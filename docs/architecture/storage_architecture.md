# SkillPath AI – Multi-Layer Data Storage Architecture

## 1. Purpose

The storage layer provides specialized data-access capabilities for analytical processing, transactional application state and evidence retrieval.

It consumes validated Silver datasets rather than uncontrolled raw source information.

The storage layer supports subsequent competency feature engineering, learning recommendations, capacity-constrained scheduling and event-driven replanning.

## 2. Architectural approach

SkillPath AI adopts a polyglot persistence architecture.

Apache Parquet and DuckDB provide analytical storage and processing.

SQLite provides relational transactional storage.

ChromaDB provides persistent vector indexing and metadata-filtered document retrieval.

Each technology is selected according to the workload it supports.

## 3. Data consumption contract

Storage materialization consumes an explicitly selected successful Silver quality run.

The decision cutoff, Bronze snapshot identifier, quality run identifier and applicable processing versions form the lineage context of the storage release.

Incomplete or unsuccessful quality runs must not be used as baseline inputs.

## 4. Analytical storage

Validated structured datasets are materialized into Parquet files and made available through DuckDB.

The analytical layer supports SQL joins, aggregations, competency reporting, learning capacity analysis and subsequent offline feature engineering.

The baseline comprises 15 structured datasets containing 235 accepted records.

Unknown competency values remain null rather than being converted into zero proficiency.

## 5. Transactional storage

SQLite provides local relational application storage.

The transactional layer establishes the foundation for subsequent learning plan persistence, approval state, application metadata and online feature serving.

Primary keys and applicable foreign-key constraints support relational integrity.

SQLite is selected for the functional prototype because it does not require a dedicated database server.

The proposed enterprise deployment may use PostgreSQL or an equivalent managed relational database when concurrency and distributed access requirements increase.

## 6. Vector storage

ChromaDB provides persistent vector indexing of sanitized evidence documents.

The vector representation uses TF-IDF as a lightweight and reproducible lexical retrieval baseline.

TF-IDF does not provide the conceptual understanding of a neural semantic embedding model.

The baseline includes 11 eligible source documents. Future assessment DOC012 is excluded from baseline retrieval.

Document metadata associates indexed content with its source and employee identifiers.

Employee metadata filters support scoped retrieval. Application-level authentication and authorization must additionally enforce the permitted employee scope.

## 7. Temporal integrity

Storage materialization preserves the decision-time context established in the Silver quality layer.

Future competency evidence and future assessment documents must not enter the baseline analytical or retrieval datasets.

Schedule disruption events are retained separately from baseline learning availability.

Historical JD and rubric versions require controlled downstream version selection.

## 8. Privacy and governance

Only sanitized Silver documents should enter the vector index.

Original raw employee evidence remains in Bronze storage.

Known synthetic email addresses are excluded from published Silver and indexed content.

Metadata filtering and privacy scrubbing provide foundational safeguards, but do not constitute comprehensive anonymization or access-control enforcement.

## 9. Source lineage and release versioning

A storage release is associated with a successful quality run and its original Bronze snapshot.

Storage release metadata should retain processing versions, timestamps, relevant checksums and embedding configuration.

The same release context should be used across analytical, transactional and vector consumers.

## 10. Reconciliation

Independent storage integration tests compare the materialized Parquet and DuckDB datasets against validated Silver records.

Evidence identifiers are compared across storage representations.

SQLite structural integrity and declared foreign-key relationships are checked independently.

Vector tests verify source document coverage, employee ownership, embedding dimensional consistency and exclusion of the known future and PII fixtures.

## 11. Expected baseline metrics

- Accepted structured records: 235
- Structured datasets: 15
- Eligible source documents: 11
- Approved numerical evidence observations: 15
- Pending additional requirements: 2
- Baseline learning capacity: 312 hours
- Schedule events: 3
- Employee journeys ready for further review: 3
- Blocked employee journeys: 1

These baseline values are derived from the previously verified synthetic data and quality execution. Actual storage results must be independently verified.

## 12. Architectural decisions

ADR-015: Adopt specialized analytical, transactional and vector storage technologies.

ADR-016: Use Apache Parquet as a portable analytical data representation.

ADR-017: Use DuckDB for local analytical SQL.

ADR-018: Use SQLite as the prototype transactional data store.

ADR-019: Use ChromaDB for persistent evidence vector indexing.

ADR-020: Use TF-IDF as the initial local vector retrieval baseline.

ADR-021: Preserve the explicit Silver quality-run context across storage materialization.

ADR-022: Independently reconcile materialized storage artifacts against validated source datasets.

## 13. Testing strategy

The Session 5 storage tests inspect a completed local storage release without modifying its analytical or transactional databases.

Vector database verification operates on a temporary copy of the persistent index.

The new test suite contains 32 tests covering storage inventory, record reconciliation, analytical queries, transactional integrity, document coverage, scoped retrieval, privacy and temporal integrity.

The expected cumulative regression suite contains 101 tests.

The tests require a selected successful quality run and materialized storage release.

## 14. Known limitations

The current architecture targets a small, local functional prototype rather than an enterprise-scale distributed deployment.

Cross-database distributed transactions, concurrent writer coordination and high availability are not established by the artifact-level tests.

TF-IDF retrieval is lexical rather than deeply semantic.

Metadata filtering is not equivalent to enforced RBAC.

The storage tests do not independently verify application query-vector generation, retrieval relevance, pipeline rollback or every failure-publication scenario.

The analytical and vector layers require downstream version-selection controls to prevent temporal leakage.

The feature registry, offline feature materialization and online feature serving interfaces will be developed in subsequent sessions.

## 15. Downstream integration

Session 6 will use validated analytical datasets to derive reusable competency and learning-planning features.

Session 7 will establish offline and online feature-serving consistency.

The recommendation and scheduling services will consume governed features and authorized retrieval results rather than accessing uncontrolled raw data.