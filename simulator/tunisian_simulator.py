
"""
SolarSouk-STEG telemetry simulator.

Generates six solar/electrical metrics across five Tunisian governorates.
Injects three labelled anomalies:
1. Evening feeder overload
2. Voltage sag
3. Inverter generation failure

Each packet follows the fields defined in tunisovereign.proto.
"""

"""
SolarSouk-STEG telemetry simulator.

Generates six solar/electrical metrics for 12 nodes in 4 Tunisian micro-grids
(Tozeur, Kebili, Tataouine, Sfax), following decision D2 of docs/CONTRACTS.md.

Realistic patterns:
- bell-shaped solar curve (zero at night, peak around 13:00 Tunis time)
- cloud dips shared by all nodes of the same governorate
- irrigation pumps running in the morning and in the evening
- low-sun evening peak on the feeder

Three labelled anomalies (scenarios D3):
1. Evening feeder overload   (KEB-PUMP-01, 19:00)
2. Voltage sag               (TOZ-FARM-01, 11:00)
3. Inverter generation drop  (SFX-SME-01,  13:00)

Reproducible: the same --seed and --date give exactly the same data.
Labels are written to a JSON file for the F1 evaluation.

Each packet follows the fields defined in tunisovereign.proto.

Usage:
    python -m simulator.tunisian_simulator --seed 42 --labels data/labels.json
"""

import argparse
import hashlib
import hmac
import json
import math
import os
import random
from datetime import datetime, timedelta, timezone


TUNIS_TZ = timezone(timedelta(hours=1))

# Node codes follow D2: <GOV3>-<TYPE>-<NN>
GOVERNORATE_NODES = [
    {"node_code": "TOZ-FARM-01", "governorate": "Tozeur", "site_type": "FARM"},
    {"node_code": "TOZ-SME-01", "governorate": "Tozeur", "site_type": "SME"},
    {"node_code": "TOZ-PUMP-01", "governorate": "Tozeur", "site_type": "PUMP"},
    {"node_code": "KEB-FARM-01", "governorate": "Kebili", "site_type": "FARM"},
    {"node_code": "KEB-SME-01", "governorate": "Kebili", "site_type": "SME"},
    {"node_code": "KEB-PUMP-01", "governorate": "Kebili", "site_type": "PUMP"},
    {"node_code": "TAT-FARM-01", "governorate": "Tataouine", "site_type": "FARM"},
    {"node_code": "TAT-SME-01", "governorate": "Tataouine", "site_type": "SME"},
    {"node_code": "TAT-PUMP-01", "governorate": "Tataouine", "site_type": "PUMP"},
    {"node_code": "SFX-FARM-01", "governorate": "Sfax", "site_type": "FARM"},
    {"node_code": "SFX-SME-01", "governorate": "Sfax", "site_type": "SME"},
    {"node_code": "SFX-PUMP-01", "governorate": "Sfax", "site_type": "PUMP"},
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

# Injected anomalies (day 1 only). Values are outside the D4 thresholds.
ANOMALY_SCENARIOS = [
    {
        "node_code": "KEB-PUMP-01",
        "hour": 19,
        "metric_type": "FEEDER_LOAD_PCT",
        "value": 104.0,
        "anomaly_type": "EVENING_FEEDER_OVERLOAD",
    },
    {
        "node_code": "TOZ-FARM-01",
        "hour": 11,
        "metric_type": "VOLTAGE",
        "value": 175.0,
        "anomaly_type": "VOLTAGE_SAG",
    },
    {
        "node_code": "SFX-SME-01",
        "hour": 13,
        "metric_type": "GEN_KW",
        "value": 0.0,
        "anomaly_type": "INVERTER_GENERATION_FAILURE",
    },
]

PUMP_HOURS = {6, 7, 8, 18, 19, 20}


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


def _cloud_factors(rng, governorates, hours):
    """Cloud cover shared by all nodes of one governorate (1.0 = clear sky)."""
    factors = {}
    for gov in governorates:
        for hour in range(hours):
            if rng.random() < 0.10:
                factors[(gov, hour)] = rng.uniform(0.45, 0.80)
            else:
                factors[(gov, hour)] = 1.0
    return factors


def generate_telemetry_batch(
    hours=24,
    inject_anomalies=True,
    secret_key=DEFAULT_SECRET_KEY,
    seed=42,
    start_date=None,
):
    """Generate telemetry packets and labelled anomaly examples.

    start_date: "YYYY-MM-DD" (Tunis time). Defaults to today.
    """
    rng = random.Random(seed)
    packets = []

    if start_date is None:
        now = datetime.now(TUNIS_TZ)
        start_time = now.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        y, m, d = (int(x) for x in str(start_date).split("-"))
        start_time = datetime(y, m, d, tzinfo=TUNIS_TZ)

    governorates = sorted({n["governorate"] for n in GOVERNORATE_NODES})
    clouds = _cloud_factors(rng, governorates, hours)

    scenarios = {
        (s["node_code"], s["hour"], s["metric_type"]): s
        for s in ANOMALY_SCENARIOS
    }

    for hour in range(hours):
        timestamp_dt = start_time + timedelta(hours=hour)
        timestamp = timestamp_dt.isoformat()
        hour_of_day = hour % 24

        # Bell-shaped daylight: zero at night, maximum around 12-13h.
        daylight = max(0.0, math.sin(math.pi * (hour_of_day - 6) / 12.0))
        # Low-sun evening peak centred on 20:00.
        evening = math.exp(-(((hour_of_day - 20) / 2.0) ** 2))

        for node in GOVERNORATE_NODES:
            cloud = clouds[(node["governorate"], hour)]

            irradiance = 900.0 * daylight * cloud + rng.uniform(-20.0, 20.0)
            irradiance = min(1000.0, max(0.0, irradiance))

            gen_kw = max(
                0.0,
                12.0 * (irradiance / 1000.0) + rng.uniform(-0.3, 0.3),
            )
            batt_soc = min(
                100.0,
                max(
                    15.0,
                    60.0
                    + 15.0 * math.sin(2 * math.pi * hour_of_day / 24)
                    + rng.uniform(-2.0, 2.0),
                ),
            )
            if hour_of_day in PUMP_HOURS:
                pump_kw = max(0.0, 5.0 + rng.uniform(-0.7, 0.7))
            else:
                pump_kw = max(0.0, 0.3 + rng.uniform(-0.2, 0.2))
            voltage = 230.0 + rng.uniform(-3.0, 3.0)
            feeder_load_pct = (
                50.0 + 10.0 * daylight + 22.0 * evening
                + rng.uniform(-3.0, 3.0)
            )

            readings = {
                "GEN_KW": gen_kw,
                "BATT_SOC": batt_soc,
                "PUMP_KW": pump_kw,
                "VOLTAGE": voltage,
                "FEEDER_LOAD_PCT": feeder_load_pct,
                "IRRADIANCE": irradiance,
            }

            anomaly_by_metric = {}
            if inject_anomalies:
                for metric_type in METRIC_TYPES:
                    scenario = scenarios.get(
                        (node["node_code"], hour, metric_type)
                    )
                    if scenario:
                        readings[metric_type] = scenario["value"]
                        anomaly_by_metric[metric_type] = scenario["anomaly_type"]

            for metric_type in METRIC_TYPES:
                value = round(readings[metric_type], 2)
                anomaly_type = anomaly_by_metric.get(metric_type)

                packets.append({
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
                })

    return packets


def save_labels(packets, path):
    """Write the injected anomalies to a JSON file (ground truth)."""
    labels = [
        {
            "node_code": p["node_code"],
            "governorate": p["governorate"],
            "hour": p["hour"],
            "iso_timestamp": p["iso_timestamp"],
            "metric_type": p["metric_type"],
            "value": p["value"],
            "anomaly_type": p["anomaly_type"],
        }
        for p in packets
        if p["is_anomaly"]
    ]
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(labels, f, indent=2)
    return labels


def _parse_args():
    parser = argparse.ArgumentParser(description="SolarSouk telemetry simulator")
    parser.add_argument("--seed", type=int, default=42, help="random seed")
    parser.add_argument("--hours", type=int, default=24, help="hours to simulate")
    parser.add_argument("--date", default=None, help="start date YYYY-MM-DD (Tunis time)")
    parser.add_argument("--no-anomalies", action="store_true", help="normal data only")
    parser.add_argument("--labels", default=None, help="write labels JSON to this path")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    batch = generate_telemetry_batch(
        hours=args.hours,
        inject_anomalies=not args.no_anomalies,
        seed=args.seed,
        start_date=args.date,
    )

    print(f"Seed: {args.seed}")
    print(f"Generated packets: {len(batch)}")
    print(f"Nodes: {len(GOVERNORATE_NODES)}")
    print(f"Metrics: {', '.join(METRIC_TYPES)}")

    anomalies = [p for p in batch if p["is_anomaly"]]
    print(f"Injected anomaly packets: {len(anomalies)}")
    for packet in anomalies:
        print(
            f"{packet['anomaly_type']}: "
            f"{packet['node_code']} | {packet['metric_type']}="
            f"{packet['value']} | hour={packet['hour']}"
        )

    if args.labels:
        save_labels(batch, args.labels)
        print(f"Labels saved to {args.labels}")

    assert len(batch) == args.hours * len(GOVERNORATE_NODES) * len(METRIC_TYPES)
    assert {p["metric_type"] for p in batch} == set(METRIC_TYPES)
    if not args.no_anomalies and args.hours >= 20:
        assert len(anomalies) == 3

    print("Simulator validation: PASSED")
