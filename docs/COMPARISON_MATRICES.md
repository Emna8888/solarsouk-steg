# Architecture Comparison Matrices

## 1. Communication Protocol Comparison

| Criterion | REST | GraphQL | gRPC |
|---|---|---|---|
| Data format | JSON | JSON | Protocol Buffers |
| Communication | HTTP request-response | HTTP query and mutation | HTTP/2 RPC |
| Contract | Endpoint-based API | Typed schema | Proto3 service definition |
| Data selection | Fixed endpoint response | Client selects required fields | Defined message structure |
| Streaming | Requires additional mechanisms | Requires additional mechanisms | Native streaming support |
| Main advantage | Simple integration | Flexible data queries | Efficient structured communication |
| Project implementation | Django REST Framework | Strawberry GraphQL with DataLoader | TelemetryIngestService |
| Project use | Dashboard and application operations | Structured data queries | Telemetry ingestion and urgent audit |

### Why the project uses all three

- REST provides a familiar interface for application operations.
- GraphQL lets clients request specific fields and uses DataLoader to reduce repeated database queries.
- gRPC uses Protocol Buffers and client-streaming telemetry for structured ingestion.

## 2. Agent Architecture Comparison

| Criterion | Monolithic Agent | Sequential Pipeline | LangGraph |
|---|---|---|---|
| Structure | One large agent component | Fixed sequence of steps | Nodes connected as a graph |
| State management | Usually handled internally | Passed between steps | Shared graph state |
| Conditional routing | Limited or custom logic | Limited | Conditional edges |
| Retry and replanning | Requires custom implementation | Requires custom implementation | Graph transitions support loops |
| Checkpointing | Requires additional implementation | Requires additional implementation | Supports checkpointing |
| Modularity | Low | Medium | High |
| Project suitability | Difficult to maintain and test | Suitable for simple workflows | Supports the project's decision and replan loop |

### Selected architecture

The project uses LangGraph because the energy decision process needs shared state, conditional routing, retries and replanning.

The graph follows this flow:

Parse → Forecast → Decide → Score → Gate

The gate can route execution to proof generation, replanning or alert handling.

## 3. Modular Agent Skills

| Skill | Responsibility | Role in the workflow |
|---|---|---|
| DarjaIntentParserSkill | Parses the prosumer's Darja request | Extracts the requested energy operation |
| IrradianceAndLoadForecasterSkill | Estimates solar generation and load | Provides forecast data for decisions |
| PumpPeakShavingOptimizerSkill | Evaluates pump scheduling and load shifting | Helps reduce peak demand |
| ZKGreenEnergyOriginProverSkill | Creates a salted SHA-256 commitment and anchors it on-chain | Records settlement evidence |

### Skill design principles

- Each skill has a defined responsibility.
- Skills can be tested independently.
- The LangGraph workflow coordinates their execution.
- The commitment layer uses a salted SHA-256 hash. It does not implement a zk-SNARK proof.

## Contributors

- Ritej Ben Issa
- Emna Ghanem
- Aya Ben Ayed
- Amina Ben Amor
