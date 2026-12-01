# ML evaluation on simulator data

Train: 7 normal days (seeds 1-7). Test: seed 42, 3 injected anomalies. Unit: one (node, hour).

| Configuration | Precision | Recall | F1 |
|---|---|---|---|
| Rules + Z-score + IsolationForest | 0.6 | 1.0 | 0.75 |
| Rules + IsolationForest | 0.75 | 1.0 | 0.8571 |
