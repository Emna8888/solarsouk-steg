"""Calls the LangGraph agent (contract C4). Falls back to a mock until agent.run_agent exists."""
import secrets
import uuid


def _mock_agent(payload):
    return {
        "mock": True,
        "thread_id": f"mock-{uuid.uuid4().hex[:8]}",
        "parsed_intent": {"microgrid": payload.get("microgrid"), "device": "pump", "requested_start": "18:00"},
        "anomaly_status": "CRITICAL",
        "mcp_decision": {
            "pump_shift": {"from": "18:00", "to": "11:00"},
            "feeder_load_before_pct": 95.0, "feeder_load_after_pct": 71.0,
            "within_limit": True, "carbon_credits_kg": 42.5,
        },
        "commitment_hash": "0x" + secrets.token_hex(32),
        "tx_hash": "0x" + secrets.token_hex(32),
        "block_number": 1,
        "final_recommendation": "Shift the pump from 18:00 to 11:00 (mock agent)",
        "confidence": 0.84,
        "trace": [{"node": "intake", "output": "mock"}, {"node": "policy_gate", "output": "mock"}],
    }


def call_agent(payload):
    try:
        from agent.langgraph_agent import run_agent
    except ImportError:
        return _mock_agent(payload)
    return run_agent(payload)
