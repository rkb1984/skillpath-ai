# SkillPath AI - Learning Engine Operational Runbook

## 1. Purpose

This runbook supports local academic operation and
release verification of the Session 8 learning engine.

It is not a production deployment runbook.

## 2. Runtime prerequisites

- Ubuntu Linux.
- Python 3.12.12 or a separately validated compatible runtime.
- Repository Python virtual environment.
- Installed project dependencies.
- Existing accepted authoritative feature release.
- Local Session 8 evidence directories.
- Git access to the project repository.

The accepted implementation baseline is:

4f553aac98e4f8096bff3a04ece61338cd4b6862

## 3. Environment initialization

From the repository root:

    source .venv/bin/activate

    export SESSION8_ROOT="$HOME/skillpath-evidence/session8"

    export PREVIOUS_EVIDENCE_DIR="$SESSION8_ROOT/8.7-replanning"

    export EVIDENCE_DIR="$SESSION8_ROOT/8.8-release-closure"

    export FEATURE_RELEASE_ID="FEAT_698ac7f04f6d5f3d8c79f2cdd737194a2aa9490daef23fcb0c2a2c38acf1d05d"

    export DECISION_CUTOFF="2026-12-07T09:00:00+05:30"

The decision cutoff and operational event visibility
timestamps belong to the synthetic snapshot replay.

Do not replace them with the current wall clock.

## 4. Repository verification

    git status --short --branch

    git rev-parse HEAD

    python --version

Before operating a release candidate, verify that its
commit and working-tree state match the intended baseline.

## 5. Regression verification

    python -m pytest -q

The accepted regression inventory contains 851 tests.

The exact accepted test identifiers are recorded in:

    $EVIDENCE_DIR/8.8.1-test-inventory.json

Collect the current identifiers using:

    python -m pytest --collect-only -q

Release acceptance requires preservation of the original
test identifiers, not merely the same total count.

## 6. Authoritative physical verification

    python -m src.feature_store.audit \
        --feature-release-id "$FEATURE_RELEASE_ID"

Compare the canonical release audit against:

    docs/architecture/session7_baseline.json

Verify the five Session 8 catalog artifacts:

    sha256sum -c docs/architecture/session8_catalog_baseline.sha256

This establishes the 39 original physical references.

Do not rebuild or republish authoritative artifacts
merely to make an unexpected fingerprint match.

## 7. Logical verification

Use a fresh external verification directory.

The accepted verification utility is:

    python -m scripts.verify_replanning_baseline

The utility reconstructs both online and offline
planning contracts, validates baseline schedules and
verifies original historical revision content.

It writes a logical reference summary into EVIDENCE_DIR.

The expected verification inventory is:

- 41 logical fingerprint references.
- 20 canonical planning artifact byte matches.
- Online/offline parity.

Compare its generated summary with the accepted
Checkpoint 8.7 logical verification summary.

## 8. Operational demonstration

The following utilities form the operational calculation
and governance demonstration:

    python -m scripts.demo_event_replanning

    python -m scripts.validate_event_replans

    python -m scripts.demo_timeline_diffs

    python -m scripts.demo_event_repository

    python -m scripts.demo_event_governance

These are not standalone data-initialization commands.

They require the prepared input artifacts, expected
directory structure and appropriate database generations.

Event consumption and governance utilities mutate their
target database copies.

Prepare fresh isolated databases from the accepted
five-revision baseline before replay.

Never point a mutable replay at accepted operational
evidence or the original authoritative database.

## 9. Integrated audit

The read-side integrated comparison utility is:

    python -m scripts.demo_replanning_e2e

It expects a prepared reference governance database,
independent replay databases and canonical artifacts.

The utility verifies 19 operational artifact matches,
eight revision contents and states, three consumed
events and equivalent journey semantic projections.

It also writes journey projections and an integrated
semantic summary to its configured evidence directory.

Use a writable isolated evidence workspace.

## 10. Expected journey outcomes

J001:

- EVT001 consumed.
- V4 approved.
- APPROVED_EVENT_ALIGNED.
- 24 learning hours allocated.

J002:

- EVT002 consumed.
- V2 rejected.
- V1 approval retained.
- APPROVED_EVENT_OUTDATED.
- Management intervention required.

J003:

- EVT003 consumed.
- V2 pending review.
- No effective approval.
- 25 learning hours unallocated.
- Infeasible approval prohibited.

J004: BLOCKED.

J999: NOT_FOUND.

## 11. Performance benchmarking

The engineering benchmark utility is:

    python -u -m scripts.benchmark_learning_engine

The benchmark expects EVIDENCE_DIR to contain the
prepared integration workspace and requires
PREVIOUS_EVIDENCE_DIR for the original database backup.

It measures 52 workloads and 1520 observations.

The target benchmarks directory must not already exist.

Measured results are written to:

    benchmarks/latency_samples.csv
    benchmarks/latency_summary.csv
    benchmarks/benchmark_results.json

The benchmark uses fresh temporary database copies
for initial event persistence.

Existing accepted evidence must not be overwritten.

## 12. Benchmark interruption recovery

If a benchmark stops before completion:

1. Confirm that no earlier benchmark process is running.
2. Inspect the execution log and identify any traceback.
3. Move incomplete results into a timestamped recovery
   directory.
4. Preserve the previous unsuccessful execution log.
5. Verify accepted evidence manifests and source fingerprints.
6. Run the benchmark in a new output directory.
7. Verify all sample counts and statistical summaries.
8. Regenerate only the affected downstream evidence.

Never combine raw observations from different executions
and present them as a single controlled experiment.

## 13. Evidence integrity

Accepted evidence manifests must be verified from their
own directory because paths are relative.

For example:

    cd "$EVIDENCE_DIR"

    sha256sum -c 8.8.1-entry-evidence.sha256

    sha256sum -c 8.8.2-evidence.sha256

    sha256sum -c 8.8.3-evidence.sha256

A mismatch is an investigation requirement.

Do not replace expected hashes merely to suppress
a failed acceptance check.

## 14. Operational database integrity

SQLite database verification includes:

    PRAGMA integrity_check;
    PRAGMA foreign_key_check;

Historical revisions must remain unchanged.

Approval and rejection transitions must use supported
repository operations, never direct SQL state edits.

Use fresh database copies for experiments.

Do not directly copy a database that has an active writer
unless an appropriate consistent backup procedure is used.

## 15. Failure handling

Invalid event:

Reject without persisting a new revision.

Conflicting duplicate event:

Reject without changing the original committed result.

Exact duplicate event:

Return the original committed receipt.

Stale expected parent:

Reject and require reconciliation.

Unresolved original draft:

Resolve through explicit governed review.

Infeasible candidate:

Preserve candidate for review, but prohibit approval.

Unknown assessment effort:

Retain unknown status and require explicit acknowledgement
where the governance contract permits approval.

Outdated effective approval:

Flag missing operational events and require management
intervention.

## 16. Release integration gate

Before creating or merging a release pull request:

- Verify the intended Git baseline and branch divergence.
- Preserve all accepted application source fingerprints.
- Verify the exact 851-test inventory.
- Execute the full regression suite.
- Verify original physical and logical references.
- Verify accepted operational evidence.
- Review architecture and measured performance documents.
- Inspect the exact release diff.
- Verify patch applicability where appropriate.

After merge:

- Verify the actual merged commit and release contents.
- Repeat mandatory post-merge acceptance verification.
- Record pull request and merge metadata.
- Preserve a clean working tree.
- Finalize the versioned acceptance matrix.

Do not claim successful release integration before
the actual merge and post-merge verification.

## 17. Recovery boundaries

The current prototype provides transactional rollback
within SQLite and immutable request/revision history.

It does not provide a production disaster recovery SLA,
distributed transaction guarantees, production access
control certification or autonomous remediation.

Escalate unexpected evidence, schema or state inconsistencies
rather than attempting unsupported direct mutations.

## 18. Academic evidence

Keep execution-specific evidence outside Git.

Preserve previous archives and their fingerprints.

The final consolidated report must distinguish measured
results, accepted requirements, known limitations and
remaining evidence gaps.

See session8_release_acceptance.md and
learning_engine_performance.md.
