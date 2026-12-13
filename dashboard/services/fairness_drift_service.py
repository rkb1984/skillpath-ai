"""Read-only inputs for the Fairness & Drift page and the report script.

Everything comes from what the pipeline run already stored: the baseline
plan revisions (planning input + recommendation), the replanning cases and
the governed Silver tables. Nothing here writes to the run.
"""
import json
from datetime import date
from pathlib import Path

from dashboard.services.replanning_service import (
    build_impact_summary,
    load_replanning_cases,
    load_revision_inventory,
)
from dashboard.utils.paths import PROJECT_ROOT
from dashboard.views.privacy_access import load_sanitized_documents
from src.orchestration import drift_triggers
from src.planning import fairness

SCENARIO_PATH = PROJECT_ROOT / "data" / "scenarios" / "drift_scenario.json"
LEAVE_REASON = "APPROVED_UNAVAILABILITY"


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def baseline_revisions(context):
    return [
        row for row in load_revision_inventory(context)
        if row["version"] == 1 and not row["is_operational"]
    ]


def latest_impacts(context):
    latest = {}
    for case in load_replanning_cases(context):
        journey_id = case["journey_id"]
        version = case["revised_revision"]["version"]
        if journey_id not in latest or version > latest[journey_id]["revised_revision"]["version"]:
            latest[journey_id] = case
    return [build_impact_summary(latest[j]) for j in sorted(latest)]


def build_fairness(context):
    silver = context.quality_directory
    shifts = {
        row["employee_id"]: row["shift_type"]
        for row in _read(silver / "master" / "employees.json")
    }
    on_leave = {
        row["employee_id"]
        for row in _read(silver / "schedules" / "event_backlog.json")
        if row.get("reason_category") == LEAVE_REASON
    }
    impacts = {row["journey_id"]: row for row in latest_impacts(context)}

    counterfactuals, outcomes = [], []
    for revision in baseline_revisions(context):
        content = revision["content"]
        journey_id = revision["journey_id"]
        employee_id = revision["employee_id"]
        counterfactuals.append(
            fairness.counterfactual_check(journey_id, content["input"])
        )
        if journey_id in impacts:
            outcomes.append(fairness.journey_outcome(
                journey_id,
                employee_id,
                shifts.get(employee_id),
                employee_id in on_leave,
                content["recommendation"]["decision"]["coverage_ratio"],
                impacts[journey_id],
            ))

    parity = fairness.parity_report(outcomes)
    return {
        "outcomes": outcomes,
        "counterfactuals": counterfactuals,
        "parity": parity,
        "summary": fairness.fairness_summary(counterfactuals, parity),
    }


def other_releases(context):
    """Feature releases from other runs in the same folder, newest first."""
    found = []
    for run in sorted(context.run_directory.parent.glob("run-*"), reverse=True):
        if run.resolve() == context.run_directory.resolve():
            continue
        releases = run / "workspace" / "outputs" / "features" / "releases"
        for release in sorted(releases.glob("FEAT_*")):
            if (release / "manifest.json").is_file():
                found.append({"run": run.name, "path": release})
    return found


def build_drift(context, baseline_release=None, scenario=False, as_of=None):
    config = drift_triggers.load_config()
    silver = context.quality_directory
    jds = _read(silver / "master" / "job_descriptions.json")
    skills = _read(silver / "master" / "skills.json")
    modules = _read(silver / "master" / "learning_modules.json")
    documents = load_sanitized_documents(silver)

    if scenario:
        extra = _read(SCENARIO_PATH)
        jds = jds + extra["job_descriptions"]
        documents = documents + extra["documents"]

    revisions = baseline_revisions(context)
    journeys = [r["content"]["input"]["rows"]["journey_contexts"][0] for r in revisions]
    competency = [
        row for r in revisions for row in r["content"]["input"]["rows"]["competency"]
    ]
    by_employee = {}
    for journey in journeys:
        by_employee.setdefault(journey["employee_id"], []).append(journey["journey_id"])

    as_of = as_of or date.today().isoformat()
    triggers, release = [], None

    if baseline_release is not None:
        release, found = drift_triggers.release_triggers(
            baseline_release, context.feature_directory, config
        )
        triggers += found

    triggers += drift_triggers.jd_triggers(journeys, jds, skills, as_of, config)
    triggers += drift_triggers.new_tech_triggers(
        documents, skills, modules, by_employee, config
    )
    slippage, found = drift_triggers.slippage_triggers(latest_impacts(context), config)
    triggers += found
    freshness, found = drift_triggers.freshness_triggers(competency, config)
    triggers += found

    return {
        "as_of": as_of,
        "scenario_applied": scenario,
        "release_comparison": release,
        "slippage": slippage,
        "freshness": freshness,
        "triggers": triggers,
    }
