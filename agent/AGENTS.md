# Agent Brain (Track 7, SolarSouk-STEG)

Entry point: agent/langgraph_agent.py, function run_agent(payload) -> dict (contract C4).

## Graph (LangGraph StateGraph, MemorySaver checkpointer)

parse -> forecast -> decide -> score -> gate -> (prove -> finalize | replan -> decide | alert)

| Node | Function | What it does |
|---|---|---|
| parse | node_parse_intent | DarjaIntentParserSkill: Groq LLM with fallback to rules |
| forecast | node_forecast | IrradianceAndLoadForecasterSkill: solar output at 11:00, unless the payload gives forecast_gen_kw |
| decide | node_mcp_decision | PumpPeakShavingOptimizerSkill, which calls the MCP tools |
| score | node_score | score_reading (contract C3, stub in agent/ml_stub.py), first pass only |
| gate | node_policy_gate + route_after_gate | Conditional edge: PASS -> prove, FAIL -> replan or alert |
| replan | node_replan | Pump power / 2, attempts + 1, back to decide (MAX_RETRIES = 2) |
| alert | node_alert_auditor | REFUSED, confidence 0.0, commitment_hash / tx_hash / block_number = null |
| prove | node_zk_proof | ZKGreenEnergyOriginProverSkill |
| finalize | node_finalize | Recommendation; confidence = max(0.5, 0.95 - 0.15 x attempts) |

The sequence diagram is in docs/uml/agent_sequence.puml (and .png).

## Payload

Required: text, microgrid. node_code defaults to TOZ-FARM-01.
Optional: feeder_load_pct (default 80), pump_kw (default 15), forecast_gen_kw (default: computed by the forecaster), panel_kwp (default 60), cloud_factor (default 1.0).

## Result (C4)

thread_id, parsed_intent, anomaly_status, mcp_decision, commitment_hash, tx_hash, block_number, final_recommendation, confidence, trace.
When the plan is refused after the retries: commitment_hash, tx_hash and block_number are null.

## MCP server (mcp_server/tunisovereign_mcp.py, FastMCP, mcp version below 2)

- Resources: solarsouk://feeder/{feeder_id}/capacity-policy and solarsouk://tariff/{governorate}
- Tools: compute_pump_schedule, check_feeder_headroom (feeder limit 92 %, solar window 10:00-15:00), estimate_carbon_credits (0.45 kg CO2 per kWh)
- Prompt: sovereign_auditor_system_prompt

## Environment variables (all optional)

- LLM_BACKEND: rules (default) or groq. ollama is not implemented yet.
- GROQ_API_KEY: your own free Groq key, in your own .env, never in Git.
- GROQ_MODEL: default openai/gpt-oss-120b (llama-3.3-70b was shut down by Groq on 2026-08-16).

Tests force LLM_BACKEND=rules (tests/conftest.py), so they never use the network.

## Run the tests

From the repo root:

    pip install -r requirements.txt
    python -m pytest tests -v

## Known limits

- The agent calls the MCP tool functions in-process, not through the MCP protocol (JSON-RPC).
- commitment_hash is a salted SHA-256 computed locally. The salt is not stored. tx_hash and block_number are mocks until anchor_settlement (C6) is connected.
- score_reading is a stub until Amina's function is connected (C3).
- The checkpointer is MemorySaver (in memory), not PostgreSQL yet.
- There is no human interrupt yet when the plan is refused.