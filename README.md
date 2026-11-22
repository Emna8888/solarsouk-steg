# MedTriage-Sovereign

**Decentralized public-hospital emergency triage, bed & CNAM claim hub** — DS2 Capstone 2026–2027 (*TuniSovereign-AI*), ISG Tunis.

> Hospital telemetry streams in over gRPC → IsolationForest detects epidemic surges and duplicate CNAM claims → a LangGraph agent plans a response using a custom FastMCP server → a privacy-preserving commitment is anchored on a Solidity smart contract → everything is visible on a live Streamlit command center, with n8n sending the alerts.

- **Team:** Emna Ghannem · Amina Ben Amor · Eya Ben Ayed · Ritej Benissa
- **Based on:** the official starter template `ChaoukiBayoudhi/tunisovereign-ds2-starter-template` (MIT)

## 1. The problem

Overcrowded emergency rooms and uneven bed capacity across governorates, shortages of chronic-care medicines, duplicate or abusive CNAM claims, and the need for a tamper-proof, privacy-preserving audit trail between hospitals, CNAM and the Ministry.

## 2. Architecture (6 layers)

```
Simulator ──gRPC──▶ Django 6 core (REST · GraphQL · gRPC · Channels/SSE · JWT 4 roles) ──▶ PostgreSQL / Redis
                         │                                   │
                         ▼                                   ▼
              ML: IsolationForest + Z-score        LangGraph agent ◀──▶ FastMCP server + 3 skills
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
| 4. MCP & skills | FastMCP, 3 unit-tested skills | `mcp_server/`, `agent/skills/` |
| 5. Blockchain & privacy | Solidity, Web3.py, Foundry Anvil, salted SHA-256 commitments | `contracts/` |
| 6. Dashboard & automation | Streamlit + Plotly, n8n, Docker Compose | `dashboard/`, `workflows/` |

## 3. Quickstart

### Option A — Docker (one command)

```bash
cp .env.example .env          # fill in values (see docs/CONTRACTS.md, section C8)
docker compose up --build
```

| Service | URL / port |
|---|---|
| Django API / GraphQL | http://localhost:8000 · `/graphql/` |
| gRPC | `localhost:50051` |
| Streamlit command center | http://localhost:8501 |
| Anvil (local EVM, chain 31337) | http://localhost:8545 |
| n8n | http://localhost:5678 |

### Option B — local Python (step by step)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt

python -m grpc_tools.protoc -I./protos --python_out=./grpc_service --grpc_python_out=./grpc_service ./protos/tunisovereign.proto

python manage.py migrate && python manage.py seed_demo     # TODO (Emna): confirm exact commands
python simulator/tunisian_simulator.py
python backend/tunisovereign_core/ml_anomaly.py            # prints Precision / Recall / F1
python agent/langgraph_agent.py
streamlit run dashboard/streamlit_command_center.py
```

## 4. Demo path (5 minutes)

1. Start the stack → 2. simulator streams telemetry over gRPC → 3. an injected surge appears on the dashboard → 4. the agent runs (nodes and loop visible in the trace viewer) → 5. a `tx_hash` appears → 6. verify the receipt (commitment recomputed from the witness + salt) → 7. n8n alert received.

## 5. Roles (JWT RBAC)

`HOSPITAL_STAFF` · `CNAM_AUDITOR` · `MINISTRY_ADMIN` · `AGENT_SERVICE` — permissions are listed in `docs/CONTRACTS.md` (C7).

## 6. ML evaluation

TODO (Amina): paste the Precision / Recall / F1 table from `reports/ml_metrics.md`.

| Detector | Precision | Recall | F1 |
|---|---|---|---|
| IsolationForest | | | |
| Rolling Z-score | | | |

## 7. Privacy and the ZK layer

Patient identifiers and diagnoses never leave the database. On-chain we store only a salted SHA-256 commitment, the governorate, the thread id and the numeric amounts. The contract rejects settlements above the CNAM quota. **Limitation:** this is a cryptographic commitment (accepted by the specification); the quota check uses public numbers. A Circom/SnarkJS range proof could hide the numbers as well.

## 8. Tests

```bash
pytest                      # TODO: list per package
```

## 9. Repository layout

See the tree in the template README; our additions: `docs/CONTRACTS.md`, `docs/AGENTS.md`, `docs/SKILL.md`, `reports/`, `tests/`.

## 10. Work packages and status

| Package | Owner | Status |
|---|---|---|
| Backend Core & Security | Emna Ghannem | ☐ models ☐ JWT/RBAC ☐ REST ☐ GraphQL+DataLoader ☐ UML class |
| Data Pipeline & Intelligence | Amina Ben Amor | ☐ simulator ☐ gRPC ☐ ML + P/R/F1 ☐ Celery ☐ SSE |
| Agent Brain | Eya Ben Ayed | ☐ MCP server ☐ 3 skills + tests ☐ LangGraph loop ☐ UML sequence |
| Trust Layer & Command Center | Ritej Benissa | ☐ contract ☐ Web3 client ☐ dashboard ☐ n8n ☐ Docker ☐ slides/video |

## 11. Known limitations / future work

TODO — fill in near the end (e.g. real zk-SNARK proof, real hospital data integration, mobile client).

## License

MIT (from the starter template).
