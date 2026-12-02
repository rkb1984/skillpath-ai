# SkillPath AI – Bronze Data Ingestion Architecture

## 1. Purpose

The ingestion layer provides a controlled entry point for heterogeneous enterprise data sources supporting employee onboarding, internal promotion and temporary PoC assignments.

The system preserves source data before downstream validation, transformation and feature engineering.

## 2. Source systems

The prototype simulates enterprise HR, learning management, recruitment, performance management, project management and workforce scheduling systems using synthetic CSV, JSON and text files.

The source registry defines four logical source groups:

- Master data: 10 files
- Competency evidence and document metadata: 3 files
- Unstructured source documents: 12 files
- Workforce schedules and disruption events: 2 files

The complete batch dataset comprises 27 registered source files.

## 3. Ingestion modes

### Batch ingestion

Processes all required registered source files in a single ingestion execution.

### On-demand ingestion

Processes explicitly selected source groups without replacing previously stored snapshots.

### Event ingestion

Simulates receiving an individual schedule disruption event through a command-line adapter. The selected event is serialized into a standalone JSON message and stored with provenance identifying the original source container.

A continuously running event broker and downstream event application mechanism are outside the current implementation scope.

## 4. Bronze storage

Bronze snapshots preserve the original bytes of ordinary source files, together with ingestion manifests.

Source records are not corrected, filtered or normalized during file ingestion.

Intentionally malformed source records are retained for subsequent quality-gate testing.

Snapshots are written to temporary staging directories and published using a directory rename on the same filesystem.

## 5. Versioning and provenance

Every ingested file has a SHA-256 content checksum.

A canonical dataset descriptor contains the source registry version, dataset version, selected source groups, file paths and file metadata.

The snapshot identifier is derived from the SHA-256 hash of this descriptor.

Each ingestion execution receives a separate UUID-based run identifier.

Snapshot manifests record source paths, source systems, source groups, file formats, file sizes, checksums and snapshot creation timestamps.

## 6. Idempotency

When an identical dataset descriptor is received, the ingestion pipeline verifies and reuses the existing snapshot.

It does not create an additional copy of an equivalent snapshot.

Each execution attempt still generates a separate run record for auditability.

Snapshot-level content deduplication does not guarantee exactly-once business event processing.

## 7. Failure handling

Required files must exist before successful batch ingestion.

Transient source-read errors receive bounded retries.

Persistent missing-file and permission errors terminate the execution.

Temporary staging files are cleaned up when handled publication failures occur.

An existing snapshot with invalid contents is not silently reused.

Failed ingestion runs are recorded separately from successful snapshots.

## 8. Security and privacy

Source paths are restricted to the authorized source directory.

File extensions and maximum file sizes are controlled through the source registry.

Structured logs do not intentionally include raw employee evidence contents or credentials.

Bronze storage may contain sensitive information in a production deployment and must therefore be protected through access controls, encryption, retention policies and audit mechanisms.

PII scrubbing and record-level privacy controls will be implemented in the subsequent quality-processing layer.

All current source information is synthetic.

## 9. Observability

Structured JSONL logs capture ingestion initiation, source reads, snapshot creation, snapshot reuse, failures and execution completion.

Run reports provide execution timestamps, status, processing duration and snapshot references.

A monitoring utility summarizes ingestion counts, successful and failed runs, snapshot reuse, stored file counts and average execution duration.

## 10. Automated verification

Integration tests cover:

- Source registry and file discovery
- Byte-level raw data preservation
- Source provenance
- Preservation of malformed fixtures
- Snapshot idempotency
- Dataset version changes
- On-demand ingestion
- Simulated event ingestion and duplicate delivery
- Missing-file and invalid-event failure handling
- Snapshot corruption detection
- Path traversal protection
- Temporary staging cleanup
- Structured logging

The tests use isolated temporary directories to avoid modifying development datasets.

## 11. Architectural decisions

ADR-001: Use a configuration-driven source registry.

ADR-002: Preserve original source bytes in Bronze storage.

ADR-003: Use SHA-256 content-addressed snapshot identifiers.

ADR-004: Separate immutable-by-convention data snapshots from operational run records.

ADR-005: Publish completed snapshots using temporary staging.

ADR-006: Use local filesystem storage and ordinary Python orchestration for the functional prototype.

## 12. Known limitations

The implementation assumes sequential execution by a single writer. It does not provide distributed locking, concurrent ingestion coordination or crash-durable transactional publication.

Source systems are assumed not to modify files during batch ingestion.

Snapshot immutability is a pipeline convention supported by integrity verification, not an enforced write-once storage policy.

Source file contents are currently held in memory during ingestion. Larger production workloads would require streaming, aggregate size limits or distributed processing.

Run record persistence depends on the availability of the local filesystem.

Event ingestion is a simulated replay mechanism rather than a live message broker.

The registry uses an explicit document inventory instead of dynamic upstream document discovery.

File-level deduplication across distinct snapshots is not implemented.

Schema validation, PII scrubbing, record-level quarantine, temporal feature filtering, analytical storage and learning recommendations are implemented in subsequent development sessions.