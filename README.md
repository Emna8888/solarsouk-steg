
# SolarSouk-STEG

**Autonomous agrivoltaic and rooftop solar micro-grid balancing with a privacy-preserving carbon-credit commitment** — DS2 Capstone 2026–2027 (*TuniSovereign-AI*, Track 7), ISG Tunis.

> Smart-inverter telemetry is simulated and ingested through gRPC; anomaly detection supports feeder-overload and voltage checks; a LangGraph agent plans pump rescheduling through project skills and MCP tools; a salted commitment can be anchored through a Solidity contract; and the Streamlit dashboard and n8n are provided for monitoring and alerts.

- **Team:** Emna Ghannem · Amina Ben Amor · Eya Ben Ayed · Ritej Benissa
- **Section / Group / Track:** `<BI2>` · `<group 2>` · Track 7
- **Course:** AI Engineering & Software Architecture in Django — Prof. Chaouki Bayoudhi
- **Based on:** the official starter template `ChaoukiBayoudhi/tunisovereign-ds2-starter-template` (MIT)

## 1. The problem

Farms and SMEs in high-sun governorates (Tozeur, Kebili, Tataouine, Sfax) can face grid overload when irrigation pumps operate during low-sun evening hours. The project demonstrates telemetry monitoring, pump-schedule recommendations, and a verifiable settlement workflow.

## 2. Architecture (6 layers)

```text
Simulator ──gRPC──▶ Django core (REST · GraphQL · JWT/RBAC)
                         │
                         ├──▶ ML anomaly scoring
                         │
                         └──▶ LangGraph agent ◀──▶ MCP server + skills
                                      │
                                      ▼
                              Web3.py client
                                      │
                                      ▼
                         TuniSovereignLedger.sol
                                      │
                  Streamlit dashboard ◀──┘
                         ▲
                         └──── n8n alerts / webhooks
```

| Layer | Technology | Folder |
|---|---|---|
| 1. Backend & APIs | Django, Django REST Framework, SimpleJWT, Strawberry GraphQL | `backend/` |
| 2. Simulator & telemetry | Python simulator, Protocol Buffers, gRPC | `simulator/`, `protos/`, `grpc_service/` |
| 3. ML scoring | scikit-learn, NumPy, anomaly-scoring implementation and fallback | `backend/`, `agent/` |
| 4. Agent & MCP | LangGraph, FastMCP, project skills | `agent/`, `mcp_server/` |
| 5. Blockchain & privacy | Solidity, Web3.py, Foundry/Anvil, salted SHA-256 commitments | `contracts/` |
| 6. Dashboard & automation | Streamlit, Plotly, n8n, Docker Compose | `dashboard/`, `workflows/` |

The diagram is a high-level view of the intended data flow. Individual integrations and external dependencies must be checked using the verification steps below.

## 3. Quickstart

### Option A — Docker Compose

Prerequisites:
- Docker Desktop running.
- PostgreSQL available on the host at the port/configuration expected by `.env`.
- Anvil available on the host at the RPC URL expected by `.env` if blockchain mode is being demonstrated.
- A local `.env` file configured from `.env.example`.

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
# Edit .env and set local configuration values.
docker compose up --build -d
```

The current `docker-compose.yml` starts these services:

| Service | URL |
|---|---|
| Django API | http://localhost:8000 |
| GraphQL | http://localhost:8000/graphql/ |
| Streamlit command center | http://localhost:8501 |
| n8n | http://localhost:5678 |

**Important:** the current Compose file does not start PostgreSQL or Anvil. They are external dependencies and must be started/configured separately when required. The Compose file also does not, by itself, prove that the full end-to-end demo flow works; follow the verification checklist in Section 8.

### Option B — local Python

```bash
python -m venv .venv
source .venv/bin/activate            # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt

# Django backend
python backend/manage.py migrate
python backend/manage.py seed_demo
python backend/manage.py check

# Generate gRPC stubs
python -m grpc_tools.protoc -I./protos --python_out=./grpc_service --grpc_python_out=./grpc_service ./protos/tunisovereign.proto
```

Run individual components in separate terminals as needed:

```bash
python simulator/tunisian_simulator.py
python backend/tunisovereign_core/ml_anomaly.py
python agent/langgraph_agent.py
streamlit run dashboard/streamlit_command_center.py
```

Some components require environment variables and external services. Consult `.env.example` and the relevant component documentation before starting them.

## 4. Demonstration flow

The planned demonstration is:

1. Start the required services.
2. Send simulated inverter telemetry through gRPC.
3. Show an overload or voltage anomaly.
4. Submit an agent request and inspect its trace and pump-scheduling recommendation.
5. In blockchain mode, anchor a commitment and capture the transaction receipt.
6. Verify the commitment/receipt.
7. Show the dashboard and configured n8n alert.

Only describe a step as successfully demonstrated if it has been run on the final integrated `main` branch.

## 5. Roles (JWT RBAC)

The four application roles are:

- `PROSUMER`
- `STEG_AUDITOR`
- `GRID_ADMIN`
- `AGENT_SERVICE`

See [`docs/CONTRACTS.md`](docs/CONTRACTS.md), section C7, for the documented role permissions and API contract.

## 6. ML evaluation

The repository's `reports/ml_metrics.md` records the following simulator evaluation (train: seven normal days, seeds 1–7; test: seed 42 with three injected anomalies):

| Configuration | Precision | Recall | F1 |
|---|---:|---:|---:|
| Rules + Z-score + IsolationForest | 0.60 | 1.00 | 0.75 |
| Rules + IsolationForest | 0.75 | 1.00 | 0.8571 |

The same report separately records a gRPC benchmark of 500 samples, 30 injected anomalies, and 25 detected anomalies (precision 0.8000, recall 0.6667, F1 0.7273). These are different evaluation setups and must not be combined or attributed to a single detector without further evidence.

## 7. Privacy and blockchain scope

Exact meter readings, farm identity, and location are intended to remain off-chain. The current documented commitment approach uses a salted SHA-256 hash. It is **not a zk-SNARK proof**: the commitment supports integrity/binding, while the documented settlement limit check uses public numeric inputs. A future extension could add a range proof (for example, using Circom/SnarkJS) to prove constraints without revealing the underlying values.

The local blockchain demonstration depends on the configured Anvil network and deployed contract. A mock-ledger result is not the same as an on-chain transaction; identify which mode produced any receipt shown during the defense.

## 8. Tests and final verification

Install dependencies first:

```bash
pip install -r requirements.txt
```

Run the Django test suite:

```bash
python backend/manage.py test
```

Run the pytest suite:

```bash
python -m pytest -q
```

Run Django's configuration check:

```bash
python backend/manage.py check
```

Record the actual date, branch/commit, command, and result after running the tests on the final submission commit. Do not copy an earlier test result and present it as a fresh run.

The repository's `reports/ml_metrics.md` contains a historical note that a Django test run completed with 32 tests. This is historical project evidence only; it is not confirmation that the current `main` commit passes. The final test counts and outcomes must be filled in after rerunning the commands above.

### End-to-end checks still required

- Authentication and role-based access using the demo accounts.
- Agent execution through the Django API.
- Dashboard display of the resulting telemetry/anomaly.
- Real contract receipt in chain mode (not mock mode).
- Receipt/commitment verification.
- n8n webhook delivery.
- Fresh-clone Docker startup, with PostgreSQL and Anvil supplied separately as documented.

## 9. Repository layout

Main project areas:

- `backend/` — Django application, APIs, database models and ML integration.
- `simulator/`, `protos/`, `grpc_service/` — telemetry simulator and gRPC interface.
- `agent/`, `mcp_server/` — agent workflow, skills and MCP server.
- `contracts/` — Solidity contract and Web3 client.
- `dashboard/` — Streamlit command center.
- `workflows/` — n8n workflow files.
- `tests/` — pytest tests.
- `reports/` — evaluation reports.
- `docs/` — project contracts and technical documentation.

## 10. Work packages

The following work-package areas are represented in the integrated repository. The table records ownership; it does **not** certify that every requirement has passed acceptance testing.

| Package | Owner | Integrated code present | Final owner verification |
|---|---|---|---|
| Backend Core & Security | Emna Ghannem | Yes | Pending final test and API-flow confirmation |
| Data Pipeline & Intelligence | Amina Ben Amor | Yes | Pending final gRPC/ML and telemetry-flow confirmation |
| Agent Brain | Eya Ben Ayed | Yes | Pending final agent/MCP and skills verification |
| Trust Layer & Command Center | Ritej Benissa | Yes | Pending final contract, dashboard, n8n and Docker verification |

## 11. Known limitations and future work

- The commitment mechanism is salted SHA-256, not a full zk-SNARK/range-proof implementation.
- PostgreSQL and Anvil are external to the current Docker Compose stack.
- The agent scoring code includes a fallback/stub path; the active scoring backend should be identified during testing and the demo.
- The real STEG meter integration and production deployment are outside the demonstrated local setup unless separately configured and verified.
- Persistent production-grade infrastructure, deployment hardening, and broader integration testing remain future work.

## License

MIT (from the starter template).
