# Agent skills (agent/skills/tunisovereign_skills.py)

Four reusable classes. Each has a skill_name attribute and an execute() method.

## DarjaIntentParserSkill

execute(text, default_node, microgrid=None)

Returns: microgrid, device ("pump" or "unknown"), requested_start ("HH:MM"), node_code, original_text, parser ("llm" or "rules").
The Groq answer is validated (device and time format). If the LLM is disabled, unavailable or invalid, the rules are used: a regex for 18:00 / 18h / 18h30, "soir" = 18:00, a bare hour, otherwise 12:00.

## IrradianceAndLoadForecasterSkill

execute(panel_kwp=60, hour="11:00", cloud_factor=1.0)

Returns: hour, forecast_gen_kw, peak_gen_kw.
Deterministic bell curve (sunrise 6h, sunset 18h, performance ratio 0.8). The ML forecast (forecast_24h) belongs to Amina's module.

## PumpPeakShavingOptimizerSkill

execute(intent, base_load_pct=80, extra_kw=15, forecast_gen_kw=50, pump_kwh=100)

Calls the MCP tools compute_pump_schedule, check_feeder_headroom (before and after the shift) and estimate_carbon_credits.
Returns: pump_shift {from, to}, feeder_load_before_pct, feeder_load_after_pct, within_limit, carbon_credits_kg.
The feeder id is derived from the node code (KEB-PUMP-01 -> FEEDER-KEB-01).

## ZKGreenEnergyOriginProverSkill

execute(node_code, within_limit, reading=0.0, quota=92.0)

If within_limit is false: all values are null.
Otherwise: commitment_hash = SHA-256(node_code | reading | quota | salt) with a random salt that is never sent on-chain, plus tx_hash and block_number (mock until C6), and the salt (the agent drops it).

## Tests

tests/test_skills.py: 22 tests (5 parser, 3 LLM / fallback, 4 optimizer, 4 ZK, 3 forecaster, 3 full agent loop).