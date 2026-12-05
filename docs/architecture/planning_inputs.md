# Session 8.2 — Governed planning input integration

Status: locally accepted at `48251d139c1cbe69cc9144f0b8ba6e3e3f9115f7`
(341 tests, all 39 monitored artifact fingerprints unchanged). See
[accepted input fingerprints](session8_input_baseline.json) and
[accepted catalog hashes](session8_catalog_baseline.sha256). Accepted 8.1 base:
`4275845fdc9168890d84328d3e49aa40593044a1`. No authoritative release rebuild,
materialization, activation, catalog migration or new external dependencies.

## Contract and scope

`src.planning.inputs.load_planning_input(release_id, journey_id, backend=...)`
opens the existing `FeatureStore` with an explicit FEAT identifier and calls
`Session.journey(journey_id, 'development planning only')`. Both backends return
the same business contract. The adapter supports snapshot replay only, not
historical as-of inference. The actual activation timestamp is distinct from
the synthetic decision cutoff. The adapter supports the five published feature
versions 1.0.0, dataset/storage 1.0.0, quality 1.0.1 and consumer version 1.0.0.

Validate the exact response envelope, eight lineage fields, IDs, status, versions,
required families, single journey and employee identity. Reuse publication
semantic validation on the authorized ten-family projection; empty control
families are supplied to that validator solely for its interface. Pending and
blocked controls are enforced by the verified upstream session, not read as
recommendation data. Additional consumer checks cover journey type, action
counts, formal JD identity/effective/available times and PoC brief chronology.
No claim of an exhaustive independent audit of all nested fields; producer and
store verification remain essential. Missing proficiency stays null; observed
zero stays zero. Unknown and blocked journeys return no rows/rubrics; the
catalog is not read. StoreError propagates; contract failures fail closed;
underlying database/import errors may propagate without a unified error code.

## Catalog integrity boundary

The Session 7 feature lineage includes `silver_content_sha256`, the SHA-256 of
the storage manifest's `silver_fingerprints` dictionary using the ingestion
`canonical_json_bytes` convention (no final newline). Verify the eight lineage
fields and that digest, then exact retained bytes of:

- `master/rubrics.json`
- `selected_versions.json`
- `master/learning_modules.json`

under `data/silver/runs/<quality_run_id>`. Verify hashes before parsing. Resolve
paths within the designated root. No fallback to raw files, latest releases or
regeneration. The storage release must be SUCCESS with the pinned identity.
The other Silver files are not reread here; the fingerprint map is anchored,
but this is not a new audit of every Silver or storage artifact.

Read `analytics.duckdb` in read-only mode, using fixed internal table names.
Decode the OLAP normalization of `criteria` and `_lineage`. Compare all
`rubrics` rows and all `selected_rubrics` rows with their verified Silver
counterparts. Reconcile the `active_module_rubrics` view against the active
Silver module metadata and exact selected rubric references from the verified
feature-store modules. Require one selected rubric per active module, correct
module ID, name, version, duration and rubric reference. The approved rubric
must be effective by the local cutoff date, have source snapshot lineage,
human signoff, task and reviewer role; positive criterion scores total 100;
pass threshold is an integer 1..100 (consumer policy stricter than the
existing 0..100 schema). Reviewer role is not reviewer identity or authorization.
Return the reconciled complete selected Silver rubric rows, including lineage,
not an unverified SQL projection. Assessment effort remains unknown.

## Deterministic output

After resolving the catalog, retrieve the same governed journey again and
compare canonical envelopes; a changed pinned context fails. Sort top-level
family rows by registered primary keys and rubrics by composite identity.
Return `PlanningInput` containing immutable canonical bytes; `as_dict()`
returns a fresh deserialized copy. `fingerprint` hashes the full payload;
`rubric_content_sha256` hashes the selected rubric list, using the feature
canonical convention (final newline). The backend name and wall-clock load
time are intentionally excluded from deterministic content. Activation and
selection metadata remain included. BLOCKED/NOT_FOUND have empty rows, an empty
rubric list and a null rubric digest. All other errors yield no planning input.
Trusted injected dependencies are for unit tests or internal integration; not
an authorization mechanism. Consumers must use the adapter rather than manually
constructing `PlanningInput`. Stable trusted local filesystem is assumed; no
claim of atomic cross-store snapshots under hostile concurrent writes or
production RBAC. Catalog content parity is not a hash of the whole DuckDB file.

```mermaid
flowchart TD
  F[Verified feature session] --> V[Consumer envelope checks]
  V --> G{Eligible journey?}
  G -->|No| N[Non-actionable status]
  G -->|Yes| M[Pinned storage manifest]
  M --> H[Verify Silver map and three files]
  H --> D[Reconcile DuckDB tables and active view]
  D --> R[Recheck pinned feature context]
  R --> P[Immutable PlanningInput and fingerprints]
```

## Verification and assignment mapping

Fixture tests exercise valid inputs, both injected backends, immutability,
unknown proficiency, blocked/missing journeys, invalid pins, mixed lineage,
unsupported versions, wrong identity, duplicate/missing families, temporal
violations, governance injection, corrupted/missing Silver files, changed
fingerprint map, altered rubric/selection/view, incorrect module references,
coherent but invalid catalog policies, changed session, and propagated store
failure. DuckDB disposable fixture tests require DuckDB; the real release
integration test requires all retained artifacts and existing dependencies.
The local gate requires all 304 earlier tests plus all new tests, no skips;
J001/J002/J003 OK with 25 approved rubric rows each, J004 BLOCKED, J999
NOT_FOUND, complete backend equality, observed zero and unknown preserved.
Pre/post Session 7 audit must exactly match all 34 expected hashes and original
activation. Also compare the storage manifest, analytical database and three
Silver files before/after. Do not regenerate missing or corrupt releases.

Assignment Task 4 (unified access and skew/leakage controls) and Task 5
(governed decision inputs and approved rubric reference) supported; no learning
recommendation or schedule generation yet. BITS M2 slide 5 and slide 52;
R1 chapters 3, 5, 10; T1 chapters 2 and 5. Supply-chain analogy: validate one
consistent solver input snapshot, not independently selected versions of demand,
inventory, routes and capacity.
