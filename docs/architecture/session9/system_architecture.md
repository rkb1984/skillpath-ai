# System Architecture

Deterministic-first modular Python application with ports, adapters and governed capabilities.

```mermaid
flowchart TD
    U[Application user] --> A[Agent coordinator]
    A --> S[Specialist agents]
    A --> G[Governed gateway]
    S --> G
    B[Batch and structured requests] --> G
    E[Operational events] --> G
    G --> W[Deterministic workflow]
    W --> L[Durable workflow ledger]
    W --> P[Accepted business engine]
    P --> V[Independent validation]
    V --> R[Governed draft persistence]
    H[Authorized human reviewer] --> G
    W --> R
    P --> F[Governed feature store]
```

MCP and A2A adapters enforce the same policies. All mutations require applicable authorization and business-state checks. The diagram is logical, not a deployment or import graph.

Proposed packages: `src/tools`, `src/orchestration`, `src/agents`, `src/protocols`, `src/governance`, `src/observability`.

Existing business modules remain independently executable without agent dependencies. The workflow ledger and business repository have separate transactional boundaries; uncertain effects require durable request reconciliation. No unrestricted shell, SQL, filesystem or arbitrary-code capabilities.
