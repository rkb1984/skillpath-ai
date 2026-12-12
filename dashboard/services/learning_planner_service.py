"""Read-only learning recommendation previews for SkillPath AI."""

import json
import subprocess
import sys

from decimal import Decimal
from hashlib import sha256
from math import isclose, isfinite

from dashboard.services.runtime_context import (
    RuntimeContext,
)

from dashboard.services.pipeline_service import (
    build_pipeline_environment,
)

from dashboard.services.feature_store_service import (
    load_canonical_family,
)

from dashboard.services.quality_service import (
    load_planning_eligibility,
)


VALID_STATUSES = {
    "OK",
    "BLOCKED",
    "NOT_FOUND",
}


class LearningPlannerError(ValueError):
    """Invalid or unavailable learning planning preview."""


BACKEND_SCRIPT = """
import json
import sys

from src.planning.inputs import load_planning_input
from src.planning.recommender import recommend
from src.planning.evaluation import build_evaluation

release_id, journey_id, backend = sys.argv[1:]

planning_input = load_planning_input(
    release_id,
    journey_id,
    backend=backend,
)

recommendation = recommend(planning_input)

evaluation = build_evaluation(
    planning_input,
    recommendation,
)

result = {
    "planning_input": planning_input.as_dict(),
    "recommendation": recommendation.as_dict(),
    "evaluation": evaluation.as_dict(),
    "fingerprints": {
        "planning_input": planning_input.fingerprint,
        "recommendation": recommendation.fingerprint,
        "evaluation": evaluation.fingerprint,
    },
}

print(json.dumps(result, allow_nan=False))
"""


def require(condition, message):

    if not condition:

        raise LearningPlannerError(message)


def execute_backend_preview(
    context: RuntimeContext,
    journey_id: str,
    backend: str = "online",
) -> dict:

    """Execute the existing planning engine in the active workspace."""

    require(
        isinstance(journey_id, str)
        and bool(journey_id.strip()),
        "A journey identifier is required.",
    )

    require(
        backend in {"online", "offline"},
        "Unsupported feature backend.",
    )

    environment = build_pipeline_environment()

    environment["PYTHONPATH"] = str(
        context.workspace
    )

    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    command = [
        sys.executable,
        "-B",
        "-c",
        BACKEND_SCRIPT,
        context.feature_release_id,
        journey_id,
        backend,
    ]

    try:

        result = subprocess.run(
            command,
            cwd=context.workspace,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )

    except subprocess.TimeoutExpired as exc:

        raise LearningPlannerError(
            "Learning recommendation preview timed out."
        ) from exc

    except OSError as exc:

        raise LearningPlannerError(
            "Unable to launch planning backend."
        ) from exc

    if result.returncode != 0:

        raise LearningPlannerError(
            "Planning backend execution failed:\n"
            + (result.stderr or result.stdout)[-4000:]
        )

    try:

        payload = json.loads(result.stdout)

    except json.JSONDecodeError as exc:

        raise LearningPlannerError(
            "Planning backend returned invalid JSON."
        ) from exc

    validate_preview(
        context,
        journey_id,
        payload,
    )

    return payload

def validate_preview(
    context: RuntimeContext,
    journey_id: str,
    payload: dict,
) -> None:

    """Validate identity, provenance and business consistency."""

    require(
        isinstance(payload, dict),
        "Preview must be a JSON object.",
    )

    require(
        set(payload) == {
            "planning_input",
            "recommendation",
            "evaluation",
            "fingerprints",
        },
        "Unexpected preview contract.",
    )

    planning = payload["planning_input"]

    recommendation = payload["recommendation"]

    evaluation = payload["evaluation"]

    fingerprints = payload["fingerprints"]

    decision = recommendation["decision"]

    specification = evaluation["evaluation"]

    require(
        planning["journey_id"] == journey_id
        and decision["journey_id"] == journey_id
        and specification["journey_id"] == journey_id,
        "Journey identity mismatch.",
    )

    expected_lineage = {
        "bronze_snapshot_id":
            context.bronze_snapshot_id,

        "quality_run_id":
            context.quality_run_id,

        "storage_release_id":
            context.storage_release_id,

        "decision_cutoff":
            context.decision_cutoff,
    }

    for envelope in (
        planning,
        recommendation,
        evaluation,
    ):

        require(
            envelope["feature_release_id"]
            == context.feature_release_id,
            "Feature release mismatch.",
        )

        require(
            envelope["decision_cutoff"]
            == context.decision_cutoff,
            "Decision cutoff mismatch.",
        )

        require(
            envelope["selection_mode"]
            == "SNAPSHOT_REPLAY",
            "Expected release-pinned planning.",
        )

        for key, expected in expected_lineage.items():

            require(
                envelope["lineage"].get(key)
                == expected,
                f"Planning lineage mismatch: {key}",
            )

    require(
        planning["lineage"]
        == recommendation["lineage"]
        == evaluation["lineage"],
        "Preview lineage inconsistency.",
    )

    require(
        recommendation["input_sha256"]
        == fingerprints["planning_input"]
        == evaluation["input_sha256"],
        "Planning input fingerprint mismatch.",
    )

    require(
        evaluation["recommendation_sha256"]
        == fingerprints["recommendation"],
        "Recommendation fingerprint mismatch.",
    )

    require(
        recommendation["decision_sha256"]
        == evaluation["decision_sha256"],
        "Decision fingerprint mismatch.",
    )

    require(
        planning["rubric_content_sha256"]
        == recommendation["rubric_content_sha256"]
        == evaluation["rubric_content_sha256"],
        "Rubric fingerprint mismatch.",
    )

    status = planning["status"]

    require(
        status in VALID_STATUSES,
        "Unknown planning status.",
    )

    require(
        status
        == decision["status"]
        == specification["status"],
        "Planning status mismatch.",
    )

    require(
        recommendation["schedule_feasibility"]
        == "NOT_EVALUATED"
        and specification["schedule_feasibility"]
        == "NOT_EVALUATED",
        "Preview unexpectedly contains schedule decisions.",
    )

    require(
        recommendation["assessment_hours_included"]
        is False,
        "Assessment effort must not be included.",
    )

    if status != "OK":

        require(
            planning["rows"] == {}
            and planning["rubrics"] == [],
            "Ineligible journey contains planning data.",
        )

        require(
            not decision["selected_modules"]
            and not decision["development_requirements"]
            and not decision["assessment_requests"]
            and decision["learning_hours"] is None,
            "Ineligible journey contains recommendations.",
        )

        require(
            not specification["module_evaluations"]
            and not specification["independent_assessments"],
            "Ineligible journey contains evaluations.",
        )

        return

    validate_actionable_preview(
        planning,
        decision,
        specification,
    )

def validate_actionable_preview(
    planning: dict,
    decision: dict,
    evaluation: dict,
) -> None:

    """Check consistency of the actionable planning projection."""

    rows = planning["rows"]

    journey = rows["journey_contexts"][0]

    summary = rows["target_summaries"][0]

    modules = decision["selected_modules"]

    developments = decision[
        "development_requirements"
    ]

    assessments = decision[
        "assessment_requests"
    ]

    require(
        journey["employee_id"]
        == decision["employee_id"]
        == evaluation["employee_id"],
        "Employee identity mismatch.",
    )

    require(
        len(developments)
        == journey["development_count"]
        == summary["development_gap_count"],
        "Development gap count mismatch.",
    )

    require(
        len(assessments)
        == journey["assessment_count"]
        == summary["unknown_skills"],
        "Assessment count mismatch.",
    )

    require(
        summary["required_skills"]
        == summary["observed_skills"]
        + summary["unknown_skills"],
        "Required skill count mismatch.",
    )

    required = {
        row["skill_id"]
        for row in developments
    }

    covered = set(
        decision["covered_skill_ids"]
    )

    uncovered = set(
        decision["uncovered_skill_ids"]
    )

    require(
        covered.isdisjoint(uncovered)
        and covered | uncovered == required,
        "Development coverage mismatch.",
    )

    expected_ratio = (
        len(covered) / len(required)
        if required
        else None
    )

    require(
        expected_ratio == decision["coverage_ratio"],
        "Coverage ratio mismatch.",
    )

    ids = [
        row["module_id"]
        for row in modules
    ]

    require(
        len(ids) == len(set(ids)),
        "Duplicate recommended modules.",
    )

    require(
        [row["sequence"] for row in modules]
        == list(range(1, len(modules) + 1)),
        "Invalid module sequence.",
    )

    seen = set()

    for module in modules:

        require(
            set(module["direct_prerequisite_ids"])
            <= seen,
            "Module appears before its prerequisites.",
        )

        require(
            isfinite(module["duration_hours"])
            and module["duration_hours"] > 0,
            "Invalid module duration.",
        )

        seen.add(module["module_id"])

    total_hours = sum(
        (
            Decimal(str(row["duration_hours"]))
            for row in modules
        ),
        Decimal("0"),
    )

    require(
        isclose(
            float(total_hours),
            decision["learning_hours"],
            rel_tol=1e-12,
            abs_tol=1e-12,
        ),
        "Module workload does not reconcile.",
    )

    require(
        evaluation["learning_hours"]
        == decision["learning_hours"],
        "Evaluation workload mismatch.",
    )

    checkpoints = evaluation[
        "module_evaluations"
    ]

    diagnostics = evaluation[
        "independent_assessments"
    ]

    require(
        [row["module_id"] for row in checkpoints]
        == ids,
        "Module evaluation inventory mismatch.",
    )

    require(
        {
            row["requirement"]["skill_id"]
            for row in diagnostics
        }
        == {
            row["skill_id"]
            for row in assessments
        },
        "Independent assessment mismatch.",
    )

    require(
        evaluation["unknown_effort_count"]
        == len(checkpoints) + len(diagnostics),
        "Unknown evaluation effort count mismatch.",
    )

    for checkpoint in checkpoints + diagnostics:

        require(
            checkpoint["score"] is None
            and checkpoint["signoff"] is None
            and checkpoint["eligible_for_execution"]
            is False,
            "Preview contains unauthorized assessment results.",
        )

def load_journey_inventory(
    context: RuntimeContext,
) -> list[dict]:

    """Build a selectable inventory of published journeys."""

    eligibility = load_planning_eligibility(
        context
    )

    journeys = load_canonical_family(
        context,
        "journey_contexts",
    )

    index = {
        row["journey_id"]: row
        for row in journeys
    }

    result = []

    for row in sorted(
        eligibility,
        key=lambda item: item["journey_id"],
    ):

        journey_id = row["journey_id"]

        published = index.get(journey_id)

        if row["planning_status"] == "BLOCKED":

            require(
                published is None,
                "Blocked journey contains actionable features.",
            )

        else:

            require(
                published is not None,
                "Eligible journey context is missing.",
            )

        result.append(
            {
                "journey_id": journey_id,

                "employee_id":
                    row["employee_id"],

                "planning_status":
                    row["planning_status"],

                "reason_codes":
                    row["reason_codes"],

                "journey_type": (
                    published["journey_type"]
                    if published
                    else None
                ),

                "target_role_id": (
                    published["target_role_id"]
                    if published
                    else None
                ),

                "target_date": (
                    published["target_date"]
                    if published
                    else None
                ),
            }
        )

    return result

def build_gap_records(
    payload: dict,
) -> list[dict]:

    """Flatten verified targets for dashboard presentation."""

    planning = payload["planning_input"]

    if planning["status"] != "OK":

        return []

    rows = planning["rows"]

    features = {
        row["skill_id"]: row
        for row in rows["journey_features"]
    }

    result = []

    for target in rows["targets"]:

        if target["target_level"] <= 0:

            continue

        feature = features[
            target["skill_id"]
        ]

        result.append(
            {
                "skill_id":
                    target["skill_id"],

                "skill_name":
                    target["skill_name"],

                "current_proficiency":
                    target["proficiency"],

                "target_proficiency":
                    target["target_level"],

                "gap":
                    target["gap"],

                "attainment":
                    target["attainment"],

                "importance_weight":
                    target["importance_weight"],

                "weighted_shortfall":
                    target["weighted_shortfall"],

                "status":
                    target["status"],

                "development_action":
                    feature["development_action"],
            }
        )

    return result

def build_module_records(
    payload: dict,
) -> list[dict]:

    """Prepare selected modules and their dependencies."""

    decision = payload[
        "recommendation"
    ]["decision"]

    return [
        {
            "sequence":
                module["sequence"],

            "module_id":
                module["module_id"],

            "module_name":
                module["module_name"],

            "duration_hours":
                module["duration_hours"],

            "selected_as_root":
                module["selected_as_root"],

            "covered_skill_ids":
                module["covered_skill_ids"],

            "direct_prerequisite_ids":
                module["direct_prerequisite_ids"],

            "required_by_module_ids":
                module["required_by_module_ids"],

            "rubric_id":
                module["rubric_id"],

            "rubric_version":
                module["rubric_version"],
        }

        for module in decision["selected_modules"]
    ]


def build_selection_trace(
    payload: dict,
) -> list[dict]:

    """Expose the actual greedy selection iterations."""

    steps = payload[
        "recommendation"
    ]["decision"]["selection_steps"]

    return [
        {
            "iteration": index,

            "root_module_id":
                step["root_module_id"],

            "added_module_ids":
                step["added_module_ids"],

            "newly_covered_skill_ids":
                step["newly_covered_skill_ids"],

            "incremental_hours":
                step["incremental_hours"],

            "hours_per_new_skill":
                step["hours_per_new_skill"],
        }

        for index, step in enumerate(
            steps,
            start=1,
        )
    ]

def build_prerequisite_graph(
    payload: dict,
) -> dict:

    """Construct a display graph from selected module dependencies."""

    modules = build_module_records(payload)

    selected_ids = {
        row["module_id"]
        for row in modules
    }

    edges = []

    nodes = []

    depths = {}

    for module in modules:

        module_id = module["module_id"]

        parents = module[
            "direct_prerequisite_ids"
        ]

        require(
            set(parents) <= selected_ids,
            "Missing selected prerequisite.",
        )

        require(
            all(parent in depths for parent in parents),
            "Invalid prerequisite order.",
        )

        depth = max(
            (
                depths[parent] + 1
                for parent in parents
            ),
            default=0,
        )

        depths[module_id] = depth

        nodes.append(
            {
                "module_id": module_id,

                "module_name":
                    module["module_name"],

                "duration_hours":
                    module["duration_hours"],

                "depth": depth,

                "selected_as_root":
                    module["selected_as_root"],

                "covers_development_skill":
                    bool(module["covered_skill_ids"]),
            }
        )

        for parent in parents:

            edges.append(
                {
                    "source": parent,
                    "target": module_id,
                }
            )

    return {
        "nodes": nodes,
        "edges": edges,
    }

def build_workload_summary(
    payload: dict,
) -> dict:

    """Compare recommended workload against baseline capacity."""

    planning = payload["planning_input"]

    if planning["status"] != "OK":

        raise LearningPlannerError(
            "Workload unavailable for ineligible journey."
        )

    decision = payload[
        "recommendation"
    ]["decision"]

    evaluation = payload[
        "evaluation"
    ]["evaluation"]

    capacity = planning["rows"]["capacity"][0]

    reference = planning["rows"]["workloads"][0]

    modules = decision["selected_modules"]

    required = decision["learning_hours"]

    available = capacity[
        "deadline_capacity_hours"
    ]

    slack = (
        available - required
        if available is not None
        else None
    )

    utilization = (
        required / available
        if available is not None and available > 0
        else None
    )

    root_hours = sum(
        row["duration_hours"]
        for row in modules
        if row["selected_as_root"]
    )

    non_root_hours = sum(
        row["duration_hours"]
        for row in modules
        if not row["selected_as_root"]
    )

    reference_matches = (
        [
            row["module_id"]
            for row in modules
        ] == reference["reference_module_order"]
        and isclose(
            required,
            reference["reference_workload_hours"],
            abs_tol=1e-12,
        )
    )

    if not capacity["calendar_complete"]:

        aggregate_status = "UNKNOWN"

    elif available is None:

        aggregate_status = "UNKNOWN"

    elif required <= available:

        aggregate_status = "FITS_AGGREGATE"

    else:

        aggregate_status = "INSUFFICIENT_AGGREGATE"

    return {
        "journey_id":
            decision["journey_id"],

        "learning_hours":
            required,

        "baseline_capacity_hours":
            available,

        "aggregate_slack_hours":
            slack,

        "aggregate_utilization":
            utilization,

        "aggregate_capacity_status":
            aggregate_status,

        "root_module_hours":
            root_hours,

        "non_root_module_hours":
            non_root_hours,

        "selected_modules":
            len(modules),

        "module_evaluations":
            len(evaluation["module_evaluations"]),

        "independent_assessments":
            len(evaluation["independent_assessments"]),

        "unknown_effort_count":
            evaluation["unknown_effort_count"],

        "assessment_duration_hours":
            evaluation["assessment_duration_hours"],

        "assessment_hours_included":
            False,

        "calendar_complete":
            capacity["calendar_complete"],

        "reference_workload_hours":
            reference["reference_workload_hours"],

        "reference_matches":
            reference_matches,

        "schedule_feasibility":
            "NOT_EVALUATED",
    }

def operational_database_fingerprint(
    context: RuntimeContext,
) -> str:

    """Fingerprint the existing operational plan database."""

    path = (
        context.workspace
        / "operational"
        / "operational-plans.sqlite3"
    )

    digest = sha256()

    with path.open("rb") as handle:

        for block in iter(
            lambda: handle.read(1024 * 1024),
            b"",
        ):

            digest.update(block)

    return digest.hexdigest()


def verify_recommendation_replay(
    context: RuntimeContext,
    journey_id: str,
) -> dict:

    """Verify repeatability against the selected release."""

    before = operational_database_fingerprint(
        context
    )

    first = execute_backend_preview(
        context,
        journey_id,
    )

    second = execute_backend_preview(
        context,
        journey_id,
    )

    after = operational_database_fingerprint(
        context
    )

    identical = (
        first == second
    )

    unchanged = (
        before == after
    )

    return {
        "journey_id": journey_id,

        "feature_release_id":
            context.feature_release_id,

        "input_fingerprint":
            first["fingerprints"]["planning_input"],

        "decision_fingerprint":
            first["recommendation"]["decision_sha256"],

        "recommendation_fingerprint":
            first["fingerprints"]["recommendation"],

        "evaluation_fingerprint":
            first["fingerprints"]["evaluation"],

        "identical_replay":
            identical,

        "operational_database_unchanged":
            unchanged,

        "passed":
            identical and unchanged,
    }
