"""Unit tests for SkillPath AI dashboard components."""

import json
import os

from pathlib import Path

import pytest

from dashboard.services.runtime_context import (
    EXPECTED_STAGES,
    load_runtime_context,
)

from dashboard.services.pipeline_service import (
    build_pipeline_environment,
)

from dashboard.components.stage_status import (
    build_stage_dataframe,
)


@pytest.fixture
def valid_run(tmp_path):

    run_directory = tmp_path / "run-test"

    versions = {
        "bronze_snapshot_id": "SNAP_" + "a" * 64,
        "quality_run_id": "QUALITY_" + "b" * 32,
        "storage_release_id": "STORE_" + "c" * 32,
        "feature_release_id": "FEAT_" + "d" * 64,
    }

    workspace = run_directory / "workspace"

    directories = [
        run_directory / "logs",

        workspace
        / "data"
        / "silver"
        / "runs"
        / versions["quality_run_id"],

        workspace
        / "data"
        / "storage"
        / "releases"
        / versions["storage_release_id"],

        workspace
        / "outputs"
        / "features"
        / "releases"
        / versions["feature_release_id"],
    ]

    for directory in directories:

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

    report = {
        "status": "SUCCESS",
        "source_commit": "a" * 40,
        "decision_cutoff": (
            "2026-12-07T09:00:00+05:30"
        ),
        "versions": versions,
        "stages": [
            {
                "stage": name,
                "status": "SUCCESS",
                "return_code": 0,
                "duration_seconds": 0.1,
            }
            for name in EXPECTED_STAGES
        ],
    }

    report_path = (
        run_directory / "pipeline-report.json"
    )

    report_path.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    return run_directory, report


def test_valid_context(valid_run):

    run_directory, report = valid_run

    context = load_runtime_context(
        run_directory
    )

    assert (
        context.feature_release_id
        == report["versions"]["feature_release_id"]
    )

    assert context.workspace.is_dir()


def test_missing_report(tmp_path):

    with pytest.raises(FileNotFoundError):

        load_runtime_context(
            tmp_path / "missing-run"
        )


def test_failed_pipeline_rejected(valid_run):

    run_directory, report = valid_run

    report["status"] = "FAILED"

    (
        run_directory / "pipeline-report.json"
    ).write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):

        load_runtime_context(run_directory)


def test_incomplete_pipeline_rejected(valid_run):

    run_directory, report = valid_run

    report["stages"].pop()

    (
        run_directory / "pipeline-report.json"
    ).write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):

        load_runtime_context(run_directory)


def test_invalid_release_rejected(valid_run):

    run_directory, report = valid_run

    report["versions"][
        "feature_release_id"
    ] = "latest"

    (
        run_directory / "pipeline-report.json"
    ).write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):

        load_runtime_context(run_directory)


def test_missing_artifact_rejected(valid_run):

    run_directory, report = valid_run

    feature_directory = (
        run_directory
        / "workspace"
        / "outputs"
        / "features"
        / "releases"
        / report["versions"]["feature_release_id"]
    )

    feature_directory.rmdir()

    with pytest.raises(FileNotFoundError):

        load_runtime_context(run_directory)


def test_environment_isolation(monkeypatch):

    monkeypatch.setenv(
        "FEATURE_RELEASE_ID",
        "historical-release",
    )

    environment = build_pipeline_environment()

    assert (
        "FEATURE_RELEASE_ID"
        not in environment
    )

    assert (
        os.environ["FEATURE_RELEASE_ID"]
        == "historical-release"
    )


def test_stage_dataframe(valid_run):

    _, report = valid_run

    frame = build_stage_dataframe(report)

    assert len(frame) == 13

    assert (
        frame["Status"] == "SUCCESS"
    ).all()


def test_empty_stage_dataframe():

    frame = build_stage_dataframe(
        {"stages": []}
    )

    assert frame.empty