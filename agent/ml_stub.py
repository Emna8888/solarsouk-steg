"""Stub de score_reading (contrat C3, Amina). A remplacer par son import réel."""

FEEDER_CRITICAL_PCT = 92.0
FEEDER_MEDIUM_PCT = 85.0


def score_reading(node_code: str, metric: str, value: float) -> dict:
    if value > FEEDER_CRITICAL_PCT:
        severity = "CRITICAL"
    elif value > FEEDER_MEDIUM_PCT:
        severity = "MEDIUM"
    else:
        severity = "LOW"
    return {"score": round(min(value / 100.0, 1.0), 2), "severity": severity, "forecast_24h": value}