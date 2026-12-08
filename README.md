
# SolarSouk-STEG
### Autonomous Agrivoltaic and Rooftop Solar Microgrid Management

**DS2 Capstone 2026–2027 — TuniSovereign-AI, Track 7**  
**ISG Tunis**

SolarSouk-STEG is an academic prototype demonstrating intelligent monitoring and energy allocation for simulated solar microgrids. It combines telemetry ingestion, machine-learning-based anomaly detection, an AI agent, blockchain-based commitment records, and a monitoring dashboard.

- **Section:** 3LNBI2
- **Group:** Group 2
- **Track:** 7
- **Team:** Emna Ghannem, Amina Ben Amor, Eya Ben Ayed, Ritej Benissa
- **Course:** AI Engineering & Software Architecture in Django
- **Instructor:** Prof. Chaouki Bayoudhi
- **Starter template:** [tunisovereign-ds2-starter-template](https://github.com/ChaoukiBayoudhi/tunisovereign-ds2-starter-template)
- **License:** MIT (inherited from the starter template)

---

# 1. Project Overview

## 1.1 Problem Statement

Solar-powered farms and small businesses depend on electricity for activities such as irrigation, pumping, and equipment operation.

In regions with high solar potential, including Tozeur, Kebili, Tataouine, and Sfax, energy production and consumption can vary throughout the day. Poorly scheduled energy consumption may contribute to feeder overloads, voltage instability, and inefficient energy allocation.

SolarSouk-STEG explores how software technologies can support the monitoring and management of these energy systems.

## 1.2 Project Objectives

The project aims to demonstrate a system capable of:

- Collecting and storing simulated energy telemetry.
- Monitoring microgrid conditions.
- Detecting unusual telemetry patterns and potential anomalies.
- Interpreting energy requests using an intelligent agent.
- Evaluating requests against energy and feeder constraints.
- Generating pump-scheduling recommendations.
- Recording supported execution commitments through a blockchain integration.
- Providing a dashboard for monitoring system activity.
- Applying authentication, authorization, and role-based access control.

**Scope:** SolarSouk-STEG is an academic software prototype based on simulated microgrid data. It is not connected to or controlling the real STEG electricity network.

---

# 2. System Architecture

The architecture is organized into six main working layers.

```text
                  SIMULATED ENERGY ENVIRONMENT
                              |
                              v
                    Telemetry Simulator
                              |
                             gRPC
                              |
                              v
                    DJANGO BACKEND CORE
                    REST / GraphQL / JWT
                              |
                 +------------+------------+
                 |                         |
                 v                         v
          ML ANOMALY SCORING          DATABASE
                 |                         |
                 +------------+------------+
                              |
                              v
                       LANGGRAPH AGENT
                              |
                         MCP SERVER
                              |
                    Project Skills / Tools
                              |
                              v
                      POLICY EVALUATION
                              |
                              v
                      TRUST LAYER
                              |
                       Web3.py Client
                              |
                              v
                    SOLIDITY CONTRACT
                              |
                              v
                    EXECUTION RECEIPT
                              |
                              v
                    STREAMLIT DASHBOARD
                              |
                              v
                       N8N ALERTS
```

The diagram represents the high-level intended architecture. Individual integrations depend on the configuration and availability of their required services.

## 2.1 Architecture Layers

| Layer | Responsibility | Main Technologies | Repository |
|---|---|---|---|
| Backend Core | APIs, authentication, authorization, persistence | Django, DRF, JWT, Strawberry GraphQL | `backend/` |
| Data & Intelligence | Telemetry simulation, ingestion, anomaly detection | Python, gRPC, Protocol Buffers, scikit-learn | `simulator/`, `protos/`, `grpc_service/` |
| Agent Brain | Intent interpretation and energy decision coordination | LangGraph, MCP, Python | `agent/`, `mcp_server/` |
| Trust Layer | Commitment generation and blockchain interaction | Solidity, Web3.py, Foundry/Anvil | `contracts/` |
| Command Center | Monitoring and visualization | Streamlit, Plotly | `dashboard/` |
| Automation | Webhooks and alert notifications | n8n, Gmail | `workflows/` |

## 2.2 How the Components Work Together

1. The simulator generates energy-related telemetry.
2. The backend receives, validates, and stores incoming data.
3. The anomaly detection component analyzes telemetry readings.
4. The agent interprets energy requests and coordinates available tools.
5. The policy evaluation stage checks whether a proposed allocation respects system constraints.
6. The Trust Layer can generate and anchor a commitment when blockchain mode is configured.
7. The dashboard displays relevant system information and execution results.
8. Configured automation workflows can process alerts through n8n.

---

# 3. Starter Template and Project Development

The project is based on the official TuniSovereign DS2 starter template.

The template provides the initial software foundation and project structure. The team extended it to implement the SolarSouk-STEG use case.

The project development includes:

- Adapting the backend to the microgrid domain.
- Defining energy-related database models.
- Implementing REST and GraphQL APIs.
- Adding JWT authentication and role-based permissions.
- Developing telemetry ingestion and simulation.
- Integrating anomaly detection.
- Implementing an agent workflow and MCP tools.
- Adding blockchain commitment functionality.
- Developing the monitoring dashboard and automation workflows.
- Preparing technical documentation and UML diagrams.

The final repository combines the original starter foundation with the team's domain-specific implementation and integrations.

---

# 4. Demonstration Workflow

The intended demonstration follows this sequence:

1. Start the required application services.
2. Generate simulated energy telemetry.
3. Ingest telemetry through the configured gRPC service.
4. Display telemetry and anomaly-analysis results.
5. Submit an energy request through the agent interface.
6. Display the agent's decision and scheduling recommendation.
7. When blockchain mode is configured, anchor a commitment.
8. Display the corresponding transaction and verification result.
9. Display monitoring information and configured alerts in the dashboard.

The availability of individual steps depends on the configured environment and integration status of the relevant components.

---

# 5. Backend and Security

## 5.1 Backend Technologies

The backend uses:

- Django for application structure and business logic.
- Django REST Framework for REST API endpoints.
- SimpleJWT for token-based authentication.
- Strawberry GraphQL for GraphQL access.
- Database models for persistent application data.

## 5.2 Authentication and Authorization

The application defines four principal roles:

| Role | Description |
|---|---|
| `PROSUMER` | Energy producer or consumer |
| `STEG_AUDITOR` | Audit and verification access |
| `GRID_ADMIN` | Administrative access |
| `AGENT_SERVICE` | Service-level access for agent operations |

JWT authentication identifies authenticated users, while role-based access control determines which operations and resources they can access.

## 5.3 Main API Areas

The backend provides API functionality for:

- Authentication and token management.
- Microgrids and energy nodes.
- Telemetry readings.
- Anomaly events.
- Pump schedules.
- Agent executions.
- Blockchain receipts.
- Darja intent requests.
- External irradiance information.

Main endpoint prefixes include:

```text
/api/auth/
/api/v1/
/graphql/
```

For the detailed endpoint and permission contracts, see `docs/CONTRACTS.md`.

---

# 6. Data and Intelligence

## 6.1 Telemetry

The system uses simulated telemetry to represent microgrid conditions.

The telemetry data includes:

| Metric | Description |
|---|---|
| `GEN_KW` | Energy generation |
| `BATT_SOC` | Battery state of charge |
| `PUMP_KW` | Pump power consumption |
| `VOLTAGE` | Electrical voltage |
| `FEEDER_LOAD_PCT` | Feeder load percentage |
| `IRRADIANCE` | Solar irradiance |

The gRPC interface uses Protocol Buffers to define structured telemetry messages.

## 6.2 Anomaly Detection

The project includes anomaly-scoring functionality using statistical and machine-learning approaches.

The documented evaluation includes:

| Configuration | Precision | Recall | F1 |
|---|---:|---:|---:|
| Rules + Z-score + IsolationForest | 0.60 | 1.00 | 0.75 |
| Rules + IsolationForest | 0.75 | 1.00 | 0.8571 |

A separate gRPC benchmark recorded:

- Samples: 500
- Injected anomalies: 30
- Detected anomalies: 25
- Precision: 0.8000
- Recall: 0.6667
- F1: 0.7273

These figures come from different evaluation setups and should not be interpreted as one combined experiment.

---

# 7. Agent and Decision Workflow

The agent component uses LangGraph to coordinate the interpretation and evaluation of energy requests.

The workflow includes:

- Intent parsing.
- Telemetry and anomaly context.
- MCP tool execution.
- Energy allocation evaluation.
- Policy checks.
- Scheduling recommendations.
- Execution result generation.

The system can process requests expressed through the supported intent interface, including Darja-oriented input.

The final recommendation depends on the available telemetry, system constraints, and configured agent components.

## 7.1 MCP Integration

The MCP server exposes project resources and tools used by the agent.

Documented resources include:

```text
solarsouk://feeder/{id}/capacity-policy
solarsouk://tariff/{governorate}
```

Documented tools include:

```text
compute_pump_schedule
check_feeder_headroom
estimate_carbon_credits
```

---

# 8. Blockchain and Privacy

## 8.1 Trust Layer

The Trust Layer uses a Solidity smart contract and a Web3.py client to support commitment and settlement operations.

The documented workflow includes:

1. Generate a commitment.
2. Submit the commitment to the configured blockchain environment.
3. Obtain a transaction receipt.
4. Verify the commitment or receipt.

The local development demonstration uses Foundry/Anvil when configured.

## 8.2 Privacy

The project follows the principle that sensitive meter readings, farm identities, and precise locations should not be exposed in blockchain records.

The documented commitment approach uses a salted SHA-256 hash.

**Technical limitation:** A salted hash commitment is not a zero-knowledge proof or zk-SNARK. It supports integrity and binding, but does not independently prove that a hidden value satisfies a range constraint.

## 8.3 Blockchain Environment

The blockchain demonstration depends on the configured Anvil network and deployed contract.

A mock-ledger result is not equivalent to an actual on-chain transaction. The network and verification status should be identified when presenting a receipt.

---

# 9. Dashboard and Automation

## 9.1 Streamlit Command Center

The dashboard provides a monitoring interface for the project.

Its sections cover areas such as:

- Microgrid monitoring.
- Telemetry information.
- Anomaly detection.
- Agent execution results.
- Energy allocation recommendations.
- Blockchain receipt history.
- Anomaly detection benchmarks.

The dashboard is intended to provide a unified view of the system rather than requiring users to inspect backend code or individual service logs.

## 9.2 n8n Automation

The project includes n8n workflow files and a webhook-based alert integration.

A published live workflow named `SolarSouk-STEG Critical Anomaly Alert` was reported to contain:

```text
Webhook → Prepare Critical Alert → Gmail
```

However, a discrepancy was identified between the live workflow and the exported repository file `tunisovereign_n8n_boundary_workflow.json`.

The exported file was reported to contain six nodes with no connections, and its Django endpoint did not match the backend route.

Consequently, the live workflow and exported repository version require alignment and further verification. The exported file should not be treated as proof of a fully verified integration.

---

# 10. Installation and Quickstart

## 10.1 Prerequisites

- Python and pip.
- Git.
- Docker Desktop (for Docker deployment).
- PostgreSQL configured as required.
- Foundry/Anvil for local blockchain demonstrations.
- A configured `.env` file.

Some integrations require additional services and environment variables.

## 10.2 Environment Configuration

Create a local environment file from the provided example.

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and provide the required local configuration values.

Do not commit real API keys, passwords, private keys, or other secrets.

## 10.3 Docker Compose

Start the configured services:

```bash
docker compose up --build -d
```

The current Compose configuration exposes the following application interfaces:

| Service | URL |
|---|---|
| Django API | http://localhost:8000 |
| GraphQL | http://localhost:8000/graphql/ |
| Streamlit Dashboard | http://localhost:8501 |
| n8n | http://localhost:5678 |

**Important:** The current Compose file does not start PostgreSQL or Anvil. These are external dependencies and must be configured separately when required.

## 10.4 Local Python Setup

Create and activate a virtual environment:

```bash
python -m venv .venv
```

Windows Git Bash:

```bash
source .venv/Scripts/activate
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Run database migrations and initialize demo data:

```bash
python backend/manage.py migrate
python backend/manage.py seed_demo
python backend/manage.py check
```

Generate gRPC Python files:

```bash
python -m grpc_tools.protoc \
  -I./protos \
  --python_out=./grpc_service \
  --grpc_python_out=./grpc_service \
  ./protos/tunisovereign.proto
```

## 10.5 Running Individual Components

The following components can be started independently when their dependencies are available.

Simulator:

```bash
python simulator/tunisian_simulator.py
```

ML anomaly component:

```bash
python backend/tunisovereign_core/ml_anomaly.py
```

Agent:

```bash
python agent/langgraph_agent.py
```

Dashboard:

```bash
streamlit run dashboard/streamlit_command_center.py
```

Some components require additional configuration and external services.

---

# 11. Testing and Verification

## 11.1 Test Commands

Django tests:

```bash
python backend/manage.py test
```

Pytest:

```bash
python -m pytest -q
```

Pytest excluding the Anvil-dependent ledger tests:

```bash
python -m pytest -q --ignore=contracts/test_ledger.py
```

Solidity ledger tests:

```bash
python -m pytest -q contracts/test_ledger.py
```

Django configuration check:

```bash
python backend/manage.py check
```

The Solidity ledger tests require a reachable Anvil instance.

## 11.2 Recorded Verification Results

The following results were recorded during local verification of the updated PR #17 branch:

| Check | Recorded Result |
|---|---|
| Pytest suite excluding Anvil-dependent ledger tests | 89 passed, 4 skipped, 0 failed |
| Solidity ledger tests | Not run locally because Anvil was unavailable |
| `git diff --check` | No errors reported |
| Latest `main` changes | Confirmed included in the updated feature branch |
| Trust Layer Execution 22 | Reported successful by Ritej on Foundry-Anvil-Local |

The Trust Layer result was teammate-reported and was not independently reproduced in the same local environment.

The four skipped tests are not counted as passed tests.

These results describe the verification performed on the updated PR #17 branch and should not be interpreted as a fresh test run on a different commit.


---

# 12. Repository Structure

The main project directories are organized as follows:

```text
solarsouk-steg/
│
├── agent/
│   ├── langgraph_agent.py
│   └── skills/
│
├── backend/
│   ├── manage.py
│   └── tunisovereign_core/
│
├── contracts/
│   └── Solidity contract and ledger tests
│
├── dashboard/
│   └── streamlit_command_center.py
│
├── docs/
│   ├── CONTRACTS.md
│   └── UML documentation
│
├── grpc_service/
│
├── mcp_server/
│
├── protos/
│   └── tunisovereign.proto
│
├── reports/
│   └── ml_metrics.md
│
├── simulator/
│   └── tunisian_simulator.py
│
├── tests/
│
├── workflows/
│   └── n8n workflow exports
│
├── .env.example
├── docker-compose.yml
├── requirements.txt
└── README.md
```

This is a high-level representation of the repository. Individual files may vary as the project evolves.

---

# 13. Team Responsibilities

The project was divided into four main work packages.

| Work Package | Responsible Member | Main Responsibilities |
|---|---|---|
| Backend Core & Security | Emna Ghannem | Django backend, APIs, database, JWT authentication, RBAC |
| Data & Intelligence | Amina Ben Amor | Telemetry, gRPC, simulator, anomaly detection, ML evaluation |
| Agent Brain | Eya Ben Ayed | LangGraph, intent parsing, MCP, project skills |
| Trust Layer & Command Center | Ritej Benissa | Solidity, blockchain integration, dashboard, n8n, Docker |

The responsibilities describe the planned team ownership and do not certify that every integration has passed final acceptance testing.

---


# 14. Project Documentation

Additional technical documentation is available in the repository:

- `docs/CONTRACTS.md` — interface and integration contracts.
- UML Class Diagram — application entities and relationships.
- UML Sequence Diagram — interactions between the system components.
- `reports/ml_metrics.md` — anomaly-detection evaluation results.

---

# 15. Conclusion

SolarSouk-STEG demonstrates how backend engineering, telemetry processing, machine learning, intelligent agents, blockchain commitments, and dashboard visualization can be combined in an academic microgrid-management prototype.

The project provides a foundation for exploring intelligent energy monitoring, constrained allocation, and verifiable execution records while highlighting the importance of modular architecture, clear integration contracts, security, and privacy.

---

**SolarSouk-STEG — TuniSovereign-AI**  
**ISG Tunis | DS2 Capstone 2026–2027 | Track 7**
