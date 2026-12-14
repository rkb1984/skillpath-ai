# SkillPath AI

## Enterprise Competency and Learning Planning Platform

### Project Objective

Design and develop an end-to-end AI-enabled data and feature pipeline for enterprise learning, competency development, onboarding and career progression.

### Business Use Cases

1. New-hire onboarding
2. Internal promotion and career development
3. Work-stack transition and Proof of Concept assignments

### Core Capabilities

- Multi-source data ingestion
- Multi-layer data storage architecture
- Data validation and quarantine
- Privacy protection and governance
- Feature engineering and unified feature store
- Training-serving skew and data leakage prevention
- Personalized learning recommendations
- Prerequisite-aware learning scheduling
- Post-training evaluation rubrics
- Event-driven schedule recalculation
- Pipeline orchestration, versioning and observability

### Technology Stack

- Python 3.12
- Pandas
- Pydantic
- PyYAML
- Pytest
- Git
- VS Code

### Data Governance

This project uses entirely synthetic employee, competency, training and workload data. No confidential enterprise or real employee information is used.

### Project Status

Under development.

Session 1: Development environment setup completed.
- Session 2: Synthetic data generation and enterprise data
  modeling completed.

### Synthetic Dataset

- 4 employee journeys
- 20 competencies
- 5 enterprise roles
- 25 learning modules
- 25 evaluation rubric templates
- 16 prerequisite relationships
- 12 source documents
- 22 competency evidence records
- 48 weekly availability records
- 3 schedule disruption events

### Generate Synthetic Data

    python -m src.data_generation.generate_all

### Execute Integration Tests

    python -m pytest tests/test_data_generation_integration.py -v

## Session 3 – Bronze Data Ingestion

### Batch ingestion

    python -m src.ingestion.cli batch

### On-demand ingestion

    python -m src.ingestion.cli on-demand --groups master

### Simulated event ingestion

    python -m src.ingestion.cli event --event-id EVT003

### Ingestion monitoring

    python -m src.ingestion.monitor

### Ingestion integration tests

    python -m pytest tests/test_ingestion_integration.py -v

### Complete regression test suite

    python -m pytest -v

### Architecture documentation

See docs/architecture/bronze_ingestion.md.

Bronze snapshots, ingestion run records and runtime logs
are generated locally and excluded from Git version control.

## Session 4 – Data Quality and Silver Transformation

The quality layer validates complete Bronze snapshots
using executable schema contracts and cross-dataset
business rules.

### Capabilities

- Pydantic schema validation
- Referential and semantic integrity checks
- Duplicate and contradictory evidence detection
- Supported PII redaction
- Temporal evidence and document filtering
- Record-level lineage
- Privacy-aware quarantine
- Planning eligibility assessment
- Quality monitoring and reconciliation

### Execute integration tests

    python -m pytest tests/test_quality_integration.py -v

### Execute complete regression suite

    python -m pytest -v

### Quality monitoring

Set QUALITY_RUN_ID to an existing successful
quality execution identifier.

    python -m src.quality.monitor --run-id "$QUALITY_RUN_ID"

### Generated artifacts

- data/silver/runs/
- data/quarantine/runs/
- outputs/quality/

Generated artifacts are excluded from Git version control.

### Architecture documentation

See docs/architecture/data_quality_and_privacy.md.

### Known limitations

Privacy controls, role-based access control, temporal
conflict handling and distributed publication require
further production-hardening.

## Session 5 – Multi-Layer Data Storage

SkillPath AI uses specialized storage technologies
for different application workloads.

### Storage technologies

- Apache Parquet: columnar analytical datasets
- DuckDB: analytical SQL and data aggregation
- SQLite: transactional application storage
- ChromaDB: persistent evidence vector retrieval
- TF-IDF: local lexical vector representation

### Storage integration tests

Generate a successful quality run and storage
release using the Session 5 materialization steps.

Set QUALITY_RUN_ID and STORAGE_RELEASE_ID to
the corresponding successful local identifiers.

    python -m pytest tests/test_storage_integration.py -v

### Storage reconciliation

    python -m src.storage.monitor \
        --release-id "$STORAGE_RELEASE_ID" \
        --quality-run-id "$QUALITY_RUN_ID"

### Cumulative regression tests

    python -m pytest -v

### Architecture documentation

See docs/architecture/storage_architecture.md.

Generated storage releases are excluded from
Git version control and must be reproduced locally.

## Sessions 6–7 – Feature Engineering and Unified Feature Store

Session 6 publishes verified, versioned feature records; Session 7
materializes the same release into DuckDB/Parquet and SQLite, adds
release-pinned retrieval, activation and a read-only three-way audit.
The submitted Session 7 final local evidence records 304 tests passed
before and after PR #5 merged into main, 12 families, 202 records,
151 registered definitions and 34 unchanged protected artifacts.

- [Release architecture and traceability](docs/architecture/session7_release.md)
- [Feature registry reference](docs/architecture/session7_registry.md)
- [Reproducibility and closure runbook](docs/architecture/session7_runbook.md)
- [Accepted baseline audit metadata](docs/architecture/session7_baseline.json)

With the existing activated release and environment from the runbook:

    python -m src.feature_store.audit --feature-release-id "$FEATURE_RELEASE_ID"
    python -m pytest -q

Runtime artifacts are excluded from Git. Do not regenerate the accepted
release or activation marker to close Session 7. Purpose checks are not
production RBAC; feature parity is not a trained-model accuracy claim.

## Session 8 – Learning Plan and Schedule Engine

Checkpoint 8.1: [architecture and decision contracts](docs/architecture/learning_plan_engine.md), locally accepted at `4275845fdc9168890d84328d3e49aa40593044a1` (304 tests, 34 protected fingerprints unchanged).

Checkpoint 8.2: [governed planning input integration](docs/architecture/planning_inputs.md), locally accepted at `48251d139c1cbe69cc9144f0b8ba6e3e3f9115f7` (341 tests; 34 authoritative and five supplemental fingerprints unchanged; five input fingerprints recorded).

Checkpoint 8.3: [deterministic personalized learning recommendation](docs/architecture/learning_recommender.md). Locally accepted at `ec05d1b4233e5a21796d654db602ee088735dfb4` (384 tests; 19 module selections, 3 assessment requests).

Checkpoint 8.4: [governed evaluation specification](docs/architecture/evaluation.md). Locally accepted at `7f2578a00ab78799bbc354d9c753f101c4fc8bb8` (417 tests; 19 module evaluations and three diagnostic requests).

Checkpoint 8.5: [conditional finite-capacity learning scheduling](docs/architecture/learning_scheduler.md). Locally accepted at `d15edf304cf843de15b92ebe0e1a58000e9afda6` (482 tests; 90 required, 80 allocated and 10 unallocated hours). No capacity reservation or assessment results.

Checkpoint 8.6: [operational plan persistence](docs/architecture/plan_repository.md). Implementation; local acceptance pending.

### Event-driven learning schedule replanning

Checkpoint 8.7 implements validated schedule events,
employee-specific capacity overlays, explicit work evidence,
remaining-work scheduling, independent validation,
TimelineDiff and governed operational revisions.

See [Event-driven replanning architecture](docs/architecture/event_driven_replanning.md).

The integrated demonstration is available through:

    python -m scripts.demo_replanning_e2e

The demonstration requires prepared local acceptance
evidence through the EVIDENCE_DIR environment variable.

The local regression inventory is 851 tests.

## Session 8 release acceptance and measured performance

The deterministic learning-plan engine provides governed
planning inputs, personalized competency recommendations,
evaluation specifications, finite-capacity scheduling,
event-driven replanning, independent validation and
transactional approval governance.

The accepted implementation baseline contains 851 regression
tests, including 323 Checkpoint 8.7 operational tests.

Local performance benchmarking measured 52 workloads and
1520 observations on the synthetic academic dataset.

Observed median latency:

- Integrated online five-journey planning: 1.832 seconds.
- Integrated offline five-journey planning: 2.840 seconds.
- Integrated operational recalculation: 4.767-6.230 milliseconds.
- Initial event persistence: 20.828-22.016 milliseconds.
- Idempotent event replay: approximately 0.207 milliseconds.

These are sequential local measurements, not production SLAs.

Documentation:

- [Session 8 release acceptance](docs/architecture/session8_release_acceptance.md)
- [Measured learning-engine performance](docs/architecture/learning_engine_performance.md)
- [Learning-engine operational runbook](docs/architecture/learning_engine_runbook.md)
- [Event-driven replanning](docs/architecture/event_driven_replanning.md)

The benchmark utility is available as:

    python -u -m scripts.benchmark_learning_engine

The utility requires a prepared local evidence workspace.
Consult the operational runbook before executing it.

The versioned external acceptance matrix records actual
release-integration and academic-closure status.

## Privacy, RBAC and DPDP controls

The dashboard opens on a **sign-in page**. Accounts sit in a local SQLite
file as salted PBKDF2 hashes, with a lockout after 5 failed attempts. The demo
password is `auth.demo_password` in `config/privacy_policy.yaml`. Once signed
in, **Viewing as** lets you preview someone with *narrower* access (e.g. L&D
partner as a manager), and every switch is logged. Each role only gets its
own pages, journeys in its scope and the data categories it is allowed to read:

- interview notes: hiring manager and L&D partner only
- promotion committee inputs (appraisal, 360): committee only
- calendar details (why hours dropped): the employee only - others see hours

Rules live in `config/privacy_policy.yaml` (including the DPDP processing
register). The **Privacy & Access** page shows the access matrix, the
records each role can open, the register, employee rights requests and
the access audit log (privacy officer only). The quality gate now also
masks Aadhaar and PAN alongside email and phone.

    python -m src.governance.identity seed          # optional: create accounts up front
    python -m pytest tests/test_access_policy.py tests/test_identity.py tests/dashboard/test_privacy_access.py -q

Details: [docs/architecture/privacy_rbac_dpdp.md](docs/architecture/privacy_rbac_dpdp.md)

## Fairness parity and drift triggers

The **Fairness & Drift** page (L&D partner and privacy officer) shows the
fairness and drift checks, and the same evidence is written by a script:

- **Fairness:** shift type and leave reasons never reach the recommender.
  Re-running it with leave weeks zeroed or a 1.5 h/week rotation gives an
  identical decision (6/6 checks on the demo run). Cohort parity for DAY vs
  ROTATIONAL and leave vs no leave uses the four-fifths band. Raw allocation
  gaps caused by fewer available hours are flagged to the manager, not
  scored against the employee.
- **Drift:** continual-learning triggers for feature-release drift (the
  existing `compare_releases`), evolving JDs, promotion-bar changes, new
  tech stacks in PoC briefs or JDs, recurring schedule slippage and stale
  evidence. `data/scenarios/drift_scenario.json` is a what-if overlay that
  shows the JD and new-stack triggers without touching the four cases.

    python -m scripts.run_fairness_drift_report --run "$DEMO_RUN" --output fairness_drift.json
    python -m pytest tests/test_fairness_drift.py -q

Details: [docs/architecture/fairness_and_drift.md](docs/architecture/fairness_and_drift.md)
