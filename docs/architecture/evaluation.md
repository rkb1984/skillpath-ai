# Session 8.4 — Governed evaluation and assessment specification

Status: locally accepted at `7f2578a00ab78799bbc354d9c753f101c4fc8bb8` (417 tests). Accepted base: 8.3 commit
`ec05d1b4233e5a21796d654db602ee088735dfb4` (384 tests). Task 5, evaluation
criteria and schedule prerequisites. No actual scoring, sign-off, approval,
competency update, scheduling, release publication or dependency installation.

## Contract

`build_evaluation(planning_input, recommendation) -> EvaluationSpec` consumes
adapter-issued immutable PlanningInput and Recommendation. Recompute the existing
pure `recommend()` and require exact canonical byte equality: matching a supplied
hash is insufficient. No new recommendation policy, database access or clock.
The adapter remains the trust boundary for physical and temporal integrity;
manual construction of a dataclass or self-consistent hashes does not authenticate
origin. Version 1.0.0 evaluation contract and policy. Outer provenance retains
input, recommendation, decision and catalog digests, release, activation, cutoff,
versions and all eight lineage fields. Nested `evaluation_sha256` hashes the
capacity-independent evaluation content; full fingerprint includes provenance.

For each selected module (including prerequisites), bind the exact composite
(module_id, rubric_id, rubric_version), preserve the full approved rubric and
source lineage plus per-rubric digest. Recheck approved/effective status by local
cutoff date, source snapshot, nonblank practical task and reviewer role, required
human signoff, nonempty uniquely named criteria (casefold/trim), positive integer
scores totaling 100 and integer threshold 1..100. Reject malformed or mixed
recommendations, invalid rubric content and missing references. Duplicate criterion
names are an additional consumer policy. A reviewer role is a designated role,
not a named authenticated reviewer. Assignment remains UNASSIGNED.

IDs MODULE:<module_id> and SKILL:<skill_id> are scoped to the journey and
specification/revision, not globally unique execution identifiers. All module
reviews NOT_STARTED; scores and signoffs null. Actual execution eligibility is
false at specification creation (no completion/review evidence). BLOCKED and
NOT_FOUND emit no activities and null hours. Carry recommendation coverage status;
no interpretation of coverage as a pass.

## ADR-8-05a — Unknown effort, not estimated zero

No approved duration for module practical evaluations or independent diagnostics
exists in the catalog. Adopt policy UNKNOWN_UNTIL_APPROVED v1. Every required
assessment_duration_hours is null; all 22 evaluation activities have unknown
assessment effort. Learning hours remain 24/20/46. Aggregate assessment hours are
null if any activity is required (zero only for an eligible empty activity set,
null for ineligible journeys). Timing PROVISIONAL; no dated milestones yet.
8.5 can allocate known learning hours conditionally, represent assessment
milestones as undated/conditional and report unknown assessment effort separately.
Do not allocate a zero-hour assessment or claim full feasibility. Known learning
shortage => INFEASIBLE; otherwise unknown effort => UNKNOWN full feasibility.
Reviewer availability and review turnaround are also unspecified. A future approved
versioned duration policy must distinguish estimated vs measured employee effort
and reviewer time, and must not mutate the accepted catalog.

## ADR-8-05b — Separate planned precedence from execution release

Policy CONDITIONAL_PLAN_HUMAN_SIGNED_PASS_TO_PROGRESS. Each module evaluation
requires evidence of learning completion; each dependent's actual learning start
requires all direct prerequisite module evaluations to have a recorded human-signed
PASS (score >= exact rubric threshold, valid complete criteria scoring, evidence,
authorized reviewer, and exact journey/revision/module/rubric identity). A score
alone, elapsed time, planned completion, missing result or failed review is not a
release. All upstream prerequisite gates must have been respected; no transitive
bypass. For planning only, allow conditional downstream learning order; do not
pretend a signoff date or guarantee execution. The specification encodes direct
prerequisite evaluation IDs and initial gate status (NO_PREREQUISITE_GATE or
AWAITING_PREREQUISITE_SIGNOFF), not an authorization check or state machine.
Actual evidence capture, validation, reviewer authorization and durable transitions
are future operational work. Do not confuse module-evaluation eligibility (false
initially) with permission to begin a root learning activity.

## Independent assessment design request

ASSESS represents unknown existing proficiency, not post-training evaluation.
Preserve the entire requirement and target evidence references. No approved
independent diagnostic rubric, reviewer role, practical task or duration is
available: DESIGN_REQUIRED, rubric/reviewer/score/signoff null, human signoff
required, no execution or conditional scheduling of the diagnostic itself until
an approved design exists. An approved human must specify the task, criteria,
threshold, role, duration and evidence protocol before execution. Do not borrow a
module rubric or generate an unapproved test. J003 SK008 has incidental selected
module M010 at eligible exit level; both records remain separate, no automatic
waiver or competency assertion. Record candidate-linked incidental modules for
review only. No new learning or prerequisite links induced by independent requests.

## Verification and local acceptance

32 fixture tests + 1 real-release integration test (33 additions, 417 total).
Positive, negative and adversarial tests include exact rubric binding, unknown
hours, prerequisite IDs, incidental assessment, ineligible/no-work/partial cases,
coherent invalid rubric digests, forged recommendation with recomputed decision
hash, immutability and capacity noninterference. Real integration uses both
physical backends and accepted 8.3 recommendation summary (copied verbatim).
Local script requires all 384 earlier tests plus 33 new tests, no skips. Reconcile
34 original artifacts, five catalog artifacts, five input digests, one shared rubric
digest, five recommendation and five decision digests before and after. Save
complete canonical synthetic evaluation, input and recommendation payloads.
Expected 19 module evaluations, 3 independent design requests, 22 unknown effort
activities, 12 direct prerequisite signoff references across eligible journeys.
No production employee data export. No original artifact regeneration or activation.

Academic mapping: BITS M2 slide 5 (V-model); T1 ch4 pp77–80,83–88,91–92
(CONOPS, success/constraints, roles and risks); R1 ch6 pp178–188 (model evaluation
and baselines), ch11 pp339–353 (responsible AI). Employee rubric policy is a
project-specific adaptation, not a claim that these sources prescribe it.
Supply chain analogy: conditional downstream production vs actual quality release.
