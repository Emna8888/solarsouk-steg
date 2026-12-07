# SolarSouk-STEG

**Autonomous agrivoltaic & rooftop solar micro-grid balancing with a ZK carbon-credit cooperative** — DS2 Capstone 2026–2027 (*TuniSovereign-AI*, Track 7), ISG Tunis.

> Smart-inverter telemetry streams in over gRPC → IsolationForest detects feeder overloads and voltage anomalies → a LangGraph agent plans a response (pump rescheduling) using a custom FastMCP server → a privacy-preserving commitment is anchored on a Solidity smart contract for net-metering and carbon-credit settlement → everything is visible on a live Streamlit command center, with n8n sending the alerts.

- **Team:** Emna Ghannem · Amina Ben Amor · Eya Ben Ayed · Ritej Benissa
- **Section / Group / Track:** `<BI2>` · `<group 2>` · Track 7
- **Course:** AI Engineering & Software Architecture in Django — Prof. Chaouki Bayoudhi
- **Based on:** the official starter template `ChaoukiBayoudhi/tunisovereign-ds2-starter-template` (MIT)

## 1. The problem

Farms and SMEs in high-sun governorates (Tozeur, Kebili, Tataouine, Sfax) face summer grid overloads when irrigation pumps run in the low-sun evening, and lack automated net-metering settlement and verifiable carbon-credit aggregation.

## 2. Architecture (6 layers)

```
Simulator ──gRPC──▶ Django 6 core (REST · GraphQL · gRPC · Channels/SSE · JWT 4 roles) ──▶ PostgreSQL / Redis
                         │                                   │
                         ▼                                   ▼
              ML: IsolationForest + Z-score        LangGraph agent ◀──▶ FastMCP server + skills
                         │                                   │
                         └──────────────▶ Web3.py ──▶ TuniSovereignLedger.sol (Anvil)
                                                             │
                         Streamlit dashboard ◀───────────────┘        n8n ◀── webhooks (alerts)
```

> TODO (Ritej): replace with the final architecture diagram image (`docs/img/architecture.png`).

| Layer | Technology | Folder |
|---|---|---|
| 1. Backend & APIs | Django 6, DRF, SimpleJWT, Strawberry GraphQL (DataLoader), gRPC | `backend/`, `protos/`, `grpc_service/` |
| 2. Simulator & ML | NumPy, scikit-learn IsolationForest, rolling Z-score | `simulator/`, `backend/.../ml_anomaly.py` |
| 3. Agent | LangGraph + PostgreSQL checkpointer, Groq / Ollama | `agent/` |
| 4. MCP & skills | FastMCP, unit-tested skills | `mcp_server/`, `agent/skills/` |
| 5. Blockchain & privacy | Solidity, Web3.py, Foundry Anvil, salted SHA-256 commitments | `contracts/` |
| 6. Dashboard & automation | Streamlit + Plotly, n8n, Docker Compose | `dashboard/`, `workflows/` |

## 3. Quickstart

### Option A — Docker

Prerequisites:
- Docker Desktop running.
- PostgreSQL running and accessible on host port 5433.
- Anvil running and accessible on host port 8545.
- A configured .env file based on .env.example.

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
# Edit .env and set your local configuration values.
docker compose up --build -d
```

The current Compose file starts these services:

| Service | URL |
|---|---|
| Django API | http://localhost:8000 |
| GraphQL | http://localhost:8000/graphql/ |
| Streamlit command center | http://localhost:8501 |
| n8n | http://localhost:5678 |

PostgreSQL and Anvil are external dependencies. Compose does not start them.
The example configuration uses `host.docker.internal` to reach them from containers.

### Option B — local Python (step by step)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt

# Django backend
cd backend
python manage.py migrate
python manage.py seed_demo           # 4 micro-grids, 12 nodes, 4 users (password: Demo12345!)
python manage.py check
cd ..

# gRPC stubs, simulator, ML, agent, dashboard
python -m grpc_tools.protoc -I./protos --python_out=./grpc_service --grpc_python_out=./grpc_service ./protos/tunisovereign.proto
python simulator/tunisian_simulator.py
python backend/tunisovereign_core/ml_anomaly.py            # prints Precision / Recall / F1
python agent/langgraph_agent.py
streamlit run dashboard/streamlit_command_center.py
```

## 4. Demo path (5 minutes)

1. Start the stack → 2. simulator streams inverter telemetry over gRPC → 3. an injected evening overload appears on the dashboard → 4. the agent runs (nodes and loop visible in the trace viewer) and shifts the pump into the solar window → 5. a `tx_hash` appears → 6. verify the receipt (commitment recomputed from the witness + salt) → 7. n8n alert received.

## 5. Roles (JWT RBAC)

`PROSUMER` · `STEG_AUDITOR` · `GRID_ADMIN` · `AGENT_SERVICE` — permissions are listed in `docs/CONTRACTS.md` (C7).

## 6. ML evaluation

TODO (Amina): paste the Precision / Recall / F1 table from `reports/ml_metrics.md`.

| Detector | Precision | Recall | F1 |
|---|---|---|---|
| IsolationForest | | | |
| Rolling Z-score | | | |

## 7. Privacy and the ZK layer

Exact meter readings, farm identity and location never leave the database. On-chain we store only a salted SHA-256 commitment, the governorate, the thread id and public numbers (kWh settled, daily limit). The contract rejects settlements above the limit and refuses a commitment that was already anchored, which prevents double counting of carbon credits. **Limitation:** this is a cryptographic commitment (accepted by the specification); the limit check uses public numbers. A Circom/SnarkJS range proof could hide the numbers as well.

## 8. Tests

```bash
pytest                      # TODO: list per package
```

## 9. Repository layout

See the tree in the template README; our additions: `docs/CONTRACTS.md`, `docs/AGENTS.md`, `docs/SKILL.md`, `reports/`, `tests/`, `backend/config/`, `backend/manage.py`.

## 10. Work packages and status

| Package | Owner | Status |
|---|---|---|
| Backend Core & Security | Emna Ghannem | ☑ models + seed ☐ JWT/RBAC ☐ REST ☐ GraphQL+DataLoader ☐ UML class |
| Data Pipeline & Intelligence | Amina Ben Amor | ☐ simulator ☐ gRPC ☐ ML + P/R/F1 ☐ Celery ☐ SSE |
| Agent Brain | Eya Ben Ayed | ☐ MCP server ☐ skills + tests ☐ LangGraph loop ☐ UML sequence |
| Trust Layer & Command Center | Ritej Benissa | ☐ contract ☐ Web3 client ☐ dashboard ☐ n8n ☐ Docker ☐ slides/video |

## 11. Known limitations / future work

TODO — fill in near the end (e.g. real zk-SNARK proof, real STEG meter integration, on-chain carbon-credit token).

## License

MIT (from the starter template).
