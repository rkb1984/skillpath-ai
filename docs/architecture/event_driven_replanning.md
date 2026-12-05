# Event-Driven Learning Schedule Replanning

## 1. Purpose and scope

Checkpoint 8.7 extends SkillPath AI with event-driven
remaining-work scheduling, independently validated
operational candidates, structured timeline differences
and governed operational plan revisions.

Authoritative planning inputs, competency decisions,
selected modules, approved rubrics and baseline
schedules remain immutable.

Accepted implementation baseline:

28dad59609c02c6b2450ad078dd2a20f5e2ff5cf

The implementation uses synthetic assignment data,
explicit SNAPSHOT_REPLAY semantics and simulated
human-review declarations.

## 2. Architectural flow

    Authoritative planning release
                |
        Original ScheduleDraft
                |
        Validated schedule event
                |
        Employee capacity overlay
                |
        Explicit work reconciliation
                |
        Remaining-work scheduler
                |
        Independent replan validator
                |
        Structured TimelineDiff
                |
        Transactional event repository
                |
        Explicit human review
                |
        Operational revision projection
                |
        Journey-level projection

## 3. Component responsibilities

| Module | Responsibility |
|---|---|
| events.py | Event contracts and temporal validation |
| capacity_overlay.py | Employee-specific capacity adjustments |
| work_evidence.py | Completed and protected work reconciliation |
| replanner.py | Remaining-work finite-capacity allocation |
| replan_validation.py | Independent constraint validation |
| timeline_diff.py | Structured planning differences |
| event_repository.py | Atomic event persistence and idempotency |
| repository.py | Revision lifecycle and approval governance |
| operational_projection.py | Revision-specific operational read model |
| journey_projection.py | Effective approval and event-alignment reconciliation |

## 4. Temporal semantics

The authoritative decision cutoff is:

2026-12-07T09:00:00+05:30

Event visibility requires:

    decision_cutoff < event_timestamp <= received_at <= as_of

The as_of timestamp represents explicit simulated event
visibility rather than the system wall clock.

Capacity events affect complete Monday-to-Sunday weeks.

Elapsed and already-started weekly buckets are excluded
from new allocations. Partial-week capacity is not
estimated through daily proration.

Missing calendar capacity remains distinct from observed
zero capacity.

Learning effort is represented in exact integer minutes.

## 5. Mathematical formulation

### Work conservation

For every selected module:

    D = C + P + R

Where:

- D: Required learning effort.
- C: Evidenced completed learning.
- P: Protected outstanding learning.
- R: Flexible outstanding learning.

After recalculation:

    D = C + P + X + U

Where:

- X: Newly allocated flexible learning.
- U: Unallocated flexible learning.

Outstanding learning equals D - C.

Elapsed planned work is not automatically classified
as completed learning.

### Weekly finite-capacity constraints

For each eligible week:

    F = max(0, A - P)
    V = max(0, P - A)

Where:

- A: Revised eligible weekly capacity.
- P: Protected weekly learning commitment.
- F: Available flexible capacity.
- V: Protected commitment overload.

New flexible allocations must not exceed F.

Protected commitments are preserved even when their
retention makes the candidate infeasible.

### Timeline reconciliation

For module m and week w:

    Delta allocation = revised allocation - baseline allocation

At aggregate level:

    A1 - A0 = -C - (U1 - U0)

Learning completion anchor movement is measured in
calendar days.

Missing completion anchors remain explicitly null.
Artificial completion dates are not generated.

## 6. Allocation algorithm

The replanner uses a deterministic greedy heuristic.

It processes selected modules in prerequisite-compatible
order and allocates flexible work into eligible weekly
capacity.

Prerequisite-related shortages propagate to dependent
learning modules.

Global optimality and minimum possible completion dates
are not certified.

Protected timing conflicts and capacity overloads are
reported explicitly.

## 7. Work evidence and assessment governance

Completed and protected work require explicit evidence
bound to the employee, journey, module and source schedule.

Evidence authentication is caller-attested in this
academic prototype.

Completed-work evidence for prerequisite-dependent
modules fails closed until signed prerequisite-PASS
evidence is supported.

The original selected modules, rubric fingerprints and
prerequisite evaluation identifiers remain unchanged.

Conditional learning completion anchors do not
constitute assessment PASS or human sign-off.

Unknown assessment effort remains unknown.

No assessment duration, score, PASS or sign-off is
invented.

No learning execution, assessment execution or capacity
reservation is authorized by the planning artifacts.

## 8. Independent validation

Candidate generation and candidate verification are
separate responsibilities.

The validator reconstructs accepted input contracts
and independently checks allocation invariants without
invoking the allocation generator.

Nine validation categories are implemented:

1. Identity and lineage.
2. Temporal and module scope.
3. Work evidence preservation.
4. Weekly finite-capacity constraints.
5. Module effort conservation.
6. Prerequisite timing.
7. Evaluation and rubric preservation.
8. Feasibility and exception reconciliation.
9. Governance preservation.

A technically valid candidate can be business-infeasible.

J003 is an example of a valid infeasible planning result.

## 9. Structured TimelineDiff

The comparison grain is module-week within an employee
journey.

The immutable TimelineDiff artifact includes:

- Weekly capacity and allocation differences.
- Module-level effort and shortage changes.
- Learning completion anchor movements.
- Provisional assessment anchor movements.
- Completed and protected work evidence.
- Original and revised planning exceptions.
- Event and validation lineage.

Reason codes describe observed planning conditions.

Counterfactual causal attribution is not certified.

Comparisons are between the original baseline and the
operational candidate, rather than arbitrary operational
revision pairs.

## 10. Transactional persistence

The existing SQLite schema version 1 is retained.

A durable event request key is derived as:

    EVENT_REPLAN:<event_id>

The immutable request ledger records event identity,
event content, visibility context, expected parent,
actor declarations and artifact fingerprints.

BEGIN IMMEDIATE serializes competing writes.

A successful event transaction atomically persists:

1. Immutable plan revision content.
2. Initial DRAFT lifecycle state.
3. Append-only review history.
4. Event request and result.

Exact request replay returns the original committed
result without creating another revision.

Conflicting event identities and stale parents fail.

Technical failures roll back all transactional writes.

Business-infeasible but valid candidates may be persisted.

One distinct operational event per journey is supported.
Subsequent distinct events fail closed pending cumulative
revision-aware processing.

Exactly-once business effect within a single database
does not imply distributed exactly-once message delivery.

## 11. Human approval governance

Original approvals remain effective until a replacement
receives successful explicit approval.

UNKNOWN feasibility requires explicit acknowledgement.

INFEASIBLE revisions cannot be approved.

J003's unresolved original draft is explicitly submitted
and rejected using simulated human-review declarations.

Its immutable content and complete review history remain
preserved.

Draft resolution and subsequent event consumption are
separate governed transactions.

The original rejection remains recorded if the later
event transaction fails.

## 12. Operational read models

The original SQL views remain baseline-oriented.

Operational consumers must use the verified application
projection for revised allocations.

Revision projections distinguish immutable planning
content from mutable review state.

Journey projections distinguish:

- Latest revision.
- Effective approved revision.
- Consumed events.
- Events missing from the effective approval.
- Business feasibility.
- Management intervention requirements.

Approval does not imply operational currency.

Journey projections require a complete inventory from
a quiescent operational snapshot.

Concurrent production-grade read consistency is outside
the current implementation scope.

## 13. Verified disruption results

| Measure | J001 / EVT001 | J002 / EVT002 | J003 / EVT003 |
|---|---:|---:|---:|
| Original capacity hours | 96 | 72 | 36 |
| Revised capacity hours | 84 | 60 | 27 |
| Future eligible capacity hours | 76 | 48 | 21 |
| Required learning hours | 24 | 20 | 46 |
| Evidenced completed hours | 0 | 0 | 0 |
| Revised allocated hours | 24 | 20 | 21 |
| Revised shortage hours | 0 | 0 | 25 |
| Additional shortage hours | 0 | 0 | 15 |
| Completion anchor delay days | 21 | 28 | Unknown |
| Full feasibility | UNKNOWN | UNKNOWN | INFEASIBLE |

Aggregate required learning: 90 hours.

Aggregate revised allocation: 65 hours.

Aggregate unallocated learning: 25 hours.

Unknown assessment activities: 22.

A separate synthetic work-evidence scenario demonstrates
four completed hours, four protected hours and a
two-hour protected capacity overload.

Synthetic evidence does not represent actual employee
performance.

## 14. Verified governance results

| Journey | Latest revision | Latest status | Effective approval |
|---|---|---|---|
| J001 | V4 | APPROVED | V4 |
| J002 | V2 | REJECTED | V1 |
| J003 | V2 | PENDING_REVIEW | None |

Journey-level classifications:

- J001: APPROVED_EVENT_ALIGNED.
- J002: APPROVED_EVENT_OUTDATED.
- J003: NO_APPROVED_PLAN.

Management intervention is required for J002 and J003.

Rejecting the J002 replacement does not reverse EVT002.
The original approved plan has outdated capacity assumptions.

J003 remains pending review because its revised candidate
contains a known learning capacity shortage.

Final operational database inventory:

- Eight immutable plan revisions.
- Eight lifecycle states.
- Twenty-five review history records.
- Twenty-one successful request records.
- Three consumed operational events.

## 15. Reproducibility

The isolated operational replay verified:

- Nineteen operational artifact byte matches.
- Eight revision content and lifecycle state matches.
- Three event ledger records.
- Three equivalent journey semantic projections.

The replay reproduces scheduling, independent validation,
timeline differences, persistence and governance using
accepted overlays and work evidence.

It does not independently rebuild the authoritative
feature release or regenerate the original event overlays.

Generated revision identifiers, review timestamps and
physical SQLite fingerprints are execution-specific.

Canonical business artifacts remain deterministic for
identical authoritative inputs and business decisions.

## 16. Architecture decision records

### ADR-8.7-01: Immutable operational overlays

Decision: preserve the authoritative release and represent
operational disruptions separately.

Consequence: operational schedules may change without
rewriting upstream competency decisions or planning inputs.

### ADR-8.7-02: Integer-minute arithmetic

Decision: represent learning effort in exact integer minutes.

Consequence: deterministic capacity and conservation checks.

### ADR-8.7-03: Conservative weekly time fence

Decision: exclude elapsed and current weekly buckets.

Consequence: potentially conservative capacity estimates,
without invented intraweek availability.

### ADR-8.7-04: Independent solution verification

Decision: separate allocation generation from validation.

Consequence: invalid candidates are rejected before
supported operational persistence.

### ADR-8.7-05: Single-database atomicity

Decision: reuse the immutable SQLite request ledger.

Consequence: atomic revision and event writes without a
schema migration or distributed transaction.

### ADR-8.7-06: Explicit review-state governance

Decision: preserve prior approvals until successful
replacement approval and resolve original drafts explicitly.

Consequence: immutable history and no automatic approval
of invalidated learning plans.

### ADR-8.7-07: Separate operational read representation

Decision: retain baseline SQL views and introduce
application-level operational projections.

Consequence: clients must use the appropriate read model.

## 17. Known limitations

- No distributed message broker.
- One distinct persisted event per journey.
- No cryptographic authentication of evidence or actor roles.
- No general cross-revision evidence migration.
- No operational signed-PASS evidence contract.
- No daily capacity proration.
- No global optimization guarantee.
- No counterfactual causal attribution.
- No actual capacity reservation.
- No learning or assessment execution authorization.
- No concurrent journey-level read snapshot guarantee.
- Baseline-oriented SQL views remain unchanged.

These limitations define the academic prototype boundary.

## 18. Regression and preservation strategy

The locally verified regression inventory contains
851 passing tests.

Original Checkpoint 8.6 tests: 528.

Additional Checkpoint 8.7 tests: 323.

Final acceptance additionally requires verification of:

- 39 original physical fingerprint references.
- 41 original logical fingerprint references.
- 25 accepted implementation file fingerprints.
- 33 operational evidence references.
- Six preserved operational database copies.
- Reproducible incremental Git patch.

Execution-specific evidence remains outside the Git
repository in the persistent Session 8 evidence directory.

Sandbox execution was waived in favor of incremental
Ubuntu implementation and local verification.

## 19. Implications for agentic AI architecture

Deterministic planning services remain responsible for
capacity, allocation, prerequisite constraints and
business feasibility.

Independent verification and governed persistence remain
separate from agentic orchestration.

A future AI agent may invoke these services, coordinate
workflows and explain verified planning results.

It must not invent planning quantities, bypass human
review or independently authorize execution.

## 20. Next checkpoint

Checkpoint 8.8 will complete Session 8 integration and
assignment-oriented acceptance before the orchestration
and agentic layers are introduced.
