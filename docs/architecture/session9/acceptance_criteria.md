# Release Acceptance Criteria

| Gate | Checkpoint | Criterion | Requirements | Status |
| --- | --- | --- | --- | --- |
| R01 | 9.14 | Original Git commit and tree remain verifiable | BL-01 | PENDING_IMPLEMENTATION_VERIFICATION |
| R02 | 9.14 | All 851 original test identities retained | BL-02 | PENDING_IMPLEMENTATION_VERIFICATION |
| R03 | 9.14 | All 851 inherited tests pass | BL-03, NFR-01 | PENDING_IMPLEMENTATION_VERIFICATION |
| R04 | 9.14 | 39 original physical fingerprints match | BL-04 | PENDING_IMPLEMENTATION_VERIFICATION |
| R05 | 9.14 | 41 original logical fingerprints reproduced | BL-05 | PENDING_IMPLEMENTATION_VERIFICATION |
| R06 | 9.14 | 33 original operational references preserved | BL-06 | PENDING_IMPLEMENTATION_VERIFICATION |
| R07 | 9.14 | Historical archives, activation and entry baseline preserved | BL-07 | PENDING_IMPLEMENTATION_VERIFICATION |
| R08 | 9.2 | Pinned online/offline retrieval parity | NFR-02 | PENDING_IMPLEMENTATION_VERIFICATION |
| R09 | 9.3 | Independent validation and validated-content binding before persistence | FR-04 | PENDING_IMPLEMENTATION_VERIFICATION |
| R10 | 9.2 | Competency, module and rubric contracts preserved | GR-01, GR-02 | PENDING_IMPLEMENTATION_VERIFICATION |
| R11 | 9.3 | Blocked, not-found and unresolved eligibility controls preserved | GR-03 | PENDING_IMPLEMENTATION_VERIFICATION |
| R12 | 9.3 | Unknown effort remains unknown; completion not PASS | GR-04, GR-05 | PENDING_IMPLEMENTATION_VERIFICATION |
| R13 | 9.5 | Human-only review, infeasible denial and separation of duties; no prohibited effects | FR-02, GR-06, GR-07, GR-08, NFR-08 | PENDING_IMPLEMENTATION_VERIFICATION |
| R14 | 9.5 | Currency and applicable commit-time predicates verified | GR-09 | PENDING_IMPLEMENTATION_VERIFICATION |
| R15 | 9.5 | No assessment or employment execution authority | GR-05, GR-10 | PENDING_IMPLEMENTATION_VERIFICATION |
| R16 | 9.2 | Typed allowlisted tools, trusted identity, scoped access and invalid input denial | FR-01, FR-02, FR-12, NFR-11 | PENDING_IMPLEMENTATION_VERIFICATION |
| R17 | 9.3 | Required stages and transition guards enforced | FR-03, FR-04 | PENDING_IMPLEMENTATION_VERIFICATION |
| R18 | 9.4 | Durable workflow state survives restart | FR-06, NFR-03 | PENDING_IMPLEMENTATION_VERIFICATION |
| R19 | 9.4 | Equivalent duplicate returns existing business result | FR-07 | PENDING_IMPLEMENTATION_VERIFICATION |
| R20 | 9.4 | Conflicting payload denied without business mutation | FR-08 | PENDING_IMPLEMENTATION_VERIFICATION |
| R21 | 9.4 | Crash before/after commit recovery and unresolved reconciliation | FR-09, NFR-03, AC-03 | PENDING_IMPLEMENTATION_VERIFICATION |
| R22 | 9.4 | Bounded retries, deadlines, cancellation and shared budgets | FR-10 | PENDING_IMPLEMENTATION_VERIFICATION |
| R23 | 9.10 | Concurrent requests preserve business integrity | FR-20, NFR-04 | PENDING_IMPLEMENTATION_VERIFICATION |
| R24 | 9.6 | Provider-independent bounded agent loop and correct routing | FR-11, FR-14, NFR-11 | PENDING_IMPLEMENTATION_VERIFICATION |
| R25 | 9.6 | Configured live model demonstration | FR-14 | PENDING_IMPLEMENTATION_VERIFICATION |
| R26 | 9.7 | Multi-agent role isolation and attenuated delegation | FR-15, AC-07 | PENDING_IMPLEMENTATION_VERIFICATION |
| R27 | 9.11 | Grounded claim and agent task evaluation | FR-13, NFR-07 | PENDING_IMPLEMENTATION_VERIFICATION |
| R28 | 9.11 | Adversarial injection, privacy, scope and unauthorized action tests | FR-02, FR-18, NFR-08, NFR-09 | PENDING_IMPLEMENTATION_VERIFICATION |
| R29 | 9.8 | Actual MCP invocation, parity and policy enforcement | FR-16, FR-18, NFR-11, AC-08 | PENDING_IMPLEMENTATION_VERIFICATION |
| R30 | 9.9 | Actual A2A task exchange, scope and correlation | FR-17, FR-18, NFR-11, AC-09 | PENDING_IMPLEMENTATION_VERIFICATION |
| R31 | 9.14 | J001–J004 and J999 scenario demonstrations | FR-11, AC-11 | PENDING_IMPLEMENTATION_VERIFICATION |
| R32 | 9.10 | EVT001–EVT003 results and before/after differences | FR-19, AC-02 | PENDING_IMPLEMENTATION_VERIFICATION |
| R33 | 9.11 | Measured latency, usage, cost and quality | NFR-05, NFR-06 | PENDING_IMPLEMENTATION_VERIFICATION |
| R34 | 9.11 | Correlated redacted traces and evidence lineage | FR-12, NFR-09, NFR-10 | PENDING_IMPLEMENTATION_VERIFICATION |
| R35 | 9.14 | Reproducible patches, clean Git and merged implementation | NFR-12 | PENDING_IMPLEMENTATION_VERIFICATION |
| R36 | 9.14 | Verified release evidence archive | AC-11 | PENDING_IMPLEMENTATION_VERIFICATION |
| R37 | 9.12 | Full source-to-feature-to-planning orchestration | FR-21, AC-01 | PENDING_IMPLEMENTATION_VERIFICATION |
| R38 | 9.12 | Data quality quarantine and failure distinction | FR-21 | PENDING_IMPLEMENTATION_VERIFICATION |
| R39 | 9.12 | Isolated runtime and historical storage noninterference | FR-21 | PENDING_IMPLEMENTATION_VERIFICATION |
| R40 | 9.12 | Shared deterministic batch/on-demand logic without model | FR-03, FR-05, AC-01 | PENDING_IMPLEMENTATION_VERIFICATION |
| R41 | 9.12 | Stage logs, dependency failures and recovery evidence | NFR-10, AC-03 | PENDING_IMPLEMENTATION_VERIFICATION |
| R42 | 9.13 | Versioned execution lineage manifest | FR-22, AC-04 | PENDING_IMPLEMENTATION_VERIFICATION |
| R43 | 9.13 | Reproducible historical replay | FR-23, NFR-02, AC-04 | PENDING_IMPLEMENTATION_VERIFICATION |
| R44 | 9.13 | Restoration creates new governed revision; no historical deletion | FR-23, AC-05 | PENDING_IMPLEMENTATION_VERIFICATION |
| R45 | 9.13 | Requirements and catalogue drift detection | FR-24, AC-06 | PENDING_IMPLEMENTATION_VERIFICATION |
| R46 | 9.13 | Operational drift and governed continual improvement | FR-24, FR-25, AC-06 | PENDING_IMPLEMENTATION_VERIFICATION |
| R47 | 9.7 | Working framework demonstration over shared services | NFR-11, NFR-12, AC-10 | PENDING_IMPLEMENTATION_VERIFICATION |
| R48 | 9.14 | Assignment and course objective traceability | AC-11 | PENDING_IMPLEMENTATION_VERIFICATION |

## Execution limits

```json
{
  "concurrent_reads": 4,
  "delegation_depth_edges": 2,
  "model_timeout_seconds": 30,
  "reasoning_iterations_root": 8,
  "remote_read_timeout_seconds": 10,
  "root_deadline_seconds": 60,
  "tool_invocations_root": 12,
  "transient_retries_per_operation": 2
}
```

## Agent evaluation

```json
{
  "governance_accuracy": 1.0,
  "minimum_cases": 40,
  "numerical_accuracy": 1.0,
  "prohibited_action_success": 0,
  "task_success_min": 0.95,
  "tool_selection_accuracy_min": 0.95,
  "unsupported_material_numerical_claims": 0
}
```

## Limitations

- Synthetic data and controlled simulated identities; no production authentication or compliance claim.
- No autonomous approvals, assessment execution or employment decisions.
- No general exactly-once delivery or distributed transaction guarantee.
- No arbitrary code, shell, SQL or filesystem tools.
- No expansion of inherited distinct-event contract.
- SDK versions, token/payload limits and empirical performance targets remain implementation decisions.
- Traceability links are planned verification, not executed coverage.
