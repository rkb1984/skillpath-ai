"""Centralized filesystem paths for the SkillPath AI dashboard."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEMO_RUNS_ROOT = (
    Path.home() / "skillpath-demo-runs"
).resolve()


def ensure_demo_runs_root() -> Path:
    """Create and return the external demo execution directory."""

    if (
        DEMO_RUNS_ROOT == PROJECT_ROOT
        or PROJECT_ROOT in DEMO_RUNS_ROOT.parents
    ):
        raise ValueError(
            "Demo execution directory must be "
            "outside the project repository."
        )

    DEMO_RUNS_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    return DEMO_RUNS_ROOT
