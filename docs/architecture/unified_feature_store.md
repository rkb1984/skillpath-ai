# Session 7.1 — Unified feature store architecture (proposed contract v1)

Status: design checkpoint; implementation and local acceptance pending. No Session 6 transformation or release is changed.

## Source and scope

The sole materialization input is an existing verified `outputs/features/releases/FEAT_<64 hex>/` directory. `src.features.publication.verify(directory)` returns the manifest after checking identity, file inventory, hashes, registry and selected semantics. `registry()` supplies the family keys and top-level field definitions. Neither store calls `publication_cli.build`, preview adapters or raw data generation. Preserve the manifest, registry, full row content and all eight source lineage fields. Use a stable source during materialization; verify before and after reading, and compare the exact bytes consumed with manifest hashes. Reject mismatches; do not repair upstream. This is a trusted local filesystem prototype.

## Architecture decision records

* ADR-7-01: materialize once from the published JSON release, not separately from Silver or streaming sources. Reuse existing registry, canonical serialization and verification. Store contracts evolve independently from transformation versions.
* ADR-7-02: offline: proposed `outputs/feature_store/offline/<feature_release_id>/`, one Parquet file per family, DuckDB read-only query catalog. Registry-driven scalar columns (VARCHAR, BIGINT, DOUBLE, BOOLEAN), nullable as registered; arrays/objects encoded as canonical JSON text, plus canonical full row JSON for exact fidelity. Scalar numbers must round-trip without changing canonical payload; test typed projection against payload, reject unsupported numeric ranges or precision loss. Preserve original timestamp strings; compare timezone-aware instants in Python. No schema inference from null-only columns. Catalog paths must remain usable after staging/rename (relative resolution or explicit read-time registration).
* ADR-7-03: online: proposed `outputs/feature_store/online/<feature_release_id>/features.sqlite`, immutable logical release; indexed composite key `(family, key_json)` with canonical ordered key array, canonical row JSON, release metadata and registry. SQLite transaction for each complete build; read-only connections for serving. No in-place latest-row upserts, no writes to Session 5 operational database.
* ADR-7-04: stage each store in same-filesystem temporary directory; validate row count, keys, checksums, metadata and canonical row parity against source before publishing. Separate completion marker/catalog for releases verified in BOTH stores; never advertise partial pair. Retry identical content by verification, fail closed on corruption; no automatic overwrite. Serialize local publishers; no distributed atomicity or crash-durability claim. A single reader pins a release for the whole request; no cross-release joins or silent fallback.
* ADR-7-05: explicit release ID mandatory in first implementation; as-of selection only among verified retained releases, using timezone-aware decision cutoff and a separately recorded actual availability/activation instant. Simulated decision cutoff is not actual publication time. Historical replay requires evidence of availability at the historical decision; if missing, reject historical claim. Explicit snapshot replay is permitted as a labeled simulation, not proof of historical availability. Select greatest eligible cutoff only if both times <= requested instant; reject same-cutoff ambiguity unless caller pins release. Do not recompute old snapshots or use future release; no default latest. Record selection and reject incompatible contract versions. A single release cannot prove full historical replay.
* ADR-7-06: preserve controls physically but expose separately from decision inputs. Pending is human-review only; blocked is eligibility control. No raw documents, new approvals, scheduling changes, employment decisions or model training. Prototype API purpose checks are not RBAC; authorized service identity, field filtering, retention, encryption and audit policy remain production work.

## Existing family inventory (not new schemas)

| Family | Registry primary key | Baseline rows | Permitted use |
|---|---|---:|---|
| competency | employee_id, skill_id | 80 | development evidence |
| targets | journey_id, skill_id | 18 | development gaps |
| target_summaries | journey_id | 3 | development context only |
| journey_features | journey_id, skill_id | 20 | transition explanation |
| journey_contexts | journey_id | 3 | development context |
| capacity | journey_id | 3 | scheduling only |
| weekly_capacity | journey_id, week_start | 30 | scheduling only |
| modules | module_id | 25 | catalog dependencies |
| actions | journey_id, skill_id | 14 | development planning only |
| workloads | journey_id | 3 | reference scenario only |
| pending | requirement_id | 2 | human review only |
| blocked | journey_id | 1 | eligibility control |

202 records, 151 top-level field definitions, not independent training examples. Registry is authoritative; no duplicated hand-coded field schema. Enterprise visible capacity is manifest metadata, not a new family. Null is distinct from zero, empty array, missing entity and absent field. Nested objects/arrays remain lossless; existing nested validation limitations persist.

## Proposed retrieval contract (not implemented interfaces)

Operations: describe release/family; point lookup by complete registered key; offline ordered scan by family and optional explicit key filters; journey bundle for development planning; separate control lookup. Return release ID, cutoff, complete source lineage, feature versions, family, rows and explicit status. Backend selection offline/online must not affect payload; no backend-specific feature logic. Exact key types and arity, known family and purpose required; bind SQL parameters, allowlist identifiers from registry. Stable lexicographic key ordering. Missing key returns NOT_FOUND, never fabricated zero; unknown field value remains JSON null. Unknown family, invalid key, unavailable release, unsupported version, corrupt store and prohibited use are distinct errors. No implicit latest, partial response or fallback. Journey bundle checks blocked control before retrieving active context and returns BLOCKED without actionable rows; missing journey is NOT_FOUND. Employee competency can exist for blocked journey employees independently. Pending controls excluded from active targets; reference workload not a feasible schedule. Do not expose pending/blocked as model inputs. No employment scoring. Record request outcome and selected release without logging sensitive payloads.

## Acceptance matrix for subsequent checkpoints

| Checkpoint | Required evidence |
|---|---|
| 7.2 | all 12 families materialized offline; 202 rows, 151 definitions, exact canonical row and typed projection parity; null/zero and nested fidelity; idempotency and failed-write cleanup |
| 7.3 | SQLite indexed keys, same full rows and metadata, transactional failure rollback, read-only access, idempotency and corruption rejection |
| 7.4 | pinned release selection, consistent point and bundle retrieval, deterministic ordering, missing vs null vs zero, explicit blocked/pending policy, no fallback or mixed releases |
| 7.5 | exhaustive 202-row parity against source and between stores, mutation rejection, unknown/zero tests, future cutoff and late availability rejection, timezone equivalence, ambiguous version rejection, capacity noninterference and blocked/pending tests |
| 7.6 | full regression suite, repeatability, architecture docs, local logs, release reconciliation and Git PR evidence |

Baseline acceptance: 80 competency rows (65 unknown, 15 observed); 18 targets; 20 transitions; 25 modules and 16 direct prerequisite edges; 11 DEVELOP and 3 ASSESS; 2 pending and 1 blocked; 312 visible hours; deadline capacities 96/72/36 (204 total); reference workloads 24/20/46; PoC slack -10; assessment hours excluded. No latency SLA is claimed; benchmark cold/warm point reads and scans later, record sample count and environment. No claim of calibrated fairness from invariant tests alone.

## Academic mapping

Assignment task 4 and its 20% feature-store/skew rubric require consistent offline/online access, metadata and safeguards. BITS M2 slide 52 (Fig M2-18) centralizes computation and shares features across training and serving; slide 5 pairs design with acceptance tests. Huyen, Designing Machine Learning Systems, ch. 10 pp. 325–327 distinguishes management, computation and consistency; ch. 5 covers leakage. Avila & Ahmad, Architecting AI Software Systems, ch. 5 pp. 102–105 and ch. 6 p. 131 support store requirements, transforms and feature-store pattern. Local architecture choices above are project decisions, not textbook prescriptions. Existing baseline event policy excludes backlog; dynamic event recalculation and full fairness evaluation remain future work.
