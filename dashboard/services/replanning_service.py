"""Read-only inspection of persisted operational replanning artifacts."""

import json
import sqlite3

from collections import Counter
from contextlib import closing
from hashlib import sha256

from dashboard.services.runtime_context import (
    RuntimeContext,
)


class ReplanningError(ValueError):
    """Invalid or unavailable replanning artifacts."""


def require(condition, message):

    if not condition:

        raise ReplanningError(message)


def to_hours(minutes):

    if minutes is None:

        return None

    return minutes / 60


def valid_minutes(value):

    return type(value) is int and value >= 0


def get_database_path(context):

    database = (
        context.workspace
        / "operational"
        / "operational-plans.sqlite3"
    ).resolve()

    require(
        database.is_file(),
        "Operational database does not exist.",
    )

    return database


def database_fingerprint(context):

    """Calculate the current database file fingerprint."""

    database = get_database_path(
        context
    )

    return sha256(
        database.read_bytes()
    ).hexdigest()


def load_revision_inventory(
    context: RuntimeContext,
):

    """Read persisted plan revisions in a consistent transaction."""

    database = get_database_path(
        context
    )

    with closing(
        sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )
    ) as connection:

        connection.row_factory = sqlite3.Row

        connection.execute(
            "PRAGMA query_only = ON"
        )

        connection.execute("BEGIN")

        application_id = connection.execute(
            "PRAGMA application_id"
        ).fetchone()[0]

        schema_version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        require(
            application_id == 0x534B5038
            and schema_version == 1,
            "Unexpected operational database format.",
        )

        rows = connection.execute(
            """
            SELECT
                r.revision_id,
                r.journey_id,
                r.employee_id,
                r.version,
                r.parent_id,
                r.content,
                r.content_sha256,
                s.status
            FROM plan_revisions AS r
            LEFT JOIN plan_state AS s
                USING (revision_id)
            ORDER BY
                r.journey_id,
                r.version
            """
        ).fetchall()

        inventory = []

        for row in rows:

            raw = row["content"]

            require(
                sha256(raw).hexdigest()
                == row["content_sha256"],
                "Persisted revision content hash mismatch.",
            )

            content = json.loads(raw)

            schedule = content["schedule"]

            require(
                schedule["feature_release_id"]
                == context.feature_release_id,
                "Persisted feature release mismatch.",
            )

            require(
                schedule["decision_cutoff"]
                == context.decision_cutoff,
                "Persisted decision cutoff mismatch.",
            )

            require(
                schedule["schedule"]["journey_id"]
                == row["journey_id"],
                "Persisted journey mismatch.",
            )

            require(
                schedule["schedule"]["employee_id"]
                == row["employee_id"],
                "Persisted employee mismatch.",
            )

            require(
                row["status"] is not None,
                "Revision review state is missing.",
            )

            inventory.append(
                {
                    "revision_id":
                        row["revision_id"],

                    "journey_id":
                        row["journey_id"],

                    "employee_id":
                        row["employee_id"],

                    "version":
                        row["version"],

                    "parent_id":
                        row["parent_id"],

                    "review_status":
                        row["status"],

                    "content_sha256":
                        row["content_sha256"],

                    "is_operational":
                        "replanning" in content,

                    "content":
                        content,
                }
            )

        connection.rollback()

    require(
        bool(inventory),
        "No operational plan revisions found.",
    )

    return inventory

def load_replanning_cases(context):

    """Find baseline and event-revised plan pairs."""

    inventory = load_revision_inventory(
        context
    )

    index = {
        row["revision_id"]: row
        for row in inventory
    }

    require(
        len(index) == len(inventory),
        "Duplicate revision identifiers.",
    )

    cases = []

    for revised in inventory:

        if not revised["is_operational"]:

            continue

        journey = revised["journey_id"]

        baselines = [
            row
            for row in inventory
            if row["journey_id"] == journey
            and row["version"] == 1
            and not row["is_operational"]
        ]

        require(
            len(baselines) == 1,
            "Missing or ambiguous baseline revision.",
        )

        baseline = baselines[0]

        require(
            baseline["parent_id"] is None,
            "Baseline revision has a parent.",
        )

        parent = index.get(
            revised["parent_id"]
        )

        require(
            parent is not None,
            "Revised plan parent does not exist.",
        )

        require(
            parent["journey_id"] == journey,
            "Cross-journey revision parent.",
        )

        require(
            parent["employee_id"]
            == revised["employee_id"],
            "Cross-employee revision parent.",
        )

        require(
            revised["version"]
            == parent["version"] + 1,
            "Revision version sequence mismatch.",
        )

        bundle = revised[
            "content"
        ]["replanning"]

        case = {
            "journey_id": journey,

            "employee_id":
                revised["employee_id"],

            "baseline_revision":
                baseline,

            "parent_revision":
                parent,

            "revised_revision":
                revised,

            "bundle":
                bundle,

            "event_ids": [
                item["event"]["event_id"]

                for item in bundle[
                    "capacity_overlay"
                ]["events"]
            ],
        }

        reconcile_replanning_case(
            case
        )

        cases.append(case)

    return cases


def select_replanning_case(
    cases,
    journey_id,
    revision_id=None,
):

    """Select a specific persisted operational scenario."""

    matches = [
        case for case in cases
        if case["journey_id"] == journey_id
        and (
            revision_id is None
            or case["revised_revision"]["revision_id"]
            == revision_id
        )
    ]

    require(
        len(matches) == 1,
        "Replanning case unavailable or ambiguous.",
    )

    return matches[0]

def reconcile_replanning_case(case):

    """Reconcile persisted replanning quantities.

    This supplements rather than replaces the
    original independent backend validator.
    """

    baseline = case[
        "baseline_revision"
    ]["content"]["schedule"]["schedule"]

    bundle = case["bundle"]

    overlay = bundle["capacity_overlay"]

    work = bundle["work_reconciliation"]

    revised = bundle["replan"]

    validation = bundle["validation"]

    timeline = bundle["timeline_diff"]

    summary = timeline["summary"]

    journey = case["journey_id"]

    employee = case["employee_id"]

    for artifact in (
        overlay,
        work,
        revised,
        validation,
        timeline,
    ):

        require(
            artifact["journey_id"] == journey,
            "Replanning artifact journey mismatch.",
        )

        require(
            artifact["employee_id"] == employee,
            "Replanning artifact employee mismatch.",
        )

    require(
        bundle["baseline_schedule"]
        == case["baseline_revision"]["content"]["schedule"],
        "Baseline artifact mismatch.",
    )

    require(
        validation["validation_status"] == "VALID",
        "Recorded independent validation is not valid.",
    )

    require(
        validation["check_count"]
        == len(validation["checks"]),
        "Validation check count mismatch.",
    )

    require(
        validation["replan_sha256"]
        == bundle["replan_sha256"],
        "Validation replan lineage mismatch.",
    )

    require(
        timeline["replan_sha256"]
        == bundle["replan_sha256"],
        "Timeline replan lineage mismatch.",
    )

    require(
        timeline["validation_sha256"]
        == bundle["validation_sha256"],
        "Timeline validation lineage mismatch.",
    )

    required = revised["required_minutes"]

    completed = revised["completed_minutes"]

    protected = revised["protected_minutes"]

    flexible = revised["flexible_allocated_minutes"]

    unallocated = revised["unallocated_minutes"]

    allocated = revised["allocated_minutes"]

    original_capacity = overlay[
        "original_capacity_minutes"
    ]

    revised_capacity = overlay[
        "revised_capacity_minutes"
    ]

    eligible_capacity = revised[
        "eligible_capacity_minutes"
    ]

    excluded_capacity = revised[
        "excluded_capacity_minutes"
    ]

    for quantity in (
        required,
        completed,
        protected,
        flexible,
        unallocated,
        allocated,
        original_capacity,
        revised_capacity,
        eligible_capacity,
        excluded_capacity,
    ):

        require(
            valid_minutes(quantity),
            "Invalid integer-minute quantity.",
        )

    require(
        required == baseline["required_minutes"],
        "Replanning workload changed.",
    )

    require(
        required
        == completed + protected + flexible + unallocated,
        "Revised workload conservation failed.",
    )

    require(
        allocated == protected + flexible,
        "Revised allocation conservation failed.",
    )

    require(
        original_capacity
        + overlay["capacity_delta_minutes"]
        == revised_capacity,
        "Capacity overlay conservation failed.",
    )

    require(
        revised_capacity
        == eligible_capacity + excluded_capacity,
        "Eligible capacity conservation failed.",
    )

    require(
        original_capacity
        == baseline["known_capacity_minutes"],
        "Baseline capacity mismatch.",
    )

    require(
        work["completed_minutes"] == completed,
        "Completed-work reconciliation mismatch.",
    )

    require(
        work["protected_minutes"] == protected,
        "Protected-work reconciliation mismatch.",
    )

    require(
        work["outstanding_minutes"]
        == required - completed,
        "Outstanding workload mismatch.",
    )

    require(
        sum(
            row["minutes"]
            for row in revised["allocations"]
        ) == allocated,
        "Revised allocation subtotal mismatch.",
    )

    require(
        sum(
            row["required_minutes"]
            for row in revised["modules"]
        ) == required,
        "Revised module requirement mismatch.",
    )

    require(
        sum(
            row["unallocated_minutes"]
            for row in revised["modules"]
        ) == unallocated,
        "Revised module shortage mismatch.",
    )

    require(
        sum(
            row["eligible_capacity_minutes"]
            for row in revised["weeks"]
        ) == eligible_capacity,
        "Weekly eligible capacity mismatch.",
    )

    for module in revised["modules"]:

        require(
            module["required_minutes"]
            == module["completed_minutes"]
            + module["protected_minutes"]
            + module["flexible_allocated_minutes"]
            + module["unallocated_minutes"],
            "Individual module conservation failed.",
        )

    for week in revised["weeks"]:

        capacity = week["eligible_capacity_minutes"]

        protected_minutes = week["protected_minutes"]

        free_capacity = max(
            0,
            capacity - protected_minutes,
        )

        require(
            week["flexible_allocated_minutes"]
            <= free_capacity,
            "Flexible allocation exceeds residual capacity.",
        )

        require(
            week["unused_flexible_capacity_minutes"]
            == free_capacity
            - week["flexible_allocated_minutes"],
            "Residual capacity conservation failed.",
        )

        require(
            week["protected_overload_minutes"]
            == max(
                0,
                protected_minutes - capacity,
            ),
            "Protected overload mismatch.",
        )

        if not week["eligible_for_new_work"]:

            require(
                week["flexible_allocated_minutes"] == 0,
                "Flexible work allocated outside time fence.",
            )

    require(
        summary["before_allocated_minutes"]
        == baseline["allocated_minutes"],
        "Timeline baseline allocation mismatch.",
    )

    require(
        summary["after_allocated_minutes"]
        == allocated,
        "Timeline revised allocation mismatch.",
    )

    require(
        summary["after_unallocated_minutes"]
        == unallocated,
        "Timeline revised shortage mismatch.",
    )

    require(
        summary["allocation_delta_minutes"]
        == allocated - baseline["allocated_minutes"],
        "Timeline allocation delta mismatch.",
    )

    require(
        summary["unallocated_delta_minutes"]
        == unallocated - baseline["unallocated_minutes"],
        "Timeline shortage delta mismatch.",
    )

    require(
        revised["conditional_only"] is True,
        "Conditional planning restriction violated.",
    )

    require(
        revised["capacity_reserved"] is False,
        "Unauthorized capacity reservation.",
    )

    require(
        revised["eligible_for_execution"] is False,
        "Unauthorized execution eligibility.",
    )

    require(
        revised["assessment_pass_inferred"] is False,
        "Assessment pass incorrectly inferred.",
    )

    require(
        validation["approval_granted"] is False,
        "Validator unexpectedly granted approval.",
    )

    return {
        "journey_id": journey,

        "workload_conservation": "PASS",

        "allocation_conservation": "PASS",

        "capacity_conservation": "PASS",

        "weekly_capacity_validation": "PASS",

        "timeline_reconciliation": "PASS",

        "governance_validation": "PASS",

        "recorded_backend_validation":
            validation["validation_status"],

        "recorded_validation_checks":
            validation["check_count"],

        "required_minutes":
            required,

        "completed_minutes":
            completed,

        "protected_minutes":
            protected,

        "flexible_allocated_minutes":
            flexible,

        "unallocated_minutes":
            unallocated,
    }

def build_impact_summary(case):

    """Project baseline-to-operational business impact."""

    bundle = case["bundle"]

    summary = bundle[
        "timeline_diff"
    ]["summary"]

    revised = bundle["replan"]

    required = summary["required_minutes"]

    before = summary["before_allocated_minutes"]

    after = summary["after_allocated_minutes"]

    return {
        "journey_id":
            case["journey_id"],

        "employee_id":
            case["employee_id"],

        "event_ids":
            case["event_ids"],

        "as_of":
            revised["as_of"],

        "required_hours":
            to_hours(required),

        "original_capacity_hours":
            to_hours(
                summary["before_capacity_minutes"]
            ),

        "revised_capacity_hours":
            to_hours(
                summary["after_capacity_minutes"]
            ),

        "capacity_delta_hours":
            to_hours(
                summary["capacity_delta_minutes"]
            ),

        "eligible_capacity_hours":
            to_hours(
                summary["eligible_capacity_minutes"]
            ),

        "excluded_capacity_hours":
            to_hours(
                summary["excluded_capacity_minutes"]
            ),

        "before_allocated_hours":
            to_hours(before),

        "after_allocated_hours":
            to_hours(after),

        "allocation_delta_hours":
            to_hours(
                summary["allocation_delta_minutes"]
            ),

        "before_unallocated_hours":
            to_hours(
                summary["before_unallocated_minutes"]
            ),

        "after_unallocated_hours":
            to_hours(
                summary["after_unallocated_minutes"]
            ),

        "unallocated_delta_hours":
            to_hours(
                summary["unallocated_delta_minutes"]
            ),

        "completed_hours":
            to_hours(
                summary["completed_minutes"]
            ),

        "protected_hours":
            to_hours(
                summary["protected_minutes"]
            ),

        "flexible_allocated_hours":
            to_hours(
                revised["flexible_allocated_minutes"]
            ),

        "protected_overload_hours":
            to_hours(
                summary["protected_overload_minutes"]
            ),

        "before_allocation_ratio": (
            before / required
            if required > 0
            else None
        ),

        "after_allocation_ratio": (
            after / required
            if required > 0
            else None
        ),

        "after_accounted_workload_ratio": (
            (
                after
                + summary["completed_minutes"]
            ) / required
            if required > 0
            else None
        ),

        "before_full_feasibility":
            summary["before_full_feasibility"],

        "after_full_feasibility":
            summary["after_full_feasibility"],

        "completion_anchor_change":
            summary["journey_completion_anchor_change"],

        "unknown_assessment_effort_count":
            summary["unknown_assessment_effort_count"],

        "baseline_review_status":
            case["baseline_revision"]["review_status"],

        "revised_review_status":
            case["revised_revision"]["review_status"],

        "baseline_revision_id":
            case["baseline_revision"]["revision_id"],

        "parent_revision_id":
            case["parent_revision"]["revision_id"],

        "revised_revision_id":
            case["revised_revision"]["revision_id"],

        "conditional_only":
            revised["conditional_only"],

        "capacity_reserved":
            revised["capacity_reserved"],

        "eligible_for_execution":
            revised["eligible_for_execution"],
    }

def build_weekly_impact_records(case):

    """Project recorded weekly capacity and allocation changes."""

    bundle = case["bundle"]

    timeline = bundle["timeline_diff"]

    revised_weeks = {
        row["week_start"]: row
        for row in bundle["replan"]["weeks"]
    }

    records = []

    for row in timeline["weekly_changes"]:

        week = revised_weeks[
            row["week_start"]
        ]

        records.append(
            {
                "week_start":
                    row["week_start"],

                "original_capacity_hours":
                    to_hours(
                        row["before_capacity_minutes"]
                    ),

                "revised_capacity_hours":
                    to_hours(
                        row["after_capacity_minutes"]
                    ),

                "capacity_delta_hours":
                    to_hours(
                        row["capacity_delta_minutes"]
                    ),

                "eligible_capacity_hours":
                    to_hours(
                        row["eligible_capacity_minutes"]
                    ),

                "excluded_capacity_hours":
                    to_hours(
                        row["excluded_capacity_minutes"]
                    ),

                "before_allocated_hours":
                    to_hours(
                        row["before_allocated_minutes"]
                    ),

                "after_allocated_hours":
                    to_hours(
                        row["after_allocated_minutes"]
                    ),

                "allocation_delta_hours":
                    to_hours(
                        row["allocation_delta_minutes"]
                    ),

                "protected_hours":
                    to_hours(
                        row["protected_minutes"]
                    ),

                "protected_overload_hours":
                    to_hours(
                        row["protected_overload_minutes"]
                    ),

                "unused_flexible_capacity_hours":
                    to_hours(
                        week[
                            "unused_flexible_capacity_minutes"
                        ]
                    ),

                "eligible_for_new_work":
                    week["eligible_for_new_work"],

                "event_ids":
                    row["event_ids"],

                "reason_codes":
                    row["reason_codes"],
            }
        )

    return records

def build_module_impact_records(case):

    """Project module-level changes from the timeline diff."""

    content = case[
        "baseline_revision"
    ]["content"]

    catalogue = {
        row["module_id"]: row
        for row in content[
            "recommendation"
        ]["decision"]["selected_modules"]
    }

    timeline = case[
        "bundle"
    ]["timeline_diff"]

    records = []

    for row in timeline["module_changes"]:

        module_id = row["module_id"]

        completion = row[
            "completion_week_change"
        ]

        start = row["first_week_change"]

        records.append(
            {
                "module_id":
                    module_id,

                "module_name":
                    catalogue[module_id]["module_name"],

                "required_hours":
                    to_hours(
                        row["required_minutes"]
                    ),

                "completed_hours":
                    to_hours(
                        row["completed_minutes"]
                    ),

                "protected_hours":
                    to_hours(
                        row["protected_minutes"]
                    ),

                "before_allocated_hours":
                    to_hours(
                        row["before_allocated_minutes"]
                    ),

                "after_allocated_hours":
                    to_hours(
                        row["after_allocated_minutes"]
                    ),

                "allocation_delta_hours":
                    to_hours(
                        row["allocation_delta_minutes"]
                    ),

                "before_unallocated_hours":
                    to_hours(
                        row["before_unallocated_minutes"]
                    ),

                "after_unallocated_hours":
                    to_hours(
                        row["after_unallocated_minutes"]
                    ),

                "shortage_delta_hours":
                    to_hours(
                        row["unallocated_delta_minutes"]
                    ),

                "before_first_week":
                    start["before"],

                "after_first_week":
                    start["after"],

                "start_movement":
                    start["movement"],

                "before_completion_week":
                    completion["before"],

                "after_completion_week":
                    completion["after"],

                "completion_movement":
                    completion["movement"],

                "completion_delta_days":
                    completion["delta_days"],

                "exception_codes":
                    row["exception_codes"],

                "prerequisite_ids":
                    row["prerequisite_ids"],
            }
        )

    return records

def build_allocation_change_records(case):

    """Project individual module-week allocation movements."""

    timeline = case[
        "bundle"
    ]["timeline_diff"]

    records = []

    for row in timeline["allocation_changes"]:

        records.append(
            {
                "module_id":
                    row["module_id"],

                "week_start":
                    row["week_start"],

                "before_allocated_hours":
                    to_hours(
                        row["before_allocated_minutes"]
                    ),

                "after_allocated_hours":
                    to_hours(
                        row["after_allocated_minutes"]
                    ),

                "allocation_delta_hours":
                    to_hours(
                        row["delta_allocated_minutes"]
                    ),

                "completed_hours":
                    to_hours(
                        row["completed_minutes"]
                    ),

                "protected_hours":
                    to_hours(
                        row["protected_minutes"]
                    ),

                "flexible_hours":
                    to_hours(
                        row["flexible_minutes"]
                    ),

                "movement":
                    row["movement"],
            }
        )

    return records

def build_schedule_comparison(case):

    """Build comparable module-week allocation matrices."""

    baseline = case[
        "baseline_revision"
    ]["content"]["schedule"]["schedule"]

    revised = case["bundle"]["replan"]

    catalogue = {
        row["module_id"]: row
        for row in case[
            "baseline_revision"
        ]["content"]["recommendation"][
            "decision"
        ]["selected_modules"]
    }

    before = Counter()

    after = Counter()

    for row in baseline["allocations"]:

        before[
            (
                row["module_id"],
                row["week_start"],
            )
        ] += row["minutes"]

    for row in revised["allocations"]:

        after[
            (
                row["module_id"],
                row["week_start"],
            )
        ] += row["minutes"]

    weeks = sorted(
        {
            row["week_start"]
            for row in baseline["weeks"]
        }
        |
        {
            row["week_start"]
            for row in revised["weeks"]
        }
    )

    module_ids = [
        row["module_id"]
        for row in baseline["modules"]
    ]

    records = []

    for module_id in module_ids:

        for week in weeks:

            key = (
                module_id,
                week,
            )

            original = before[key]

            operational = after[key]

            records.append(
                {
                    "module_id": module_id,

                    "module_name":
                        catalogue[module_id]["module_name"],

                    "week_start": week,

                    "before_hours":
                        to_hours(original),

                    "after_hours":
                        to_hours(operational),

                    "delta_hours":
                        to_hours(
                            operational - original
                        ),
                }
            )

    return records

def build_schedule_comparison(case):

    """Build comparable module-week allocation matrices."""

    baseline = case[
        "baseline_revision"
    ]["content"]["schedule"]["schedule"]

    revised = case["bundle"]["replan"]

    catalogue = {
        row["module_id"]: row
        for row in case[
            "baseline_revision"
        ]["content"]["recommendation"][
            "decision"
        ]["selected_modules"]
    }

    before = Counter()

    after = Counter()

    for row in baseline["allocations"]:

        before[
            (
                row["module_id"],
                row["week_start"],
            )
        ] += row["minutes"]

    for row in revised["allocations"]:

        after[
            (
                row["module_id"],
                row["week_start"],
            )
        ] += row["minutes"]

    weeks = sorted(
        {
            row["week_start"]
            for row in baseline["weeks"]
        }
        |
        {
            row["week_start"]
            for row in revised["weeks"]
        }
    )

    module_ids = [
        row["module_id"]
        for row in baseline["modules"]
    ]

    records = []

    for module_id in module_ids:

        for week in weeks:

            key = (
                module_id,
                week,
            )

            original = before[key]

            operational = after[key]

            records.append(
                {
                    "module_id": module_id,

                    "module_name":
                        catalogue[module_id]["module_name"],

                    "week_start": week,

                    "before_hours":
                        to_hours(original),

                    "after_hours":
                        to_hours(operational),

                    "delta_hours":
                        to_hours(
                            operational - original
                        ),
                }
            )

    return records

def build_event_records(cases):

    """Project operational event details."""

    records = []

    for case in cases:

        events = case[
            "bundle"
        ]["capacity_overlay"]["events"]

        for context in events:

            event = context["event"]

            records.append(
                {
                    "journey_id":
                        case["journey_id"],

                    "employee_id":
                        event["employee_id"],

                    "event_id":
                        event["event_id"],

                    "event_type":
                        event["event_type"],

                    "reason_category":
                        event["reason_category"],

                    "event_timestamp":
                        event["event_timestamp"],

                    "received_at":
                        context["received_at"],

                    "as_of":
                        context["as_of"],

                    "effective_from":
                        event["effective_from"],

                    "effective_to":
                        event["effective_to"],

                    "original_learning_hours":
                        event["original_learning_hours"],

                    "new_learning_hours":
                        event["new_learning_hours"],

                    "event_sha256":
                        context["event_sha256"],

                    "revised_revision_id":
                        case[
                            "revised_revision"
                        ]["revision_id"],
                }
            )

    return records


def build_portfolio_impact(cases):

    """Aggregate one operational comparison per journey."""

    rows = [
        build_impact_summary(case)
        for case in cases
    ]

    require(
        len(rows)
        == len({
            row["journey_id"]
            for row in rows
        }),
        "Portfolio contains multiple comparisons "
        "for the same journey.",
    )

    fields = (
        "required_hours",
        "original_capacity_hours",
        "revised_capacity_hours",
        "capacity_delta_hours",
        "eligible_capacity_hours",
        "excluded_capacity_hours",
        "before_allocated_hours",
        "after_allocated_hours",
        "allocation_delta_hours",
        "before_unallocated_hours",
        "after_unallocated_hours",
        "unallocated_delta_hours",
        "completed_hours",
        "protected_hours",
        "protected_overload_hours",
    )

    result = {
        field: sum(
            row[field]
            for row in rows
        )

        for field in fields
    }

    required = result["required_hours"]

    result.update(
        {
            "journey_count":
                len(rows),

            "unique_event_count":
                len({
                    event_id

                    for row in rows

                    for event_id in row["event_ids"]
                }),

            "before_allocation_ratio": (
                result["before_allocated_hours"]
                / required

                if required > 0

                else None
            ),

            "after_allocation_ratio": (
                result["after_allocated_hours"]
                / required

                if required > 0

                else None
            ),

            "infeasible_journeys":
                sum(
                    row["after_full_feasibility"]
                    == "INFEASIBLE"

                    for row in rows
                ),

            "unknown_feasibility_journeys":
                sum(
                    row["after_full_feasibility"]
                    == "UNKNOWN"

                    for row in rows
                ),

            "journeys": rows,
        }
    )

    return result

