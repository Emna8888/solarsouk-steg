import uuid
from typing import TypedDict, List
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from agent.skills.tunisovereign_skills import (
    DarjaIntentParserSkill,
    PumpPeakShavingOptimizerSkill,
    ZKGreenEnergyOriginProverSkill,
)
from mcp_server.tunisovereign_mcp import FEEDER_LIMIT_PCT

MAX_RETRIES = 2  # nombre maximum de re-plans avant l'alerte à l'auditeur


class AgentState(TypedDict):
    payload: dict
    thread_id: str
    params: dict          # base_load_pct, pump_kw, forecast_gen_kw (le re-plan les modifie)
    attempts: int         # nombre de re-plans déjà faits
    parsed_intent: dict
    anomaly_status: str
    mcp_decision: dict
    commitment_hash: str
    tx_hash: str
    block_number: int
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


def node_mcp_decision(state: AgentState) -> dict:
    p = state["params"]
    skill = PumpPeakShavingOptimizerSkill()
    decision = skill.execute(
        state["parsed_intent"],
        base_load_pct=p["base_load_pct"],
        extra_kw=p["pump_kw"],
        forecast_gen_kw=p["forecast_gen_kw"],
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


def node_policy_gate(state: AgentState) -> dict:
    d = state["mcp_decision"]
    verdict = "PASS" if d.get("within_limit") else "FAIL"
    out = f"{verdict}: feeder {d['feeder_load_after_pct']}% (limit {FEEDER_LIMIT_PCT}%)"
    return {"trace": state["trace"] + [{"node": "policy_gate", "output": out}]}


def route_after_gate(state: AgentState) -> str:
    """Conditional edge : où aller après le Policy Gate."""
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
        "trace": state["trace"] + [{"node": "alert_auditor", "output": rec}],
    }
def node_zk_proof(state: AgentState) -> dict:
    d = state["mcp_decision"]
    within = d.get("within_limit", False)
    skill = ZKGreenEnergyOriginProverSkill()
    receipt = skill.execute(
        state["parsed_intent"]["node_code"],
        within,
        reading=d["feeder_load_after_pct"],
        quota=FEEDER_LIMIT_PCT,
    )
    return {
        "commitment_hash": receipt["commitment_hash"] or "",
        "tx_hash": receipt["tx_hash"] or "",
        "block_number": receipt["block_number"] or 0,
        "trace": state["trace"] + [{"node": "zk_prover", "output": f"Skill: {skill.skill_name}"}],
    }





def node_finalize(state: AgentState) -> dict:
    shift = state["mcp_decision"]["pump_shift"]
    rec = f"Shift {state['parsed_intent']['node_code']} from {shift['from']} to {shift['to']}"
    if state["attempts"] > 0:
        rec += f" (pump power reduced to {state['params']['pump_kw']} kW after {state['attempts']} re-plan(s))"
    return {
        "final_recommendation": rec,
        "trace": state["trace"] + [{"node": "finalize", "output": "Done"}],
    }


workflow = StateGraph(AgentState)
workflow.add_node("parse", node_parse_intent)
workflow.add_node("decide", node_mcp_decision)
workflow.add_node("gate", node_policy_gate)
workflow.add_node("replan", node_replan)
workflow.add_node("alert", node_alert_auditor)
workflow.add_node("prove", node_zk_proof)
workflow.add_node("finalize", node_finalize)

workflow.set_entry_point("parse")
workflow.add_edge("parse", "decide")
workflow.add_edge("decide", "gate")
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
        },
        "attempts": 0,
        "parsed_intent": {},
        "anomaly_status": "CRITICAL",   # TODO : remplacer par le score d'Amina (C3)
        "mcp_decision": {},
        "commitment_hash": "",
        "tx_hash": "",
        "block_number": 0,
        "final_recommendation": "",
        "confidence": 0.84,             # TODO : calculer une vraie confiance
        "trace": [],
    }

    final_state = app.invoke(initial_state, config=config)

    return {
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