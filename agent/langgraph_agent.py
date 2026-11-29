import uuid
from typing import TypedDict, List
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

# Import des Skills modulaires
from agent.skills.tunisovereign_skills import (
    DarjaIntentParserSkill,
    PumpPeakShavingOptimizerSkill,
    ZKGreenEnergyOriginProverSkill
)

class AgentState(TypedDict):
    payload: dict
    thread_id: str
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
    
    # Appel du Skill 1
    skill = DarjaIntentParserSkill()
    intent = skill.execute(text, node_code, state["payload"].get("microgrid"))    
    return {"parsed_intent": intent, "trace": state["trace"] + [{"node": "intake", "output": f"Skill: {skill.skill_name}"}]}

def node_mcp_decision(state: AgentState) -> dict:
    # Appel du Skill 2
    skill = PumpPeakShavingOptimizerSkill()
    decision = skill.execute(state["parsed_intent"])
    
    return {"mcp_decision": decision, "trace": state["trace"] + [{"node": "mcp_decision", "output": f"Skill: {skill.skill_name}"}]}

def node_zk_proof(state: AgentState) -> dict:
    within = state["mcp_decision"].get("within_limit", False)
    # Appel du Skill 3
    skill = ZKGreenEnergyOriginProverSkill()
    receipt = skill.execute(state["parsed_intent"]["node_code"], within)
    
    return {
        "commitment_hash": receipt["commitment_hash"] or "",
        "tx_hash": receipt["tx_hash"] or "",
        "block_number": receipt["block_number"] or 0,
        "trace": state["trace"] + [{"node": "zk_prover", "output": f"Skill: {skill.skill_name}"}]
    }

def node_finalize(state: AgentState) -> dict:
    shift = state["mcp_decision"]["pump_shift"]
    rec = f"Shift {state['parsed_intent']['node_code']} from {shift['from']} to {shift['to']}"
    return {"final_recommendation": rec, "trace": state["trace"] + [{"node": "finalize", "output": "Done"}]}

workflow = StateGraph(AgentState)
workflow.add_node("parse", node_parse_intent)
workflow.add_node("decide", node_mcp_decision)
workflow.add_node("prove", node_zk_proof)
workflow.add_node("finalize", node_finalize)

workflow.set_entry_point("parse")
workflow.add_edge("parse", "decide")
workflow.add_edge("decide", "prove")
workflow.add_edge("prove", "finalize")
workflow.add_edge("finalize", END)

memory = MemorySaver()
app = workflow.compile(checkpointer=memory)

def run_agent(payload: dict) -> dict:
    thread_id = f"ds2-agent-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}
    
    initial_state = {
        "payload": payload,
        "thread_id": thread_id,
        "parsed_intent": {},
        "anomaly_status": "CRITICAL", 
        "mcp_decision": {},
        "commitment_hash": "",
        "tx_hash": "",
        "block_number": 0,
        "final_recommendation": "",
        "confidence": 0.84,
        "trace": []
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
        "trace": final_state["trace"]
    }




