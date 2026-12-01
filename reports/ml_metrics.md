# ML Evaluation Report

## 1. Simulator validation
- Telemetry packets generated: 720
- Nodes/governorates represented: 5
- Injected anomalies: 3
- Simulator validation: PASSED

## 2. ML benchmark
The gRPC server benchmark reported:
- Samples: 500
- Injected anomalies: 30
- Detected anomalies: 25
- Precision: 0.8000
- Recall: 0.6667
- F1-score: 0.7273

These metrics describe the reported gRPC benchmark. They should not be attributed
to Isolation Forest or Rolling Z-score individually without separate evaluations.

## 3. Functional checks
- Voltage at 175 V: CRITICAL, anomaly score 1.0
- Voltage at 230 V: LOW, anomaly score 0.0
- Feeder load at 95%: CRITICAL, anomaly score 1.0

## 4. Django tests
The Django test suite completed successfully: 32 tests, OK.

## 5. Notes
The benchmark metrics above are the reported results. Separate Precision,
Recall and F1-score values for each ML algorithm have not been established here.
