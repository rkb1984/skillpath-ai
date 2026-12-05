# Session 8.3 — Deterministic personalized learning recommendation

Status: locally accepted at `ec05d1b4233e5a21796d654db602ee088735dfb4` (384 tests).
Accepted 8.2 base:
`48251d139c1cbe69cc9144f0b8ba6e3e3f9115f7` (341 tests). Task 5 development
recommendation only. No schedule, assessment pass, plan approval, employment
decision, model training, raw-source reload or upstream release mutation.

## Contract and boundaries

`recommend(planning_input: PlanningInput) -> Recommendation` in
`src.planning.recommender` is a pure function of an adapter-issued input.
The output contract and greedy policy are independently versioned at 1.0.0.
No database access, environment lookup, external dependency, execution clock,
or feature publication is required. `Recommendation.content` is immutable
canonical JSON bytes; `as_dict()` returns a fresh copy; `fingerprint` hashes
all bytes. The outer record preserves release ID, lineage, feature versions,
cutoff, activation, selection mode, input SHA-256, rubric content SHA-256,
contract version, and decision SHA-256. `decision_sha256` hashes the canonical
nested decision only, not input identity or capacity. Canonicalization uses
existing publication helpers (including final newline).

The trusted boundary remains the 8.2 input adapter. Consumer checks validate
contract version, snapshot mode, projection identity, action classifications,
competency/target/action agreement, approved additional requirements, candidate
coverage, graph and rubric references. The rubric list hash and module/version
references are checked; complete approval, temporal and physical integrity
verification remains upstream in 8.2. A manually constructed dataclass is not
proof of origin or authorization. No claim of independent security isolation
or exhaustive validation of arbitrary hostile input. Technical errors yield no
partial recommendation; malformed decision input raises RecommendationError.

BLOCKED and NOT_FOUND produce non-actionable output with empty development,
assessment, excluded and selected lists and null learning hours/coverage ratio.
An eligible input retains status OK; its coverage_status is COMPLETE, PARTIAL,
UNCOVERED, or NO_DEVELOPMENT_REQUIRED (ratio null if denominator zero).
All states have schedule_feasibility NOT_EVALUATED and assessment_hours_included
false. Coverage means catalog coverage of target exit levels, not learning
completion, proficiency increase or eligibility for an employment decision.

## Selection policy and rationale (ADR-8-02/03/04)

1. Use published journey action labels; independently check them against
   target/proficiency semantics. DEVELOP -> active development requirement;
   ASSESS -> independent assessment request (unknown duration); NO_GAP and
   NOT_REQUIRED -> no development demand. No inferred zero for missing evidence.
2. Build module index, skill mappings and directed prerequisite graph from the
   verified published modules. Recompute closure, depth and critical path in
   dependency layers; reject missing endpoints, duplicate edges, cycles and
   disagreement with published metadata. Compare published floating point
   aggregate hours using small numeric tolerance; internal effort uses exact
   `Fraction(str(value))` for finite positive decimal durations.
3. For each DEVELOP skill, verify published candidate IDs equal all modules
   whose expected exit level meets/exceeds its target. For every candidate
   root directly covering an outstanding requirement, compute additional closure
   `A(m) - selected`, newly covered skills from that closure, and additional
   effort. Choose minimum tuple `(effort / new_count, effort, module_id)`.
   Add the entire closure once, update coverage, repeat until no new coverage.
4. Order selected modules by `(prerequisite_depth, module_id)`. Every direct
   prerequisite precedes its dependent. Include root/prerequisite reasons,
   direct `required_by_module_ids`, covered skills, exact module/rubric version,
   duration and sequence. Trace each greedy step's root, newly added modules,
   newly covered skills, incremental effort and score. Preserve target/evidence
   references and independent ASSESS requests. Record uncovered IDs and reason
   NO_ELIGIBLE_MODULE; do not silently drop requirements.

The policy uses unweighted counts of distinct outstanding DEVELOP requirements;
importance and evidence remain in requirement trace, but do not affect ranking
in v1. Expected exit levels are not additive. No completion waivers, no assumed
assessment success, no repeat learning. An ASSESS skill may incidentally be
taught as part of selected work but is never counted as resolved or used to
create training demand. No capacity, weekly capacity, workload, planning_days,
weighted_shortfall_per_week or reference_module_id influences selection. The
full input provenance hash can differ under capacity changes while the nested
decision and decision hash remain identical. Reference workload comparisons
belong in evidence, outside the decision policy.

Greedy terminates because each step covers at least one new requirement. If an
uncovered requirement still has an eligible module, that module is a feasible
candidate root in the unconstrained selection problem. Hence the algorithm
covers every coverable DEVELOP skill. Selected module IDs are unique and
prerequisite-closed. The policy is NOT guaranteed to minimize overall learning
hours: A covers S,T in 3h; B covers S,U in 4h; C covers T,V in 4h. Greedy A,B,C
costs 11h versus B,C at 8h. No post-selection redundancy pruning or optimization
solver in this checkpoint. The dependency-layer and repeated scoring approach
is intended for the small local catalog, not a benchmarked large-scale solver.

```mermaid
flowchart TD
  I[Immutable PlanningInput] --> V[Validate decision projection]
  V --> G[Independent DAG closure and candidate checks]
  G --> A[Separate DEVELOP and ASSESS]
  A --> H[Rank incremental closure hours per new skill]
  H --> S[Union selected closure and covered skills]
  S -->|Outstanding coverable skills| H
  S -->|No more eligible roots| O[Topological order and explanations]
  O --> R[Immutable Recommendation and decision digest]
```

## Verification and reproducibility

Fixture tests exercise shared ancestors, multi-skill coverage, exact ratio ties,
prerequisite coverage, observed zero vs unknown, ASSESS/NO_GAP/NOT_REQUIRED,
incidental assessment skill, uncovered requirements, deterministic row ordering,
immutability, malformed graph/actions/rubrics/context, policy counterexample,
reference non-authority and capacity noninterference. Fixtures use the existing
producer graph builder and 8.2 fixture adapter; some explicitly mutate synthetic
in-memory decision projections to isolate consumer invariants, not to certify
upstream publication. An independent output checker derives coverage, order and
hours from catalog/action inputs. The real-release integration test must match
all five 8.2 input fingerprints, shared rubric digest, backend parity and all
coverable skill requirements; assessment requests preserved. It checks actual
capacity noninterference using disposable in-memory counterfactual projections.
No actual authoritative files are modified to test these counterfactuals.

Accepted 8.2 evidence is retained in `session8_input_baseline.json` (five journey
summaries, including hashes) and `session8_catalog_baseline.sha256` (five file
hashes), copied verbatim from accepted local evidence. Do not regenerate these
references. The script verifies original 34-artifact audit, five supplemental
catalog hashes and five input fingerprints against the accepted prior state
both before and after the patch. Complete local regression: 341 existing + 43
new = 384 tests; zero skips. Actual recommendations for J001–J003 compared with
reference 24/20/46h; no bound on improvement or equality asserted. J004 blocked,
J999 not found. Export canonical synthetic planning inputs and recommendations
for independent fingerprint recomputation, without raw employee documents or
credentials; do not reuse this export practice for production employee data.
No schedule or human approval generated. 8.4 consumes module/rubric references
and separate assessment requests; 8.5 schedules the selected learning workload.

Academic mapping: R1 ch2 pp25–46 (objectives and requirements), ch6 pp178–188
(baselines and evaluation); T1 ch2 pp44–54 (decision frameworks, explainability,
interfaces); BITS M2 V-model. Set-cover, rational scoring and DAG algorithms
are supplementary OR/CS applications, not quotations from those course sources.
Supply chain analogy: unconstrained requirements, alternate sourcing and BOM
closure; unlike material quantities, a shared learning prerequisite is counted
once per journey. No global optimality or measured learning effectiveness claim.
