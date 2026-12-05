# Session 8.1 — Learning plan and schedule engine

Status: 8.1 locally accepted at `4275845fdc9168890d84328d3e49aa40593044a1`
(304 tests, 34 fingerprints unchanged). This design checkpoint changed
documentation only. Assignment Task 5 (20%) and partial Task 6. See
[Session 7 baseline](session7_baseline.json), [8.2 adapter](planning_inputs.md)
[8.3 recommendation policy](learning_recommender.md) and [8.4 evaluation policy](evaluation.md) and [8.5 scheduler](learning_scheduler.md).

## CONOPS and boundaries

Employees receive development recommendations; L&D and managers review plans;
SMEs assess practical work and sign off. Support onboarding J001, promotion
journey J002 and temporary PoC J003. J004 is blocked; REQ001/REQ002 are review
only. Batch and on-demand use the same pure planning functions; event-driven
execution changes operational schedules, not competency or approved targets.
No employment decision, promotion/probation approval, automatic assessment
pass, inferred completed work or automatic plan approval. Purpose checks are
not identity-based RBAC. Trusted synthetic local prototype only.

```mermaid
flowchart TD
  F[Session 7 verified pinned feature session] --> I[8.2 input adapter]
  C[Session 5 pinned selected rubric catalog] --> I
  I --> R[8.3 development recommendation]
  R --> E[8.4 evaluation mapping]
  E --> S[8.5 finite capacity scheduler]
  I --> S
  S --> V[Independent schedule validator]
  V --> P[8.6 operational revision repository]
  P --> H[Human review]
  X[8.7 validated schedule event] --> O[Capacity overlay and progress snapshot]
  O --> S
  P --> O
```

## ADRs (proposed contracts, not implemented APIs)

| ID | Decision and rationale | Alternative / trade-off |
|---|---|---|
| 8-01 | Use existing FeatureStore.open and Session.journey; pin release, preserve lineage | Direct raw/SQL feature reads would bypass policy and duplicate logic |
| 8-02 | Deterministic rule-based recommendation with versioned policy | No labeled outcome dataset for predictive ML; no LLM authority |
| 8-03 | Reuse published DAG metadata; independently validate closure and ordering | No prerequisite waiver without approved completion evidence |
| 8-04 | Separate recommendation from schedule and event overlay | Deadline pressure must not redefine competency or required skills |
| 8-05 | Resolve exact approved rubric ID/version from pinned validated catalog | Do not invent rubric criteria, duration or reviewer identity |
| 8-06 | Weekly serial finite-capacity heuristic, splittable learning work | No daily precision, global optimality or pooled resource claim |
| 8-07 | Separate writable operational SQLite DB, transactional revisions | Never migrate authoritative release DB in place |
| 8-08 | Event overlay scoped to employee and effective weeks | No feature rebuild or activation; ambiguous overlaps fail closed initially |
| 8-09 | Independent validator before persisting any revision | Generator success alone is insufficient |
| 8-10 | Human-reviewed immutable draft content; explicit state transitions | No silent overwrite or automated employment decision |

## Input adapter contract (8.2)

Existing interface: `FeatureStore().open(release_id=rid, backend='online')`
then `session.journey(journey_id, 'development planning only')`. Offline is
an alternate backend, not a different decision algorithm. `rows` is a mapping
of ten families (competency, journey_contexts, journey_features, targets,
target_summaries, capacity, weekly_capacity, actions, workloads, modules).
Envelope includes feature_release_id, decision_cutoff, activated_at,
selection_mode, as_of, lineage, versions, family, status. Validate all identity
and cross-family constraints, keys, supported versions and required fields.
BLOCKED and NOT_FOUND return empty mappings; no actionable inputs. StoreError
codes propagate as technical or policy failures; no silent fallback.
Pending/blocked control rows are not recommender inputs. No latest default.
Explicit ID uses SNAPSHOT_REPLAY; synthetic decision and event clocks must be
labeled separately from actual execution/activation. Preserve the eight lineage
fields and feature versions exactly. Unknown proficiency is null, not zero.

Catalog adapter: `src.storage.cli.get_release(storage_release_id)` provides
path and manifest; compare all feature lineage fields to manifest. It checks
identity and SUCCESS, not physical byte integrity. In 8.2 define read-only
catalog reconciliation against retained Silver fingerprints/selected versions
and fingerprint exact rubric content consumed; reject mismatches. Do not imply
Session 7's 34 hashes cover this separate storage catalog. Use `analytics.duckdb`
read-only, `active_module_rubrics` for selected references and `rubrics` joined
by module_id, rubric_id, rubric_version for complete criteria and signoff.
The view alone does not contain all rubric fields. No raw input or unpinned
catalog fallback. Recheck the feature session before finalizing input context.

## Decision outputs and constraints (8.3–8.5)

Proposed logical records (names illustrative): PlanningInput, Recommendation,
EvaluationSpec, ScheduleDraft, PlanRevision, TimelineDiff. All versioned;
canonical deterministic content separated from operational creation metadata.
Recommendation contains journey/employee IDs, skill/action/evidence references,
selected modules and reasons, prerequisite closure, uncovered requirements,
assessment requests and policy version. No capacity fields used by recommendation.
DEVELOP uses existing catalog_candidate_ids; ASSESS creates assessment request,
not automatic training; NO_GAP/NOT_REQUIRED do not generate development demand.
Prerequisites may incidentally cover an ASSESS skill without proving competency.
Deduplicate shared ancestors, choose deterministic incremental closure coverage
and cost with stable ID ties; expose uncovered requirements. Reference workload
is a comparison baseline only; no claim of optimality or guaranteed skill lift.

EvaluationSpec pins module/rubric IDs and versions, practical task, criteria,
threshold, reviewer role and human signoff. Role is not a named reviewer or
proof of authorization; reviewer assignment requires trusted human input.
No automatic pass. 8.4 policy UNKNOWN_UNTIL_APPROVED preserves null effort,
provisional evaluation timing and unknown full feasibility unless known shortage
proves infeasibility. Independent ASSESS requests require approved design.

ScheduleDraft contains ordered weekly allocations, within-week sequence,
required/scheduled/unallocated hours per activity, evaluation checkpoints,
capacity usage, exceptions, feasibility and policy version. Full-week buckets
only, window [max(journey start, cutoff local date), target date), no prorating
partial weeks. Missing capacity is unknown, observed zero is zero. Use integer
minutes only if all input hours convert exactly; otherwise reject or adopt an
explicit tested precision policy before allocation. No silent rounding.
Learning work may span weeks; conditional planned learning precedence requires
prerequisite learning completion first, with same-week order explicit. 8.4
requires actual human-signed prerequisite PASS before dependent learning starts.
No assumed pass or exact signoff date. Known capacity is not a reservation;
reject overlapping active employee journeys unless shared capacity is enforced.

For every activity: required = scheduled + unallocated; per employee/week,
allocated <= known available capacity; every dependent follows its ancestors.
Never allocate unknown buckets or beyond exclusive deadline. Unallocated work
is explicit. Valid partial plan differs from invalid technical output. A known
positive shortage is infeasible even if other effort remains unknown; otherwise
unknown inputs prevent a fully feasible claim. No assertion that reference
hours 24/20/46 or baseline capacities 96/72/36 are final recommended schedules.

## Operational persistence and event contracts (8.6–8.7)

Reuse Session 5 schema concepts `learning_plans`, `plan_modules`,
`approval_requests`, `event_inbox`, `journey_state`; initialize a separate
operational DB from verified references. Add versioned migrations only there.
Persist full input lineage, rubric content fingerprint, policy versions,
allocations, assessments, progress references, events and parent revision.
Unique journey/version, deterministic content hash and request idempotency key
with payload binding; stale expected-parent revision fails. Atomic plan and
related rows; event outcome and revision in one transaction. No production
exactly-once delivery claim; local idempotent effect only.

DRAFT -> PENDING_REVIEW -> APPROVED or REJECTED. APPROVED -> SUPERSEDED only
when replacement approved atomically. Replan creates new draft; do not erase
old approval or mutate content. If old plan no longer feasible, flag operational
exception for human attention; approval does not guarantee current feasibility.
Actor and reason required in prototype audit; no real authentication claim.

Events are employee-scoped, not journey-scoped in source. Route only to eligible
journeys; reject ambiguous overlapping active allocations. Validate event_id,
employee_id, event_type, record_version, original/new hours, inclusive date
range and timezone-aware event_timestamp. Treat event_timestamp as source event
time, record actual receipt separately; simulation must explicitly supply
visibility/receipt time (do not infer historical delivery). Admit only events
visible by evaluation clock; reject future/inconsistent times. For initial
prototype require whole weekly buckets, original capacity matches current
applicable overlay, and reject ambiguous overlaps or out-of-order conflicts.
Same event ID plus same canonical payload: no extra effect; same ID with changed
payload: conflict. Preserve evidenced completed work and explicitly protected
commitments; do not infer completion from elapsed weeks. If a protected
commitment exceeds revised capacity report conflict, do not hide overload.
Reschedule only remaining work, keep skill decisions and rubric content fixed.
Persist valid infeasibility as draft; technical failure rolls back. Diff includes
parent/new revision, event IDs, changed capacity and allocations, evaluation
checkpoints, unscheduled hours and unchanged recommendation fingerprint.

```mermaid
sequenceDiagram
  participant U as Caller
  participant F as Pinned feature session
  participant P as Planning service
  participant D as Operational DB
  U->>P: Generate draft with explicit release
  P->>F: Journey and verified context
  F-->>P: Governed rows and lineage
  P->>P: Recommend, map rubrics, schedule, validate
  P->>D: Atomic draft revision
  U->>P: Submit visible schedule event
  P->>D: Read parent and event history
  P->>P: Validate, overlay, replan remaining, diff
  P->>D: Atomic event outcome and new draft
  Note over D: Existing approval unchanged until human review
```

## Verification matrix (future executable gates)

| Gate | Positive | Negative / adversarial | Assignment |
|---|---|---|---|
| 8.1 | docs-only patch, compile, prior regression | reject changed source or baseline metadata | CONOPS / Task 5 design |
| 8.2 | J001–003, both backends | J004, missing, mixed lineage, tampered catalog, future evidence | Task 4/5 |
| 8.3 | stable module coverage and DAG | cycles, duplicate ancestors, pending injection, uncovered skill, capacity perturbation | Task 5 |
| 8.4 | exact approved rubrics, assessment requests | missing/wrong version, invalid criteria, false pass, unknown duration | Task 5 |
| 8.5 | valid allocation and explicit shortage | zero/missing capacity, partial weeks, deadline, precedence, double booking | Task 5 |
| 8.6 | deterministic revision, review state | stale parent, duplicate/conflicting request, rollback, forbidden approval | Task 5/6 |
| 8.7 | EVT001–003 and reproducible diffs | duplicate/conflict, future/late/overlap, frozen work, rollback, noninterference | Task 5/6 |
| 8.8 | three before/after cases, fourth blocked | all old/new regressions, unchanged 34 hashes, no pending activation | Task 5/6 |

Metrics: skill requirement coverage (count covered / DEVELOP count, report
uncovered IDs, undefined if none); rubric mapping completeness (mapped selected
modules / selected modules); prerequisite/capacity violations (zero for valid
allocations); unallocated effort and unknown assessment effort reported;
noninterference via matched counterfactuals; update latency measured with sample
count/environment; lineage and timeline diff completeness. These are prototype
verification metrics, not measured learning lift, production SLA or statistical
fairness. Full orchestration/drift, production RBAC and security deferred.

## Academic mapping and local gate

BITS M1 slide 13 trust/guardrails; M2 slide 5 V-model and slide 10 iterative
lifecycle. T1 Avila/Ahmad ch2 pp44–54, ch3 pp58–66, ch4 pp77–95; R1 Huyen ch2
pp25–46 and ch6 pp178–188. Supply chain analogy: governed snapshot -> net
requirements -> BOM closure -> finite-capacity MPS -> quality inspection ->
S&OE revision. Employees are not interchangeable resources; capacity is not
competency. No new runtime code or dependency introduced in 8.1.

Local acceptance: confirm clean synchronized main at reported merge
`eb94331df75b53d6f44f6dd3ee95c0687c6be8f8`; audit against committed baseline
before any tests, apply docs-only patch on feature/learning-plan-engine,
compile and run all 304 existing tests with zero skips, compare audit exactly
again including activation and 34 fingerprints. Stop on discrepancy; never
rebuild or reactivate the retained release. Commit/push only after acceptance;
submit persistent evidence before 8.2. See Session 7 runbook for environment.

Checkpoint 8.6 implementation: [operational plan repository](plan_repository.md). The original ADRs remain design history; the detailed repository contract governs the implemented persistence and review policies.

## Event-driven operational extension

Checkpoint 8.7 extends the immutable learning-plan
contracts with operational capacity overlays and
remaining-work replanning.

See [Event-driven replanning](event_driven_replanning.md)
for the complete design.
