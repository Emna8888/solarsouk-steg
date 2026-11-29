
"""
SolarSouk-STEG telemetry simulator.

Generates six solar/electrical metrics across five Tunisian governorates.
Injects three labelled anomalies:
1. Evening feeder overload
2. Voltage sag
3. Inverter generation failure

Each packet follows the fields defined in tunisovereign.proto.
"""

import hashlib
import hmac
import math
import random
from datetime import datetime, timedelta, timezone


GOVERNORATE_NODES = [
    {"node_code": "KAS-SBEITLA-PLOT-04", "governorate": "Kasserine"},
    {"node_code": "SBZ-REGUEB-PLOT-02", "governorate": "Sidi_Bouzid"},
    {"node_code": "GAF-METLAOUI-NODE-01", "governorate": "Gafsa"},
    {"node_code": "KAI-CHERARDA-PLOT-07", "governorate": "Kairouan"},
    {"node_code": "TOZ-NEFTA-OASIS-03", "governorate": "Tozeur"},
]

METRIC_TYPES = [
    "GEN_KW",
    "BATT_SOC",
    "PUMP_KW",
    "VOLTAGE",
    "FEEDER_LOAD_PCT",
    "IRRADIANCE",
]

DEFAULT_SECRET_KEY = "tunisovereign-hmac"


def sign_packet(node_code, governorate, metric_type, value, iso_timestamp, secret_key):
    """Create an HMAC-SHA256 signature for a telemetry packet."""
    payload = (
        f"{node_code}|{governorate}|{metric_type}|"
        f"{value:.2f}|{iso_timestamp}"
    )
    return hmac.new(
        secret_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_telemetry_batch(
    hours=24,
    inject_anomalies=True,
    secret_key=DEFAULT_SECRET_KEY,
):
    """Generate telemetry packets and labelled anomaly examples."""
    rng = random.Random(42)
    packets = []

    # Use a consistent starting time for all readings in this run.
    start_time = datetime.now(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )

    for hour in range(hours):
        timestamp = (start_time + timedelta(hours=hour)).isoformat()

        # Simplified daylight cycle: zero at night, peaks around midday.
        daylight = max(0.0, math.sin(math.pi * (hour - 6) / 12.0))
        irradiance_base = 900.0 * daylight

        for node_index, node in enumerate(GOVERNORATE_NODES):
            irradiance = max(
                0.0, irradiance_base + rng.uniform(-25.0, 25.0)
            )
            irradiance = min(1000.0, irradiance)

            gen_kw = max(
                0.0,
                12.0 * (irradiance / 1000.0) + rng.uniform(-0.3, 0.3),
            )
            batt_soc = min(
                100.0,
                max(15.0, 60.0 + 15.0 * math.sin(2 * math.pi * hour / 24)
                    + rng.uniform(-2.0, 2.0)),
            )
            pump_kw = max(0.0, 5.0 + rng.uniform(-0.7, 0.7))
            voltage = 230.0 + rng.uniform(-3.0, 3.0)
            feeder_load_pct = 55.0 + 15.0 * daylight + rng.uniform(-4.0, 4.0)

            readings = {
                "GEN_KW": gen_kw,
                "BATT_SOC": batt_soc,
                "PUMP_KW": pump_kw,
                "VOLTAGE": voltage,
                "FEEDER_LOAD_PCT": feeder_load_pct,
                "IRRADIANCE": irradiance,
            }

            # Inject three clearly labelled anomalies into one node.
            is_target_node = node_index == 0
            anomaly_by_metric = {}

            if inject_anomalies and is_target_node:
                if hour == 19:
                    readings["FEEDER_LOAD_PCT"] = 112.0
                    anomaly_by_metric["FEEDER_LOAD_PCT"] = "EVENING_FEEDER_OVERLOAD"

                if hour == 11:
                    readings["VOLTAGE"] = 175.0
                    anomaly_by_metric["VOLTAGE"] = "VOLTAGE_SAG"

                if hour == 13:
                    # Failure while sunlight is available.
                    readings["GEN_KW"] = 0.0
                    anomaly_by_metric["GEN_KW"] = "INVERTER_GENERATION_FAILURE"

            for metric_type in METRIC_TYPES:
                value = round(readings[metric_type], 2)
                anomaly_type = anomaly_by_metric.get(metric_type)

                packet = {
                    "hour": hour,
                    "node_code": node["node_code"],
                    "governorate": node["governorate"],
                    "metric_type": metric_type,
                    "value": value,
                    "iso_timestamp": timestamp,
                    "signature_hmac": sign_packet(
                        node["node_code"],
                        node["governorate"],
                        metric_type,
                        value,
                        timestamp,
                        secret_key,
                    ),
                    # Labels are for local testing/evaluation.
                    # They are not fields in the protobuf contract.
                    "is_anomaly": anomaly_type is not None,
                    "anomaly_type": anomaly_type or "NORMAL",
                }
                packets.append(packet)

    return packets


if __name__ == "__main__":
    batch = generate_telemetry_batch()

    print(f"Generated packets: {len(batch)}")
    print(f"Governorates/nodes: {len(GOVERNORATE_NODES)}")
    print(f"Metrics: {', '.join(METRIC_TYPES)}")

    anomalies = [p for p in batch if p["is_anomaly"]]
    print(f"Injected anomaly packets: {len(anomalies)}")

    for packet in anomalies:
        print(
            f"{packet['anomaly_type']}: "
            f"{packet['node_code']} | {packet['metric_type']}="
            f"{packet['value']} | hour={packet['hour']}"
        )

    assert len(batch) == 24 * len(GOVERNORATE_NODES) * len(METRIC_TYPES)
    assert {p["metric_type"] for p in batch} == set(METRIC_TYPES)
    assert len(anomalies) == 3

    print("Simulator validation: PASSED")
