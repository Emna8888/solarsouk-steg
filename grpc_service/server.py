
import os
import sys
import hmac
import hashlib
from concurrent import futures

import grpc

# Make generated protobuf modules importable.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from grpc_service import tunisovereign_pb2
from grpc_service import tunisovereign_pb2_grpc


SECRET_KEY = os.getenv(
    "TELEMETRY_HMAC_SECRET",
    "tunisovereign-hmac",
)

ALLOWED_METRICS = {
    "GEN_KW",
    "BATT_SOC",
    "PUMP_KW",
    "VOLTAGE",
    "FEEDER_LOAD_PCT",
    "IRRADIANCE",
}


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

            self.readings.append({
                "node_code": packet.node_code,
                "governorate": packet.governorate,
                "metric_type": packet.metric_type,
                "value": packet.value,
                "iso_timestamp": packet.iso_timestamp,
            })
            accepted_count += 1

            # Initial threshold checks; ML detection comes later.
            if (
                packet.metric_type == "FEEDER_LOAD_PCT"
                and packet.value > 100
            ):
                anomaly_triggered = True

            if (
                packet.metric_type == "VOLTAGE"
                and packet.value < 200
            ):
                anomaly_triggered = True

        print(f"Accepted {accepted_count} telemetry packets.")

        return tunisovereign_pb2.IngestAck(
            accepted_count=accepted_count,
            anomaly_triggered=anomaly_triggered,
            agent_thread_id="",
        )

    def TriggerUrgentAudit(self, request, context):
        # Temporary response; real audit-agent integration comes later.
        return tunisovereign_pb2.AuditResponse(
            status="RECEIVED",
            tx_hash="",
        )


def serve():
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=10)
    )

    tunisovereign_pb2_grpc.add_TelemetryIngestServiceServicer_to_server(
        TelemetryIngestServicer(),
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