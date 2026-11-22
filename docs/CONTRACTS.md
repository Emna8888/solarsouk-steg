# CONTRACTS.md — MedTriage-Sovereign

> **Status: DRAFT until Wed Nov 25, 2026 → then FROZEN.**
> These are the only things the four packages must agree on. After the freeze, any change is announced in the group chat the same day and recorded in the *Change log* at the bottom.

## 0. Ownership and branches

| Package | Owner | Branch | Folders owned |
|---|---|---|---|
| 1 Backend Core & Security | Emna Ghannem | `feat/backend-core` | `backend/tunisovereign_core/models.py`, `api_rest.py`, `schema_graphql.py`, migrations, `seed_demo` |
| 2 Data Pipeline & Intelligence | Amina Ben Amor | `feat/data-ml` | `simulator/`, `protos/`, `grpc_service/`, `backend/.../ml_anomaly.py`, Celery tasks, SSE |
| 3 Agent Brain | Eya Ben Ayed | `feat/agent` | `mcp_server/`, `agent/` |
| 4 Trust Layer & Command Center | Ritej Benissa | `feat/trust-dashboard` | `contracts/`, `dashboard/`, `workflows/`, `docker-compose.yml`, `Dockerfile`, `README.md` |

Rules: one owner per folder · PR into `develop` reviewed by the buddy (Emna ↔ Amina, Eya ↔ Ritej) · never commit `.env` or keys · shared files (`requirements.txt`, `.env.example`, `docker-compose.yml`): append your lines and tell Ritej.

## 1. Domain decisions (D1–D6) — fill in at kickoff

| # | Decision | Value (edit if the team decides otherwise) |
|---|---|---|
| D1 | Role names (exactly 4) | `HOSPITAL_STAFF`, `CNAM_AUDITOR`, `MINISTRY_ADMIN`, `AGENT_SERVICE` |
| D2 | Hospitals (governorate) | Charles Nicolle (Tunis), Hédi Chaker (Sfax), Regional Hospital (Kasserine), Regional Hospital (Sidi Bouzid), Regional Hospital (Gafsa), Sahloul (Sousse) |
| D2 | Ward code format | `<GOV3>-<WARD>-<NN>` e.g. `KAS-ER-01`, `KAS-PHARM-01`, `TUN-ICU-01` |
| D3 | Triage levels | 1 = resuscitation, 2 = emergent, 3 = urgent, 4 = less urgent, 5 = non-urgent |
| D3 | Demo scenarios | (a) epidemic surge in ER arrivals · (b) duplicate CNAM claim · (c) insulin stock runway < 5 days |
| D4 | Thresholds | surge > 3.0σ vs 14-day average · stock runway < 5 days · bed occupancy > 92 % |
| D5 | Privacy rule | Patient identifiers and diagnoses are **never** stored in clear in `AgentLoopExecution`, logs, or on-chain. Only salted hashes. Salt stays off-chain (database). |
| D6 | LLM | Default Groq (`llama-3.3-70b`); fallback Ollama; switch with `LLM_BACKEND=groq\|ollama`; the parser has a rule-based fallback so tests never need the internet |

## 2. Contracts

### C1 — Database models & seed data  (Emna → everyone)

Models: `StakeholderUser`, `Hospital`, `Ward`, `TelemetryReading`, `AnomalyAndForecastEvent`, `AgentLoopExecution`, `OnChainZKReceipt`, `TriageCase`, `CNAMClaim`, `TransferOrder`.

Mapping from the template: `CooperativeUnit → Hospital`, `ResourceNodePlot → Ward`.
Field names (frozen Nov 25): *to be filled by Emna after adapting `models.py`.*

Seed command: `python manage.py seed_demo` → 4 users (one per role), 6 hospitals (D2), about 14 wards.
Until available, other packages use hard-coded dicts / SQLite.

### C2 — Telemetry proto  (Amina → Emna, Eya)

File: `protos/tunisovereign.proto` (proto3, package `tunisovereign`).

```proto
service TelemetryIngestService {
  rpc StreamTelemetry (stream TelemetryPacket) returns (IngestAck);
  rpc TriggerUrgentAudit (AuditRequest) returns (AuditResponse);
}
message TelemetryPacket {
  string node_code = 1;       // ward code, e.g. KAS-ER-01
  string metric_type = 2;     // see list below
  double value = 3;
  string iso_timestamp = 4;
  string signature_hmac = 5;  // HMAC-SHA256 with GRPC_HMAC_SECRET
}
message IngestAck { int32 accepted_count = 1; bool anomaly_triggered = 2; string agent_thread_id = 3; }
message AuditRequest { string node_code = 1; string reason = 2; }
message AuditResponse { string status = 1; string tx_hash = 2; }
```

Metric types (fixed list): `ER_ARRIVALS`, `BED_OCC`, `WAIT_MIN`, `DRUG_STOCK`, `CLAIMS_RATE`.
gRPC port: **50051**.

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
                 "text": str | None, "node_code": str | None, "hospital": str}"""
```
Result:
```json
{
  "thread_id": "ds2-kasserine-2026-001",
  "parsed_intent": {"hospital": "Kasserine", "ward": "ER", "issue": "surge+insulin_shortage", "urgency": "high"},
  "anomaly_status": "CRITICAL",
  "mcp_decision": {"approved_units": 40, "max_quota": 60, "within_quota": true, "source_hospital": "Sousse"},
  "commitment_hash": "0x...",
  "tx_hash": "0x...",
  "block_number": 12,
  "final_recommendation": "Transfer 40 insulin boxes Sousse -> Kasserine",
  "confidence": 0.84,
  "trace": [{"node": "intake", "output": "..."}, {"node": "policy_gate", "output": "..."}]
}
```
Mock until ready: returns this example as a fixed dict.

### C5 — MCP resources & tools  (Eya)

Server: `mcp_server/tunisovereign_mcp.py` (FastMCP).

| Kind | Name | Purpose |
|---|---|---|
| resource | `medtriage://cnam/quota/{hospital}` | monthly CNAM quota rules |
| resource | `medtriage://hospital/{id}/capacity` | beds, ER capacity, saturation limit |
| tool | `find_surplus_hospital(drug, quantity)` | which hospital can supply |
| tool | `compute_bed_allocation(...)` | recommended bed / patient allocation |
| tool | `check_cnam_quota(hospital, units)` | within quota? (returns `within_quota`, `utilization_ratio`) |

### C6 — Settlement functions  (Ritej → Eya)

```python
def make_commitment(private: dict, salt: bytes) -> str:
    """Salted SHA-256 over (patient_or_claim_id || data || quota || salt). Returns 0x-hex string."""

def anchor_settlement(commitment_hash: str, governorate: str, thread_id: str,
                      allocated: int, max_quota: int) -> dict:
    """Calls TuniSovereignLedger.anchorZKSettlement. Returns {"tx_hash": str, "block_number": int}."""

def verify_commitment(private: dict, salt: bytes, commitment_hash: str) -> bool: ...
```
Mock until ready: random `0x` hash. Anvil RPC port **8545**, chain id **31337**.

### C7 — REST endpoints & JWT claims  (Emna → Ritej, Eya, Amina)

```
POST /api/auth/register/   POST /api/auth/login/   POST /api/auth/refresh/
GET/POST /api/v1/hospitals/  /api/v1/wards/  /api/v1/telemetry/
GET/POST /api/v1/anomalies/  /api/v1/claims/  /api/v1/zk-receipts/
POST /api/v1/darja-intent/        -> calls run_agent()
POST /graphql/                    -> Strawberry GraphQL
```
JWT claims: `role`, `hospital`, `wallet_address`. Django port **8000**.

| Role | Can |
|---|---|
| `HOSPITAL_STAFF` | read/write own hospital telemetry, triage cases, claims |
| `CNAM_AUDITOR` | read all claims, anomalies, receipts |
| `MINISTRY_ADMIN` | read/write everything, manage users |
| `AGENT_SERVICE` | create agent executions, anomalies, receipts |

### C8 — Environment variable names  (Ritej → Amina, Emna, Eya)

```
DATABASE_URL, REDIS_URL, DJANGO_SECRET_KEY, JWT_ACCESS_MINUTES, JWT_REFRESH_DAYS
GRPC_HMAC_SECRET, GRPC_PORT=50051
LLM_BACKEND=groq|ollama, GROQ_API_KEY, OLLAMA_BASE_URL
ANVIL_RPC_URL=http://anvil:8545, LEDGER_ADDRESS, DEPLOYER_PRIVATE_KEY
N8N_ALERT_WEBHOOK_URL, N8N_INBOUND_URL
```
Every variable must also appear (with a dummy value) in `.env.example`.

## 3. Ports

Django 8000 · gRPC 50051 · Anvil 8545 · Streamlit 8501 · n8n 5678 · PostgreSQL 5432 · Redis 6379.

## 4. Change log

| Date | Contract | Change | Who | Agreed by |
|---|---|---|---|---|
| | | | | |
