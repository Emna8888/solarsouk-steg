# ML Evaluation Report

## 1. Simulator validation
- Telemetry packets generated: 720
- Nodes/governorates represented: 5
- Injected anomalies: 3
- Simulator validation: PASSED

## 2. ML benchmark — gRPC
The gRPC server benchmark reported:
- Samples: 500
- Injected anomalies: 30
- Detected anomalies: 25
- Precision: 0.8000
- Recall: 0.6667
- F1-score: 0.7273

These metrics describe the reported gRPC benchmark and should not be attributed to individual ML algorithms without separate evaluations.

## 3. ML evaluation on simulator data

Train: 7 normal days (seeds 1–7). Test: seed 42, 3 injected anomalies. Unit: one (node, hour).

| Configuration | Precision | Recall | F1 |
|---|---:|---:|---:|
| Rules + Z-score + IsolationForest | 0.6 | 1.0 | 0.75 |
| Rules + IsolationForest | 0.75 | 1.0 | 0.8571 |

## 4. Functional checks
- Voltage at 175 V: CRITICAL, anomaly score 1.0
- Voltage at 230 V: LOW, anomaly score 0.0
- Feeder load at 95%: CRITICAL, anomaly score 1.0

## 5. Django tests
The Django test suite completed successfully: 32 tests, OK.

## 6. Notes
The gRPC benchmark and simulator evaluation use different evaluation setups. Their metrics are reported separately.