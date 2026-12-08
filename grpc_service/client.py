"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""


import grpc

from grpc_service import tunisovereign_pb2
from grpc_service import tunisovereign_pb2_grpc
from simulator.tunisian_simulator import generate_telemetry_batch


def main():
    packets = generate_telemetry_batch()

    messages = (
        tunisovereign_pb2.TelemetryPacket(
            node_code=packet["node_code"],
            governorate=packet["governorate"],
            metric_type=packet["metric_type"],
            value=packet["value"],
            iso_timestamp=packet["iso_timestamp"],
            signature_hmac=packet["signature_hmac"],
        )
        for packet in packets
    )

    with grpc.insecure_channel("localhost:50051") as channel:
        stub = tunisovereign_pb2_grpc.TelemetryIngestServiceStub(
            channel
        )

        response = stub.StreamTelemetry(messages)

    print("\n--- gRPC ingestion result ---")
    print(f"Packets generated: {len(packets)}")
    print(f"Packets accepted: {response.accepted_count}")
    print(f"Anomaly triggered: {response.anomaly_triggered}")

    if response.accepted_count == len(packets):
        print("Client validation: PASSED")
    else:
        print("Client validation: FAILED")


if __name__ == "__main__":
    main()
