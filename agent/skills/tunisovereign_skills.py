
"""Skills modulaires SolarSouk (Track 7).

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor.
"""

import math
import re
import secrets

from agent.llm import chat_json
from agent import ledger
from mcp_server.tunisovereign_mcp import (
    check_feeder_headroom,
    compute_pump_schedule,
    estimate_carbon_credits,
)


def _parse_start_time(text: str) -> str:
    """Extract the requested time. Default to 12:00."""
    t = text.lower()

    match = re.search(r"(?<!\d)(\d{1,2})\s*[:h]\s*(\d{2})?(?!\d)", t)

    if match:
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)

        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"

    if "soir" in t or "el achiya" in t:
        return "18:00"

    # Do not interpret an energy amount such as 18 kWh as a time.
    match = re.search(r"(?<!\d)(\d{1,2})(?!\d)(?!\s*kwh)", t)

    if match and 0 <= int(match.group(1)) <= 23:
        return f"{int(match.group(1)):02d}:00"

    return "12:00"


def _parse_requested_kwh(text: str):
    """Extract an explicit energy amount followed by the kWh unit."""
    match = re.search(
        r"\b(\d+(?:[.,]\d+)?)\s*kwh\b",
        text.lower(),
    )

    if not match:
        return None

    amount = float(match.group(1).replace(",", "."))

    if not math.isfinite(amount) or amount <= 0:
        return None

    return amount


def _valid_kwh(value) -> bool:
    """Check that an energy value is a positive number."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


_SYSTEM_PROMPT = (
    "Tu extrais l'intention d'un message en darija tunisienne, arabizi ou français "
    "adressé à un système de gestion de pompe d'irrigation solaire. "
    'Réponds uniquement en JSON : {"device": "pump" ou "unknown", '
    '"requested_start": "HH:MM", "requested_kwh": nombre ou null}. '
    '"ce soir" ou "el achiya" = 18:00. '
    "Si aucune heure n'est donnée, utilise 12:00. "
    "requested_kwh doit être le nombre explicitement demandé en kWh. "
    "Ne devine jamais une quantité absente."
)


def _valid_time(value) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None
    )


class DarjaIntentParserSkill:
    """Skill 1: Darja/French text to structured intent."""

    def __init__(self):
        self.skill_name = "DarjaIntentParserSkill"

    def _parse_rules(self, text: str) -> dict:
        t = text.lower()

        return {
            "device": (
                "pump"
                if any(word in t for word in ("pompa", "pompe", "pump"))
                else "unknown"
            ),
            "requested_start": _parse_start_time(text),
            "requested_kwh": _parse_requested_kwh(text),
        }

    def _parse_llm(self, text: str):
        out = chat_json(_SYSTEM_PROMPT, text)

        if (
            isinstance(out, dict)
            and out.get("device") in ("pump", "unknown")
            and _valid_time(out.get("requested_start"))
        ):
            amount = out.get("requested_kwh")

            if not _valid_kwh(amount):
                amount = _parse_requested_kwh(text)

            return {
                "device": out["device"],
                "requested_start": out["requested_start"],
                "requested_kwh": amount,
            }

        return None

    def execute(self, text: str, default_node: str, microgrid: str = None) -> dict:
        parsed = self._parse_llm(text)
        parser = "llm"

        if parsed is None:
            parsed = self._parse_rules(text)
            parser = "rules"

        return {
            "microgrid": microgrid,
            "device": parsed["device"],
            "requested_start": parsed["requested_start"],
            "requested_kwh": parsed.get("requested_kwh"),
            "node_code": default_node,
            "original_text": text,
            "parser": parser,
        }


class PumpPeakShavingOptimizerSkill:
    """Skill 2: decides pump scheduling using MCP tools."""

    def __init__(self):
        self.skill_name = "PumpPeakShavingOptimizerSkill"

    def execute(
        self,
        intent: dict,
        base_load_pct: float = 80.0,
        extra_kw: float = 15.0,
        forecast_gen_kw: float = 50.0,
        pump_kwh: float = 100.0,
        capacity_kw: float = 100.0,
    ) -> dict:
        requested = intent.get("requested_start", "18:00")
        node_code = intent.get("node_code", "TOZ-FARM-01")
        governorate = intent.get("microgrid") or "Tozeur"
        feeder_id = f"FEEDER-{node_code.split('-')[0]}-01"

        schedule = compute_pump_schedule(
            node_code,
            requested,
            forecast_gen_kw,
        )
        optimized = schedule["optimized_start"]

        before = check_feeder_headroom(
            feeder_id,
            extra_kw,
            requested,
            base_load_pct,
            capacity_kw=capacity_kw,
            solar_kw=forecast_gen_kw,
        )

        after = check_feeder_headroom(
            feeder_id,
            extra_kw,
            optimized,
            base_load_pct,
            capacity_kw=capacity_kw,
            solar_kw=forecast_gen_kw,
        )

        carbon = estimate_carbon_credits(pump_kwh, governorate)

        return {
            "pump_shift": {
                "from": requested,
                "to": optimized,
            },
            "feeder_load_before_pct": before["load_after_pct"],
            "feeder_load_after_pct": after["load_after_pct"],
            "within_limit": after["within_limit"],
            "carbon_credits_kg": carbon,
        }


class ZKGreenEnergyOriginProverSkill:
    """Skill 3: cryptographic commitment and settlement.

    exact_kwh = allocated pump energy.
    limit_kwh = daily energy quota.

    The system creates a salted SHA-256 commitment.
    It does not generate a zk-SNARK proof.
    """

    def __init__(self):
        self.skill_name = "ZKGreenEnergyOriginProverSkill"

    def execute(
        self,
        node_code: str,
        within_limit: bool,
        exact_kwh: int = 0,
        limit_kwh: int = 0,
        governorate: str = "",
        thread_id: str = "",
    ) -> dict:

        no_settlement = {
            "commitment_hash": None,
            "tx_hash": None,
            "block_number": None,
        }

        # Reject settlement if the feeder policy gate fails.
        if not within_limit:
            return no_settlement

        # Reject non-integer values and booleans.
        if (
            not isinstance(exact_kwh, int)
            or isinstance(exact_kwh, bool)
            or not isinstance(limit_kwh, int)
            or isinstance(limit_kwh, bool)
        ):
            return no_settlement

        # Reject zero or negative values.
        if exact_kwh <= 0 or limit_kwh <= 0:
            return no_settlement

        # Reject allocation above the daily quota.
        if exact_kwh > limit_kwh:
            return no_settlement

        # Generate a private salt.
        salt = secrets.token_hex(16)

        private = {
            "node_id": node_code,
            "exact_kwh": exact_kwh,
            "limit_kwh": limit_kwh,
        }

        # Create the salted commitment.
        commitment = ledger.commit(private, salt)

        # Anchor the commitment on the configured ledger.
        receipt = ledger.anchor(
            commitment,
            governorate or "unknown",
            thread_id or "unknown",
            exact_kwh,
            limit_kwh,
        )

        return {
            "commitment_hash": commitment,
            "tx_hash": receipt["tx_hash"],
            "block_number": receipt["block_number"],
            "ledger": receipt["mode"],
            "mock": bool(receipt.get("mock", False)),
            "network_name": receipt.get("network_name"),
            "salt": salt,
            "private_witness": private,
        }


class IrradianceAndLoadForecasterSkill:
    """Skill 4: deterministic solar production forecast."""

    PERFORMANCE_RATIO = 0.8
    SUNRISE_H, SUNSET_H = 6.0, 18.0

    def __init__(self):
        self.skill_name = "IrradianceAndLoadForecasterSkill"

    def execute(
        self,
        panel_kwp: float = 60.0,
        hour: str = "11:00",
        cloud_factor: float = 1.0,
    ) -> dict:
        hh, mm = hour.split(":")
        h = int(hh) + int(mm) / 60

        cloud = min(1.0, max(0.0, cloud_factor))
        peak = panel_kwp * self.PERFORMANCE_RATIO * cloud

        if self.SUNRISE_H <= h <= self.SUNSET_H:
            gen = peak * math.sin(
                math.pi * (h - self.SUNRISE_H)
                / (self.SUNSET_H - self.SUNRISE_H)
            )
        else:
            gen = 0.0

        return {
            "forecast_gen_kw": round(gen, 2),
            "peak_gen_kw": round(peak, 2),
        }
