"""Serveur MCP SolarSouk (Track 7) - contrat C5.

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SolarSouk-MCP")

# Constantes de la politique (une seule source de vérité)
FEEDER_LIMIT_PCT = 92.0
FEEDER_CAPACITY_KW = 100.0  # provisoire : vient de MicroGrid.feeder_capacity_kw
SOLAR_START_H, SOLAR_END_H = 10, 15          # fenêtre solaire 10h-15h
SOLAR_TARGET_START = "11:00"
CARBON_KG_PER_KWH = 0.45
DEFAULT_TARIFF = 210
TARIFFS_MILLIMES = {"Tozeur": 210, "Kebili": 205, "Tataouine": 215, "Sfax": 220}


def _hour(hhmm: str) -> int:
    return int(hhmm.split(":")[0])


def _in_solar_window(hhmm: str) -> bool:
    return SOLAR_START_H <= _hour(hhmm) < SOLAR_END_H


# ---------- RESSOURCES ----------

@mcp.resource("solarsouk://feeder/{feeder_id}/capacity-policy")
def get_feeder_policy(feeder_id: str) -> dict:
    """Politique de capacité du feeder : limite de surcharge et fenêtre solaire."""
    return {
        "feeder_id": feeder_id,
        "overload_limit_pct": FEEDER_LIMIT_PCT,
        "capacity_kw": FEEDER_CAPACITY_KW,
        "solar_window": f"{SOLAR_START_H:02d}:00-{SOLAR_END_H:02d}:00",
    }


@mcp.resource("solarsouk://tariff/{governorate}")
def get_tariff(governorate: str) -> dict:
    """Tarif de net-metering STEG (millimes/kWh) pour un gouvernorat."""
    return {
        "governorate": governorate,
        "tariff_millimes_per_kwh": TARIFFS_MILLIMES.get(governorate, DEFAULT_TARIFF),
    }


# ---------- OUTILS ----------

@mcp.tool()
def compute_pump_schedule(node_code: str, requested_start: str, forecast_gen_kw: float) -> dict:
    """Décale la pompe dans la fenêtre solaire si elle est demandée en dehors
    et si une production solaire est prévue."""
    if _in_solar_window(requested_start):
        optimized, reason = requested_start, "Déjà dans la fenêtre solaire"
    elif forecast_gen_kw <= 0:
        optimized, reason = requested_start, "Aucune production solaire prévue : pas de décalage possible"
    else:
        optimized, reason = SOLAR_TARGET_START, "Décalage vers la fenêtre solaire pour éviter la pointe du soir"
    return {
        "node_code": node_code,
        "original_start": requested_start,
        "optimized_start": optimized,
        "reason": reason,
    }


@mcp.tool()
def check_feeder_headroom(
    feeder_id: str,
    extra_kw: float,
    hour: str,
    base_load_pct: float = 80.0,
    capacity_kw: float = FEEDER_CAPACITY_KW,
    solar_kw: float = 50.0,
) -> dict:
    """Charge du feeder après ajout de la pompe. Dans la fenêtre solaire, le solaire
    local couvre la pompe jusqu'à solar_kw ; le reste est tiré du réseau."""
    if _in_solar_window(hour):
        net_extra_kw = max(0.0, extra_kw - solar_kw)
    else:
        net_extra_kw = extra_kw
    load_pct = round(base_load_pct + net_extra_kw / capacity_kw * 100.0, 1)
    return {
        "feeder_id": feeder_id,
        "hour": hour,
        "load_after_pct": load_pct,
        "limit_pct": FEEDER_LIMIT_PCT,
        "within_limit": load_pct <= FEEDER_LIMIT_PCT,
    }


@mcp.tool()
def estimate_carbon_credits(kwh: float, governorate: str) -> float:
    """Crédits carbone évités (kg de CO2), 0.45 kg par kWh solaire."""
    return round(kwh * CARBON_KG_PER_KWH, 2)


# ---------- PROMPT ----------

@mcp.prompt()
def sovereign_auditor_system_prompt(track_name: str, governorate: str) -> str:
    """Prompt système standard pour l'agent LangGraph."""
    return (
        f"You are the autonomous TuniSovereign-AI auditor for {track_name} in {governorate}, Tunisia. "
        "Always verify telemetry anomalies via ML, check feeder capacity via MCP tools, and anchor "
        "privacy-preserving ZK commitments before authorizing physical actuation or fund release."
    )


if __name__ == "__main__":
    mcp.run()
