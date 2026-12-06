import os
import sys
import hmac
import hashlib
from collections import deque
from datetime import datetime
from concurrent import futures
from threading import Lock

import grpc

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(PROJECT_ROOT, "backend")
for _path in (PROJECT_ROOT, BACKEND_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from grpc_service import tunisovereign_pb2
from grpc_service import tunisovereign_pb2_grpc
from backend.tunisovereign_core.ml_anomaly import (
    TunisianTelemetryAnomalyEngine,
    METRIC_TYPES,
    forecast_peak_load,
)
from simulator.tunisian_simulator import generate_telemetry_batch

# Contract C8 names the variable GRPC_HMAC_SECRET; the old name still works.
SECRET_KEY = (
    os.getenv("GRPC_HMAC_SECRET")
    or os.getenv("TELEMETRY_HMAC_SECRET")
    or "tunisovereign-hmac"
)

ALLOWED_METRICS = set(METRIC_TYPES)

# Contract C1: anomaly_type values.
ANOMALY_TYPE_BY_METRIC = {
    "FEEDER_LOAD_PCT": "FEEDER_OVERLOAD",
    "VOLTAGE": "VOLTAGE_DEVIATION",
    "GEN_KW": "GENERATION_DROP",
}

# The agent can be slow (LLM): limit how many runs one stream can start.
MAX_AGENT_CALLS_PER_STREAM = 3


def verify_signature(packet):
    """Verify the packet's HMAC-SHA256 signature."""
    payload = (
        f"{packet.node_code}|{packet.governorate}|"
        f"{packet.metric_type}|{packet.value:.2f}|"
        f"{packet.iso_timestamp}"
    )

    expected_signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(
        packet.signature_hmac,
        expected_signature,
    )


def _init_django():
    """
    Connect to Emna's Django models and to the agent bridge.

    Returns a dict, or None when the database is not available. In that
    case the server still works, but only in memory (no database writes).
    Set GRPC_SAVE_TO_DB=0 to disable the database on purpose.
    """
    if os.getenv("GRPC_SAVE_TO_DB", "1") != "1":
        print("Database writes disabled (GRPC_SAVE_TO_DB=0).")
        return None
    try:
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
        import django

        django.setup()
        from tunisovereign_core import models
        from tunisovereign_core.agent_bridge import call_agent
        from tunisovereign_core.n8n_alerts import send_critical_anomaly_alert

        models.EnergyNode.objects.exists()  # fails now if the DB is down
        print("Django database connected: telemetry will be saved.")
        return {"models": models, "call_agent": call_agent, "send_critical_anomaly_alert": send_critical_anomaly_alert}
    except Exception as exc:  # noqa: BLE001
        print(f"WARNING: database unavailable ({exc!r}); running in memory only.")
        return None


def _build_engine():
    """
    Train the Isolation Forest on NORMAL simulator days only.

    Seeds 1..7 are different from the test day (seed 42).
    """
    engine = TunisianTelemetryAnomalyEngine(contamination=0.01)
    train = []
    for seed in range(1, 8):
        normal = generate_telemetry_batch(
            seed=seed, inject_anomalies=False, start_date="2026-12-01"
        )
        grouped = {}
        for p in normal:
            grouped.setdefault((p["node_code"], p["hour"]), {})[
                p["metric_type"]
            ] = p["value"]
        train.extend(grouped.values())
    engine.fit(train)
    return engine


class TelemetryIngestServicer(
    tunisovereign_pb2_grpc.TelemetryIngestServiceServicer
):
    def __init__(self):
        self.readings = deque(maxlen=5000)
        self.hourly_loads = {}
        self.pending_observations = {}
        self.lock = Lock()
        self._missing_nodes_warned = set()

        self.anomaly_engine = _build_engine()
        print("Isolation Forest trained on 7 normal simulated days.")
        self.db = _init_django()

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------
    def _evaluate(self, obs):
        """Score one complete observation (six metrics of one node/time)."""
        values = obs["values"]
        engine = self.anomaly_engine

        rule_metrics, z_flag, iso_flag = [], False, False
        for metric in METRIC_TYPES:
            reading = dict(values)
            reading.update(
                node_code=obs["node_code"],
                metric_type=metric,
                value=values[metric],
            )
            result = engine.score_reading(reading)
            if result["rule_anomaly"]:
                rule_metrics.append(metric)
            z_flag = z_flag or result["rolling_z_anomaly"]
            iso_flag = iso_flag or result["isolation_forest_anomaly"]

        if rule_metrics or (z_flag and iso_flag):
            severity = "CRITICAL"
        elif z_flag or iso_flag:
            severity = "MEDIUM"
        else:
            severity = "LOW"

        iso_score = -float(
            engine.model.score_samples([engine._make_features(values)])[0]
        )

        return {
            "node_code": obs["node_code"],
            "governorate": obs["governorate"],
            "iso_timestamp": obs["iso_timestamp"],
            "severity": severity,
            "rule_metrics": rule_metrics,
            "z_flag": z_flag,
            "iso_flag": iso_flag,
            "iso_score": iso_score,
        }

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    def _save(self, stored_readings, events):
        """Save readings and anomaly events; run the agent on CRITICAL ones."""
        if self.db is None:
            return ""

        from django.db import close_old_connections

        models = self.db["models"]
        first_thread_id = ""
        try:
            codes = {r["node_code"] for r in stored_readings}
            nodes = {
                n.node_code: n
                for n in models.EnergyNode.objects.filter(
                    node_code__in=codes
                )
            }
            for code in codes - set(nodes):
                if code not in self._missing_nodes_warned:
                    self._missing_nodes_warned.add(code)
                    print(
                        f"WARNING: node {code} is not in the database "
                        "(run seed_demo or fix the node codes); skipped."
                    )

            rows = [
                models.TelemetryReading(
                    node=nodes[r["node_code"]],
                    timestamp=r["timestamp"],
                    metric_type=r["metric_type"],
                    value=r["value"],
                    ingestion_protocol="gRPC",
                )
                for r in stored_readings
                if r["node_code"] in nodes
            ]
            models.TelemetryReading.objects.bulk_create(rows, batch_size=500)
            print(f"Saved {len(rows)} telemetry readings to the database.")

            agent_calls = 0
            seen = set()
            alerted = set()
            for event in events:
                node = nodes.get(event["node_code"])
                if node is None:
                    continue
                row = models.AnomalyAndForecastEvent.objects.create(
                    node=node,
                    anomaly_type=event["anomaly_type"],
                    severity=event["severity"],
                    isolation_forest_score=event["iso_score"],
                )

                key = (event["node_code"], event["anomaly_type"])
                if event["severity"] == "CRITICAL" and key not in alerted:
                    alerted.add(key)
                    try:
                        self.db["send_critical_anomaly_alert"](row)
                    except Exception as exc:  # noqa: BLE001
                        print("N8N ALERT ERROR:", repr(exc))
                if (
                    event["severity"] != "CRITICAL"
                    or key in seen
                    or agent_calls >= MAX_AGENT_CALLS_PER_STREAM
                ):
                    continue
                seen.add(key)
                agent_calls += 1

                try:
                    result = self.db["call_agent"]({
                        "trigger_source": "gRPC_Anomaly",
                        "node_code": event["node_code"],
                        "microgrid": event["governorate"],
                    })
                except Exception as exc:  # noqa: BLE001
                    print(f"AGENT ERROR for {event['node_code']}: {exc!r}")
                    continue

                # Privacy (D5): no exact readings are stored here.
                execution = models.AgentLoopExecution.objects.create(
                    thread_id=result.get("thread_id", ""),
                    trigger_source="gRPC_Anomaly",
                    parsed_intent_json=result.get("parsed_intent", {}),
                    mcp_tools_invoked=result.get("mcp_tools_invoked", []),
                    skills_executed=result.get("skills_executed", []),
                    trace_json=result.get("trace", []),
                    final_recommendation=result.get(
                        "final_recommendation", ""
                    ),
                    confidence_score=float(result.get("confidence", 0.0)),
                )
                row.agent_execution = execution
                row.save(update_fields=["agent_execution"])
                first_thread_id = first_thread_id or execution.thread_id
                print(
                    f"AGENT RUN {execution.thread_id} for "
                    f"{event['node_code']} ({event['anomaly_type']})"
                )
        finally:
            close_old_connections()

        return first_thread_id

    # ------------------------------------------------------------------
    # gRPC methods
    # ------------------------------------------------------------------
    def StreamTelemetry(self, request_iterator, context):
        accepted_count = 0
        anomaly_triggered = False
        stored_readings = []
        events = []

        for packet in request_iterator:
            if packet.metric_type not in ALLOWED_METRICS:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    f"Unknown metric: {packet.metric_type}",
                )

            if not verify_signature(packet):
                context.abort(
                    grpc.StatusCode.UNAUTHENTICATED,
                    "Invalid HMAC signature",
                )

            try:
                timestamp = datetime.fromisoformat(
                    packet.iso_timestamp.replace("Z", "+00:00")
                )
            except ValueError:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    "Invalid ISO timestamp",
                )

            metric = packet.metric_type
            value = float(packet.value)

            with self.lock:
                self.readings.append({
                    "node_code": packet.node_code,
                    "governorate": packet.governorate,
                    "metric_type": metric,
                    "value": value,
                    "iso_timestamp": packet.iso_timestamp,
                })
                accepted_count += 1
                stored_readings.append({
                    "node_code": packet.node_code,
                    "timestamp": timestamp,
                    "metric_type": metric,
                    "value": value,
                })

                # Store feeder load by node and hour (for the forecast).
                if metric == "FEEDER_LOAD_PCT":
                    hour_key = timestamp.replace(
                        minute=0, second=0, microsecond=0
                    ).isoformat()
                    self.hourly_loads.setdefault(
                        packet.node_code, {}
                    )[hour_key] = value

                # Collect the six metrics of each node and timestamp.
                key = (packet.node_code, packet.iso_timestamp)
                obs = self.pending_observations.setdefault(
                    key,
                    {
                        "node_code": packet.node_code,
                        "governorate": packet.governorate,
                        "iso_timestamp": packet.iso_timestamp,
                        "values": {},
                    },
                )
                obs["values"][metric] = value

                if all(name in obs["values"] for name in METRIC_TYPES):
                    result = self._evaluate(obs)
                    del self.pending_observations[key]

                    if result["severity"] != "LOW":
                        anomaly_triggered = True
                        print(
                            f"ANOMALY {result['severity']}: "
                            f"{result['node_code']} at "
                            f"{result['iso_timestamp']} | "
                            f"rules={result['rule_metrics']} "
                            f"z={result['z_flag']} "
                            f"iso={result['iso_flag']}"
                        )
                        # One event per rule metric; z-score on voltage.
                        # Isolation-Forest-only alerts are logged, not stored.
                        types = [
                            ANOMALY_TYPE_BY_METRIC[m]
                            for m in result["rule_metrics"]
                        ]
                        if not types and result["z_flag"]:
                            types = ["VOLTAGE_DEVIATION"]
                        for anomaly_type in types:
                            events.append({**result,
                                           "anomaly_type": anomaly_type})

        print(f"Accepted {accepted_count} telemetry packets.")

        thread_id = self._save(stored_readings, events)

        # 24-hour feeder forecast per node.
        with self.lock:
            load_history = {
                node: dict(hours)
                for node, hours in self.hourly_loads.items()
            }

        for node_code, hourly_data in load_history.items():
            sorted_hours = sorted(hourly_data.items())
            if len(sorted_hours) < 24:
                print(
                    f"FORECAST SKIPPED: {node_code} has only "
                    f"{len(sorted_hours)} hourly observations; "
                    "24 are required."
                )
                continue
            forecast = forecast_peak_load(
                [value for _, value in sorted_hours], horizon=24
            )
            print(
                f"24H LOAD FORECAST for {node_code}: "
                f"predicted peak={forecast['predicted_peak_load_pct']}%, "
                f"peak in {forecast['peak_hour_ahead']} hour(s)"
            )

        return tunisovereign_pb2.IngestAck(
            accepted_count=accepted_count,
            anomaly_triggered=anomaly_triggered,
            agent_thread_id=thread_id,
        )

    def TriggerUrgentAudit(self, request, context):
        if self.db is None:
            return tunisovereign_pb2.AuditResponse(
                status="RECEIVED", tx_hash=""
            )
        try:
            result = self.db["call_agent"]({
                "trigger_source": "Scheduled_Audit",
                "node_code": request.node_code,
                "microgrid": "",
            })
        except Exception as exc:  # noqa: BLE001
            return tunisovereign_pb2.AuditResponse(
                status=f"ERROR: {exc}", tx_hash=""
            )
        return tunisovereign_pb2.AuditResponse(
            status="COMPLETED", tx_hash=result.get("tx_hash", "")
        )


def serve():
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=10)
    )

    servicer = TelemetryIngestServicer()

    tunisovereign_pb2_grpc.add_TelemetryIngestServiceServicer_to_server(
        servicer,
        server,
    )

    port = server.add_insecure_port("[::]:50051")
    if port == 0:
        raise RuntimeError("Could not bind gRPC server to port 50051.")

    server.start()
    print(f"SolarSouk-STEG gRPC server running on port {port}.")

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("Stopping gRPC server...")
        server.stop(grace=2).wait()


if __name__ == "__main__":
    serve()


"""
2. Understand what this code does
- StreamTelemetry receives the stream of telemetry packets from the simulator.
- verify_signature() checks that each packet's HMAC signature is valid.
- ALLOWED_METRICS ensures the metric name belongs to the six metrics defined for your project.
- self.readings temporarily stores valid readings in memory.
- IngestAck sends the client a response with the number of accepted packets.
- TriggerUrgentAudit currently returns a temporary response; it does not yet trigger the real audit agent.
- The initial anomaly checks detect feeder overload and voltage sag. The inverter failure will need context-aware detection and will be handled as we implement the ML pipeline.
Bel tounsi: el simulator howa elli ykawwen les données, w el gRPC server howa elli يستقبلhom. Baad ma yest9bel kol packet, yet2akked elli el signature s7i7a, 
w baad ya9belha. Taw les données mazelt yetkhaznou temporairement fi mémoire, mouch fi base de données.
"""