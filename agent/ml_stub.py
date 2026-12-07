"""Stub de score_reading (contrat C3). Utilisé quand la fonction d'Amina n'est pas disponible
(tests, démo hors Django). Même seuil qu'elle (D4) : CRITICAL au-dessus de 92 %, sinon LOW.

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

FEEDER_CRITICAL_PCT = 92.0


def score_reading(node_code: str, metric: str, value: float) -> dict:
    critical = value > FEEDER_CRITICAL_PCT
    return {
        "score": 1.0 if critical else 0.0,
        "severity": "CRITICAL" if critical else "LOW",
        "forecast_24h": 0.0,  # comme la vraie fonction tant qu'il n'y a pas 24 mesures
    }
