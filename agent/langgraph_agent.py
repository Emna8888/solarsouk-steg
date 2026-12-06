
import uuid
from typing import TypedDict, List

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from agent.ml_stub import score_reading
from agent.skills.tunisovereign_skills import (
    DarjaIntentParserSkill,
    IrradianceAndLoadForecasterSkill,
    PumpPeakShavingOptimizerSkill,
    ZKGreenEnergyOriginProverSkill,
)
from mcp_server.tunisovereign_mcp import FEEDER_LIMIT_PCT, SOLAR_TARGET_START

MAX_RETRIES = 2


class AgentState(TypedDict):
    payload: dict
    thread_id: str
    params: dict
    attempts: int
    parsed_intent: dict
    anomaly_status: str
    mcp_decision: dict
    commitment_hash: str
    tx_hash: str
    block_number: int
    final_recommendation: str
    confidence: float
    trace: List[dict]
    salt: str
    private_witness: dict


def node_parse_intent(state: AgentState) -> dict:
    text = state["payload"].get("text", "")
    node_code = state["payload"].get("node_code", "TOZ-FARM-01")

    skill = DarjaIntentParserSkill()
    intent = skill.execute(
        text,
        node_code,
        state["payload"].get("microgrid"),
    )

    return {
        "parsed_intent": intent,
        "trace": state["trace"] + [
            {"node": "intake", "output": f"Skill: {skill.skill_name}"}
        ],
    }


def node_forecast(state: AgentState) -> dict:
    """Solar production forecast."""
    payload = state["payload"]
    skill = IrradianceAndLoadForecasterSkill()

    forecast = skill.execute(
        panel_kwp=float(payload.get("panel_kwp", 60.0)),
        hour=SOLAR_TARGET_START,
        cloud_factor=float(payload.get("cloud_factor", 1.0)),
    )

    params = dict(state["params"])

    if "forecast_gen_kw" not in payload:
        params["forecast_gen_kw"] = forecast["forecast_gen_kw"]

    output = (
        f"forecast {forecast['forecast_gen_kw']} kW at "
        f"{SOLAR_TARGET_START} (peak {forecast['peak_gen_kw']} kW)"
    )

    return {
        "params": params,
        "trace": state["trace"] + [
            {"node": "forecast", "output": output}
        ],
    }


def node_mcp_decision(state: AgentState) -> dict:
    params = state["params"]
    skill = PumpPeakShavingOptimizerSkill()

    decision = skill.execute(
        state["parsed_intent"],
        base_load_pct=params["base_load_pct"],
        extra_kw=params["pump_kw"],
        forecast_gen_kw=params["forecast_gen_kw"],
    )

    shift = decision["pump_shift"]

    output = (
        f"pump {params['pump_kw']} kW, "
        f"shift {shift['from']} -> {shift['to']}, "
        f"feeder {decision['feeder_load_after_pct']}%"
    )

    return {
        "mcp_decision": decision,
        "trace": state["trace"] + [
            {"node": "mcp_decision", "output": output}
        ],
    }


def node_score(state: AgentState) -> dict:
    """Score the original feeder situation once."""
    if state["attempts"] > 0:
        return {"trace": state["trace"]}

    before = state["mcp_decision"]["feeder_load_before_pct"]

    result = score_reading(
        state["parsed_intent"]["node_code"],
        "FEEDER_LOAD",
        before,
    )

    output = (
        f"score_reading: {result['severity']} "
        f"(score {result['score']}, "
        f"forecast_24h {result['forecast_24h']})"
    )

    return {
        "anomaly_status": result["severity"],
        "trace": state["trace"] + [
            {"node": "ml_score", "output": output}
        ],
    }


def node_policy_gate(state: AgentState) -> dict:
    decision = state["mcp_decision"]

    verdict = "PASS" if decision.get("within_limit") else "FAIL"

    output = (
        f"{verdict}: feeder {decision['feeder_load_after_pct']}% "
        f"(limit {FEEDER_LIMIT_PCT}%)"
    )

    return {
        "trace": state["trace"] + [
            {"node": "policy_gate", "output": output}
        ]
    }


def route_after_gate(state: AgentState) -> str:
    if state["mcp_decision"].get("within_limit"):
        return "prove"

    if state["attempts"] < MAX_RETRIES:
        return "replan"

    return "alert"


def node_replan(state: AgentState) -> dict:
    params = dict(state["params"])

    params["pump_kw"] = round(params["pump_kw"] / 2, 1)

    attempts = state["attempts"] + 1

    output = (
        f"Plan refused, retry {attempts}/{MAX_RETRIES}: "
        f"pump power reduced to {params['pump_kw']} kW"
    )

    return {
        "params": params,
        "attempts": attempts,
        "trace": state["trace"] + [
            {"node": "replan", "output": output}
        ],
    }


def node_alert_auditor(state: AgentState) -> dict:
    load = state["mcp_decision"]["feeder_load_after_pct"]

    recommendation = (
        f"REFUSED after {state['attempts']} re-plan(s): "
        f"feeder still at {load}% "
        f"(limit {FEEDER_LIMIT_PCT}%). Auditor alerted, no settlement."
    )

    return {
        "final_recommendation": recommendation,
        "confidence": 0.0,
        "trace": state["trace"] + [
            {"node": "alert_auditor", "output": recommendation}
        ],
    }


def node_zk_proof(state: AgentState) -> dict:
    """Validate the allocation and anchor its commitment on Anvil."""
    payload = state["payload"]
    intent = state["parsed_intent"]
    decision = state["mcp_decision"]

    skill = ZKGreenEnergyOriginProverSkill()

    allocated_kwh = intent.get("requested_kwh")
    max_quota_kwh = payload.get("daily_export_limit_kwh")

    trace_output = f"Skill: {skill.skill_name}"

    if not decision.get("within_limit", False):
        trace_output += " | Skipped: feeder limit exceeded"

        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "trace": state["trace"] + [
                {"node": "zk_prover", "output": trace_output}
            ],
        }

    if allocated_kwh is None or max_quota_kwh is None:
        trace_output += " | Skipped: kWh allocation or quota missing"

        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "trace": state["trace"] + [
                {"node": "zk_prover", "output": trace_output}
            ],
        }

    if (
        not isinstance(allocated_kwh, (int, float))
        or isinstance(allocated_kwh, bool)
        or not isinstance(max_quota_kwh, (int, float))
        or isinstance(max_quota_kwh, bool)
    ):
        trace_output += " | Skipped: invalid allocation or quota"

        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "trace": state["trace"] + [
                {"node": "zk_prover", "output": trace_output}
            ],
        }

    if (
        allocated_kwh <= 0
        or max_quota_kwh <= 0
        or not float(allocated_kwh).is_integer()
        or not float(max_quota_kwh).is_integer()
    ):
        trace_output += " | Skipped: allocation and quota must be positive whole kWh"

        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "trace": state["trace"] + [
                {"node": "zk_prover", "output": trace_output}
            ],
        }

    allocated_kwh = int(allocated_kwh)
    max_quota_kwh = int(max_quota_kwh)

    if allocated_kwh > max_quota_kwh:
        trace_output += " | Skipped: allocation exceeds daily quota"

        return {
            "commitment_hash": "",
            "tx_hash": "",
            "block_number": 0,
            "trace": state["trace"] + [
                {"node": "zk_prover", "output": trace_output}
            ],
        }

    receipt = skill.execute(
        node_code=intent["node_code"],
        within_limit=True,
        governorate=intent.get("microgrid") or "Tozeur",
        thread_id=state["thread_id"],
        allocated_kwh=allocated_kwh,
        max_quota_kwh=max_quota_kwh,
    )

    trace_output += " | Anchored"

    return {
        "commitment_hash": receipt["commitment_hash"] or "",
        "tx_hash": receipt["tx_hash"] or "",
        "block_number": receipt["block_number"] or 0,
        "salt": receipt["salt"],
        "private_witness": receipt["private_witness"],
        "trace": state["trace"] + [
            {"node": "zk_prover", "output": trace_output}
        ],
    }


def node_finalize(state: AgentState) -> dict:
    node_code = state["parsed_intent"]["node_code"]
    shift = state["mcp_decision"]["pump_shift"]

    if shift["from"] == shift["to"]:
        recommendation = (
            f"Keep {node_code} at {shift['from']} "
            "(already compatible with the solar window)"
        )
    else:
        recommendation = (
            f"Shift {node_code} from {shift['from']} to {shift['to']}"
        )

    if state["attempts"] > 0:
        recommendation += (
            f" (pump power reduced to {state['params']['pump_kw']} kW "
            f"after {state['attempts']} re-plan(s))"
        )

    confidence = round(
        max(0.5, 0.95 - 0.15 * state["attempts"]),
        2,
    )

    return {
        "final_recommendation": recommendation,
        "confidence": confidence,
        "trace": state["trace"] + [
            {"node": "finalize", "output": "Done"}
        ],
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
    "gate",
    route_after_gate,
    {
        "prove": "prove",
        "replan": "replan",
        "alert": "alert",
    },
)

workflow.add_edge("replan", "decide")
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
        "anomaly_status": "LOW",
        "mcp_decision": {},
        "commitment_hash": "",
        "tx_hash": "",
        "block_number": 0,
        "salt": "",
        "private_witness": {},
        "final_recommendation": "",
        "confidence": 0.0,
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
        "salt": final_state.get("salt"),
        "private_witness": final_state.get("private_witness"),
        "final_recommendation": final_state["final_recommendation"],
        "confidence": final_state["confidence"],
        "trace": final_state["trace"],
    }
