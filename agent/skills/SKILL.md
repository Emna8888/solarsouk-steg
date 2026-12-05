# Agent skills (agent/skills/tunisovereign_skills.py)

Four reusable classes. Each has a skill_name attribute and an execute() method.

## DarjaIntentParserSkill

execute(text, default_node, microgrid=None)

Returns: microgrid, device ("pump" or "unknown"), requested_start ("HH:MM"), node_code, original_text, parser ("llm" or "rules").
The Groq answer is validated (device and time format). If the LLM is disabled, unavailable or invalid, the rules are used: a regex for 18:00 / 18h / 18h30, "soir" = 18:00, a bare hour, otherwise 12:00.

## IrradianceAndLoadForecasterSkill

execute(panel_kwp=60, hour="11:00", cloud_factor=1.0)

Returns: hour, forecast_gen_kw, peak_gen_kw.
Deterministic bell curve (sunrise 6h, sunset 18h, performance ratio 0.8). The ML forecast (forecast_24h) belongs to the ml_anomaly module.

## PumpPeakShavingOptimizerSkill

execute(intent, base_load_pct=80, extra_kw=15, forecast_gen_kw=50, pump_kwh=100, capacity_kw=100)

Calls the MCP tools compute_pump_schedule, check_feeder_headroom (before and after the shift) and estimate_carbon_credits.
Returns: pump_shift {from, to}, feeder_load_before_pct, feeder_load_after_pct, within_limit, carbon_credits_kg.
The feeder id is derived from the node code (KEB-PUMP-01 -> FEEDER-KEB-01).

## ZKGreenEnergyOriginProverSkill

execute(node_code, within_limit, exact_kwh=0, limit_kwh=0, governorate="", thread_id="")

If within_limit is false or exact_kwh is above limit_kwh: commitment_hash, tx_hash and block_number are null.
Otherwise: a random hex salt (never sent on-chain), commitment_hash = SHA-256 of the sorted JSON of {node_id, exact_kwh, limit_kwh} then "|" and the salt, then the settlement through agent/ledger.py (mock by default, anchor_settlement with LEDGER_BACKEND=chain).
Returns: commitment_hash, tx_hash, block_number, ledger ("mock" or "chain"), salt, private_witness.

## Tests

tests/test_skills.py covers the four skills, the LLM fallback, the scoring adapter, the ledger adapter and the full agent loop. tests/conftest.py forces the rules parser, the stub scorer and the mock ledger.