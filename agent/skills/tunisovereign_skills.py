"""Skills modulaires SolarSouk (Track 7)."""
import hashlib
import math
import re
import secrets

from contracts.web3_zk_client import make_commitment, anchor_settlement

from agent.llm import chat_json
from mcp_server.tunisovereign_mcp import (
    check_feeder_headroom,
    compute_pump_schedule,
    estimate_carbon_credits,
)


def _local_commitment(node_code: str, reading: float, quota: float, salt: str) -> str:
    """C = SHA-256(node_code | reading | quota | salt). Provisoire : sera remplacé
    par la fonction officielle de Ritej."""
    data = f"{node_code}|{reading:.1f}|{quota:.1f}|{salt}"
    return "0x" + hashlib.sha256(data.encode("utf-8")).hexdigest()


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


_SYSTEM_PROMPT = (
    "Tu extrais l'intention d'un message en darija tunisienne, arabizi ou français "
    "adressé Ã  un système de gestion de pompe d'irrigation solaire. "
    'Réponds uniquement en JSON : {"device": "pump" ou "unknown", '
    '"requested_start": "HH:MM"} (format 24h). '
    '"ce soir" ou "el achiya" = 18:00. Si aucune heure n\'est donnée, utilise "12:00".'
)


def _valid_time(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None


class DarjaIntentParserSkill:
    """Skill 1 : texte Darja/Français -> intention structurée (LLM, repli sur des règles)."""

    def __init__(self):
        self.skill_name = "DarjaIntentParserSkill"

    def _parse_rules(self, text: str) -> dict:
        t = text.lower()
        return {
            "device": "pump" if any(w in t for w in ("pompa", "pompe", "pump")) else "unknown",
            "requested_start": _parse_start_time(text),
        }

    def _parse_llm(self, text: str):
        out = chat_json(_SYSTEM_PROMPT, text)
        if (
            isinstance(out, dict)
            and out.get("device") in ("pump", "unknown")
            and _valid_time(out.get("requested_start"))
        ):
            return {"device": out["device"], "requested_start": out["requested_start"]}
        return None

    def execute(self, text: str, default_node: str, microgrid: str = None) -> dict:
        parsed = self._parse_llm(text)
        parser = "llm"
        if parsed is None:
            parsed, parser = self._parse_rules(text), "rules"
        return {
            "microgrid": microgrid,
            "device": parsed["device"],
            "requested_start": parsed["requested_start"],
            "node_code": default_node,
            "original_text": text,
            "parser": parser,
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
    """Creates a private commitment and anchors it on Anvil."""

    def __init__(self):
        self.skill_name = "ZKGreenEnergyOriginProverSkill"

    def execute(
        self,
        node_code: str,
        within_limit: bool,
        governorate: str,
        thread_id: str,
        allocated_kwh: int,
        max_quota_kwh: int,
    ) -> dict:

        if not within_limit:
            return {
                "commitment_hash": None,
                "tx_hash": None,
                "block_number": None,
                "salt": None,
                "private_witness": None,
            }

        if allocated_kwh < 0 or max_quota_kwh <= 0:
            raise ValueError("Invalid energy allocation or quota.")

        if allocated_kwh > max_quota_kwh:
            raise ValueError("Energy allocation exceeds daily quota.")

        private_witness = {
            "node_id": node_code,
            "exact_kwh": int(allocated_kwh),
            "limit_kwh": int(max_quota_kwh),
        }

        salt = secrets.token_hex(32)

        commitment_hash = make_commitment(private_witness, salt)

        chain_receipt = anchor_settlement(
            commitment_hash=commitment_hash,
            governorate=governorate,
            thread_id=thread_id,
            allocated=int(allocated_kwh),
            max_quota=int(max_quota_kwh),
        )

        return {
            "commitment_hash": chain_receipt["commitment_hash"],
            "tx_hash": chain_receipt["tx_hash"],
            "block_number": chain_receipt["block_number"],
            "salt": salt,
            "private_witness": private_witness,
        }


class IrradianceAndLoadForecasterSkill:
    """Skill 4 : prévision de production solaire (courbe en cloche simple, déterministe)."""

    PERFORMANCE_RATIO = 0.8
    SUNRISE_H, SUNSET_H = 6.0, 18.0

    def __init__(self):
        self.skill_name = "IrradianceAndLoadForecasterSkill"

    def execute(self, panel_kwp: float = 60.0, hour: str = "11:00", cloud_factor: float = 1.0) -> dict:
        hh, mm = hour.split(":")
        h = int(hh) + int(mm) / 60
        cloud = min(1.0, max(0.0, cloud_factor))
        peak = panel_kwp * self.PERFORMANCE_RATIO * cloud
        if self.SUNRISE_H <= h <= self.SUNSET_H:
            gen = peak * math.sin(math.pi * (h - self.SUNRISE_H) / (self.SUNSET_H - self.SUNRISE_H))
        else:
            gen = 0.0
        return {"hour": hour, "forecast_gen_kw": round(gen, 1), "peak_gen_kw": round(peak, 1)}
