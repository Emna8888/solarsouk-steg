"""Skills modulaires SolarSouk (Track 7)."""
import random
import re

from mcp_server.tunisovereign_mcp import (
    check_feeder_headroom,
    compute_pump_schedule,
    estimate_carbon_credits,
)


def _parse_start_time(text: str) -> str:
    """Extrait l'heure demandée : '18:00', '18h', '18h30'. Sinon 'soir' = 18:00."""
    t = text.lower()
    m = re.search(r"(?<!\d)(\d{1,2})\s*[:h]\s*(\d{2})?(?!\d)", t)
    if m:
        h, mn = int(m.group(1)), int(m.group(2) or 0)
        if 0 <= h <= 23 and 0 <= mn <= 59:
            return f"{h:02d}:{mn:02d}"
    if "soir" in t:
        return "18:00"
    m = re.search(r"(?<!\d)(\d{1,2})(?!\d)", t)
    if m and 0 <= int(m.group(1)) <= 23:
        return f"{int(m.group(1)):02d}:00"
    return "12:00"


class DarjaIntentParserSkill:
    """Skill 1 : texte Darja/Français -> intention structurée."""

    def __init__(self):
        self.skill_name = "DarjaIntentParserSkill"

    def execute(self, text: str, default_node: str, microgrid: str = None) -> dict:
        t = text.lower()
        device = "pump" if any(w in t for w in ("pompa", "pompe", "pump")) else "unknown"
        return {
            "microgrid": microgrid,
            "device": device,
            "requested_start": _parse_start_time(text),
            "node_code": default_node,
            "original_text": text,
        }


class PumpPeakShavingOptimizerSkill:
    """Skill 2 : décide le décalage de la pompe en appelant les outils MCP."""

    def __init__(self):
        self.skill_name = "PumpPeakShavingOptimizerSkill"

    def execute(
        self,
        intent: dict,
        base_load_pct: float = 80.0,
        extra_kw: float = 15.0,
        forecast_gen_kw: float = 50.0,
        pump_kwh: float = 100.0,
    ) -> dict:
        requested = intent.get("requested_start", "18:00")
        node_code = intent.get("node_code", "TOZ-FARM-01")
        governorate = intent.get("microgrid") or "Tozeur"
        feeder_id = f"FEEDER-{node_code.split('-')[0]}-01"

        schedule = compute_pump_schedule(node_code, requested, forecast_gen_kw)
        optimized = schedule["optimized_start"]

        before = check_feeder_headroom(feeder_id, extra_kw, requested, base_load_pct, solar_kw=forecast_gen_kw)
        after = check_feeder_headroom(feeder_id, extra_kw, optimized, base_load_pct, solar_kw=forecast_gen_kw)
        carbon = estimate_carbon_credits(pump_kwh, governorate)

        return {
            "pump_shift": {"from": requested, "to": optimized},
            "feeder_load_before_pct": before["load_after_pct"],
            "feeder_load_after_pct": after["load_after_pct"],
            "within_limit": after["within_limit"],
            "carbon_credits_kg": carbon,
        }


class ZKGreenEnergyOriginProverSkill:
    """Skill 3 : engagement ZK (mock pour l'instant, à remplacer à l'étape suivante)."""

    def __init__(self):
        self.skill_name = "ZKGreenEnergyOriginProverSkill"

    def execute(self, node_code: str, within_limit: bool) -> dict:
        if not within_limit:
            return {"commitment_hash": None, "tx_hash": None, "block_number": None}

        commitment = "0x" + "".join([str(random.randint(0, 9)) for _ in range(64)])
        tx_hash = "0x" + "".join([str(random.randint(0, 9)) for _ in range(64)])
        return {"commitment_hash": commitment, "tx_hash": tx_hash, "block_number": 12}