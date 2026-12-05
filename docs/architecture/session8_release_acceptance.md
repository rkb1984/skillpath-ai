# SkillPath AI - Session 8 Release Acceptance

## 1. Purpose

Session 8 establishes a deterministic learning-plan engine
over the governed data and feature foundation developed
in Sessions 1-7.

The engine provides personalized recommendations, assessment
specifications, finite-capacity learning schedules,
event-driven remaining-work replanning, independent
validation, governed persistence and operational projections.

It is the deterministic service foundation for the
future agentic orchestration layer.

## 2. Accepted implementation baseline

Commit:

4f553aac98e4f8096bff3a04ece61338cd4b6862

Regression baseline: 851 tests.

Session 7 baseline: 304 tests.
Session 8 additional tests: 547.

Checkpoint 8.7 additional tests: 323.

## 3. Architectural flow

    Governed authoritative feature release
                     |
            Planning input adapter
                     |
         Competency recommendation engine
                     |
         Evaluation specification engine
                     |
          Finite-capacity scheduler
                     |
         Baseline independent validation
                     |
          Operational event validation
                     |
          Employee capacity overlay
                     |
           Learning work reconciliation
                     |
          Remaining-work replanner
                     |
          Independent replan validator
                     |
              TimelineDiff
                     |
          Transactional plan repository
                     |
          Explicit human review
                     |
          Operational read projections
                     |
          Future agentic orchestration

This architecture separates deterministic business
calculations from probabilistic language-model behavior.

## 4. Core architectural invariants

- Authoritative feature releases are immutable.
- Accepted competency decisions are preserved during
  operational schedule recalculation.
- Selected learning modules and approved rubrics remain
  unchanged during operational replanning.
- Unknown assessment effort remains unknown.
- Learning completion and assessment PASS are distinct.
- Protected work is explicitly evidenced and preserved.
- New allocations respect eligible finite capacity.
- Prerequisite-related constraints are independently checked.
- Operational changes require validated event contracts.
- Duplicate event requests are idempotent.
- Prior approvals survive until replacement approval.
- Infeasible plans cannot receive approval.
- Historical revision content remains immutable.
- Approval is distinct from operational currency.
- Planning does not authorize actual assessment execution.

## 5. Mathematical contracts

Baseline learning conservation:

    D = A + U

D: Required learning effort.
A: Allocated learning effort.
U: Unallocated learning effort.

Operational learning conservation:

    D = C + P + X + U

C: Evidenced completed learning.
P: Protected outstanding allocation.
X: Newly allocated flexible learning.

Weekly flexible capacity:

    F = max(0, K - P)

K: Revised eligible weekly capacity.

Protected overload:

    V = max(0, P - K)

These contracts use integer-minute arithmetic.

The scheduler is a deterministic greedy heuristic.
Global optimization is not certified.

## 6. Business acceptance scenarios

| Journey | Expected and verified outcome |
|---|---|
| J001 | Approved replacement aligned with EVT001 |
| J002 | Rejected replacement; previous approval retained but outdated |
| J003 | Infeasible operational candidate pending review |
| J004 | BLOCKED; no operational allocation |
| J999 | NOT_FOUND; no operational allocation |

## 7. Verified learning allocation

| Metric | J001 | J002 | J003 |
|---|---:|---:|---:|
| Required hours | 24 | 20 | 46 |
| Baseline allocated hours | 24 | 20 | 36 |
| Revised allocated hours | 24 | 20 | 21 |
| Revised shortage hours | 0 | 0 | 25 |
| Completion anchor delay days | 21 | 28 | Undetermined |
| Full feasibility | UNKNOWN | UNKNOWN | INFEASIBLE |
| Latest revision | 4 | 2 | 2 |
| Effective approved revision | 4 | 1 | None |

Aggregate required learning: 90 hours.
Baseline allocation: 80 hours.
Revised allocation: 65 hours.
Revised shortage: 25 hours.
Additional shortage: 15 hours.

These are learning-only planning quantities, not actual
employee learning completion.

Twenty-two assessment activities retain unknown effort.

## 8. Requirements traceability

The following is an engineering traceability mapping
for the Session 8 learning-plan and schedule-engine scope.

It is not an official reproduction of the assignment
rubric or an externally awarded academic grade.

| Requirement area | Implementation | Verification evidence |
|---|---|---|
| Governed planning inputs | inputs.py | F01, N03 |
| Personalized competency decisions | recommender.py | F02 |
| Governed evaluation specifications | evaluation.py | F03 |
| Capacity-constrained baseline schedules | scheduler.py | F04 |
| Disruption-driven recalculation | events.py, capacity_overlay.py, replanner.py | F05 |
| Completed and protected work | work_evidence.py | F06 |
| Independent constraint verification | replan_validation.py | F07 |
| Explainable schedule differences | timeline_diff.py | F08 |
| Ineligible journey handling | Planning input and downstream contracts | F09 |
| Atomic event persistence | event_repository.py, repository.py | G01 |
| Idempotency and conflicts | Immutable request ledger | G02 |
| Unresolved draft governance | Explicit lifecycle transitions | G03 |
| Replacement approval | repository.py | G04 |
| Infeasible approval prevention | repository.py | G05 |
| Effective approval selection | journey_projection.py | G06 |
| Regression preservation | Exact pytest node inventory | N01 |
| Physical integrity | Authoritative release audit | N02 |
| Logical reproducibility | verify_replanning_baseline.py | N03 |
| Operational evidence preservation | SHA-256 evidence manifests | N04 |
| Integrated reproducibility | demo_replanning_e2e.py | N05 |
| Measured operation latency | benchmark_learning_engine.py | N06 |
| Historical noninterference | SQLite integrity and fingerprints | N07 |
| Architecture and runbook | Session 8 release documents | N08 |
| Release integration | Pull request and post-merge audit | N09 |
| Academic evidence archive | Persistent report and ZIP manifest | N10 |

## 9. Integration verification

Checkpoint 8.8.2 reconstructed and verified:

- 39 original physical fingerprint references.
- 41 original logical fingerprint references.
- 20 original canonical planning artifacts.
- Online/offline planning input parity.
- Five planning journeys.
- Three validated source events.
- Three employee capacity overlays.
- Four work reconciliations, including synthetic evidence.
- Nineteen deterministic operational artifacts.
- Eight matching revision contents and lifecycle states.
- Three consumed event ledger records.
- 323 operational acceptance tests.
- Ten ineligible-journey tests.

The original operational database and previously accepted
evidence remain unchanged.

## 10. Operational governance

J001 replacement V4 is approved and event-aligned.

J002 replacement V2 is rejected. Original approved V1
remains governed but does not incorporate EVT002.

J003 original draft was explicitly submitted and rejected.
The replacement was created through a separate transaction.
Its 25-hour learning shortage prevents approval.

Human decisions are simulated declarations for academic
demonstration, not authenticated real-world approvals.

## 11. Measured performance

Checkpoint 8.8.3 collected 1,520 observations across
52 benchmark workloads.

See learning_engine_performance.md for the measured results,
experimental methodology and interpretation limitations.

Performance evidence was independently recalculated
from the raw uploaded measurements.

## 12. Architectural decisions

ADR-S8-01: Deterministic calculations remain outside
the language-model layer.

ADR-S8-02: Operational changes are immutable overlays
and governed revisions rather than upstream mutations.

ADR-S8-03: Independent verification is mandatory before
supported operational persistence.

ADR-S8-04: Approval state and business feasibility are
distinct from computational validity.

ADR-S8-05: Performance is measured rather than inferred.

ADR-S8-06: Release acceptance requires evidence-linked
verification, not merely successful demonstration output.

## 13. Release acceptance tracking

The release matrix contains 25 mandatory requirements.

As of accepted Checkpoint 8.8.3:

- 20 requirements passed.
- Five requirements remained pending.
- Overall release acceptance remained false.

Checkpoint 8.8.4 addresses architecture documentation.
Checkpoint 8.8.5 addresses regression preservation,
operational evidence preservation and release integration.
Checkpoint 8.8.6 addresses final academic evidence.

The external versioned acceptance matrices are the
authoritative records of final acceptance progress.

## 14. Operational limitations

- Synthetic academic workload.
- Single distinct persisted event per journey.
- Caller-attested learning evidence.
- Simulated human-review declarations.
- No signed prerequisite-PASS evidence integration.
- No actual learning or assessment execution authorization.
- No actual capacity reservation.
- No global optimization guarantee.
- No distributed message delivery guarantee.
- Quiescent operational read snapshots.
- No production concurrent throughput certification.
- No production latency SLA.
- No production authentication or authorization certification.

These limitations must remain visible in future
agentic demonstrations.

## 15. Next architectural milestone

Session 9 will introduce orchestration and agentic
capabilities that consume the deterministic planning,
validation and governance contracts.

Agents must not directly invent business quantities
or bypass repository lifecycle rules.

## 16. Related documents

- learning_plan_engine.md
- learning_scheduler.md
- plan_repository.md
- event_driven_replanning.md
- learning_engine_performance.md
- learning_engine_runbook.md
