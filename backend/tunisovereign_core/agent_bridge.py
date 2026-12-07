"""Calls the LangGraph agent (contract C4).

Uses agent.langgraph_agent.run_agent(payload) when it exists. Until then it falls back to a mock
(logged as a warning, and the response carries "mock": true).
Set AGENT_STRICT=1 in .env to raise the real error instead of falling back (use it for integration and the demo).

payload: {"trigger_source": "Darja_Voice|gRPC_Anomaly|Scheduled_Audit",
          "text": str (optional), "node_code": str (optional), "microgrid": str}

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
import importlib
import logging
import os
import secrets
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # repo root, where the `agent/` package lives
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

logger = logging.getLogger(__name__)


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
        module = importlib.import_module("agent.langgraph_agent")
        run = getattr(module, "run_agent")
    except (ImportError, AttributeError) as exc:
        if os.environ.get("AGENT_STRICT") == "1":
            raise
        logger.warning("Agent unavailable (%s): using the mock agent", exc)
        return _mock_agent(payload)
    return run(payload)
