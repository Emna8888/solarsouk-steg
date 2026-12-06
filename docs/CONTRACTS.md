# CONTRACTS.md — SolarSouk-STEG (Track 7)

> **Status: DRAFT → FROZEN at the kickoff meeting, Sat Nov 28, 2026.**
> These are the only things the four packages must agree on. After the freeze, any change is announced in the group chat the same day and recorded in the *Change log* at the bottom.

## 0. Ownership and branches

| Package | Owner | Branch | Folders owned |
|---|---|---|---|
| 1 Backend Core & Security | Emna Ghannem | `feat/backend-core` | `backend/` (models, settings, REST, GraphQL, JWT, seed) |
| 2 Data Pipeline & Intelligence | Amina Ben Amor | `feat/data-ml` | `simulator/`, `protos/`, `grpc_service/`, `ml_anomaly.py`, Celery tasks, SSE |
| 3 Agent Brain | Eya Ben Ayed | `feat/agent` | `mcp_server/`, `agent/` |
| 4 Trust Layer & Command Center | Ritej Benissa | `feat/trust-dashboard` | `contracts/`, `dashboard/`, `workflows/`, `docker-compose.yml`, `Dockerfile`, `README.md` |

Rules: one owner per folder · PR into `develop` reviewed by the buddy (Emna ↔ Amina, Eya ↔ Ritej) · never commit `.env` or keys · shared files (`requirements.txt`, `.env.example`, `docker-compose.yml`): append your lines and tell Ritej.

## 1. Domain decisions (D1–D6)

| # | Decision | Value |
|---|---|---|
| D1 | Roles (exactly 4) | `PROSUMER`, `STEG_AUDITOR`, `GRID_ADMIN`, `AGENT_SERVICE` |
| D2 | Micro-grids | Tozeur (`TOZ`), Kebili (`KEB`), Tataouine (`TAT`), Sfax (`SFX`) |
| D2 | Node code format | `<GOV3>-<TYPE>-<NN>`, types `FARM`, `SME`, `PUMP` → `TOZ-FARM-01`, `KEB-PUMP-01`, `SFX-SME-01` |
| D3 | Demo scenarios | (a) evening feeder overload > 92 % → agent shifts the pump into 10:00–15:00 · (b) voltage outside 220 V ± 6 % · (c) inverter generation drop → net-metering settlement + carbon credits |
| D4 | Thresholds | feeder load > 92 % in the low-sun evening · voltage outside 206.8–233.2 V · solar window 10:00–15:00 · battery SoC < 15 % (our addition) · generation drop > 30 % vs forecast (our addition) |
| D5 | Privacy rule | Exact meter readings, farm identity and location are **never** written in clear in `AgentLoopExecution`, logs or on-chain. Only salted commitments + public numbers. Salt stays off-chain. |
| D6 | LLM | Default Groq (`llama-3.3-70b`); fallback Ollama; switch with `LLM_BACKEND=groq\|ollama`; the parser has a rule-based fallback so tests never need the internet |

## 2. Contracts

### C1 — Database models & seed data  (Emna → everyone)

App: `backend/tunisovereign_core/`. Custom user: `AUTH_USER_MODEL = "tunisovereign_core.StakeholderUser"`.

| Model | Key fields |
|---|---|
| `StakeholderUser` | `role` (PROSUMER / STEG_AUDITOR / GRID_ADMIN / AGENT_SERVICE), `governorate`, `microgrid` (FK), `wallet_address`, `preferred_dialect` |
| `MicroGrid` | `id` (UUID), `name`, `governorate`, `feeder_capacity_kw`, `daily_export_limit_kwh`, `contract_address` |
| `EnergyNode` | `microgrid` (FK, related `nodes`), `owner` (FK), `node_code` (unique), `site_type` (FARM / SME / PUMP), `panel_kwp`, `battery_kwh`, `pump_kw`, `is_pump_active` |
| `TelemetryReading` | `node` (FK, related `readings`), `timestamp`, `metric_type`, `value`, `ingestion_protocol` |
| `AnomalyAndForecastEvent` | `node` (FK, related `anomalies`), `detected_at`, `anomaly_type` (FEEDER_OVERLOAD / VOLTAGE_DEVIATION / OFFPEAK_PUMPING / GENERATION_DROP), `severity` (LOW / MEDIUM / CRITICAL), `isolation_forest_score`, `forecasted_deficit_24h`, `agent_execution` (FK, optional) |
| `AgentLoopExecution` | `thread_id`, `trigger_source`, `darja_transcript`, `parsed_intent_json`, `mcp_tools_invoked`, `skills_executed`, `trace_json`, `final_recommendation`, `confidence_score` |
| `OnChainZKReceipt` | `agent_execution` (1-to-1, related `zk_receipt`), `zk_commitment_hash`, `public_inputs_json`, `tx_hash`, `block_number`, `network_name`, `is_verified_on_chain` |
| `PumpSchedule` | `node` (FK), `start_time`, `end_time`, `pump_kw`, `status` (PROPOSED / APPROVED / ANCHORED / REJECTED), `agent_execution` (FK) |
| `NetMeterSettlement` | `node` (FK), `period_start`, `period_end`, `kwh_exported`, `kwh_imported`, `tariff_millimes_per_kwh`, `net_amount_tnd`, `carbon_credits_kg`, `status` (PENDING / SETTLED / DISPUTED), `agent_execution` (FK) |

Seed: `python manage.py seed_demo` (idempotent) → 4 micro-grids, 12 nodes, 4 users (`prosumer_toz`, `auditor1`, `admin1`, `agent_service`; demo password `Demo12345!`).

### C2 — Telemetry proto  (Amina → Emna, Eya)

File: `protos/tunisovereign.proto` (proto3, package `tunisovereign`).

```proto
service TelemetryIngestService {
  rpc StreamTelemetry (stream TelemetryPacket) returns (IngestAck);
  rpc TriggerUrgentAudit (AuditRequest) returns (AuditResponse);
}
message TelemetryPacket {
  string node_code = 1;       // e.g. TOZ-FARM-01
  string metric_type = 2;     // see list below
  double value = 3;
  string iso_timestamp = 4;
  string signature_hmac = 5;  // HMAC-SHA256 with GRPC_HMAC_SECRET
}
message IngestAck { int32 accepted_count = 1; bool anomaly_triggered = 2; string agent_thread_id = 3; }
message AuditRequest { string node_code = 1; string reason = 2; }
message AuditResponse { string status = 1; string tx_hash = 2; }
```

Metric types (must match `TelemetryReading.MetricType`): `GEN_KW`, `BATT_SOC`, `PUMP_KW`, `VOLTAGE`, `FEEDER_LOAD_PCT`, `IRRADIANCE`. gRPC port **50051**.

### C3 — ML scoring function  (Amina → Eya, Emna)

```python
def score_reading(node_code: str, metric: str, value: float) -> dict:
    """Returns {"score": float, "severity": "LOW"|"MEDIUM"|"CRITICAL", "forecast_24h": float}"""
```
Mock until ready: returns `CRITICAL` when `value` is above a constant.

### C4 — Agent entry point & result JSON  (Eya → Emna, Ritej)

```python
def run_agent(payload: dict) -> dict:
    """payload: {"trigger_source": "Darja_Voice|gRPC_Anomaly|Scheduled_Audit",
                 "text": str | None, "node_code": str | None, "microgrid": str}"""
```
Result:
```json
{
  "thread_id": "ds2-kebili-2026-001",
  "parsed_intent": {"microgrid": "Kebili", "device": "pump", "requested_start": "18:00"},
  "anomaly_status": "CRITICAL",
  "mcp_decision": {
    "pump_shift": {"from": "18:00", "to": "11:00"},
    "feeder_load_before_pct": 95.0, "feeder_load_after_pct": 71.0,
    "within_limit": true, "carbon_credits_kg": 42.5
  },
  "commitment_hash": "0x...",
  "tx_hash": "0x...",
  "block_number": 12,
  "final_recommendation": "Shift KEB-PUMP-01 from 18:00 to 11:00",
  "confidence": 0.84,
  "trace": [{"node": "intake", "output": "..."}, {"node": "policy_gate", "output": "..."}]
}
```
Mock until ready: returns this example as a fixed dict.

### C5 — MCP resources & tools  (Eya)

Server: `mcp_server/tunisovereign_mcp.py` (FastMCP).

| Kind | Name | Purpose |
|---|---|---|
| resource | `solarsouk://feeder/{id}/capacity-policy` | feeder capacity, overload limit (92 %), solar window |
| resource | `solarsouk://tariff/{governorate}` | net-metering tariff (millimes/kWh) |
| tool | `compute_pump_schedule(...)` | best pump window given forecast generation and load |
| tool | `check_feeder_headroom(feeder, extra_kw, hour)` | would the feeder stay under the limit? |
| tool | `estimate_carbon_credits(kwh, governorate)` | avoided CO2 in kg |

Skills (`agent/skills/`): `IrradianceAndLoadForecasterSkill`, `PumpPeakShavingOptimizerSkill`, `ZKGreenEnergyOriginProverSkill`, plus a small `DarjaIntentParserSkill`.

### C6 — Settlement functions  (Ritej → Eya)

```python
def make_commitment(private: dict, salt: bytes) -> str:
    """Salted SHA-256 over (node_id || exact_kwh || limit || salt). Returns 0x-hex string."""

def anchor_settlement(commitment_hash: str, governorate: str, thread_id: str,
                      allocated: int, max_quota: int) -> dict:
    """Calls TuniSovereignLedger.anchorZKSettlement. Returns {"tx_hash": str, "block_number": int}."""

def verify_commitment(private: dict, salt: bytes, commitment_hash: str) -> bool: ...
```
`allocated` = kWh settled, `max_quota` = daily export limit. Mock until ready: random `0x` hash. Anvil RPC port **8545**, chain id **31337**.

### C7 — REST endpoints & JWT claims  (Emna → all)

```
POST /api/auth/register/   POST /api/auth/login/   POST /api/auth/refresh/
GET/POST /api/v1/microgrids/  /api/v1/nodes/  /api/v1/telemetry/
GET/POST /api/v1/anomalies/  /api/v1/pump-schedules/  /api/v1/settlements/  /api/v1/zk-receipts/  /api/v1/agent-executions/
POST /api/v1/darja-intent/          -> calls run_agent()
POST /api/v1/external-irradiance/   -> receives the daily n8n Open-Meteo call
POST /graphql/                      -> Strawberry GraphQL
```
JWT claims: `role`, `microgrid`, `wallet_address`. Django port **8000**.

| Role | Can |
|---|---|
| `PROSUMER` | read/write own node telemetry, pump schedules, settlements |
| `STEG_AUDITOR` | read all telemetry, anomalies, settlements, receipts |
| `GRID_ADMIN` | read/write everything, manage users |
| `AGENT_SERVICE` | create agent executions, anomalies, pump schedules, receipts |

### C8 — Environment variable names  (Ritej → all)

```
DATABASE_URL, REDIS_URL, DJANGO_SECRET_KEY, DEBUG
JWT_ACCESS_MINUTES, JWT_REFRESH_DAYS
GROQ_API_KEY, OLLAMA_BASE_URL
WEB3_RPC_URL=http://host.docker.internal:8545, CONTRACT_ADDRESS, AGENT_PRIVATE_KEY
ANVIL_RPC_URL (optional fallback), LEDGER_ADDRESS (optional fallback)
N8N_CRITICAL_WEBHOOK_URL, N8N_WEBHOOK_URL
```
Every variable must also appear (with a dummy value) in `.env.example`.

## 3. Ports

Django 8000 · gRPC 50051 · Anvil 8545 · Streamlit 8501 · n8n 5678 · PostgreSQL 5432 · Redis 6379.

## 4. Change log

| Date | Contract | Change | Who | Agreed by |
|---|---|---|---|---|
| 2026-11-28 | C1 | Added optional FK `AnomalyAndForecastEvent.agent_execution` (migration 0002), so one GraphQL query can go anomaly -> agent run -> receipt | Emna | pending team review |
| | | | | |
