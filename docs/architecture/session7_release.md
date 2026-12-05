# Session 7 — Unified feature store release review

Status: checkpoints 7.1–7.6 accepted on submitted final local evidence (304 tests before and after merge; PR #5, merge eb94331df75b53d6f44f6dd3ee95c0687c6be8f8). The earlier checkpoint documents record historical design-time status, superseded by this review. No changes to application code or generated artifacts.

## Architecture and boundaries

```mermaid
flowchart TD
  B[Bronze snapshot] --> Q[Quality / Silver]
  Q --> S[Session 5 storage release]
  S --> F[Session 6 feature computation and verified JSON publication]
  F --> O[Offline: DuckDB catalog + 12 Parquet files]
  F --> N[Online: SQLite composite key + canonical payload]
  O --> A[Verify both against source; activation marker]
  N --> A
  A --> U[Unified release-pinned retrieval]
  O --> U
  N --> U
  U --> C[Future learning planning consumer]
  F --> V[Read-only operator audit]
  O --> V
  N --> V
  A --> V
```

The marker binds canonical materialization manifests, not a distributed transaction. Both stores derive from the same verified JSON, never from each other. Offline typed projections and canonical rows; online `(family,key_json)` primary key, canonical payload, metadata. The shared registry defines keys, types, nullable fields and purposes. [Full registry](session7_registry.md); [accepted baseline fingerprints and audit summary](session7_baseline.json).

```mermaid
sequenceDiagram
  participant P as Publisher
  participant S as Verified source
  participant O as Offline staging
  participant N as Online staging
  participant A as Activation catalog
  P->>S: Verify and read exact source bytes
  P->>O: Materialize, reconcile, rename
  P->>N: Materialize transaction, reconcile, rename
  P->>S: Verify source again
  P->>A: Verify both stores and publish marker
  Note over A: Actual UTC activation; retry preserves time
```

```mermaid
flowchart TD
  R[Request with release ID or as-of] --> T{Selection valid?}
  T -->|No| E[Explicit error; no fallback]
  T -->|Yes| V[Verify marker and both stores; pin release]
  V --> P{Purpose and key valid?}
  P -->|No| E
  P -->|Yes| J{Journey request?}
  J -->|Yes| B{Blocked?}
  B -->|Yes| X[BLOCKED; empty bundle]
  B -->|No| D[Read pinned backend]
  J -->|No| D
  D --> F[Reverify pair after data reads]
  F --> G[OK or NOT_FOUND; lineage and versions]
```

Controls pending and blocked require separate control retrieval; ordinary scans are offline only. Active bundles include employee competency, journey-specific families and shared catalog, with scheduling/reference meanings retained. No learning schedule or employment score is produced. Unknown is null, not observed zero or missing entity. Historical selection requires both cutoff and activation <= as-of; greatest eligible cutoff wins, ties fail unless pinned. Explicit ID alone is SNAPSHOT_REPLAY. Future synthetic as-of is a simulation, not real historical availability.

## Accepted evidence and traceability

Local reported results: 207 baseline +26 offline +23 online +19 unified +29 audit = 304 tests, no reported skips. 12 families, 202 rows, 151 top-level definitions, 34 protected files. 65 unknown and 15 observed competency rows; J001/J002/J003 deadline capacity 96/72/36 hours, reference workload 24/20/46 hours, reference slack 72/52/-10 hours; assessment hours excluded, not executable schedules. J004 blocked; REQ001/REQ002 pending.

| Requirement / ADR | Implementation | Representative executable evidence |
|---|---|---|
| Shared computation / 7-01 | publication.py; offline.load_source | test_publication.py::test_publish_verify; test_offline_store.py::test_source_changed_during_read |
| Offline schema and fidelity / 7-02 | offline.py | test_offline_store.py::test_materialize_parity; test_typed_tamper_even_with_updated_checksum; test_explicit_schema |
| Online indexed retrieval / 7-03 | online.py | test_online_store.py::test_all_rows; test_index_and_readonly; test_transaction_rollback |
| Publication and complete pair / 7-04 | offline.py, online.py, unified.py | test_offline_store.py::test_idempotent; test_online_store.py::test_idempotent; test_unified_store.py::test_partial_pair; test_corruption_after_open |
| Temporal selection / 7-05 | unified.py | test_unified_store.py::test_latest_and_tie; test_feature_store_audit.py::test_real_multiple_release_selection; test_late_activation_actual_pair; test_timezone_boundary |
| Evidence leakage / 7-05 | competency.py, publication.py | test_feature_store_audit.py::test_evidence_noninterference; test_publication_rejects_future_lineage |
| Governance / 7-06 | unified.py | test_unified_store.py::test_policy; test_bundle_and_scan; test_feature_store_audit.py::test_baseline_release_integration |
| Representation skew | audit.py | test_feature_store_audit.py::test_reconciliation_rejects; test_fixture_audit; test_baseline_release_integration |
| Capacity noninterference | planning.py | test_feature_store_audit.py::test_capacity_counterfactual |
| Activation integrity | unified.py, audit.py | test_feature_store_audit.py::test_marker_tampering; test_pinned_marker_change |

Academic mapping: assignment task 4 feature-store/skew rubric; BITS M2 shared feature computation and V-model; Huyen ch. 5 leakage and ch. 10 feature stores; Avila & Ahmad ch. 5–6 requirements and integration. See [original ADRs](unified_feature_store.md) and checkpoint specifications for design rationale. No claim of full rubric completion outside this component.

## Limitations and operational risks

- Trusted local filesystem/clock and advisory locks, no authenticated append-only activation history, signatures, distributed atomicity, crash durability or hostile concurrency protection. Fresh sessions cannot authenticate plausible backdating; retained fingerprints detect differences relative to trusted evidence.
- Purpose declarations are not identity authorization. Internal audit/raw readers require trusted operators. Production RBAC, retention, encryption and durable audit are future work.
- Full pair verification per retrieval is deliberately expensive. 7.3 internal SQLite warm median/P95 89.07/93.03 microseconds; open/read/close median/P95 256.3/292.04 microseconds. Not unified retrieval latency or production SLA.
- Parity is exact representation consistency, not proof of all upstream semantics, trained-model accuracy, drift monitoring or statistical fairness. Capacity counterfactual tests a narrow invariant. Historical selection covers retained releases only.
- Runtime outputs are Git-ignored; merging source code does not transfer databases or activation history. Preserve secure backups of source, stores and marker as a unit; do not recreate a historical marker.

See [runbook](session7_runbook.md) for read-only closure, isolated reproduction and Git workflow.
