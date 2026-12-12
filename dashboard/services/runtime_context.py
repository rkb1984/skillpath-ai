"""Runtime context and pipeline report validation."""

import json
import re

from pathlib import Path

from pydantic import (
    BaseModel,
    ConfigDict,
    field_validator,
)

from dashboard.utils.paths import PROJECT_ROOT


EXPECTED_STAGES = (
    "00_isolation",
    "01_ingestion",
    "02_quality",
    "03_storage",
    "04_features",
    "05_offline_store",
    "06_online_store",
    "07_activation",
    "08_feature_audit",
    "09_learning_planning",
    "10_event_delivery",
    "11_event_replay",
    "12_monitoring",
)


class RuntimeContext(BaseModel):
    """References a successful isolated pipeline execution."""

    model_config = ConfigDict(frozen=True)

    run_directory: Path

    source_commit: str

    decision_cutoff: str

    bronze_snapshot_id: str

    quality_run_id: str

    storage_release_id: str

    feature_release_id: str

    @field_validator("run_directory")
    @classmethod
    def validate_run_directory(
        cls,
        value: Path,
    ) -> Path:

        path = value.resolve()

        if path == PROJECT_ROOT or PROJECT_ROOT in path.parents:
            raise ValueError(
                "Runtime workspace must be outside the repository."
            )

        if not path.is_dir():
            raise ValueError(
                f"Runtime directory does not exist: {path}"
            )

        return path

    @property
    def workspace(self) -> Path:
        return self.run_directory / "workspace"

    @property
    def logs_directory(self) -> Path:
        return self.run_directory / "logs"

    @property
    def report_path(self) -> Path:
        return self.run_directory / "pipeline-report.json"

    @property
    def feature_directory(self) -> Path:
        return (
            self.workspace
            / "outputs"
            / "features"
            / "releases"
            / self.feature_release_id
        )

    @property
    def quality_directory(self) -> Path:
        return (
            self.workspace
            / "data"
            / "silver"
            / "runs"
            / self.quality_run_id
        )

    @property
    def storage_directory(self) -> Path:
        return (
            self.workspace
            / "data"
            / "storage"
            / "releases"
            / self.storage_release_id
        )


def load_runtime_context(
    run_directory: Path,
) -> RuntimeContext:
    """Load and validate a successful pipeline execution."""

    run_directory = Path(run_directory).resolve()

    if (
        run_directory == PROJECT_ROOT
        or PROJECT_ROOT in run_directory.parents
    ):
        raise ValueError(
            "Runtime workspace must be outside the repository."
        )

    report_path = run_directory / "pipeline-report.json"

    if not report_path.is_file():
        raise FileNotFoundError(
            f"Pipeline report not found: {report_path}"
        )

    report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    if report.get("status") != "SUCCESS":
        raise ValueError(
            "Only successful pipeline runs can "
            "produce an active runtime context."
        )

    stages = report["stages"]

    actual_stages = tuple(
        stage["stage"] for stage in stages
    )

    if actual_stages != EXPECTED_STAGES:
        raise ValueError(
            "Unexpected pipeline stage sequence."
        )

    if not all(
        stage["status"] == "SUCCESS"
        and stage.get("return_code") == 0
        for stage in stages
    ):
        raise ValueError(
            "One or more pipeline stages failed."
        )

    versions = report["versions"]

    patterns = {
        "bronze_snapshot_id": r"SNAP_[a-f0-9]{64}",
        "quality_run_id": r"QUALITY_[a-f0-9]{32}",
        "storage_release_id": r"STORE_[a-f0-9]{32}",
        "feature_release_id": r"FEAT_[a-f0-9]{64}",
    }

    for name, pattern in patterns.items():

        value = versions.get(name)

        if not isinstance(value, str) or not re.fullmatch(
            pattern, value
        ):
            raise ValueError(
                f"Invalid release identifier: {name}"
            )

    context = RuntimeContext(
        run_directory=run_directory,
        source_commit=report["source_commit"],
        decision_cutoff=report["decision_cutoff"],
        bronze_snapshot_id=versions["bronze_snapshot_id"],
        quality_run_id=versions["quality_run_id"],
        storage_release_id=versions["storage_release_id"],
        feature_release_id=versions["feature_release_id"],
    )

    required_directories = (
        context.workspace,
        context.logs_directory,
        context.feature_directory,
        context.quality_directory,
        context.storage_directory,
    )

    for directory in required_directories:
        if not directory.is_dir():
            raise FileNotFoundError(
                f"Required artifact directory missing: {directory}"
            )

    return context
