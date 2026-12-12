"""Read-only baseline learning schedule previews."""

import json
import sqlite3
import subprocess
import sys

from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from hashlib import sha256

from dashboard.services.runtime_context import (
    RuntimeContext,
)

from dashboard.services.pipeline_service import (
    build_pipeline_environment,
)

from dashboard.services.learning_planner_service import (
    load_journey_inventory,
    operational_database_fingerprint,
)


class LearningScheduleError(ValueError):
    """Invalid or unavailable schedule preview."""


def require(condition, message):

    if not condition:
        raise LearningScheduleError(message)


def valid_minutes(value):

    return type(value) is int and value >= 0


def to_hours(value):

    if value is None:
        return None

    return value / 60


BACKEND_SCRIPT = """
import json
import sys

from src.planning.inputs import load_planning_input
from src.planning.recommender import recommend
from src.planning.evaluation import build_evaluation
from src.planning.scheduler import schedule_batch
from src.planning.schedule_validation import validate_batch

release_id = sys.argv[1]
backend = sys.argv[2]
journeys = sys.argv[3:]

items = []

for journey_id in journeys:

    p = load_planning_input(
        release_id,
        journey_id,
        backend=backend,
    )

    r = recommend(p)
    e = build_evaluation(p, r)

    items.append((p, r, e))

drafts = schedule_batch(items)

validate_batch(items, drafts)

result = {
    "feature_release_id": release_id,
    "backend": backend,
    "journey_ids": journeys,
    "independent_validation": "PASS",
    "drafts": [
        {
            "planning_input": p.as_dict(),
            "recommendation": r.as_dict(),
            "evaluation": e.as_dict(),
            "draft": d.as_dict(),
            "fingerprints": {
                "planning_input": p.fingerprint,
                "recommendation": r.fingerprint,
                "evaluation": e.fingerprint,
                "draft": d.fingerprint,
            },
        }
        for (p, r, e), d in zip(items, drafts)
    ],
}

print(json.dumps(result, allow_nan=False))
"""


def discover_batch_journeys(context):

    """Discover all published actionable journeys."""

    inventory = load_journey_inventory(context)

    journeys = sorted(
        row["journey_id"]
        for row in inventory
        if row["planning_status"] == "READY_FOR_REVIEW"
    )

    require(
        bool(journeys),
        "No actionable journeys available.",
    )

    require(
        len(journeys) == len(set(journeys)),
        "Duplicate journey identifiers.",
    )

    return journeys


def execute_schedule_preview(
    context: RuntimeContext,
    backend: str = "online",
) -> dict:

    """Execute and independently validate a baseline batch."""

    require(
        backend in {"online", "offline"},
        "Unsupported feature backend.",
    )

    journeys = discover_batch_journeys(context)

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
        backend,
        *journeys,
    ]

    try:

        result = subprocess.run(
            command,
            cwd=context.workspace,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )

    except subprocess.TimeoutExpired as exc:

        raise LearningScheduleError(
            "Schedule preview timed out."
        ) from exc

    except OSError as exc:

        raise LearningScheduleError(
            "Unable to launch scheduling backend."
        ) from exc

    if result.returncode != 0:

        raise LearningScheduleError(
            "Scheduling backend failed:\n"
            + (result.stderr or result.stdout)[-4000:]
        )

    try:

        payload = json.loads(result.stdout)

    except json.JSONDecodeError as exc:

        raise LearningScheduleError(
            "Scheduling backend returned invalid JSON."
        ) from exc

    validate_schedule_preview(
        context,
        payload,
        journeys,
        backend,
    )

    return payload

def validate_schedule_preview(
    context,
    payload,
    expected_journeys,
    expected_backend,
):

    """Validate batch identity and schedule provenance."""

    require(
        payload["feature_release_id"]
        == context.feature_release_id,
        "Batch feature release mismatch.",
    )

    require(
        payload["backend"] == expected_backend,
        "Batch backend mismatch.",
    )

    require(
        payload["journey_ids"] == expected_journeys,
        "Batch journey scope mismatch.",
    )

    require(
        payload["independent_validation"] == "PASS",
        "Independent schedule validation missing.",
    )

    entries = payload["drafts"]

    require(
        len(entries) == len(expected_journeys),
        "Batch cardinality mismatch.",
    )

    observed = []

    scope_fingerprints = set()

    for entry in entries:

        planning = entry["planning_input"]

        recommendation = entry["recommendation"]

        evaluation = entry["evaluation"]

        draft = entry["draft"]

        schedule = draft["schedule"]

        fingerprints = entry["fingerprints"]

        journey_id = schedule["journey_id"]

        observed.append(journey_id)

        scope_fingerprints.add(
            draft["batch_scope_sha256"]
        )

        require(
            planning["journey_id"]
            == recommendation["decision"]["journey_id"]
            == evaluation["evaluation"]["journey_id"]
            == journey_id,
            "Schedule journey identity mismatch.",
        )

        for envelope in (
            planning,
            recommendation,
            evaluation,
            draft,
        ):

            require(
                envelope["feature_release_id"]
                == context.feature_release_id,
                "Schedule feature release mismatch.",
            )

            require(
                envelope["decision_cutoff"]
                == context.decision_cutoff,
                "Schedule decision cutoff mismatch.",
            )

            require(
                envelope["selection_mode"]
                == "SNAPSHOT_REPLAY",
                "Expected explicit release pinning.",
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

            require(
                all(
                    envelope["lineage"].get(key) == value
                    for key, value
                    in expected_lineage.items()
                ),
                "Schedule lineage mismatch.",
            )

        require(
            draft["input_sha256"]
            == fingerprints["planning_input"],
            "Input fingerprint mismatch.",
        )

        require(
            draft["recommendation_sha256"]
            == fingerprints["recommendation"],
            "Recommendation fingerprint mismatch.",
        )

        require(
            draft["evaluation_spec_sha256"]
            == fingerprints["evaluation"],
            "Evaluation fingerprint mismatch.",
        )

        require(
            draft["decision_sha256"]
            == recommendation["decision_sha256"],
            "Decision fingerprint mismatch.",
        )

        require(
            draft["policy"]
            == "SERIAL_FULL_WEEK_CONDITIONAL",
            "Unexpected scheduling policy.",
        )

        require(
            schedule["status"] == "OK",
            "Actionable batch contains ineligible journey.",
        )

        require(
            schedule["conditional_only"] is True
            and schedule["capacity_reserved"] is False,
            "Schedule governance contract violated.",
        )

        reconcile_schedule(entry)

    require(
        observed == expected_journeys,
        "Schedule journey ordering mismatch.",
    )

    require(
        len(scope_fingerprints) == 1,
        "Mixed batch scope fingerprints.",
    )

def reconcile_schedule(entry):

    """Reconcile reported quantities with actual allocations."""

    schedule = entry["draft"]["schedule"]

    decision = entry["recommendation"]["decision"]

    evaluation = entry["evaluation"]["evaluation"]

    modules = schedule["modules"]

    weeks = schedule["weeks"]

    allocations = schedule["allocations"]

    module_index = {
        row["module_id"]: row
        for row in modules
    }

    week_index = {
        row["week_start"]: row
        for row in weeks
    }

    require(
        len(module_index) == len(modules),
        "Duplicate schedule modules.",
    )

    require(
        len(week_index) == len(weeks),
        "Duplicate schedule weeks.",
    )

    require(
        list(module_index)
        == [
            row["module_id"]
            for row in decision["selected_modules"]
        ],
        "Scheduled module inventory mismatch.",
    )

    module_totals = Counter()

    week_totals = Counter()

    observed_pairs = set()

    for allocation in allocations:

        module = allocation["module_id"]

        week = allocation["week_start"]

        minutes = allocation["minutes"]

        require(
            module in module_index,
            "Allocation references unknown module.",
        )

        require(
            week in week_index,
            "Allocation references unknown week.",
        )

        require(
            valid_minutes(minutes) and minutes > 0,
            "Invalid allocation minutes.",
        )

        pair = (module, week)

        require(
            pair not in observed_pairs,
            "Duplicate module-week allocation.",
        )

        observed_pairs.add(pair)

        module_totals[module] += minutes

        week_totals[week] += minutes

    for module in modules:

        for field in (
            "required_minutes",
            "allocated_minutes",
            "unallocated_minutes",
        ):

            require(
                valid_minutes(module[field]),
                f"Invalid module quantity: {field}",
            )

        require(
            module["required_minutes"]
            == module["allocated_minutes"]
            + module["unallocated_minutes"],
            "Module workload conservation failed.",
        )

        require(
            module["allocated_minutes"]
            == module_totals[module["module_id"]],
            "Module allocation subtotal mismatch.",
        )

    for week in weeks:

        for field in (
            "capacity_minutes",
            "allocated_minutes",
            "unused_minutes",
        ):

            require(
                valid_minutes(week[field]),
                f"Invalid weekly quantity: {field}",
            )

        require(
            week["capacity_minutes"]
            == week["allocated_minutes"]
            + week["unused_minutes"],
            "Weekly capacity conservation failed.",
        )

        require(
            week["allocated_minutes"]
            == week_totals[week["week_start"]],
            "Weekly allocation subtotal mismatch.",
        )

    required = sum(
        row["required_minutes"]
        for row in modules
    )

    allocated = sum(
        row["allocated_minutes"]
        for row in modules
    )

    unallocated = sum(
        row["unallocated_minutes"]
        for row in modules
    )

    capacity = sum(
        row["capacity_minutes"]
        for row in weeks
    )

    unused = sum(
        row["unused_minutes"]
        for row in weeks
    )

    require(
        required == schedule["required_minutes"],
        "Journey required workload mismatch.",
    )

    require(
        allocated == schedule["allocated_minutes"],
        "Journey allocated workload mismatch.",
    )

    require(
        unallocated == schedule["unallocated_minutes"],
        "Journey unallocated workload mismatch.",
    )

    require(
        capacity == schedule["known_capacity_minutes"],
        "Journey capacity mismatch.",
    )

    require(
        required == allocated + unallocated,
        "Journey workload conservation failed.",
    )

    require(
        capacity == allocated + unused,
        "Journey capacity conservation failed.",
    )

    require(
        allocated
        == sum(week_totals.values())
        == sum(module_totals.values()),
        "Cross-dimensional allocation mismatch.",
    )

    require(
        schedule["unknown_effort_count"]
        == evaluation["unknown_effort_count"],
        "Unknown evaluation effort mismatch.",
    )

    require(
        schedule["assessment_duration_hours"]
        == evaluation["assessment_duration_hours"],
        "Assessment duration mismatch.",
    )

    for milestone in schedule[
        "module_evaluation_milestones"
    ]:

        require(
            milestone["eligible_for_execution"] is False
            and milestone["scheduled_week"] is None
            and milestone["review_status"] == "NOT_STARTED",
            "Unauthorized milestone execution state.",
        )

    return {
        "journey_id": schedule["journey_id"],
        "required_minutes": required,
        "allocated_minutes": allocated,
        "unallocated_minutes": unallocated,
        "capacity_minutes": capacity,
        "unused_minutes": unused,
        "module_conservation": "PASS",
        "weekly_conservation": "PASS",
        "journey_conservation": "PASS",
        "governance_validation": "PASS",
    }

def select_journey_schedule(
    payload,
    journey_id,
):

    """Select a validated journey from the complete batch."""

    matches = [
        entry
        for entry in payload["drafts"]
        if entry["draft"]["schedule"]["journey_id"]
        == journey_id
    ]

    require(
        len(matches) == 1,
        "Journey schedule unavailable or ambiguous.",
    )

    return matches[0]

def build_weekly_records(entry):

    """Prepare weekly capacity and utilization records."""

    schedule = entry["draft"]["schedule"]

    records = []

    cumulative_capacity = 0

    cumulative_allocated = 0

    required = schedule["required_minutes"]

    for index, week in enumerate(
        schedule["weeks"],
        start=1,
    ):

        capacity = week["capacity_minutes"]

        allocated = week["allocated_minutes"]

        unused = week["unused_minutes"]

        cumulative_capacity += capacity

        cumulative_allocated += allocated

        records.append(
            {
                "week_number": index,

                "week_start":
                    week["week_start"],

                "week_end":
                    week["week_end"],

                "capacity_hours":
                    to_hours(capacity),

                "allocated_hours":
                    to_hours(allocated),

                "unused_hours":
                    to_hours(unused),

                "utilization": (
                    allocated / capacity
                    if capacity > 0
                    else None
                ),

                "cumulative_capacity_hours":
                    to_hours(cumulative_capacity),

                "cumulative_allocated_hours":
                    to_hours(cumulative_allocated),

                "remaining_required_hours":
                    to_hours(
                        required - cumulative_allocated
                    ),

                "capacity_status":
                    week["capacity_status"],
            }
        )

    return records

def build_module_records(entry):

    """Prepare module-level allocation and evaluation details."""

    schedule = entry["draft"]["schedule"]

    recommendation = entry[
        "recommendation"
    ]["decision"]

    catalogue = {
        row["module_id"]: row
        for row in recommendation["selected_modules"]
    }

    milestones = {
        row["module_id"]: row
        for row in schedule[
            "module_evaluation_milestones"
        ]
    }

    records = []

    for sequence, module in enumerate(
        schedule["modules"],
        start=1,
    ):

        module_id = module["module_id"]

        required = module["required_minutes"]

        allocated = module["allocated_minutes"]

        unallocated = module["unallocated_minutes"]

        if allocated == required:

            status = "FULLY_ALLOCATED"

        elif allocated > 0:

            status = "PARTIALLY_ALLOCATED"

        else:

            status = "NOT_ALLOCATED"

        milestone = milestones[module_id]

        records.append(
            {
                "sequence": sequence,

                "module_id": module_id,

                "module_name":
                    catalogue[module_id]["module_name"],

                "required_hours":
                    to_hours(required),

                "allocated_hours":
                    to_hours(allocated),

                "unallocated_hours":
                    to_hours(unallocated),

                "allocation_ratio":
                    allocated / required,

                "allocation_status":
                    status,

                "first_week":
                    module["first_week"],

                "completion_week":
                    module["completion_week"],

                "prerequisite_ids":
                    module["prerequisite_ids"],

                "evaluation_timing_status":
                    milestone["timing_status"],

                "evaluation_review_status":
                    milestone["review_status"],

                "eligible_for_execution":
                    milestone["eligible_for_execution"],
            }
        )

    return records

def build_timeline_records(entry):

    """Prepare weekly allocation segments for visualization."""

    schedule = entry["draft"]["schedule"]

    catalogue = {
        row["module_id"]: row
        for row in entry[
            "recommendation"
        ]["decision"]["selected_modules"]
    }

    records = []

    for allocation in schedule["allocations"]:

        module_id = allocation["module_id"]

        start = date.fromisoformat(
            allocation["week_start"]
        )

        end = start + timedelta(days=7)

        records.append(
            {
                "module_id": module_id,

                "module_name":
                    catalogue[module_id]["module_name"],

                "bucket_start":
                    start.isoformat(),

                "bucket_end_exclusive":
                    end.isoformat(),

                "allocated_hours":
                    to_hours(allocation["minutes"]),

                "within_week_sequence":
                    allocation["within_week_sequence"],

                "conditional_only": True,
            }
        )

    return records

def build_schedule_summary(entry):

    """Produce journey-level schedule business metrics."""

    schedule = entry["draft"]["schedule"]

    modules = build_module_records(entry)

    required = schedule["required_minutes"]

    allocated = schedule["allocated_minutes"]

    capacity = schedule["known_capacity_minutes"]

    unallocated = schedule["unallocated_minutes"]

    allocated_weeks = [
        row["week_start"]
        for row in schedule["weeks"]
        if row["allocated_minutes"] > 0
    ]

    counts = Counter(
        row["allocation_status"]
        for row in modules
    )

    return {
        "journey_id":
            schedule["journey_id"],

        "employee_id":
            schedule["employee_id"],

        "window_start":
            schedule["window_start"],

        "deadline_exclusive":
            schedule["deadline_exclusive"],

        "required_hours":
            to_hours(required),

        "allocated_hours":
            to_hours(allocated),

        "unallocated_hours":
            to_hours(unallocated),

        "capacity_hours":
            to_hours(capacity),

        "unused_capacity_hours":
            to_hours(capacity - allocated),

        "allocation_ratio": (
            allocated / required
            if required > 0
            else None
        ),

        "capacity_utilization": (
            allocated / capacity
            if capacity > 0
            else None
        ),

        "total_modules":
            len(modules),

        "fully_allocated_modules":
            counts["FULLY_ALLOCATED"],

        "partially_allocated_modules":
            counts["PARTIALLY_ALLOCATED"],

        "unallocated_modules":
            counts["NOT_ALLOCATED"],

        "available_weeks":
            len(schedule["weeks"]),

        "allocated_weeks":
            len(allocated_weeks),

        "last_allocated_week": (
            max(allocated_weeks)
            if allocated_weeks
            else None
        ),

        "unknown_effort_count":
            schedule["unknown_effort_count"],

        "assessment_duration_hours":
            schedule["assessment_duration_hours"],

        "calendar_complete":
            schedule["calendar_complete"],

        "missing_calendar_days":
            schedule["missing_calendar_days"],

        "partial_weeks":
            len(schedule["partial_weeks"]),

        "learning_allocation_status":
            schedule["learning_allocation_status"],

        "full_feasibility":
            schedule["full_feasibility"],

        "exceptions":
            schedule["exceptions"],

        "conditional_only":
            schedule["conditional_only"],

        "capacity_reserved":
            schedule["capacity_reserved"],
    }


def build_batch_summary(payload):

    """Reconcile portfolio-level scheduling quantities."""

    journeys = [
        build_schedule_summary(entry)
        for entry in payload["drafts"]
    ]

    required = sum(
        row["required_hours"]
        for row in journeys
    )

    allocated = sum(
        row["allocated_hours"]
        for row in journeys
    )

    unallocated = sum(
        row["unallocated_hours"]
        for row in journeys
    )

    capacity = sum(
        row["capacity_hours"]
        for row in journeys
    )

    return {
        "journey_count":
            len(journeys),

        "required_hours":
            required,

        "allocated_hours":
            allocated,

        "unallocated_hours":
            unallocated,

        "capacity_hours":
            capacity,

        "unused_capacity_hours":
            capacity - allocated,

        "allocation_ratio": (
            allocated / required
            if required > 0
            else None
        ),

        "capacity_utilization": (
            allocated / capacity
            if capacity > 0
            else None
        ),

        "infeasible_journeys":
            sum(
                row["full_feasibility"] == "INFEASIBLE"
                for row in journeys
            ),

        "unknown_feasibility_journeys":
            sum(
                row["full_feasibility"] == "UNKNOWN"
                for row in journeys
            ),

        "feasible_journeys":
            sum(
                row["full_feasibility"] == "FEASIBLE"
                for row in journeys
            ),

        "unknown_effort_count":
            sum(
                row["unknown_effort_count"]
                for row in journeys
            ),

        "journeys": journeys,
    }

def compare_persisted_baseline(
    context,
    payload,
):

    """Compare verified previews with version-one baseline plans."""

    database = (
        context.workspace
        / "operational"
        / "operational-plans.sqlite3"
    ).resolve()

    require(
        database.is_file(),
        "Operational database is missing.",
    )

    with closing(
        sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )
    ) as connection:

        connection.row_factory = sqlite3.Row

        app_id = connection.execute(
            "PRAGMA application_id"
        ).fetchone()[0]

        version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        require(
            app_id == 0x534B5038
            and version == 1,
            "Unexpected operational database format.",
        )

        rows = connection.execute(
            """
            SELECT
                r.revision_id,
                r.journey_id,
                r.version,
                r.parent_id,
                r.content,
                r.content_sha256,
                s.status
            FROM plan_revisions AS r
            JOIN plan_state AS s
                USING (revision_id)
            WHERE r.version = 1
            ORDER BY r.journey_id
            """
        ).fetchall()

    index = {
        row["journey_id"]: row
        for row in rows
    }

    require(
        set(index) == set(payload["journey_ids"]),
        "Persisted baseline batch inventory mismatch.",
    )

    results = []

    for entry in payload["drafts"]:

        preview = entry["draft"]

        journey = preview["schedule"]["journey_id"]

        row = index[journey]

        raw = row["content"]

        require(
            sha256(raw).hexdigest()
            == row["content_sha256"],
            "Persisted baseline content hash mismatch.",
        )

        require(
            row["parent_id"] is None,
            "Baseline revision has unexpected parent.",
        )

        content = json.loads(raw)

        require(
            "replanning" not in content,
            "Version-one baseline contains event revision.",
        )

        persisted = content["schedule"]

        require(
            persisted["feature_release_id"]
            == context.feature_release_id,
            "Persisted baseline release mismatch.",
        )

        require(
            persisted["schedule"]["journey_id"]
            == journey,
            "Persisted baseline journey mismatch.",
        )

        same_schedule = (
            persisted["schedule"]
            == preview["schedule"]
        )

        same_schedule_hash = (
            persisted["schedule_sha256"]
            == preview["schedule_sha256"]
        )

        same_batch_scope = (
            persisted["batch_scope_sha256"]
            == preview["batch_scope_sha256"]
        )

        results.append(
            {
                "journey_id": journey,

                "revision_id":
                    row["revision_id"],

                "revision_version":
                    row["version"],

                "current_review_status":
                    row["status"],

                "schedule_matches":
                    same_schedule,

                "schedule_hash_matches":
                    same_schedule_hash,

                "batch_scope_matches":
                    same_batch_scope,

                "persisted_schedule_sha256":
                    persisted["schedule_sha256"],

                "preview_schedule_sha256":
                    preview["schedule_sha256"],

                "passed": (
                    same_schedule
                    and same_schedule_hash
                ),
            }
        )

    return results

def verify_schedule_replay(
    context,
    backend="online",
):

    """Verify repeatability without persisting new plans."""

    before = operational_database_fingerprint(
        context
    )

    first = execute_schedule_preview(
        context,
        backend,
    )

    second = execute_schedule_preview(
        context,
        backend,
    )

    after = operational_database_fingerprint(
        context
    )

    identical = first == second

    unchanged = before == after

    return {
        "feature_release_id":
            context.feature_release_id,

        "backend": backend,

        "journey_ids":
            first["journey_ids"],

        "identical_replay":
            identical,

        "operational_database_unchanged":
            unchanged,

        "schedule_fingerprints": {
            entry["draft"]["schedule"]["journey_id"]:
                entry["draft"]["schedule_sha256"]

            for entry in first["drafts"]
        },

        "passed":
            identical and unchanged,
    }