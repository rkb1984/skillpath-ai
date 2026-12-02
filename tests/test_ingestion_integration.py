
"""
SkillPath AI - Session 3 Ingestion Integration Tests.

Tests use isolated temporary directories.
"""

import json
import shutil

from pathlib import Path

import pytest

from src.data_generation.common import PROJECT_ROOT

from src.ingestion.pipeline import (
    BronzeIngestionPipeline,
)

from src.ingestion.utils import (
    sha256_bytes,
    safe_path,
)

from src.ingestion.source_registry import (
    load_registry,
    discover_sources,
)


# ============================================================
# 1. SHARED TEST FIXTURE
# ============================================================

@pytest.fixture
def environment(tmp_path):

    source = tmp_path / "source"
    bronze = tmp_path / "bronze"

    registry = (
        PROJECT_ROOT
        / "config"
        / "source_registry.yaml"
    )

    log_path = (
        tmp_path
        / "logs"
        / "ingestion.jsonl"
    )

    shutil.copytree(
        PROJECT_ROOT / "data" / "source",
        source,
    )

    pipeline = BronzeIngestionPipeline(
        source_root=source,
        bronze_root=bronze,
        registry_path=registry,
        log_path=log_path,
    )

    yield {
        "source": source,
        "bronze": bronze,
        "registry": registry,
        "log_path": log_path,
        "pipeline": pipeline,
    }

    # Release logger file handles after each test.
    for handler in list(pipeline.logger.handlers):

        pipeline.logger.removeHandler(handler)

        handler.close()


def snapshot_count(environment):

    return len([
        path
        for path in (
            environment["bronze"] / "snapshots"
        ).iterdir()
        if path.is_dir()
    ])


def run_records(environment):

    return [
        json.loads(path.read_text())
        for path in (
            environment["bronze"] / "runs"
        ).glob("RUN_*.json")
    ]


def snapshot_path(environment, result):

    return (
        environment["bronze"]
        / "snapshots"
        / result["snapshot_id"]
    )


# ============================================================
# 2. REGISTRY AND DISCOVERY TESTS
# ============================================================

def test_registered_source_count(environment):

    registry = load_registry(
        environment["registry"]
    )

    sources = discover_sources(
        environment["source"],
        registry,
    )

    assert len(sources) == 27


def test_source_group_selection(environment):

    registry = load_registry(
        environment["registry"]
    )

    sources = discover_sources(
        environment["source"],
        registry,
        groups=["master"],
    )

    assert len(sources) == 10

    assert all(
        row["source_group"] == "master"
        for row in sources
    )


def test_unregistered_file_not_ingested(environment):

    (
        environment["source"] / "unregistered.txt"
    ).write_text("This file is not registered.")

    result = environment["pipeline"].run()

    assert result["file_count"] == 27

    snapshot = snapshot_path(
        environment,
        result,
    )

    assert not (
        snapshot / "raw/unregistered.txt"
    ).exists()


# ============================================================
# 3. BRONZE SNAPSHOT TESTS
# ============================================================

def test_batch_ingestion(environment):

    result = environment["pipeline"].run(
        mode="batch"
    )

    assert result["status"] == "SUCCESS"

    assert result["file_count"] == 27

    assert snapshot_count(environment) == 1

    assert len(run_records(environment)) == 1


def test_raw_file_byte_preservation(environment):

    result = environment["pipeline"].run()

    snapshot = snapshot_path(
        environment,
        result,
    )

    manifest = json.loads(
        (snapshot / "manifest.json").read_text()
    )

    assert len(manifest["files"]) == 27

    for row in manifest["files"]:

        original = (
            environment["source"]
            / row["source_path"]
        ).read_bytes()

        stored = (
            snapshot
            / row["bronze_path"]
        ).read_bytes()

        assert original == stored

        assert len(stored) == row["size_bytes"]

        assert (
            sha256_bytes(stored)
            == row["sha256"]
        )


def test_malformed_evidence_preserved(environment):

    result = environment["pipeline"].run()

    snapshot = snapshot_path(
        environment,
        result,
    )

    evidence = json.loads(
        (
            snapshot
            / "raw/evidence/skill_evidence.json"
        ).read_text()
    )

    lookup = {
        row["evidence_id"]: row
        for row in evidence
    }

    assert lookup["EV019"][
        "proficiency_level"
    ] == 9

    assert lookup["EV020"][
        "confidence"
    ] == 1.5

    assert lookup["EV021"][
        "skill_id"
    ] == "SK_UNKNOWN"


def test_manifest_provenance(environment):

    result = environment["pipeline"].run()

    snapshot = snapshot_path(
        environment,
        result,
    )

    manifest = json.loads(
        (snapshot / "manifest.json").read_text()
    )

    assert manifest["snapshot_id"] == result[
        "snapshot_id"
    ]

    assert manifest["file_count"] == 27

    assert manifest["dataset_version"] == "1.0.0"

    assert manifest["created_at"]

    assert set(manifest["source_groups"]) == {
        "master",
        "evidence",
        "documents",
        "schedules",
    }

    for row in manifest["files"]:

        assert row["source_system"]

        assert row["source_path"]

        assert row["bronze_path"]

        assert len(row["sha256"]) == 64

        assert row["size_bytes"] >= 0


# ============================================================
# 4. IDEMPOTENCY AND VERSIONING
# ============================================================

def test_repeated_ingestion_is_idempotent(environment):

    first = environment["pipeline"].run()

    second = environment["pipeline"].run()

    assert first["status"] == "SUCCESS"

    assert second["status"] == "REUSED"

    assert first["snapshot_id"] == second[
        "snapshot_id"
    ]

    assert first["run_id"] != second["run_id"]

    assert snapshot_count(environment) == 1

    assert len(run_records(environment)) == 2


def test_changed_source_creates_new_snapshot(environment):

    first = environment["pipeline"].run()

    path = (
        environment["source"]
        / "documents/DOC001.txt"
    )

    old_content = path.read_bytes()

    path.write_bytes(
        old_content + b"\nUpdated synthetic resume.\n"
    )

    second = environment["pipeline"].run()

    assert second["status"] == "SUCCESS"

    assert first["snapshot_id"] != second[
        "snapshot_id"
    ]

    assert snapshot_count(environment) == 2

    first_snapshot = snapshot_path(
        environment,
        first,
    )

    assert (
        first_snapshot
        / "raw/documents/DOC001.txt"
    ).read_bytes() == old_content


def test_on_demand_ingestion(environment):

    result = environment["pipeline"].run(
        mode="on-demand",
        groups=["master"],
    )

    assert result["status"] == "SUCCESS"

    assert result["file_count"] == 10

    snapshot = snapshot_path(
        environment,
        result,
    )

    assert (snapshot / "raw/master").is_dir()

    assert not (
        snapshot / "raw/documents"
    ).exists()


# ============================================================
# 5. EVENT INGESTION
# ============================================================

def test_individual_event_ingestion(environment):

    result = environment["pipeline"].run(
        mode="event",
        event_id="EVT003",
    )

    assert result["status"] == "SUCCESS"

    assert result["file_count"] == 1

    snapshot = snapshot_path(
        environment,
        result,
    )

    event = json.loads(
        (
            snapshot
            / "raw/events/EVT003.json"
        ).read_text()
    )

    assert event["event_id"] == "EVT003"

    assert event["employee_id"] == "EMP003"

    assert event["new_learning_hours"] == 1.5


def test_duplicate_event_delivery(environment):

    first = environment["pipeline"].run(
        mode="event",
        event_id="EVT003",
    )

    second = environment["pipeline"].run(
        mode="event",
        event_id="EVT003",
    )

    assert second["status"] == "REUSED"

    assert first["snapshot_id"] == second[
        "snapshot_id"
    ]

    assert snapshot_count(environment) == 1


# ============================================================
# 6. FAILURE HANDLING AND SECURITY
# ============================================================

def test_missing_source_fails_without_snapshot(environment):

    (
        environment["source"]
        / "master/employees.csv"
    ).unlink()

    with pytest.raises(FileNotFoundError):

        environment["pipeline"].run()

    assert snapshot_count(environment) == 0

    records = run_records(environment)

    assert len(records) == 1

    assert records[0]["status"] == "FAILED"


def test_unknown_event_fails_without_snapshot(environment):

    with pytest.raises(
        ValueError,
        match="Expected exactly one event",
    ):

        environment["pipeline"].run(
            mode="event",
            event_id="EVT999",
        )

    assert snapshot_count(environment) == 0

    assert run_records(environment)[0][
        "status"
    ] == "FAILED"


def test_corrupted_snapshot_is_not_reused(environment):

    result = environment["pipeline"].run()

    snapshot = snapshot_path(
        environment,
        result,
    )

    (
        snapshot
        / "raw/master/employees.csv"
    ).write_text("CORRUPTED")

    with pytest.raises(
        ValueError,
        match="Snapshot",
    ):

        environment["pipeline"].run()

    assert snapshot_count(environment) == 1

    assert any(
        row["status"] == "FAILED"
        for row in run_records(environment)
    )


def test_path_traversal_rejected(environment):

    with pytest.raises(ValueError):

        safe_path(
            environment["source"],
            "../outside.txt",
        )

    with pytest.raises(ValueError):

        safe_path(
            environment["source"],
            "/etc/passwd",
        )


def test_failed_publication_cleans_staging(
    environment,
    monkeypatch,
):

    def fail_rename(self, target):

        raise OSError(
            "Simulated publication failure"
        )

    monkeypatch.setattr(
        Path,
        "rename",
        fail_rename,
    )

    with pytest.raises(OSError):

        environment["pipeline"].run()

    assert snapshot_count(environment) == 0

    staging = (
        environment["bronze"] / ".staging"
    )

    assert list(staging.iterdir()) == []

    assert run_records(environment)[0][
        "status"
    ] == "FAILED"


# ============================================================
# 7. OBSERVABILITY
# ============================================================

def test_structured_logging(environment):

    result = environment["pipeline"].run()

    lines = environment["log_path"].read_text().splitlines()

    logs = [
        json.loads(line)
        for line in lines
    ]

    events = {
        row["event"]
        for row in logs
    }

    assert "INGESTION_STARTED" in events

    assert "SOURCE_READ" in events

    assert "SNAPSHOT_CREATED" in events

    assert "INGESTION_FINISHED" in events

    assert all(
        row["run_id"] == result["run_id"]
        for row in logs
    )

    assert all(
        row["timestamp"]
        for row in logs
    )
