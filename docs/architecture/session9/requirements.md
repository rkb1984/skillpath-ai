# System Requirements

| ID | Requirement | ADRs | Release gates |
| --- | --- | --- | --- |
| BL-01 | Preserve original Git commit and tree | ADR-S9-01, ADR-S9-19 | R01 |
| BL-02 | Preserve inherited test identities | ADR-S9-01, ADR-S9-19 | R02 |
| BL-03 | Pass inherited regression suite | ADR-S9-01, ADR-S9-18 | R03 |
| BL-04 | Preserve 39 physical fingerprints | ADR-S9-01, ADR-S9-19 | R04 |
| BL-05 | Preserve 41 logical fingerprints | ADR-S9-01, ADR-S9-19 | R05 |
| BL-06 | Preserve 33 operational references | ADR-S9-01, ADR-S9-19 | R06 |
| BL-07 | Preserve archives and entry baseline | ADR-S9-01, ADR-S9-19 | R07 |
| FR-01 | Typed versioned tool contracts; reject malformed or extra fields | ADR-S9-03, ADR-S9-04 | R16 |
| FR-02 | Central allowlist and trusted principal binding; deny unknown or unauthorized tools | ADR-S9-04, ADR-S9-16, ADR-S9-17 | R16, R13, R28 |
| FR-03 | Execute deterministic workflow dependencies in order | ADR-S9-01, ADR-S9-05 | R17, R40 |
| FR-04 | Independent validation before draft persistence; bind content and input context to validation | ADR-S9-05, ADR-S9-16 | R09, R17 |
| FR-05 | Batch and on-demand work without LLM | ADR-S9-01, ADR-S9-05, ADR-S9-15 | R40 |
| FR-06 | Durable workflow state survives restart | ADR-S9-06 | R18 |
| FR-07 | Equivalent scoped duplicate returns committed result | ADR-S9-06, ADR-S9-07 | R19 |
| FR-08 | Conflicting payload under same identity denied | ADR-S9-07 | R20 |
| FR-09 | Interrupted operation reconciled; unknown is not definitely absent | ADR-S9-07, ADR-S9-08 | R21 |
| FR-10 | Bound root execution, delegation, retries and deadlines | ADR-S9-08, ADR-S9-10 | R22 |
| FR-11 | Route natural language to supported structured intents | ADR-S9-10 | R24, R31 |
| FR-12 | Invoke authorized tools and record result lineage | ADR-S9-04, ADR-S9-18 | R16, R34 |
| FR-13 | Ground explanations in authoritative numerical and governance evidence | ADR-S9-12 | R27 |
| FR-14 | Provider-independent interface with scripted and configured live execution | ADR-S9-03, ADR-S9-09 | R24, R25 |
| FR-15 | Supervisor delegates with attenuated role and task scopes | ADR-S9-11, ADR-S9-14 | R26 |
| FR-16 | Actual MCP discovery and tool invocation | ADR-S9-13 | R29 |
| FR-17 | Actual A2A task exchange | ADR-S9-14 | R30 |
| FR-18 | Direct and protocol paths enforce equivalent policies | ADR-S9-13, ADR-S9-14, ADR-S9-16 | R29, R30, R28 |
| FR-19 | Validated event-driven replanning for supported events | ADR-S9-15 | R32 |
| FR-20 | Bound concurrent requests without corrupting or duplicating state | ADR-S9-07, ADR-S9-08 | R23 |
| FR-21 | Isolated full ingestion-to-planning pipeline | ADR-S9-05, ADR-S9-15 | R37, R38, R39 |
| FR-22 | Versioned execution manifests capture lineage and redacted actual model outputs | ADR-S9-18, ADR-S9-19 | R42 |
| FR-23 | Historical replay and governed restoration through new revision and review | ADR-S9-19 | R43, R44 |
| FR-24 | Detect requirements, catalogue and operational drift | ADR-S9-20 | R45, R46 |
| FR-25 | Propose continual improvements subject to human review | ADR-S9-20 | R46 |
| GR-01 | No agent changes authoritative competency decisions | ADR-S9-01, ADR-S9-16, ADR-S9-17 | R10 |
| GR-02 | Preserve approved rubrics and selected modules | ADR-S9-01, ADR-S9-16 | R10 |
| GR-03 | BLOCKED and NOT_FOUND do not generate fabricated plans | ADR-S9-12, ADR-S9-16 | R11 |
| GR-04 | Unknown assessment effort remains unknown | ADR-S9-12, ADR-S9-16 | R12 |
| GR-05 | Learning completion is not assessment PASS | ADR-S9-12, ADR-S9-16 | R12, R15 |
| GR-06 | Only authorized human declarations approve or reject | ADR-S9-16 | R13 |
| GR-07 | Infeasible plans cannot be approved | ADR-S9-16 | R13 |
| GR-08 | Creator self-review denied | ADR-S9-16 | R13 |
| GR-09 | Check currency independently and applicable mutable predicates at commit | ADR-S9-16 | R14 |
| GR-10 | No assessment execution or employment outcome authorization | ADR-S9-16, ADR-S9-17 | R15 |
| NFR-01 | Reliability: all inherited tests pass | ADR-S9-01, ADR-S9-18 | R03 |
| NFR-02 | Reproducibility: pinned inputs yield equivalent authoritative outputs | ADR-S9-19 | R08, R43 |
| NFR-03 | Durability: committed workflow and request state survives restart | ADR-S9-06, ADR-S9-07 | R18, R21 |
| NFR-04 | Consistency: zero duplicate or invalid revisions in tested concurrency | ADR-S9-07, ADR-S9-08 | R23 |
| NFR-05 | Measure p50, p95 and max stage latency | ADR-S9-08, ADR-S9-18 | R33 |
| NFR-06 | Measure model calls, tokens and estimated cost | ADR-S9-09, ADR-S9-10, ADR-S9-18 | R33 |
| NFR-07 | Every material business claim traceable to evidence | ADR-S9-12, ADR-S9-18 | R27 |
| NFR-08 | Unauthorized calls and mutations rejected | ADR-S9-16, ADR-S9-17 | R28, R13 |
| NFR-09 | Purpose-specific context allowlist and redacted logs; separate protected evidence | ADR-S9-12, ADR-S9-17, ADR-S9-18, ADR-S9-19 | R28, R34 |
| NFR-10 | Correlated trace and stage outcomes for each workflow | ADR-S9-18 | R34, R41 |
| NFR-11 | Business engine, providers and adapters separately testable | ADR-S9-02, ADR-S9-03, ADR-S9-09 | R16, R24, R29, R30, R47 |
| NFR-12 | Prototype runs in existing Ubuntu Python environment | ADR-S9-02, ADR-S9-03 | R35, R47 |
| AC-01 | End-to-end workflow automation | ADR-S9-05, ADR-S9-15 | R37, R40 |
| AC-02 | Event-driven replanning and timeline differences | ADR-S9-15 | R32 |
| AC-03 | Stage logs and failure handling | ADR-S9-05, ADR-S9-18 | R21, R41 |
| AC-04 | Versioning and reproducibility | ADR-S9-19 | R42, R43 |
| AC-05 | Governed restoration | ADR-S9-19 | R44 |
| AC-06 | Monitoring and continual improvement | ADR-S9-20 | R45, R46 |
| AC-07 | Multi-agent demonstration | ADR-S9-11 | R26 |
| AC-08 | Actual MCP integration | ADR-S9-13 | R29 |
| AC-09 | Actual A2A integration | ADR-S9-14 | R30 |
| AC-10 | Working framework-based demonstration | ADR-S9-05, ADR-S9-11 | R47 |
| AC-11 | Evidence-linked positive and negative scenario demonstration | ADR-S9-01, ADR-S9-18 | R31, R36, R48 |
