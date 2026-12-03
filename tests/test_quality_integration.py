
"""
SkillPath AI - Session 4 Integration Tests.

Tests cover:
- Bronze-to-Silver transformation
- Schema validation
- Referential integrity
- Contradictory evidence
- Privacy scrubbing
- Temporal eligibility
- Record-level quarantine
- Planning eligibility
- Critical master-data failure handling
- Data reconciliation

All tests use isolated temporary directories.
"""

import json
import shutil

from datetime import datetime

import pytest

from pydantic import ValidationError

from src.data_generation.common import (
    PROJECT_ROOT,
    AS_OF_DATE,
)

from src.ingestion.pipeline import (
    BronzeIngestionPipeline,
)

from src.quality.pipeline import (
    QualityPipeline,
)

from src.quality.snapshot import (
    SnapshotError,
)

from src.quality.rules import (
    MasterDataError,
)

from src.quality.schemas import (
    SkillEvidence,
)

from src.quality.privacy import (
    scrub_text,
    scrub_record,
)


# ============================================================
# 1. TEST ENVIRONMENT AND HELPER FUNCTIONS
# ============================================================

@pytest.fixture
def environment(tmp_path):

    """
    Create an isolated environment for each test.
    """

    source = tmp_path / "source"
    bronze = tmp_path / "bronze"
    silver = tmp_path / "silver"
    quarantine = tmp_path / "quarantine"
    reports = tmp_path / "reports"

    registry = (
        PROJECT_ROOT
        / "config"
        / "source_registry.yaml"
    )

    shutil.copytree(
        PROJECT_ROOT / "data" / "source",
        source,
    )

    ingestion = BronzeIngestionPipeline(
        source_root=source,
        bronze_root=bronze,
        registry_path=registry,
        log_path=(
            tmp_path
            / "logs"
            / "ingestion.jsonl"
        ),
    )

    quality = QualityPipeline(
        bronze_root=bronze,
        silver_root=silver,
        quarantine_root=quarantine,
        report_root=reports,
        registry_path=registry,
    )

    yield {
        "source": source,
        "bronze": bronze,
        "silver": silver,
        "quarantine": quarantine,
        "reports": reports,
        "ingestion": ingestion,
        "quality": quality,
    }

    # Close logger handlers after each test.

    for handler in list(
        ingestion.logger.handlers
    ):

        ingestion.logger.removeHandler(handler)

        handler.close()


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def save_json(path, records):

    path.write_text(
        json.dumps(
            records,
            indent=2,
            ensure_ascii=False,
        ) + "\n",
        encoding="utf-8",
    )


def run_quality(environment):

    """
    Ingest the current temporary source data and
    execute the quality pipeline.
    """

    ingestion_result = (
        environment["ingestion"].run(
            mode="batch"
        )
    )

    return environment["quality"].run(
        snapshot_id=ingestion_result[
            "snapshot_id"
        ]
    )


@pytest.fixture
def baseline(environment):

    """
    Execute the standard quality pipeline.
    """

    return run_quality(environment)


def silver_path(environment, result):

    return (
        environment["silver"]
        / "runs"
        / result["quality_run_id"]
    )


def quarantine_path(environment, result):

    return (
        environment["quarantine"]
        / "runs"
        / result["quality_run_id"]
    )


def rejected_records(environment, result):

    return read_json(
        quarantine_path(
            environment,
            result,
        )
        / "rejected_records.json"
    )


def planning_lookup(environment, result):

    records = read_json(
        silver_path(
            environment,
            result,
        )
        / "planning_status.json"
    )

    return {
        row["journey_id"]: row
        for row in records
    }


def assert_no_silver_publication(environment):

    directory = (
        environment["silver"] / "runs"
    )

    assert (
        not directory.exists()
        or not any(directory.iterdir())
    )


# ============================================================
# 2. BASELINE PIPELINE AND RECONCILIATION
# ============================================================

def test_quality_pipeline_success(baseline):

    assert baseline["status"] == "SUCCESS"

    assert baseline["quality_run_id"].startswith(
        "QUALITY_"
    )

    assert baseline["bronze_snapshot_id"].startswith(
        "SNAP_"
    )

    assert baseline["quality_version"] == "1.0.1"


def test_baseline_record_reconciliation(baseline):

    assert baseline[
        "input_structured_records"
    ] == 241

    assert baseline[
        "accepted_records"
    ] == 235

    assert baseline[
        "quarantined_records"
    ] == 4

    assert baseline[
        "deferred_records"
    ] == 2

    assert (

        baseline["input_structured_records"]

        == baseline["accepted_records"]

        + baseline["quarantined_records"]

        + baseline["deferred_records"]

    )


def test_baseline_acceptance_rate(baseline):

    assert baseline[
        "accepted_rate_pct"
    ] == pytest.approx(97.51)


def test_silver_output_inventory(
    environment,
    baseline,
):

    directory = silver_path(
        environment,
        baseline,
    )

    structured_outputs = [

        path

        for path in directory.rglob("*.json")

        if path.parent.name in {
            "master",
            "evidence",
            "schedules",
        }

    ]

    assert len(structured_outputs) == 15

    assert (
        directory / "planning_status.json"
    ).is_file()

    assert (
        directory / "selected_versions.json"
    ).is_file()

    assert (
        directory / "deferred_records.json"
    ).is_file()

    documents = list(
        (directory / "documents").glob("*.txt")
    )

    assert len(documents) == 11


# ============================================================
# 3. SCHEMA AND BUSINESS VALIDATION
# ============================================================

def test_invalid_proficiency_schema(environment):

    rows = read_json(
        environment["source"]
        / "evidence/skill_evidence.json"
    )

    record = next(
        row for row in rows
        if row["evidence_id"] == "EV019"
    )

    with pytest.raises(ValidationError):

        SkillEvidence.model_validate(record)


def test_missing_jd_version_quarantined(
    environment,
    baseline,
):

    rejected = rejected_records(
        environment,
        baseline,
    )

    record = next(
        row for row in rejected
        if row["record_id"] == "J004"
    )

    assert "DQ002" in record["rule_ids"]


def test_invalid_proficiency_quarantined(
    environment,
    baseline,
):

    rejected = rejected_records(
        environment,
        baseline,
    )

    record = next(
        row for row in rejected
        if row["record_id"] == "EV019"
    )

    assert "DQ003" in record["rule_ids"]


def test_invalid_confidence_quarantined(
    environment,
    baseline,
):

    rejected = rejected_records(
        environment,
        baseline,
    )

    record = next(
        row for row in rejected
        if row["record_id"] == "EV020"
    )

    assert "DQ012" in record["rule_ids"]


def test_unknown_skill_quarantined(
    environment,
    baseline,
):

    rejected = rejected_records(
        environment,
        baseline,
    )

    record = next(
        row for row in rejected
        if row["record_id"] == "EV021"
    )

    assert "DQ005" in record["rule_ids"]


def test_conflicting_evidence_detected(
    environment,
    baseline,
):

    rejected = rejected_records(
        environment,
        baseline,
    )

    conflicts = {

        row["record_id"]

        for row in rejected

        if "DQ008" in row["rule_ids"]

    }

    assert conflicts == {
        "EV019",
        "EV020",
    }


# ============================================================
# 4. UNKNOWN VALUES AND HUMAN APPROVAL
# ============================================================

def test_unknown_proficiency_preserved(
    environment,
    baseline,
):

    evidence = read_json(
        silver_path(environment, baseline)
        / "evidence/skill_evidence.json"
    )

    lookup = {
        row["evidence_id"]: row
        for row in evidence
    }

    assert lookup["EV006"][
        "proficiency_level"
    ] is None

    assert lookup["EV018"][
        "proficiency_level"
    ] is None

    assert lookup["EV016"][
        "proficiency_level"
    ] == 0


def test_pending_requirements_preserved(
    environment,
    baseline,
):

    requirements = read_json(
        silver_path(environment, baseline)
        / "evidence/additional_requirements.json"
    )

    assert len(requirements) == 2

    assert all(

        row["review_status"] == "PENDING"

        for row in requirements

    )

    # Three pending evidence observations and
    # two pending additional requirements.

    assert baseline[
        "pending_review_records"
    ] == 5


# ============================================================
# 5. TEMPORAL VALIDATION
# ============================================================

def test_future_evidence_deferred(
    environment,
    baseline,
):

    directory = silver_path(
        environment,
        baseline,
    )

    evidence = read_json(
        directory
        / "evidence/skill_evidence.json"
    )

    assert "EV022" not in {

        row["evidence_id"]
        for row in evidence

    }

    deferred = read_json(
        directory / "deferred_records.json"
    )

    assert any(

        row["record_id"] == "EV022"

        and "DQ014" in row["rule_ids"]

        for row in deferred

    )


def test_future_document_not_published(
    environment,
    baseline,
):

    directory = silver_path(
        environment,
        baseline,
    )

    assert not (
        directory / "documents/DOC012.txt"
    ).exists()

    metadata = read_json(
        directory
        / "evidence/source_documents.json"
    )

    assert "DOC012" not in {

        row["source_id"]
        for row in metadata

    }

    deferred = read_json(
        directory / "deferred_records.json"
    )

    assert {

        row["record_id"]

        for row in deferred

    } == {
        "EV022",
        "DOC012",
    }


def test_published_evidence_respects_cutoff(
    environment,
    baseline,
):

    cutoff = datetime.fromisoformat(
        baseline["decision_cutoff"]
    )

    directory = silver_path(
        environment,
        baseline,
    )

    for filename in [

        "evidence/skill_evidence.json",

        "evidence/source_documents.json",

        "evidence/additional_requirements.json",

    ]:

        for row in read_json(
            directory / filename
        ):

            assert datetime.fromisoformat(
                row["effective_at"]
            ) <= cutoff

            assert datetime.fromisoformat(
                row["available_at"]
            ) <= cutoff


# ============================================================
# 6. PRIVACY VALIDATION
# ============================================================

def test_email_redaction():

    text = "Contact employee004@example.invalid"

    clean, findings = scrub_text(text)

    assert (
        "employee004@example.invalid"
        not in clean
    )

    assert "[REDACTED_EMAIL]" in clean

    assert findings == {
        "EMAIL": 1
    }


def test_phone_redaction_preserves_metadata():

    record = {

        "employee_id": "EMP001",

        "available_at":
            "2026-12-07T09:00:00+05:30",

        "evidence_text":
            "Synthetic contact: +91 99999 00000",

    }

    clean, findings = scrub_record(record)

    assert clean["employee_id"] == "EMP001"

    assert clean["available_at"] == record[
        "available_at"
    ]

    assert (
        "[REDACTED_PHONE]"
        in clean["evidence_text"]
    )

    assert findings == {
        "PHONE": 1
    }


def test_silver_document_privacy(
    environment,
    baseline,
):

    directory = silver_path(
        environment,
        baseline,
    )

    original = (

        environment["bronze"]

        / "snapshots"

        / baseline["bronze_snapshot_id"]

        / "raw/documents/DOC011.txt"

    ).read_text(encoding="utf-8")

    clean = (

        directory

        / "documents/DOC011.txt"

    ).read_text(encoding="utf-8")

    assert (
        "employee004@example.invalid"
        in original
    )

    assert (
        "employee004@example.invalid"
        not in clean
    )

    assert "[REDACTED_EMAIL]" in clean

    assert baseline[
        "privacy_redactions"
    ].get("EMAIL", 0) >= 1


def test_quarantine_does_not_copy_raw_payload(
    environment,
    baseline,
):

    path = (

        quarantine_path(
            environment,
            baseline,
        )

        / "rejected_records.json"

    )

    content = path.read_text(
        encoding="utf-8"
    )

    assert (
        "employee004@example.invalid"
        not in content
    )

    records = json.loads(content)

    for record in records:

        assert "evidence_text" not in record

        assert "proficiency_level" not in record

        assert "confidence" not in record

        assert "bronze_snapshot_id" in record

        assert "source_record_number" in record


# ============================================================
# 7. PROVENANCE AND RECORD-LEVEL LINEAGE
# ============================================================

def test_silver_lineage_points_to_bronze(
    environment,
    baseline,
):

    silver = silver_path(
        environment,
        baseline,
    )

    bronze = (

        environment["bronze"]

        / "snapshots"

        / baseline["bronze_snapshot_id"]

        / "raw"

    )

    evidence = read_json(
        silver / "evidence/skill_evidence.json"
    )

    for row in evidence:

        lineage = row["_lineage"]

        assert lineage[
            "bronze_snapshot_id"
        ] == baseline["bronze_snapshot_id"]

        source_records = read_json(

            bronze / lineage["source_path"]

        )

        source_index = (

            lineage["source_record_number"] - 1

        )

        original = source_records[
            source_index
        ]

        assert original[
            "evidence_id"
        ] == row["evidence_id"]


def test_invalid_document_provenance(
    environment,
):

    path = (

        environment["source"]

        / "evidence/skill_evidence.json"

    )

    records = read_json(path)

    for row in records:

        if row["evidence_id"] == "EV003":

            row["source_id"] = "DOC999"

    save_json(path, records)

    result = run_quality(environment)

    rejected = rejected_records(
        environment,
        result,
    )

    assert any(

        row["record_id"] == "EV003"

        and "DQ017" in row["rule_ids"]

        for row in rejected

    )


# ============================================================
# 8. PLANNING ELIGIBILITY AND EVENTS
# ============================================================

def test_employee_planning_eligibility(
    environment,
    baseline,
):

    lookup = planning_lookup(
        environment,
        baseline,
    )

    for journey_id in [
        "J001",
        "J002",
        "J003",
    ]:

        assert lookup[journey_id][
            "planning_status"
        ] == "READY_FOR_REVIEW"

    assert lookup["J004"][
        "planning_status"
    ] == "BLOCKED"

    assert "INVALID_JOURNEY" in lookup[
        "J004"
    ]["reason_codes"]


def test_missing_availability_blocks_planning(
    environment,
):

    import csv

    path = (

        environment["source"]

        / "schedules/availability.csv"

    )

    with path.open(
        newline="",
        encoding="utf-8",
    ) as file:

        reader = csv.DictReader(file)

        fields = reader.fieldnames

        records = [

            row

            for row in reader

            if not (

                row["employee_id"] == "EMP001"

                and row["week_number"] == "1"

            )

        ]

    with path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields,
        )

        writer.writeheader()

        writer.writerows(records)

    result = run_quality(environment)

    lookup = planning_lookup(
        environment,
        result,
    )

    assert lookup["J001"][
        "planning_status"
    ] == "BLOCKED"

    assert "MISSING_AVAILABILITY" in lookup[
        "J001"
    ]["reason_codes"]

    assert 1 in lookup["J001"][
        "missing_weeks"
    ]

    assert lookup["J002"][
        "planning_status"
    ] == "READY_FOR_REVIEW"


def test_schedule_events_not_applied_to_baseline(
    environment,
    baseline,
):

    directory = silver_path(
        environment,
        baseline,
    )

    availability = read_json(
        directory
        / "schedules/availability.json"
    )

    backlog = read_json(
        directory
        / "schedules/event_backlog.json"
    )

    assert len(backlog) == 3

    assert sum(

        row["learning_hours"]

        for row in availability

    ) == pytest.approx(312.0)

    poc_capacity = sum(

        row["learning_hours"]

        for row in availability

        if row["employee_id"] == "EMP003"

        and row["week_number"] <= 6

    )

    assert poc_capacity == pytest.approx(36.0)


# ============================================================
# 9. DUPLICATE AND SEMANTIC VALIDATION
# ============================================================

def test_duplicate_evidence_quarantined(
    environment,
):

    path = (

        environment["source"]

        / "evidence/skill_evidence.json"

    )

    records = read_json(path)

    duplicate = next(

        row

        for row in records

        if row["evidence_id"] == "EV003"

    )

    records.append(duplicate.copy())

    save_json(path, records)

    result = run_quality(environment)

    rejected = rejected_records(
        environment,
        result,
    )

    duplicates = [

        row

        for row in rejected

        if row["record_id"] == "EV003"

        and "DQ010" in row["rule_ids"]

    ]

    assert len(duplicates) == 2

    accepted = read_json(

        silver_path(environment, result)

        / "evidence/skill_evidence.json"

    )

    assert not any(

        row["evidence_id"] == "EV003"

        for row in accepted

    )


def test_skill_name_mismatch_quarantined(
    environment,
):

    path = (

        environment["source"]

        / "evidence/skill_evidence.json"

    )

    records = read_json(path)

    for row in records:

        if row["evidence_id"] == "EV003":

            row["skill_name"] = "Python"

    save_json(path, records)

    result = run_quality(environment)

    rejected = rejected_records(
        environment,
        result,
    )

    assert any(

        row["record_id"] == "EV003"

        and "DQ011" in row["rule_ids"]

        for row in rejected

    )


def test_invalid_temporal_relationship(
    environment,
):

    path = (

        environment["source"]

        / "evidence/skill_evidence.json"

    )

    records = read_json(path)

    for row in records:

        if row["evidence_id"] == "EV003":

            row["available_at"] = (
                "2020-01-01T09:00:00+05:30"
            )

    save_json(path, records)

    result = run_quality(environment)

    rejected = rejected_records(
        environment,
        result,
    )

    assert any(

        row["record_id"] == "EV003"

        and "DQ013" in row["rule_ids"]

        for row in rejected

    )


# ============================================================
# 10. CRITICAL MASTER-DATA FAILURES
# ============================================================

def test_circular_prerequisites_stop_publication(
    environment,
):

    path = (

        environment["source"]

        / "master/module_prerequisites.csv"

    )

    with path.open(
        "a",
        encoding="utf-8",
    ) as file:

        # Existing dependency: M002 requires M001.
        # Add the reverse dependency.

        file.write("M001,M002\n")

    with pytest.raises(
        MasterDataError,
        match="DQ006",
    ):

        run_quality(environment)

    assert_no_silver_publication(environment)

    reports = list(

        environment["reports"].glob("*.json")

    )

    assert len(reports) == 1

    assert read_json(reports[0])[
        "status"
    ] == "FAILED"


def test_inactive_rubric_stops_publication(
    environment,
):

    path = (

        environment["source"]

        / "master/rubrics.json"

    )

    records = read_json(path)

    for row in records:

        if row["rubric_id"] == "R_M001":

            row["status"] = "INACTIVE"

    save_json(path, records)

    with pytest.raises(
        MasterDataError,
        match="DQ015",
    ):

        run_quality(environment)

    assert_no_silver_publication(environment)


def test_outdated_jd_version_blocks_journey(
    environment,
):

    import csv

    jd_path = (

        environment["source"]

        / "master/job_descriptions.json"

    )

    descriptions = read_json(jd_path)

    original = next(

        row

        for row in descriptions

        if row["role_id"] == "ROLE_ANALYST"

    )

    newer = original.copy()

    newer["jd_id"] = (
        "JD_ROLE_ANALYST_V2"
    )

    newer["jd_version"] = "2.0"

    newer["effective_from"] = "2026-12-01"

    newer["available_at"] = (
        "2026-12-01T09:00:00+05:30"
    )

    descriptions.append(newer)

    save_json(jd_path, descriptions)

    # Keep the authoritative role-skill matrix
    # consistent with the new JD version.

    matrix_path = (

        environment["source"]

        / "master/role_skills.csv"

    )

    with matrix_path.open(
        newline="",
        encoding="utf-8",
    ) as file:

        reader = csv.DictReader(file)

        fields = reader.fieldnames

        matrix = list(reader)

    new_rows = [

        {

            **row,

            "jd_version": "2.0",

            "effective_from": "2026-12-01",

        }

        for row in matrix

        if row["role_id"] == "ROLE_ANALYST"

        and row["jd_version"] == "1.0"

    ]

    with matrix_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        writer = csv.DictWriter(

            file,

            fieldnames=fields,

        )

        writer.writeheader()

        writer.writerows(matrix + new_rows)

    result = run_quality(environment)

    rejected = rejected_records(
        environment,
        result,
    )

    assert any(

        row["record_id"] == "J001"

        and "DQ002" in row["rule_ids"]

        for row in rejected

    )

    lookup = planning_lookup(
        environment,
        result,
    )

    assert lookup["J001"][
        "planning_status"
    ] == "BLOCKED"


# ============================================================
# 11. BRONZE SNAPSHOT PROTECTION
# ============================================================

def test_corrupted_bronze_snapshot_rejected(
    environment,
):

    result = environment["ingestion"].run()

    snapshot = (

        environment["bronze"]

        / "snapshots"

        / result["snapshot_id"]

    )

    path = (
        snapshot / "raw/master/employees.csv"
    )

    path.write_bytes(
        path.read_bytes()
        + b"\nCORRUPTED\n"
    )

    with pytest.raises(SnapshotError):

        environment["quality"].run(
            snapshot_id=result["snapshot_id"]
        )

    assert_no_silver_publication(environment)


def test_partial_bronze_snapshot_rejected(
    environment,
):

    result = environment["ingestion"].run(

        mode="on-demand",

        groups=["master"],

    )

    with pytest.raises(SnapshotError):

        environment["quality"].run(
            snapshot_id=result["snapshot_id"]
        )

    assert_no_silver_publication(environment)

# Session 6.1: point-in-time conflict regression.
@pytest.mark.parametrize("available_at, expected_conflict", [
    ("2026-12-07T09:00:01+05:30", False),
    ("2026-12-07T03:30:00+00:00", True),
    ("2026-12-07T08:59:59+05:30", True),
])
def test_late_arriving_conflicting_evidence(
    environment, available_at, expected_conflict
):
    path = environment["source"] / "evidence/skill_evidence.json"
    rows = read_json(path)
    original = next(r for r in rows if r["evidence_id"] == "EV002")
    late = next(r for r in rows if r["evidence_id"] == "EV001")
    late.update(proficiency_level=4, effective_at=original["effective_at"],
                available_at=available_at, review_status="APPROVED")
    save_json(path, rows)
    # Preserve the existing strict evidence/document provenance contract.
    documents_path = environment["source"] / "evidence/source_documents.json"
    documents = read_json(documents_path)
    document = next(d for d in documents if d["source_id"] == late["source_id"])
    document.update(effective_at=late["effective_at"], available_at=available_at)
    save_json(documents_path, documents)
    result = run_quality(environment)
    directory = silver_path(environment, result)
    accepted = {r["evidence_id"] for r in read_json(
        directory / "evidence/skill_evidence.json")}
    rejected = {r["record_id"]: r["rule_ids"] for r in
                rejected_records(environment, result)}
    deferred = {r["record_id"] for r in read_json(
        directory / "deferred_records.json")}
    if expected_conflict:
        assert "DQ008" in rejected["EV002"]
        assert "DQ008" in rejected["EV001"]
        assert not {"EV002", "EV001"} & accepted
        assert "EV001" not in deferred
    else:
        assert "EV002" in accepted
        assert "EV002" not in rejected
        assert "EV001" in deferred
        assert "EV001" not in rejected
    assert result["input_structured_records"] == 241
    assert result["accepted_records"] + result["quarantined_records"] + result["deferred_records"] == 241


@pytest.mark.parametrize("effective_at, available_at", [
    ("2026-12-08T09:00:00+05:30", "2026-12-08T10:00:00+05:30"),
    ("2026-11-20T14:00:00+05:30", "invalid"),
    ("2026-11-20T14:00:00+05:30", "2026-11-20T16:00:00"),
    ("2026-11-20T14:00:00+05:30", "2026-11-20T13:00:00+05:30"),
])
def test_temporally_ineligible_conflict_candidates(effective_at, available_at):
    from src.quality.rules import conflicting_evidence_indices
    first = dict(employee_id="EMP001", skill_id="SK001",
                 effective_at=effective_at, available_at=available_at,
                 proficiency_level=2)
    second = dict(first, proficiency_level=4)
    cutoff = datetime.fromisoformat("2026-12-07T09:00:00+05:30")
    assert conflicting_evidence_indices([first, second], cutoff) == set()


@pytest.mark.parametrize("version, supported", [
    ("1.0.0", True), ("1.0.1", True), ("9.0.0", False),
])
def test_storage_loader_quality_version_compatibility(environment, baseline, version, supported):
    from src.storage.silver_loader import SilverLoader
    run_id = baseline["quality_run_id"]
    report_path = environment["reports"] / f"{run_id}.json"
    report = read_json(report_path)
    report["quality_version"] = version
    save_json(report_path, report)
    loader = SilverLoader(environment["silver"], environment["reports"])
    if supported:
        bundle = loader.load(run_id)
        assert bundle["report"]["quality_version"] == version
        assert len(bundle["datasets"]["skill_evidence"]) == 18
    else:
        with pytest.raises(ValueError, match="Unsupported quality contract version"):
            loader.load(run_id)
