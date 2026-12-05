# Session 8.5 — Conditional finite-capacity learning scheduling

Status: locally accepted at `d15edf304cf843de15b92ebe0e1a58000e9afda6` (482 tests). Accepted 8.4 baseline
`7f2578a00ab78799bbc354d9c753f101c4fc8bb8` (417 tests). Task 5 scheduling.
This scheduler performs no operational persistence, capacity reservation, actual review or release mutation; see [8.6 repository](plan_repository.md).

## Interface and trust boundary

`schedule_batch(items)` takes an explicit nonempty batch of triples
(PlanningInput, Recommendation, EvaluationSpec). Returns immutable ScheduleDraft
objects in input order. Canonical bytes include full provenance, a scope digest
of sorted journey/input pairs, schedule policy/version and nested schedule digest.
The scope digest is independent of batch order, but changes with scope membership.
Input must come from the verified upstream adapter; reconstruct recommendation and
evaluation and require exact equality. No authentication of manually constructed
inputs, production RBAC, or physical database access in this pure consumer.
Reject duplicate journey IDs, mixed release/lineage/activation/cutoff/version
contexts and overlapping eligible employee planning windows in the supplied batch.
The caller MUST supply the complete relevant active journey population; a batch
cannot prove the absence of omitted journeys. No reservation or cross-request
concurrency guarantee. Operational repository must enforce overlap on persistence
in 8.6. Do not combine individually generated drafts as a pooled plan.

## ADR-8-06: exact-minute serial allocation

Preserve producer calendar [max(start, local cutoff date), target date). Target
exclusive, full seven-day source buckets only; not daily timestamps. Reconcile
both capacity projections, visible_at (published field `available_at`), unique
week numbers, interval overlap, partial records and missing day count, cumulative
and aggregate capacity, completeness and deadline. No synthetic calendar rows
or daily prorating. Full known zero buckets remain OBSERVED_ZERO; missing days
explicitly counted and unavailable for allocation; partial buckets reported
separately with source capacity and overlap days. Convert decimal source effort
to integer minutes using Fraction(str(value))*60, reject nonfinite/negative,
boolean and nonrepresentable effort. Published aggregate floats checked with
small numeric tolerance; actual allocations and conservation exact integers.

Serial order is the existing prerequisite-valid module sequence, not the greedy
root selection order. Traverse eligible buckets chronologically with a single
cursor, consuming min(module remainder, week remainder); split across weeks.
Within-week sequence resets to 1 per bucket. No arbitrary daily/hour timestamp.
Do not schedule any later module until earlier module effort is fully allocated.
This is stronger than direct precedence; no alternative sequencing optimization.
Each module has required/allocated/unallocated minutes and first/completion week
(null for never started or incomplete as applicable). Capacity summaries expose
used/unused known minutes. No work disappears: required = allocated + unallocated.

All allocations conditional, not execution permission. Milestones retain rubric
digest and direct prerequisite PASS IDs, require human-signed PASS for progression;
review status remains NOT_STARTED, eligibility false. The learning completion
week is a lower-bound anchor, not a scheduled evaluation week or actual completion.
Every actual evaluation week remains null, effort null; no zero-hour allocation,
review date or invented success. Independent assessment design requests copied
verbatim and remain unscheduled. No actual execution state machine.

## Feasibility and exceptions

Learning status ALLOCATED, SHORTAGE, UNKNOWN_CAPACITY, NOT_APPLICABLE. Positive
unallocated work with no missing days is SHORTAGE under the full-week policy
(including deliberate exclusion of partial weeks); with missing days it is
UNKNOWN_CAPACITY, not a proven absolute shortage. Known capacity is never imputed.
Full feasibility INFEASIBLE if a known policy shortage or uncovered development
requirement; otherwise UNKNOWN if unallocated work or unknown evaluation effort;
FEASIBLE only for eligible no-work/no-assessment case under current policy.
Ineligible journeys have null totals, empty activities, NOT_APPLICABLE. Exceptions
explicitly identify missing days, partial exclusions, remaining work, unknown
assessment effort, diagnostic design and uncovered requirements. This is a
conditional learning-only draft; no guarantee of actual review timing.

## ADR-8-09: independent schedule validator

`validate_batch(items, drafts)` independently checks actual allocation records;
never calls the allocator. Shares input normalization and provenance functions
with generator, but independently accumulates capacity and module effort, checks
chronological/within-week ordering, full earlier work, direct predecessors,
no duplicate module/week entries, no over-allocation, no idle earlier capacity
and no unallocated work with available capacity. Reconstruct module, week and
milestone summaries, statuses and exceptions from actual allocations and inputs;
check canonical equality and provenance. A coherent rehashed forged output is
rejected. Generator calls validator before returning; validator independently
callable before persistence. A valid shortage is not a technical exception.
No claim of independently duplicated upstream adapter or optimization solver.

## Verification and acceptance

64 sandbox fixture tests + 1 physical integration test; local target 65 new and
482 total, zero skips. Actual canonical 8.4 replay yields J001 24/24/0h,
J002 20/20/0h, J003 46/36/10h required/allocated/unallocated, full feasibility
UNKNOWN/UNKNOWN/INFEASIBLE. 19 module milestones, three independent assessments,
22 unknown effort activities, 12 signoff references. J004 BLOCKED and J999
NOT_FOUND. Baseline 39 physical and 26 logical values preserved; copy accepted
8.4 evaluation-summary.json verbatim as session8_evaluation_baseline.json.
Local script checks all prior values before/after, physical backend parity,
complete regression and actual schedules. Export canonical synthetic payloads
only. No release rebuild, activation, package installation or storage migration.

Academic mapping: M2 slide 5 V-model; R2 section 6.2 pp117–125 shared cluster
scheduling; T1 chapter 5 pp99–112 pipeline requirements and verification; R1
chapter 2 pp25–46 design objectives/requirements. Serial integer-minute allocation
and human gate semantics are project-specific OR/engineering adaptations.
Supply chain analogy: finite-capacity MPS with quality release constraints.

## Remaining-work replanning

The original finite-capacity scheduling contract remains
unchanged. Operational replanning uses explicit work
evidence, capacity overlays and a conservative weekly
time fence.

See [Event-driven replanning](event_driven_replanning.md).
