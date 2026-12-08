"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import uuid
from typing import TypedDict, List
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
import logging
import math
from agent import scoring
from agent.skills.tunisovereign_skills import (
    DarjaIntentParserSkill,
    IrradianceAndLoadForecasterSkill,
    PumpPeakShavingOptimizerSkill,
    ZKGreenEnergyOriginProverSkill,
)
from mcp_server.tunisovereign_mcp import FEEDER_LIMIT_PCT, SOLAR_TARGET_START
log = logging.getLogger(__name__)

MAX_RETRIES = 2  # nombre maximum de re-plans avant l'alerte ÃƒÂ  l'auditeur
DEFAULT_PUMP_HOURS = 4.0                 # durÃƒÂ©e de marche de la pompe (h) pour passer de kW ÃƒÂ  kWh
DEFAULT_DAILY_EXPORT_LIMIT_KWH = 500.0   # provisoire : fournie par la vue d'Emna (MicroGrid)
DEFAULT_FEEDER_CAPACITY_KW = 100.0       # provisoire : fournie par la vue d'Emna (MicroGrid)


class AgentState(TypedDict):
    payload: dict
    thread_id: str
    params: dict          # le re-plan modifie pump_kw
    attempts: int         # nombre de re-plans dÃƒÂ©jÃƒÂ  faits
    parsed_intent: dict
    anomaly_status: str
    mcp_decision: dict
    commitment_hash: str
    tx_hash: str
    block_number: int
    salt: str
    private_witness: dict
    ledger_info: dict
    final_recommendation: str
    confidence: float
    trace: List[dict]


def node_parse_intent(state: AgentState) -> dict:
    text = state["payload"].get("text", "")
    node_code = state["payload"].get("node_code", "TOZ-FARM-01")
    skill = DarjaIntentParserSkill()
    intent = skill.execute(text, node_code, state["payload"].get("microgrid"))
    return {
        "parsed_intent": intent,
        "trace": state["trace"] + [{"node": "intake", "output": f"Skill: {skill.skill_name}"}],
    }


def node_forecast(state: AgentState) -> dict:
    """PrÃƒÂ©vision de production solaire. N'ÃƒÂ©crase pas une valeur donnÃƒÂ©e dans le payload."""
    payload = state["payload"]
    skill = IrradianceAndLoadForecasterSkill()
    f = skill.execute(
        panel_kwp=float(payload.get("panel_kwp", 60.0)),
        hour=SOLAR_TARGET_START,
        cloud_factor=float(payload.get("cloud_factor", 1.0)),
    )
    p = dict(state["params"])
    if "forecast_gen_kw" not in payload:
        p["forecast_gen_kw"] = f["forecast_gen_kw"]
    out = f"forecast {f['forecast_gen_kw']} kW at {SOLAR_TARGET_START} (peak {f['peak_gen_kw']} kW)"
    return {"params": p, "trace": state["trace"] + [{"node": "forecast", "output": out}]}


def node_mcp_decision(state: AgentState) -> dict:
    p = state["params"]
    skill = PumpPeakShavingOptimizerSkill()
    decision = skill.execute(
        state["parsed_intent"],
        base_load_pct=p["base_load_pct"],
        extra_kw=p["pump_kw"],
        forecast_gen_kw=p["forecast_gen_kw"],
        pump_kwh=p["pump_kw"] * p["pump_hours"],
        capacity_kw=p["capacity_kw"],
    )
    shift = decision["pump_shift"]
    out = (
        f"pump {p['pump_kw']} kW, shift {shift['from']} -> {shift['to']}, "
        f"feeder {decision['feeder_load_after_pct']}%"
    )
    return {
        "mcp_decision": decision,
        "trace": state["trace"] + [{"node": "mcp_decision", "output": out}],
    }


def node_score(state: AgentState) -> dict:
    """ML & Forecast (contrat C3). ScorÃƒÂ© une seule fois, sur la situation d'origine."""
    if state["attempts"] > 0:
        return {"trace": state["trace"]}
    before = state["mcp_decision"]["feeder_load_before_pct"]
    r, source = scoring.score(state["parsed_intent"]["node_code"], "FEEDER_LOAD_PCT", before)
    out = f"score_reading ({source}): {r['severity']} (score {r['score']}, forecast_24h {r['forecast_24h']})"
    return {
        "anomaly_status": r["severity"],
        "trace": state["trace"] + [{"node": "ml_score", "output": out}],
    }


def node_policy_gate(state: AgentState) -> dict:
    d = state["mcp_decision"]
    verdict = "PASS" if d.get("within_limit") else "FAIL"
    out = f"{verdict}: feeder {d['feeder_load_after_pct']}% (limit {FEEDER_LIMIT_PCT}%)"
    return {"trace": state["trace"] + [{"node": "policy_gate", "output": out}]}


def route_after_gate(state: AgentState) -> str:
    """Conditional edge : oÃƒÂ¹ aller aprÃƒÂ¨s le Policy Gate."""
    if state["mcp_decision"].get("within_limit"):
        return "prove"
    if state["attempts"] < MAX_RETRIES:
        return "replan"
    return "alert"


def node_replan(state: AgentState) -> dict:
    p = dict(state["params"])
    p["pump_kw"] = round(p["pump_kw"] / 2, 1)
    attempts = state["attempts"] + 1
    out = f"Plan refused, retry {attempts}/{MAX_RETRIES}: pump power reduced to {p['pump_kw']} kW"
    return {
        "params": p,
        "attempts": attempts,
        "trace": state["trace"] + [{"node": "replan", "output": out}],
    }


def node_alert_auditor(state: AgentState) -> dict:
    load = state["mcp_decision"]["feeder_load_after_pct"]
    rec = (
        f"REFUSED after {state['attempts']} re-plan(s): feeder still at {load}% "
        f"(limit {FEEDER_LIMIT_PCT}%). Auditor alerted, no settlement."
    )
    return {
        "final_recommendation": rec,
        "confidence": 0.0,
        "trace": state["trace"] + [{"node": "alert_auditor", "output": rec}],
    }


def node_zk_proof(state: AgentState) -> dict:
    p = state["params"]
    intent = state["parsed_intent"]
    within = state["mcp_decision"].get("within_limit", False)
    skill = ZKGreenEnergyOriginProverSkill()

    requested_kwh = intent.get("requested_kwh")
    daily_limit = p.get("daily_limit_kwh")

    if requested_kwh is None:
        requested_kwh = p["pump_kw"] * p["pump_hours"]

    valid_allocation = (
        isinstance(requested_kwh, (int, float))
        and not isinstance(requested_kwh, bool)
        and math.isfinite(requested_kwh)
        and requested_kwh > 0
        and float(requested_kwh).is_integer()
    )

    valid_limit = (
        isinstance(daily_limit, (int, float))
        and not isinstance(daily_limit, bool)
        and math.isfinite(daily_limit)
        and daily_limit > 0
    )

    if not valid_allocation or not valid_limit:
        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "salt": "",
            "private_witness": {},
            "ledger_info": {},
            "trace": state["trace"] + [{
                "node": "zk_prover",
                "output": "Invalid energy allocation. Nothing anchored."
            }],
        }

    exact_kwh = int(requested_kwh)
    limit_kwh = math.floor(daily_limit)

    if not within or exact_kwh > limit_kwh:
        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "salt": "",
            "private_witness": {},
            "ledger_info": {},
            "trace": state["trace"] + [{
                "node": "zk_prover",
                "output": "Energy or feeder limit exceeded. Nothing anchored."
            }],
        }

    try:
        receipt = skill.execute(
            intent["node_code"],
            within,
            exact_kwh=exact_kwh,
            limit_kwh=limit_kwh,
            governorate=intent.get("microgrid") or "unknown",
            thread_id=state["thread_id"],
        )
    except Exception as exc:
        log.warning("Settlement failed: %s", exc)
        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "salt": "",
            "private_witness": {},
            "ledger_info": {},
            "trace": state["trace"] + [{
                "node": "zk_prover",
                "output": f"ledger error ({type(exc).__name__}). Nothing anchored."
            }],
        }

    return {
        "commitment_hash": receipt.get("commitment_hash") or "",
        "tx_hash": receipt.get("tx_hash") or "",
        "block_number": receipt.get("block_number") or 0,
        "salt": receipt.get("salt", ""),
        "private_witness": receipt.get("private_witness", {}),
        "ledger_info": {
            "mock": receipt.get("mock", False),
            "network_name": receipt.get("network_name"),
        },
        "trace": state["trace"] + [{
            "node": "zk_prover",
            "output": f"Skill: {skill.skill_name} ({receipt.get('ledger', 'no settlement')})"
        }],
    }

def node_finalize(state: AgentState) -> dict:
    node_code = state["parsed_intent"]["node_code"]
    shift = state["mcp_decision"]["pump_shift"]
    if shift["from"] == shift["to"]:
        rec = f"Keep {node_code} at {shift['from']} (already compatible with the solar window)"
    else:
        rec = f"Shift {node_code} from {shift['from']} to {shift['to']}"
    if state["attempts"] > 0:
        rec += f" (pump power reduced to {state['params']['pump_kw']} kW after {state['attempts']} re-plan(s))"
    confidence = round(max(0.5, 0.95 - 0.15 * state["attempts"]), 2)
    return {
        "final_recommendation": rec,
        "confidence": confidence,
        "trace": state["trace"] + [{"node": "finalize", "output": "Done"}],
    }


workflow = StateGraph(AgentState)
workflow.add_node("parse", node_parse_intent)
workflow.add_node("forecast", node_forecast)
workflow.add_node("decide", node_mcp_decision)
workflow.add_node("score", node_score)
workflow.add_node("gate", node_policy_gate)
workflow.add_node("replan", node_replan)
workflow.add_node("alert", node_alert_auditor)
workflow.add_node("prove", node_zk_proof)
workflow.add_node("finalize", node_finalize)

workflow.set_entry_point("parse")
workflow.add_edge("parse", "forecast")
workflow.add_edge("forecast", "decide")
workflow.add_edge("decide", "score")
workflow.add_edge("score", "gate")
workflow.add_conditional_edges(
    "gate", route_after_gate, {"prove": "prove", "replan": "replan", "alert": "alert"}
)
workflow.add_edge("replan", "decide")   # la boucle
workflow.add_edge("prove", "finalize")
workflow.add_edge("finalize", END)
workflow.add_edge("alert", END)

memory = MemorySaver()
app = workflow.compile(checkpointer=memory)


def run_agent(payload: dict) -> dict:
    thread_id = f"ds2-agent-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}

    initial_state = {
        "payload": payload,
        "thread_id": thread_id,
        "params": {
            "base_load_pct": float(payload.get("feeder_load_pct", 80.0)),
            "pump_kw": float(payload.get("pump_kw", 15.0)),
            "forecast_gen_kw": float(payload.get("forecast_gen_kw", 50.0)),
            "capacity_kw": float(payload.get("feeder_capacity_kw", DEFAULT_FEEDER_CAPACITY_KW)),
            "pump_hours": float(payload.get("pump_hours", DEFAULT_PUMP_HOURS)),
            "daily_limit_kwh": float(payload.get("daily_export_limit_kwh", DEFAULT_DAILY_EXPORT_LIMIT_KWH)),
        },
        "attempts": 0,
        "parsed_intent": {},
        "anomaly_status": "LOW",
        "mcp_decision": {},
        "commitment_hash": "",
        "tx_hash": "",
        "block_number": 0,
        "salt": "",
        "private_witness": {},
        "ledger_info": {},
        "final_recommendation": "",
        "confidence": 0.0,
        "trace": [],
    }

    final_state = app.invoke(initial_state, config=config)

    result = {
        "thread_id": final_state["thread_id"],
        "parsed_intent": final_state["parsed_intent"],
        "anomaly_status": final_state["anomaly_status"],
        "mcp_decision": final_state["mcp_decision"],
        "commitment_hash": final_state.get("commitment_hash") or None,
        "tx_hash": final_state.get("tx_hash") or None,
        "block_number": final_state.get("block_number") or None,
        "final_recommendation": final_state["final_recommendation"],
        "confidence": final_state["confidence"],
        "trace": final_state["trace"],
    }
    # ClÃƒÂ©s optionnelles (accord avec Emna) : stockÃƒÂ©es en privÃƒÂ© par la vue, retirÃƒÂ©es de la rÃƒÂ©ponse API.
    if final_state.get("salt"):
        result["salt"] = final_state["salt"]
        result["private_witness"] = final_state["private_witness"]
        info = final_state.get("ledger_info") or {}
        result["mock"] = bool(info.get("mock", False))
        if info.get("network_name"):
            result["network_name"] = info["network_name"]
    return result
