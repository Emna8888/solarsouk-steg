"""
Evaluate the anomaly engine on simulator data using the labels file.

- The Isolation Forest is trained on NORMAL days only (seeds 1..7, no anomalies).
- It is tested on a different day (seed 42) that contains the 3 injected anomalies.
- Evaluation unit: one (node, hour). A node-hour is "detected" if any of its six
  metrics is flagged. It is "true" if it appears in the labels.

Usage:
    python -m simulator.evaluate_ml
    python -m simulator.evaluate_ml --report reports/ml_metrics.md

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import argparse
import os
from collections import defaultdict

from sklearn.metrics import f1_score, precision_score, recall_score

from backend.tunisovereign_core.ml_anomaly import (
    METRIC_TYPES,
    TunisianTelemetryAnomalyEngine,
)
from simulator.tunisian_simulator import generate_telemetry_batch

TRAIN_SEEDS = range(1, 8)
TEST_SEED = 42
DATE = "2026-12-01"


def _by_node_hour(packets):
    grouped = defaultdict(dict)
    labels = {}
    for p in packets:
        key = (p["node_code"], p["hour"])
        grouped[key][p["metric_type"]] = p["value"]
        if p["is_anomaly"]:
            labels[key] = p["anomaly_type"]
    return grouped, labels


def evaluate(contamination=0.01, z_threshold=3.0, use_z=True):
    engine = TunisianTelemetryAnomalyEngine(
        contamination=contamination, z_threshold=z_threshold
    )

    train = []
    for seed in TRAIN_SEEDS:
        normal = generate_telemetry_batch(
            seed=seed, inject_anomalies=False, start_date=DATE
        )
        grouped, _ = _by_node_hour(normal)
        train.extend(grouped.values())
    engine.fit(train)

    test = generate_telemetry_batch(seed=TEST_SEED, start_date=DATE)
    grouped, labels = _by_node_hour(test)

    y_true, y_pred, details = [], [], []
    for key in sorted(grouped, key=lambda k: (k[1], k[0])):
        node_code, hour = key
        flagged = {"rule": False, "z": False, "iso": False}
        for metric in METRIC_TYPES:
            reading = dict(grouped[key])
            reading.update(node_code=node_code, metric_type=metric,
                           value=grouped[key][metric])
            r = engine.score_reading(reading)
            flagged["rule"] |= r["rule_anomaly"]
            flagged["z"] |= r["rolling_z_anomaly"]
            flagged["iso"] |= r["isolation_forest_anomaly"]
        detected = flagged["iso"] or flagged["rule"] or (use_z and flagged["z"])
        y_true.append(1 if key in labels else 0)
        y_pred.append(1 if detected else 0)
        details.append((key, labels.get(key), flagged, detected))

    return {
        "details": details,
        "samples": len(y_true),
        "injected": sum(y_true),
        "detected": sum(y_pred),
        "tp": sum(1 for t, p in zip(y_true, y_pred) if t and p),
        "precision": round(precision_score(y_true, y_pred, zero_division=0), 4),
        "recall": round(recall_score(y_true, y_pred, zero_division=0), 4),
        "f1": round(f1_score(y_true, y_pred, zero_division=0), 4),
    }


def _print(title, res):
    print(f"\n{title}")
    print(f"  node-hours={res['samples']} injected={res['injected']} "
          f"detected={res['detected']} true_positives={res['tp']}")
    print(f"  precision={res['precision']} recall={res['recall']} f1={res['f1']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default=None)
    args = parser.parse_args()

    full = evaluate(use_z=True)
    no_z = evaluate(use_z=False)
    _print("Rules + rolling Z-score + Isolation Forest", full)
    _print("Rules + Isolation Forest (Z-score off)", no_z)

    missed = [d for d in no_z["details"] if d[1] and not d[3]]
    false_alarms = [d for d in no_z["details"] if d[3] and not d[1]]
    print(f"\nMissed anomalies (Z-score off): {[(d[0], d[1]) for d in missed]}")
    print(f"False alarms (Z-score off): {[d[0] for d in false_alarms]}")

    if args.report:
        os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write("# ML evaluation on simulator data\n\n")
            f.write("Train: 7 normal days (seeds 1-7). Test: seed 42, 3 injected "
                    "anomalies. Unit: one (node, hour).\n\n")
            f.write("| Configuration | Precision | Recall | F1 |\n|---|---|---|---|\n")
            for name, r in (("Rules + Z-score + IsolationForest", full),
                            ("Rules + IsolationForest", no_z)):
                f.write(f"| {name} | {r['precision']} | {r['recall']} | {r['f1']} |\n")
        print(f"\nReport written to {args.report}")
