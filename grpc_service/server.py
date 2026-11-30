
import os
import sys
import hmac
import hashlib
from datetime import datetime
from concurrent import futures
from threading import Lock

import grpc

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from grpc_service import tunisovereign_pb2
from grpc_service import tunisovereign_pb2_grpc
from backend.tunisovereign_core.ml_anomaly import (
    TunisianTelemetryAnomalyEngine,
    METRIC_TYPES,
    forecast_peak_load,
)

SECRET_KEY = os.getenv(
    "TELEMETRY_HMAC_SECRET",
    "tunisovereign-hmac",
)

ALLOWED_METRICS = set(METRIC_TYPES)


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


class TelemetryIngestServicer(
    tunisovereign_pb2_grpc.TelemetryIngestServiceServicer
):
    def __init__(self):
        self.readings = []
        self.hourly_loads = {}
        self.pending_observations = {}
        self.lock = Lock()

        self.anomaly_engine = TunisianTelemetryAnomalyEngine()
        metrics = (
            self.anomaly_engine.fit_and_evaluate_synthetic_benchmark()
        )
        print("ML benchmark initialized:", metrics)

    def StreamTelemetry(self, request_iterator, context):
        accepted_count = 0
        anomaly_triggered = False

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

            reading = {
                "node_code": packet.node_code,
                "governorate": packet.governorate,
                "metric_type": packet.metric_type,
                "value": packet.value,
                "iso_timestamp": packet.iso_timestamp,
            }

            with self.lock:
                self.readings.append(reading)
                accepted_count += 1

                metric = packet.metric_type
                value = float(packet.value)

                # 1. Store feeder load by node and hour.
                if metric == "FEEDER_LOAD_PCT":
                    try:
                        timestamp = datetime.fromisoformat(
                            packet.iso_timestamp.replace("Z", "+00:00")
                        )
                    except ValueError:
                        context.abort(
                            grpc.StatusCode.INVALID_ARGUMENT,
                            "Invalid ISO timestamp",
                        )

                    hour_key = timestamp.replace(
                        minute=0,
                        second=0,
                        microsecond=0,
                    ).isoformat()

                    self.hourly_loads.setdefault(
                        packet.node_code, {}
                    )[hour_key] = value

                # 2. Immediate rule-based anomaly detection.
                if metric == "FEEDER_LOAD_PCT" and value > 100:
                    anomaly_triggered = True
                    print(
                        f"FEEDER OVERLOAD: {packet.node_code}, "
                        f"value={value}"
                    )

                if metric == "VOLTAGE" and value < 200:
                    anomaly_triggered = True
                    print(
                        f"VOLTAGE SAG: {packet.node_code}, "
                        f"value={value}"
                    )

                # 3. Rolling Z-score.
                z_result = self.anomaly_engine.rolling_z_score(
                    metric,
                    value,
                    node_code=packet.node_code,
                )

                if z_result["is_anomaly"]:
                    anomaly_triggered = True
                    print(
                        f"ROLLING Z-SCORE ANOMALY: {packet.node_code}, "
                        f"{metric}={value}, "
                        f"z_score={z_result['z_score']}"
                    )

                # 4. Collect metrics for each node and timestamp.
                key = (packet.node_code, packet.iso_timestamp)
                observation = self.pending_observations.setdefault(
                    key,
                    {
                        "node_code": packet.node_code,
                        "governorate": packet.governorate,
                        "iso_timestamp": packet.iso_timestamp,
                        "values": {},
                    },
                )

                observation["values"][metric] = value
                values = observation["values"]

                # 5. Detect inverter generation failure.
                if "GEN_KW" in values and "IRRADIANCE" in values:
                    if (
                        values["IRRADIANCE"] >= 300
                        and values["GEN_KW"] < 1
                    ):
                        anomaly_triggered = True
                        print(
                            f"INVERTER GENERATION FAILURE: "
                            f"{packet.node_code}, "
                            f"GEN_KW={values['GEN_KW']}, "
                            f"IRRADIANCE={values['IRRADIANCE']}"
                        )

                # 6. Run Isolation Forest with all six metrics.
                if all(name in values for name in METRIC_TYPES):
                    features = [
                        values[name] for name in METRIC_TYPES
                    ]

                    prediction = self.anomaly_engine.model.predict(
                        [features]
                    )[0]

                    if prediction == -1:
                        anomaly_triggered = True
                        print(
                            f"ISOLATION FOREST ANOMALY: "
                            f"{packet.node_code} at "
                            f"{packet.iso_timestamp}"
                        )

                    del self.pending_observations[key]

        print(f"Accepted {accepted_count} telemetry packets.")

        # 7. Forecast the next 24 hours for each node.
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

            hourly_values = [
                value for _, value in sorted_hours
            ]

            forecast = forecast_peak_load(
                hourly_values,
                horizon=24,
            )

            print(
                f"24H LOAD FORECAST for {node_code}: "
                f"predicted peak="
                f"{forecast['predicted_peak_load_pct']}%, "
                f"peak in "
                f"{forecast['peak_hour_ahead']} hour(s)"
            )

        return tunisovereign_pb2.IngestAck(
            accepted_count=accepted_count,
            anomaly_triggered=anomaly_triggered,
            agent_thread_id="",
        )

    def TriggerUrgentAudit(self, request, context):
        # Placeholder until the real audit-agent integration is implemented.
        return tunisovereign_pb2.AuditResponse(
            status="RECEIVED",
            tx_hash="",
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