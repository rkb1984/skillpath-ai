# Session 8.6 — Operational plan persistence and human review

Status: implementation; local acceptance pending. Accepted 8.5 baseline
`d15edf304cf843de15b92ebe0e1a58000e9afda6` (482 tests). Task 5/6. No changes
to authoritative data or previous executable modules. SQLite standard library.

## ADR-8-07/10 — Isolated transactional operational state

The existing Session 5 OLTP schema (`src/storage/oltp.py`) establishes plans,
modules, approval requests, journey state and event inbox. It is an authoritative
release artifact, not the writable application store. Reuse its concepts, not
its file or migration path. `PlanRepository(directory)` initializes a fixed
`operational-plans.sqlite3` under a separate operational directory. Reject the
conventional project data tree, symlink/hardlink database paths, foreign schema
and unsupported application/schema versions. Stable trusted filesystem and
caller-provided separate custom roots assumed; no hostile filesystem security
or database-access control claim. No event consumer or event inbox in 8.6.

`save_batch(items, drafts, request_id=..., expected_parents=..., actor=...,
reason=..., role='PLANNER')` independently validates the complete explicit batch
using 8.5 validator, checks exact canonical bytes and retains all four accepted
artifacts per eligible journey plus sorted batch input references and repository
contract version. The adapter remains trusted source boundary. No new feature
release. BLOCKED/NOT_FOUND yield non-actionable response, no revision/state/history
rows. An idempotency record can retain these responses. Valid INFEASIBLE drafts
are persisted with unchanged shortages; invalid technical drafts are rejected.

## Logical schema

- `plan_revisions`: immutable identity, journey/employee, version, parent FK,
  window, canonical content BLOB, SHA256, UTC creation time and creator.
- `plan_state`: separate mutable review status keyed by revision FK.
- `review_history`: append-only transition records with actor, role, reason,
  actual UTC time, request FK and explicit unknown-feasibility acknowledgement.
- `requests`: unique globally scoped operation ID, canonical payload/result bytes
  and SHA256. Same ID/same payload returns the original response, even after
  subsequent state transitions. Same ID/different payload fails. Failed requests
  leave no idempotency record, so a corrected request can retry.
- Read-only JSON views `plan_modules`, `weekly_allocations`, `evaluation_specs`
  expose persisted relational projections from canonical content; no duplicated
  mutable allocation tables. SQLite JSON functions required (tested locally).

Unique journey/version, foreign keys, append-only update/delete triggers and
transactional operations. Content digest excludes generated revision ID,
version, parent, actor and wall clock; identical business artifacts may be saved
as distinct explicitly requested revisions with equal content hash. Review state
and history do not mutate content. `get(revision_id)` rechecks content digest,
canonical bytes, identity, linked digests and recorded state/history consistency.
These checks are not authenticated signatures, not complete replay of other
batch members and not defenses against an administrator rewriting all records.

## Concurrency and overlap policy

`BEGIN IMMEDIATE` serializes writers before idempotency, expected-parent and
persisted overlap checks. All eligible revisions, state/history and request
result are committed together; exceptions roll back. Foreign keys enabled;
full synchronous mode. No distributed exactly-once or crash/power-loss test claim.
Parent must match latest revision (None for first), not latest approved. New
revision permitted only after latest APPROVED or REJECTED; resolve a draft by
submit/reject first. This is a conservative v1 workflow choice; 8.7 must explicitly
handle unresolved drafts rather than bypass it. Same employee and overlapping
nonempty half-open windows in another journey with DRAFT, PENDING_REVIEW or
APPROVED state are rejected within the transaction. REJECTED/SUPERSEDED do not
block; an older still-approved revision does. Nonoverlapping windows allowed.
This guard is per operational DB, not actual capacity reservation, and does not
discover journeys that have not been supplied/persisted. No pooled resource model.

## Human review

`transition(revision_id, action=..., request_id=..., actor=..., role=...,
reason=..., acknowledge_unknown=False)` supports SUBMIT, APPROVE, REJECT only.
DRAFT -> PENDING_REVIEW -> APPROVED or REJECTED. Latest revision only. PLANNER,
MANAGER or L_AND_D may submit; MANAGER or L_AND_D may approve/reject, and the
creator cannot review their own plan. Actor/role are trusted supplied labels,
not authenticated identity or production RBAC. Unknown full feasibility requires
explicit boolean acknowledgement to approve a conditional plan. INFEASIBLE plans
can be persisted/submitted/rejected but cannot be approved under v1 policy.
Replacement approval atomically supersedes the previous approved version;
rejection does not. No auto-approval, assessment result, signoff, execution
release, actual completion or employment decision. Assessment nulls and gate
references remain in immutable content. Current operational exceptions and
validated event overlays are deferred to 8.7.

## Verification

Fixture tests cover reopen, idempotency and conflicting IDs, stale parents,
concurrent same/different requests, rollback of multi-journey insert and
replacement approval, persistent overlap, adjacent windows, rejected replacement,
invalid transition, unknown acknowledgement, infeasibility, immutable triggers,
foreign schema and filesystem links, corrupt content, missing DB and invalid
schedule. Full integration matches both physical stores against fixed accepted
8.5 schedule baseline, with disposable SQLite. Local gate retains all 39 physical
and 36 prior logical fingerprints, 482 prior tests, canonical exports and a
separate synthetic demonstration database. Retain the accepted schedule summary
verbatim, never regenerate expected hashes. Operational IDs/times vary across
runs, business content fingerprints do not. No production employee-data exports.

Academic mapping: R1 ch6 pp162–168 experiment tracking/versioning; T3 ch7
sections 7.2/7.3/7.5 consistency; T1 ch5 pp102–103,108–113 data stores and pipeline
operations. SQLite schema and review policy are our project-specific designs.

## Operational event consumption

Checkpoint 8.7 extends the repository using its existing
immutable request ledger and transactional primitives.

Event-revised plans preserve baseline provenance and
store separately validated operational replans.

Operational clients must use the application projection
instead of interpreting baseline SQL views as revised
allocations.

See [Event-driven replanning](event_driven_replanning.md).
