"""Accès à score_reading (contrat C3) : fonction d'Amina si Django est disponible, sinon stub.

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
import importlib
import logging
import os

from agent.ml_stub import score_reading as stub_score_reading

log = logging.getLogger(__name__)
REAL_MODULE = "tunisovereign_core.ml_anomaly"


def _load_real():
    return importlib.import_module(REAL_MODULE).score_reading


def score(node_code: str, metric: str, value: float):
    """Renvoie (résultat C3, source) ; la source vaut "ml_anomaly" ou "stub"."""
    if os.getenv("SCORING_BACKEND", "auto").lower() != "stub":
        try:
            return _load_real()(node_code, metric, value), "ml_anomaly"
        except Exception as exc:  # repli sur le stub, mais on le signale
            log.warning("score_reading d'Amina indisponible, repli sur le stub : %s", exc)
    return stub_score_reading(node_code, metric, value), "stub"
