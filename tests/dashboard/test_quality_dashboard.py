"""Automated tests for the quality dashboard service."""

import json
from collections import Counter

import pytest

from dashboard.services.quality_service import (
    build_quality_summary,
    read_count,
    load_quality_report,
    load_bronze_manifest,
    load_quarantined_records,
    reconcile_blocked_journeys,
)

from dashboard.services.runtime_context import (
    RuntimeContext,
)


@pytest.fixture
def quality_report():

    return {
        "quality_run_id":
            "QUALITY_" + "b" * 32,

        "bronze_snapshot_id":
            "SNAP_" + "a" * 64,

        "decision_cutoff":
            "2026-12-07T09:00:00+05:30",

        "quality_version": "1.0.1",
        "status": "SUCCESS",

        "input_structured_records": 241,
        "accepted_records": 235,
        "quarantined_records": 4,
        "deferred_records": 2,
        "pending_review_records": 5,

        "sanitized_document_count": 11,
        "accepted_rate_pct": 97.51,
        "duration_seconds": 0.03,

        "quarantine_rules": {
            "DQ002": 1,
            "DQ003": 1,
            "DQ005": 1,
            "DQ008": 2,
            "DQ012": 1,
        },

        "planning_status": [
            {
                "journey_id": "J004",
                "employee_id": "EMP004",
                "planning_status": "BLOCKED",
            }
        ],
    }


def write_json(path, content):

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(content),
        encoding="utf-8",
    )


@pytest.fixture
def quality_context(tmp_path, quality_report):

    context = RuntimeContext(
        run_directory=tmp_path,
        source_commit="a" * 40,

        decision_cutoff=
            quality_report["decision_cutoff"],

        bronze_snapshot_id=
            quality_report["bronze_snapshot_id"],

        quality_run_id=
            quality_report["quality_run_id"],

        storage_release_id=
            "STORE_" + "c" * 32,

        feature_release_id=
            "FEAT_" + "d" * 64,
    )

    path = (
        context.workspace
        / "outputs"
        / "quality"
        / f"{context.quality_run_id}.json"
    )

    write_json(path, quality_report)

    return context


@pytest.fixture
def quarantine_rows(
    quality_context,
    quality_report,
):

    rules = [
        ["DQ002", "DQ008"],
        ["DQ003"],
        ["DQ005"],
        ["DQ008", "DQ012"],
    ]

    rows = [
        {
            "bronze_snapshot_id":
                quality_context.bronze_snapshot_id,

            "source_path":
                "evidence/test_records.json",

            "source_record_number":
                index,

            "record_id":
                f"TEST-{index}",

            "rule_ids":
                rule_ids,
        }

        for index, rule_ids in enumerate(
            rules,
            start=1,
        )
    ]

    path = (
        quality_context.workspace
        / "data"
        / "quarantine"
        / "runs"
        / quality_context.quality_run_id
        / "rejected_records.json"
    )

    write_json(path, rows)

    return path, rows


@pytest.fixture
def bronze_manifest(quality_context):

    manifest = {
        "snapshot_id":
            quality_context.bronze_snapshot_id,

        "created_at":
            "2026-12-12T09:00:00+00:00",

        "file_count": 2,
        "total_bytes": 30,
        "registry_version": "1.0",
        "dataset_version": "1.0.0",
        "source_groups": ["master", "evidence"],

        "files": [
            {
                "source_path": "master/a.json",
                "source_group": "master",
                "size_bytes": 10,
            },
            {
                "source_path": "evidence/b.json",
                "source_group": "evidence",
                "size_bytes": 20,
            },
        ],
    }

    path = (
        quality_context.workspace
        / "data"
        / "bronze"
        / "snapshots"
        / quality_context.bronze_snapshot_id
        / "manifest.json"
    )

    write_json(path, manifest)

    return path, manifest


def test_quality_reconciliation(quality_report):

    summary = build_quality_summary(
        quality_report
    )

    assert summary.reconciliation_passed

    assert summary.reconciled_records == 241


def test_acceptance_rate(quality_report):

    summary = build_quality_summary(
        quality_report
    )

    assert summary.acceptance_rate == pytest.approx(
        235 / 241 * 100
    )


def test_disposition_rates(quality_report):

    summary = build_quality_summary(
        quality_report
    )

    total = (
        summary.acceptance_rate
        + summary.quarantine_rate
        + summary.deferral_rate
    )

    assert total == pytest.approx(100.0)


def test_invalid_reconciliation(quality_report):

    quality_report["accepted_records"] += 1

    with pytest.raises(
        ValueError,
        match="reconciliation failed",
    ):

        build_quality_summary(
            quality_report
        )


def test_pending_subset_validation(quality_report):

    quality_report["pending_review_records"] = 236

    with pytest.raises(ValueError):

        build_quality_summary(
            quality_report
        )


def test_negative_count_rejected():

    with pytest.raises(ValueError):

        read_count(
            {"count": -1},
            "count",
        )


def test_boolean_count_rejected():

    with pytest.raises(ValueError):

        read_count(
            {"count": True},
            "count",
        )


def test_acceptance_rate_mismatch(quality_report):

    quality_report["accepted_rate_pct"] = 80

    with pytest.raises(ValueError):

        build_quality_summary(
            quality_report
        )


def test_zero_input_records(quality_report):

    for field in (
        "input_structured_records",
        "accepted_records",
        "quarantined_records",
        "deferred_records",
        "pending_review_records",
    ):

        quality_report[field] = 0

    quality_report["accepted_rate_pct"] = 0

    summary = build_quality_summary(
        quality_report
    )

    assert summary.reconciliation_passed
    assert summary.acceptance_rate is None
    assert summary.quarantine_rate is None
    assert summary.deferral_rate is None


def test_quality_lineage(quality_context):

    report = load_quality_report(
        quality_context
    )

    assert (
        report["quality_run_id"]
        == quality_context.quality_run_id
    )


def test_quarantine_reconciliation(
    quality_context,
    quarantine_rows,
):

    rows = load_quarantined_records(
        quality_context
    )

    assert len(rows) == 4

    observed = Counter(
        rule
        for row in rows
        for rule in row["rule_ids"]
    )

    assert sum(observed.values()) == 6


def test_quarantine_count_mismatch(
    quality_context,
    quarantine_rows,
):

    path, rows = quarantine_rows

    rows.pop()

    write_json(path, rows)

    with pytest.raises(ValueError):

        load_quarantined_records(
            quality_context
        )


def test_quarantine_rule_mismatch(
    quality_context,
    quarantine_rows,
):

    path, rows = quarantine_rows

    rows[0]["rule_ids"] = ["DQ001"]

    write_json(path, rows)

    with pytest.raises(ValueError):

        load_quarantined_records(
            quality_context
        )


def test_bronze_manifest(
    quality_context,
    bronze_manifest,
):

    manifest = load_bronze_manifest(
        quality_context
    )

    assert manifest["file_count"] == 2

    assert manifest["total_bytes"] == 30


def test_manifest_byte_mismatch(
    quality_context,
    bronze_manifest,
):

    path, manifest = bronze_manifest

    manifest["total_bytes"] += 1

    write_json(path, manifest)

    with pytest.raises(ValueError):

        load_bronze_manifest(
            quality_context
        )


def test_blocked_journey_propagation(
    quality_context,
):

    path = (
        quality_context.feature_directory
        / "blocked.json"
    )

    write_json(
        path,
        [
            {
                "journey_id": "J004",
                "employee_id": "EMP004",
                "planning_status": "BLOCKED",
            }
        ],
    )

    assert reconcile_blocked_journeys(
        quality_context
    )


def test_blocked_journey_mismatch(
    quality_context,
):

    path = (
        quality_context.feature_directory
        / "blocked.json"
    )

    write_json(path, [])

    with pytest.raises(ValueError):

        reconcile_blocked_journeys(
            quality_context
        )