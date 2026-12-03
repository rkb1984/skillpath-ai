# Baseline planning features — checkpoint 6.5

Contract 1.0.0 consumes the verified 6.4 journey preview and its release lineage.
Run `python -m src.features.planning_cli --release-id "$STORAGE_RELEASE_ID"`.
The adapter reads availability, learning_modules, module_skills,
module_prerequisites and active_module_rubrics in read-only DuckDB, reusing
selected rubric versions. No event_backlog query or mutation is performed.
The release's validated catalog is trusted as the point-in-time catalog;
module mappings and edges have no independent effective-date history.

## Calendar contract

Grain: journey × employee × week × release decision context. The planning
window is [max(journey start, cutoff local date), target date), exclusive of
the target date, consistent with the baseline 12/12/6 week journeys. The
source calendar defines inclusive seven-day buckets. Only records available
by the cutoff contribute. Overlapping or duplicate visible buckets fail.
Full buckets supply weekly and cumulative hours; partial buckets are reported
separately without prorating because no daily allocation exists. Missing
calendar days and partial weeks make deadline_capacity_hours null, not zero.
Full_bucket_capacity_hours is a subtotal, not an imputation. An expired or
same-day window has zero remaining hours. Calendar completeness does not
establish that hours have not already been consumed during the cutoff day;
this prototype works at day/week grain. Employee capacities are not pooled or
reserved; concurrent journeys for an employee would require shared resource
allocation in the scheduler. Enterprise visible hours include blocked and
post-deadline weeks; they are not all allocatable to current eligible plans.

## Catalog DAG contract

Grain: active module × module version × release decision context. Direct
prerequisites are edges from a module to its prerequisites. The transitive
closure is the deduplicated ancestor set. Depth is the maximum edge count to a
root (root = 0). Prerequisite hours sum each ancestor once; closure hours add
the module itself. Critical-path hours are the largest duration sum along a
root-to-module chain, not elapsed calendar time. Topological order sorts by
depth and ID. Unknown endpoints, duplicate edges, cycles, inactive prerequisites,
invalid duration, missing mappings or selected rubrics fail closed. No employee
completion or proficiency-based prerequisite waiver is assumed.

## Action and reference workload features

Only DEVELOP and ASSESS actions from 6.4 are included; target features are
retained unchanged. Candidate IDs are active modules mapped to the skill with
expected exit level >= resolved target, not proof of suitability. For each
DEVELOP action, choose the smallest full closure hours, tie-breaking by module
ID. Union the selected closures within the journey and count each module once.
This deterministic catalog-only reference scenario is not a recommended plan,
minimum possible plan, or guaranteed attainable competency. No prerequisite
waiver or completed-module credit is applied. ASSESS actions do not select
training; assessment duration is unknown and excluded. A module may occur in
another skill's prerequisite closure even if that skill requires assessment.
Uncovered development skills or incomplete calendars make slack and utilization
unknown. Slack = deadline capacity minus reference hours; utilization = reference
hours / capacity (null if zero). Aggregate fit is not schedule feasibility.
Known weighted shortfall per planning week = shortfall × 7 / planning days;
null for unknown shortfall or no remaining days. This is deadline pressure,
not competency or employee ranking. Capacity and shift do not alter target or
evidence features. No future disruption event payload enters this baseline.
High-load windows from subsequently arriving events belong to the versioned
replanning flow, not the cutoff baseline. No independent workload feed exists.

Baseline: 312 visible enterprise hours, 96/72/36 eligible deadline hours, 25
active modules and 16 edges, 14 actions (11 DEVELOP, 3 ASSESS). Reference hours
24/20/46 and slack 72/52/-10. PoC M017 closure 46 hours, depth 4, critical path
24 hours. The PoC shortage is conditional on the full-closure scenario only.
Human review, independent approval timestamps, complete historical replay,
production RBAC and physical storage integrity limitations persist. No learning
plan, assessment decision, promotion recommendation or schedule is published.
