"""Execute the existing SkillPath AI pipeline in isolation."""

import json
import os
import subprocess
import sys

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from dashboard.utils.paths import (
    PROJECT_ROOT,
    ensure_demo_runs_root,
)

from dashboard.services.runtime_context import (
    RuntimeContext,
    load_runtime_context,
)


HISTORICAL_ENVIRONMENT_VARIABLES = (
    "PYTHONPATH",
    "BRONZE_SNAPSHOT_ID",
    "QUALITY_RUN_ID",
    "STORAGE_RELEASE_ID",
    "FEATURE_RELEASE_ID",
    "DECISION_CUTOFF",
)


@dataclass(frozen=True)
class PipelineResult:
    """Result of an isolated pipeline execution."""

    run_directory: Path

    return_code: int

    elapsed_seconds: float

    stdout: str

    stderr: str

    report: dict | None

    context: RuntimeContext | None

    error: str | None = None

    @property
    def succeeded(self) -> bool:

        return (
            self.return_code == 0
            and self.context is not None
            and self.error is None
            and self.report is not None
            and self.report.get("status") == "SUCCESS"
        )


def create_run_directory_path() -> Path:
    """Generate a unique, not-yet-created execution directory."""

    parent = ensure_demo_runs_root()

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d-%H%M%S")

    suffix = uuid4().hex[:8]

    return parent / f"run-{timestamp}-{suffix}"


def build_pipeline_environment() -> dict:
    """Remove historical release settings from child environment."""

    env = os.environ.copy()

    for name in HISTORICAL_ENVIRONMENT_VARIABLES:

        env.pop(name, None)

    env["PYTHONUNBUFFERED"] = "1"

    return env


def run_pipeline() -> PipelineResult:
    """Execute the existing pipeline using the active interpreter."""

    run_directory = create_run_directory_path()

    command = [
        sys.executable,
        "-B",
        "-m",
        "scripts.run_assignment_pipeline",
        "--workspace",
        str(run_directory),
    ]

    started = perf_counter()

    result = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=build_pipeline_environment(),
        capture_output=True,
        text=True,
        check=False,
    )

    elapsed = perf_counter() - started

    report = None

    context = None

    error = None

    report_path = (
        run_directory / "pipeline-report.json"
    )

    try:

        if report_path.is_file():

            report = json.loads(
                report_path.read_text(
                    encoding="utf-8"
                )
            )

        if result.returncode != 0:

            error = (
                "Pipeline process exited with "
                f"code {result.returncode}."
            )

        elif report is None:

            error = "Pipeline report was not generated."

        else:

            context = load_runtime_context(
                run_directory
            )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        error = (
            f"Runtime validation failed: {exc}"
        )

    return PipelineResult(
        run_directory=run_directory,
        return_code=result.returncode,
        elapsed_seconds=elapsed,
        stdout=result.stdout,
        stderr=result.stderr,
        report=report,
        context=context,
        error=error,
    )
