# Agent Brain (Track 7, SolarSouk-STEG)

Entry point: agent/langgraph_agent.py, run_agent(payload) -> dict (contract C4).
Sequence diagram: docs/uml/agent_sequence.puml (and .png).

## Graph (LangGraph StateGraph, MemorySaver checkpointer)

parse -> forecast -> decide -> score -> gate -> (prove -> finalize | replan -> decide | alert)

| Node | Function | What it does |
|---|---|---|
| parse | node_parse_intent | DarjaIntentParserSkill: Groq LLM, fallback to rules |
| forecast | node_forecast | IrradianceAndLoadForecasterSkill: solar output at 11:00, unless the payload gives forecast_gen_kw |
| decide | node_mcp_decision | PumpPeakShavingOptimizerSkill, which calls the MCP tools |
| score | node_score | score_reading (C3) through agent/scoring.py, first pass only |
| gate | node_policy_gate + route_after_gate | Conditional edge: PASS -> prove, FAIL -> replan or alert |
| replan | node_replan | Pump power / 2, attempts + 1, back to decide (MAX_RETRIES = 2) |
| alert | node_alert_auditor | REFUSED, confidence 0.0, commitment_hash / tx_hash / block_number = null |
| prove | node_zk_proof | ZKGreenEnergyOriginProverSkill: commitment and settlement (C6) |
| finalize | node_finalize | Recommendation; confidence = max(0.5, 0.95 - 0.15 x attempts) |

## Payload

Required: text, microgrid. node_code defaults to TOZ-FARM-01.
Optional (defaults): pump_kw (15), pump_hours (4), feeder_load_pct (80), forecast_gen_kw (computed by the forecaster), panel_kwp (60), cloud_factor (1.0), daily_export_limit_kwh (500), feeder_capacity_kw (100).
The Django view fills microgrid, daily_export_limit_kwh and feeder_capacity_kw from the MicroGrid, and pump_kw from the installed pump power of the node when a node_code is given.

## Result (C4)

thread_id, parsed_intent, anomaly_status, mcp_decision, commitment_hash, tx_hash, block_number, final_recommendation, confidence, trace.
When a commitment is created, two extra keys: salt (hex string) and private_witness ({node_id, exact_kwh, limit_kwh}). The view stores them privately and removes them from the API response. mcp_decision and trace contain no node id and no exact kWh.
When the plan is refused after the retries, or when the energy is above the daily limit: commitment_hash, tx_hash and block_number are null.
It also returns mock (true when the ledger is simulated) and, in chain mode, network_name.

## Settlement (contract C6)

- exact_kwh = round(pump_kw x pump_hours), limit_kwh = daily_export_limit_kwh. The 92 % feeder check stays in the policy gate.
- Commitment: SHA-256 of the sorted JSON of the private witness, then "|" and the salt (contracts/web3_zk_client.py make_commitment; agent/ledger.py has an identical copy used when that module is not in the repository).
- Settlement: LEDGER_BACKEND=chain calls contracts.web3_zk_client.anchor_settlement (Anvil must run). Default is a mock tx_hash and block_number. If the ledger raises an error, the agent does not crash: nothing is anchored and the trace says "ledger error".

## Scoring (contract C3)

agent/scoring.py calls tunisovereign_core.ml_anomaly.score_reading(node_code, "FEEDER_LOAD_PCT", value) when Django is available, otherwise the stub in agent/ml_stub.py (CRITICAL above 92 %, else LOW). The trace says which one was used. forecast_24h stays 0.0 until 24 hourly readings exist for the node.

## MCP server (mcp_server/tunisovereign_mcp.py, FastMCP, mcp version below 2)

- Resources: solarsouk://feeder/{feeder_id}/capacity-policy (capacity, 92 % limit, solar window) and solarsouk://tariff/{governorate}
- Tools: compute_pump_schedule, check_feeder_headroom, estimate_carbon_credits (0.45 kg CO2 per kWh)
- Prompt: sovereign_auditor_system_prompt

## Environment variables (all optional)

- LLM_BACKEND: rules (default) or groq. ollama is not implemented.
- GROQ_API_KEY: your own free key, in your own .env, never in Git. GROQ_MODEL: default openai/gpt-oss-120b (llama-3.3-70b was shut down by Groq on 2026-08-16).
- SCORING_BACKEND: auto (default) or stub.
- LEDGER_BACKEND: mock (default) or chain. With chain, contracts/web3_zk_client.py reads ANVIL_RPC_URL or WEB3_RPC_URL, AGENT_PRIVATE_KEY, and LEDGER_ADDRESS or CONTRACT_ADDRESS.

tests/conftest.py forces LLM_BACKEND=rules, SCORING_BACKEND=stub and LEDGER_BACKEND=mock, so the tests use no network, no database and no blockchain.

## Run

    pip install -r requirements.txt
    python -m pytest tests -q          (43 passed when this file was written)
    python -m agent.demo --all         (options: --pump-kw 80 --trace, --feeder-load 95, --rules, --text "...")

## Known limits

- The agent calls the MCP tool functions in-process, not through the MCP protocol (JSON-RPC).
- The commitment is a salted SHA-256, not a zero-knowledge proof.
- carbon_credits_kg = 0.45 x kWh, so it reveals the energy in the public mcp_decision (C4 requires this field).
- Default values (500 kWh daily limit, 100 kW feeder capacity, 4 h pump duration) are provisional.
- The checkpointer is MemorySaver (in memory), not PostgreSQL. There is no human interrupt when the plan is refused.