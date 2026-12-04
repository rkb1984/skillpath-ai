# Session 7.2 — Offline feature store (contract 1.0.0)

Implementation of ADR-7-01, 02 and the offline portion of 04. Local integration acceptance pending. Input is an existing verified feature release, never a transformation invocation. `load_source` verifies the manifest, hashes the exact family bytes consumed, then verifies the source again. The full source manifest and registry are retained unchanged semantically. Source and destination roots must not overlap.

## Physical design

`outputs/feature_store/offline/<feature_release_id>/` contains twelve Parquet files, `catalog.duckdb`, `registry.json`, `source_manifest.json`, and `materialization.json`. Registry field order defines explicit SQL column types (including empty families and all-null columns). Arrays and objects are canonical JSON strings; `_row_json` stores the original complete canonical record. Numeric projections use BIGINT/DOUBLE with range/exactness guards; the canonical row retains integer versus floating representation. Nullability is validated logically against the registry, not advertised as a physical Parquet NOT NULL constraint. DuckDB writes temporary tables to Parquet; its persistent catalog stores the source manifest in `release_metadata`. No duplicated persistent analytical tables or absolute Parquet paths. Analytical queries bind current paths to `read_parquet(?)`; no permanent views. Source and output checksums are not signatures.

## Lifecycle

`materialize` takes a pinned source directory and output root. A Linux advisory lock on the output directory serializes cooperating publishers. Build in same-filesystem staging, check inventory, checksums, metadata, column names/types, keys, every typed projection and every canonical row against source; reverify source and rename into place. An existing destination is verified, not rewritten. Failed staging is removed on normal exception; abrupt termination may leave staging. No distributed atomicity, fsync guarantee, hostile filesystem protection or automatic repair. DuckDB read-only connections do not prevent external file changes. `verify_store` requires verified source records and is not a standalone trust anchor. The internal `read_family` is for trusted verification/analytical use only; it assumes prior verification and does not implement purpose authorization. No online activation or complete-pair marker is created. Historical availability and unified retrieval are deferred.

## Commands

```bash
python -m src.feature_store.offline_cli build --feature-release-id "$FEATURE_RELEASE_ID"
python -m src.feature_store.offline_cli verify --feature-release-id "$FEATURE_RELEASE_ID"
python -m pytest -q tests/test_offline_store.py
```

Global CLI flags `--source-root` and `--root` can select isolated roots. Existing requirements already include DuckDB; no new dependencies. Test fixture releases are isolated in pytest temporary directories. The baseline integration test reads the existing release and materializes only into a temporary output root; it never republishes upstream. Baseline target: 12 families, 202 rows, 151 definitions. Full regression expectation: 233 passed (207 existing + 26 new), zero skipped in the local environment.

## Academic rationale

BITS M2 feature-store architecture and Huyen ch. 10 motivate shared computation and serving consistency. Parquet supports column scans while DuckDB provides local analytical SQL; this implementation is a project-specific design, not a claim of production feature-store scalability. Pending and blocked rows are retained for later governance checks, not treated as approved decision inputs. No scheduling or competency transformation is changed.
