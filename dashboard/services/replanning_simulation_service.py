"""Governed operational replay and counterfactual replanning."""

import json
import os
import subprocess
import sys

from copy import deepcopy
from hashlib import sha256

from dashboard.services.replanning_service import (
    ReplanningError,
    database_fingerprint,
    load_replanning_cases,
    select_replanning_case,
    require,
)

from dashboard.services.simulation_workspace_service import (
    isolated_operational_database,
    count_database_records,
)

from src.features.publication import canonical

from src.planning.scheduler import ScheduleDraft

from src.planning.events import (
    validate_event,
    validate_visibility,
    hours_to_minutes,
)

from src.planning.capacity_overlay import (
    build_capacity_overlay,
)

from src.planning.work_evidence import (
    reconcile_work,
    validate_work_evidence,
)

from src.planning.replanner import build_replan


def load_event_message(context, event_id):

    """Retrieve an existing recorded event envelope."""

    path = context.workspace / "events.jsonl"

    messages = [
        json.loads(line)
        for line in path.read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]

    matches = [
        message
        for message in messages
        if message["event"]["event_id"] == event_id
    ]

    require(
        len(matches) == 1,
        "Event message missing or ambiguous.",
    )

    message = matches[0]

    require(
        set(message) == {
            "event",
            "received_at",
            "as_of",
            "work_evidence",
        },
        "Invalid recorded event envelope.",
    )

    validate_event(message["event"])

    return message


def load_recorded_receipt(context, event_id):

    """Retrieve the original persisted delivery receipt."""

    path = (
        context.logs_directory
        / "10_event_delivery.stdout"
    )

    records = [
        json.loads(line)
        for line in path.read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]

    matches = [
        row["receipt"]
        for row in records
        if row["status"] == "DRAFT_RECEIPT"
        and row["receipt"]["event_id"] == event_id
    ]

    require(
        len(matches) == 1,
        "Original event receipt missing or ambiguous.",
    )

    return matches[0]

def execute_workspace_python(
    context,
    arguments,
    *,
    input_text=None,
):

    """Execute Python using the isolated run's backend."""

    workspace = context.workspace.resolve()

    environment = os.environ.copy()

    for name in (
        "PYTHONPATH",
        "BRONZE_SNAPSHOT_ID",
        "QUALITY_RUN_ID",
        "STORAGE_RELEASE_ID",
        "FEATURE_RELEASE_ID",
        "DECISION_CUTOFF",
    ):

        environment.pop(name, None)

    environment["PYTHONPATH"] = str(workspace)

    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    result = subprocess.run(
        [
            sys.executable,
            "-B",
            *arguments,
        ],
        cwd=workspace,
        env=environment,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    if result.returncode != 0:

        raise ReplanningError(
            "Isolated backend execution failed. "
            f"Return code: {result.returncode}. "
            f"STDERR: {result.stderr[-2000:]}"
        )

    return result

def replay_existing_event(
    context,
    event_id,
):

    """Replay an existing event without mutating
    the authoritative operational database.
    """

    message = load_event_message(
        context,
        event_id,
    )

    expected_receipt = load_recorded_receipt(
        context,
        event_id,
    )

    before_source = database_fingerprint(
        context
    )

    with isolated_operational_database(
        context
    ) as sandbox:

        counts_before = count_database_records(
            sandbox
        )

        result = execute_workspace_python(
            context,
            [
                "-m",
                "src.orchestration.event_listener",
                "--database-dir",
                str(sandbox),
                "--routes",
                str(
                    context.workspace
                    / "routes.json"
                ),
            ],
            input_text=(
                json.dumps(message) + "\n"
            ),
        )

        records = [
            json.loads(line)
            for line in result.stdout.splitlines()
            if line.strip()
        ]

        require(
            len(records) == 1,
            "Unexpected event listener response.",
        )

        response = records[0]

        require(
            response["status"] == "DRAFT_RECEIPT",
            "Event replay was not confirmed.",
        )

        receipt = response["receipt"]

        require(
            receipt == expected_receipt,
            "Replay receipt differs from "
            "the original receipt.",
        )

        require(
            receipt["approval_granted"] is False,
            "Unexpected automatic approval.",
        )

        counts_after = count_database_records(
            sandbox
        )

        require(
            counts_before == counts_after,
            "Replay unexpectedly changed "
            "operational record counts.",
        )

    after_source = database_fingerprint(
        context
    )

    require(
        before_source == after_source,
        "Authoritative database changed.",
    )

    return {
        "event_id": event_id,

        "journey_id":
            receipt["journey_id"],

        "execution_mode":
            "ISOLATED_EXISTING_EVENT_REPLAY",

        "receipt_matches_original": True,

        "record_counts_unchanged": True,

        "authoritative_database_unchanged": True,

        "sandbox_removed":
            not sandbox.exists(),

        "new_revisions":
            counts_after["plan_revisions"]
            - counts_before["plan_revisions"],

        "new_requests":
            counts_after["requests"]
            - counts_before["requests"],

        "automatic_approval":
            receipt["approval_granted"],

        "processing_seconds":
            response["duration_seconds"],

        "record_counts_before":
            counts_before,

        "record_counts_after":
            counts_after,

        "receipt":
            receipt,

        "passed": True,
    }

CURRENCY_SCRIPT = """
import json
import sys

from pathlib import Path

from src.planning.repository import PlanRepository

from src.governance.principal import (
    PrincipalContext,
    Role,
    Purpose,
)

from src.governance.plan_currency import (
    PlanCurrencyService,
)

directory = Path(sys.argv[1])

journey_id = sys.argv[2]

repository = PlanRepository(directory)

principal = PrincipalContext(
    principal_id="dashboard-demo-planner",
    role=Role.PLANNER,
    purpose=Purpose.PLANNING,
    journey_ids=frozenset({journey_id}),
    tools=frozenset({"get_journey"}),
)

projection = PlanCurrencyService(
    repository
).read(
    journey_id,
    principal,
)

print(
    json.dumps(
        projection.as_dict(),
        allow_nan=False,
    )
)
"""


def inspect_governed_currency(
    context,
    journey_id,
):

    """Execute the trusted currency service
    against a consistent sandbox snapshot.
    """

    with isolated_operational_database(
        context
    ) as sandbox:

        counts_before = count_database_records(
            sandbox
        )

        result = execute_workspace_python(
            context,
            [
                "-c",
                CURRENCY_SCRIPT,
                str(sandbox),
                journey_id,
            ],
        )

        projection = json.loads(
            result.stdout
        )

        require(
            projection["journey_id"] == journey_id,
            "Currency projection journey mismatch.",
        )

        require(
            projection["read_consistency"]
            == "SINGLE_SQLITE_TRANSACTION",
            "Currency projection consistency mismatch.",
        )

        counts_after = count_database_records(
            sandbox
        )

        require(
            counts_before == counts_after,
            "Currency inspection changed "
            "operational record counts.",
        )

    return {
        "journey_id": journey_id,

        "execution_mode":
            "ISOLATED_GOVERNED_CURRENCY_READ",

        "principal_role":
            "PLANNER",

        "principal_purpose":
            "PLANNING",

        "simulated_identity": True,

        "projection":
            projection,

        "record_counts_unchanged": True,

        "sandbox_removed":
            not sandbox.exists(),
    }

COUNTERFACTUAL_SCRIPT = """
import json
import sys

from src.features.publication import canonical

from src.planning.scheduler import ScheduleDraft

from src.planning.events import (
    validate_event,
    validate_visibility,
)

from src.planning.capacity_overlay import (
    build_capacity_overlay,
)

from src.planning.work_evidence import (
    reconcile_work,
    validate_work_evidence,
)

from src.planning.replanner import build_replan

from src.planning.replan_validation import (
    validate_replan,
)

from src.planning.timeline_diff import (
    build_timeline_diff,
)

from src.planning.event_repository import (
    build_operational_bundle,
    verify_operational_bundle,
)

payload = json.load(sys.stdin)

draft = ScheduleDraft(
    canonical(payload["baseline_schedule"])
)

message = payload["message"]

event = validate_event(
    message["event"]
)

visible = validate_visibility(
    event,
    decision_cutoff=(
        draft.as_dict()["decision_cutoff"]
    ),
    received_at=message["received_at"],
    as_of=message["as_of"],
)

evidence = [
    validate_work_evidence(row)
    for row in message["work_evidence"]
]

overlay = build_capacity_overlay(
    draft,
    [visible],
)

work = reconcile_work(
    draft,
    evidence,
    as_of=message["as_of"],
)

candidate = build_replan(
    draft,
    overlay,
    work,
)

validation = validate_replan(
    draft,
    overlay,
    work,
    candidate,
)

validation_data = validation.as_dict()

if validation_data["validation_status"] != "VALID":
    raise ValueError(
        "Counterfactual validation failed"
    )

if validation_data["approval_granted"] is not False:
    raise ValueError(
        "Unexpected approval"
    )

timeline = build_timeline_diff(
    draft,
    overlay,
    work,
    candidate,
)

print(
    json.dumps(
        {
            "event":
                event.as_dict(),

            "event_sha256":
                event.fingerprint,

            "capacity_overlay":
                overlay.as_dict(),

            "work_reconciliation":
                work.as_dict(),

            "replan":
                candidate.as_dict(),

            "replan_sha256":
                candidate.fingerprint,

            "validation":
                validation_data,

            "validation_sha256":
                validation.fingerprint,

            "timeline_diff":
                timeline.as_dict(),

            "timeline_diff_sha256":
                timeline.fingerprint,
        },
        allow_nan=False,
    )
)
"""

def simulate_capacity_change(
    context,
    journey_id,
    new_learning_hours,
):

    """Recalculate an isolated what-if scenario.

    This is an alternative to the recorded event,
    not an additional cumulative event.
    """

    hours_to_minutes(new_learning_hours)

    cases = load_replanning_cases(
        context
    )

    case = select_replanning_case(
        cases,
        journey_id,
    )

    require(
        len(case["event_ids"]) == 1,
        "Counterfactual simulation requires "
        "exactly one recorded event.",
    )

    original_event_id = case[
        "event_ids"
    ][0]

    original = load_event_message(
        context,
        original_event_id,
    )

    message = deepcopy(original)

    original_hours = message[
        "event"
    ]["original_learning_hours"]

    require(
        new_learning_hours != original_hours,
        "The event must change original capacity.",
    )

    simulated_event_id = (
        "SIM_"
        + sha256(
            canonical(
                {
                    "original_event_id":
                        original_event_id,

                    "feature_release_id":
                        context.feature_release_id,

                    "new_learning_hours":
                        new_learning_hours,
                }
            )
        ).hexdigest()[:24]
    )

    message["event"][
        "event_id"
    ] = simulated_event_id

    message["event"][
        "new_learning_hours"
    ] = new_learning_hours

    message["event"][
        "reason_category"
    ] = "COUNTERFACTUAL_SIMULATION"

    validate_event(
        message["event"]
    )

    payload = {
        "baseline_schedule":
            case["bundle"]["baseline_schedule"],

        "message":
            message,
    }

    before = database_fingerprint(
        context
    )

    result = execute_workspace_python(
        context,
        [
            "-c",
            COUNTERFACTUAL_SCRIPT,
        ],
        input_text=json.dumps(
            payload,
            allow_nan=False,
        ),
    )

    output = json.loads(
        result.stdout
    )

    after = database_fingerprint(
        context
    )

    require(
        before == after,
        "Authoritative database changed.",
    )

    recorded = case[
        "bundle"
    ]["replan"]

    simulated = output["replan"]

    validation = output["validation"]

    require(
        validation["validation_status"] == "VALID",
        "Independent counterfactual validation failed.",
    )

    require(
        validation["replan_sha256"]
        == output["replan_sha256"],
        "Validation certificate lineage mismatch.",
    )

    require(
        validation["check_count"]
        == len(validation["checks"]),
        "Validation check count mismatch.",
    )

    require(
        validation["allocation_algorithm_reexecuted"]
        is False,
        "Expected independent validation.",
    )

    require(
        validation["approval_granted"] is False,
        "Unexpected approval.",
    )

    require(
        output["timeline_diff"]["replan_sha256"]
        == output["replan_sha256"],
        "Timeline lineage mismatch.",
    )

    require(
        output["timeline_diff"]["validation_sha256"]
        == output["validation_sha256"],
        "Timeline validation lineage mismatch.",
    )

    require(
        simulated["journey_id"] == journey_id,
        "Simulated journey identity mismatch.",
    )

    require(
        simulated["required_minutes"]
        == recorded["required_minutes"],
        "Simulated workload changed.",
    )

    require(
        simulated["required_minutes"]
        == simulated["completed_minutes"]
        + simulated["protected_minutes"]
        + simulated["flexible_allocated_minutes"]
        + simulated["unallocated_minutes"],
        "Simulated workload conservation failed.",
    )

    require(
        simulated["capacity_reserved"] is False,
        "Unexpected capacity reservation.",
    )

    require(
        simulated["eligible_for_execution"] is False,
        "Unexpected execution authorization.",
    )

    require(
        simulated["conditional_only"] is True,
        "Unexpected execution state.",
    )

    return {
        "journey_id":
            journey_id,

        "execution_mode":
            "UNPERSISTED_COUNTERFACTUAL_PREVIEW",

        "original_event_id":
            original_event_id,

        "simulated_event_id":
            simulated_event_id,

        "original_weekly_capacity_hours":
            original_hours,

        "recorded_weekly_capacity_hours":
            original["event"]["new_learning_hours"],

        "simulated_weekly_capacity_hours":
            new_learning_hours,

        "required_hours":
            simulated["required_minutes"] / 60,

        "recorded_capacity_hours":
            recorded["revised_capacity_minutes"] / 60,

        "simulated_capacity_hours":
            simulated["revised_capacity_minutes"] / 60,

        "recorded_eligible_capacity_hours":
            recorded["eligible_capacity_minutes"] / 60,

        "simulated_eligible_capacity_hours":
            simulated["eligible_capacity_minutes"] / 60,

        "recorded_allocated_hours":
            recorded["allocated_minutes"] / 60,

        "simulated_allocated_hours":
            simulated["allocated_minutes"] / 60,

        "recorded_shortage_hours":
            recorded["unallocated_minutes"] / 60,

        "simulated_shortage_hours":
            simulated["unallocated_minutes"] / 60,

        "recorded_feasibility":
            recorded["full_feasibility"],

        "simulated_feasibility":
            simulated["full_feasibility"],

        "workload_conservation":
            "PASS",

        "independent_validation":
            validation["validation_status"],

        "independent_validation_checks":
            validation["check_count"],

        "validation_sha256":
            output["validation_sha256"],

        "timeline_diff_sha256":
            output["timeline_diff_sha256"],

        "optimality_certified":
            validation["optimality_certified"],

        "approval_granted":
            validation["approval_granted"],

        "authoritative_database_unchanged":
            True,

        "revision_persisted":
            False,

        "capacity_reserved":
            False,

        "artifacts":
            output,
    }

