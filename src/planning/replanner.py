"""Deterministic conditional remaining-work replanning."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json

from src.features.publication import canonical, digest

from .capacity_overlay import (
    CapacityOverlay,
    baseline_calendar,
    build_capacity_overlay,
)
from .events import (
    parse_date,
    parse_timestamp,
    validate_event,
    validate_visibility,
)
from .work_evidence import (
    WorkReconciliation,
    reconcile_work,
    validate_work_evidence,
)


REPLAN_CONTRACT_VERSION = "1.0.0"


class ReplanError(ValueError):
    """Invalid remaining-work replanning input."""


def require(condition, message):
    if not condition:
        raise ReplanError(message)


@dataclass(frozen=True)
class ReplanDraft:
    """Immutable operational planning candidate."""

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


def verify_inputs(draft, overlay, work):
    """Reconstruct the operational inputs at the boundary."""

    require(
        isinstance(overlay, CapacityOverlay),
        "CapacityOverlay required",
    )

    require(
        isinstance(work, WorkReconciliation),
        "WorkReconciliation required",
    )

    payload, schedule, calendar = baseline_calendar(
        draft
    )

    capacity = overlay.as_dict()
    reconciliation = work.as_dict()

    require(
        canonical(capacity) == overlay.content,
        "Noncanonical capacity overlay",
    )

    require(
        canonical(reconciliation) == work.content,
        "Noncanonical work reconciliation",
    )

    for artifact in (capacity, reconciliation):

        require(
            artifact["baseline_schedule_sha256"]
            == draft.fingerprint,
            "Baseline schedule fingerprint mismatch",
        )

        require(
            artifact["journey_id"]
            == schedule["journey_id"],
            "Journey identity mismatch",
        )

        require(
            artifact["employee_id"]
            == schedule["employee_id"],
            "Employee identity mismatch",
        )

    events = []

    for item in capacity["events"]:

        event = validate_event(item["event"])

        visible = validate_visibility(
            event,
            decision_cutoff=item["decision_cutoff"],
            received_at=item["received_at"],
            as_of=item["as_of"],
        )

        events.append(visible)

    expected_overlay = build_capacity_overlay(
        draft, events
    )

    require(
        expected_overlay.content == overlay.content,
        "Capacity overlay reconstruction mismatch",
    )

    declarations = [
        validate_work_evidence(item["evidence"])
        for item in reconciliation["evidence"]
    ]

    expected_work = reconcile_work(
        draft,
        declarations,
        as_of=reconciliation["as_of"],
    )

    require(
        expected_work.content == work.content,
        "Work reconciliation reconstruction mismatch",
    )

    as_of = parse_timestamp(
        reconciliation["as_of"]
    )

    require(
        all(
            parse_timestamp(e.as_of) <= as_of
            for e in events
        ),
        "Event evaluation follows replanning time",
    )

    return payload, schedule, capacity, reconciliation


def build_replan(draft, overlay, work):
    """Allocate outstanding work against revised capacity.

    Protected commitments remain fixed. If their timing
    or capacity is infeasible, retain them as exceptions
    rather than silently deleting or moving them.
    """

    (
        payload,
        baseline,
        capacity,
        reconciliation,
    ) = verify_inputs(draft, overlay, work)

    cutoff = parse_timestamp(
        payload["decision_cutoff"]
    )

    as_of = parse_timestamp(
        reconciliation["as_of"]
    )

    local_day = as_of.astimezone(
        cutoff.tzinfo
    ).date()

    weeks = {}
    exceptions = []

    for row in capacity["weeks"]:

        week = row["week_start"]

        revised = row[
            "revised_capacity_minutes"
        ]

        eligible = parse_date(week) > local_day

        weeks[week] = {
            "week_start": week,

            "original_capacity_minutes":
                row["original_capacity_minutes"],

            "revised_capacity_minutes": revised,

            "eligible_for_new_work": eligible,

            "eligible_capacity_minutes":
                revised if eligible else 0,

            "protected_minutes": 0,

            "flexible_allocated_minutes": 0,

            "protected_overload_minutes": 0,

            "unused_flexible_capacity_minutes": 0,
        }

    protected_by_module = defaultdict(list)
    completed_by_module = defaultdict(list)

    for item in reconciliation["evidence"]:

        record = item["evidence"]

        entry = {
            "module_id": record["module_id"],
            "week_start": record["week_start"],
            "minutes": record["minutes"],
            "evidence_id": record["evidence_id"],
            "evidence_sha256":
                item["evidence_sha256"],
        }

        if record["kind"] == "COMPLETED":

            completed_by_module[
                record["module_id"]
            ].append(entry)

        else:

            protected_by_module[
                record["module_id"]
            ].append(entry)

            weeks[record["week_start"]][
                "protected_minutes"
            ] += record["minutes"]

    for week, row in weeks.items():

        available = row[
            "eligible_capacity_minutes"
        ]

        protected = row["protected_minutes"]

        row["protected_overload_minutes"] = max(
            0, protected - available
        )

        row["unused_flexible_capacity_minutes"] = max(
            0, available - protected
        )

        if row["protected_overload_minutes"]:

            exceptions.append({
                "code": "PROTECTED_CAPACITY_OVERLOAD",
                "week_start": week,
                "minutes":
                    row["protected_overload_minutes"],
            })

    module_ids = [
        m["module_id"]
        for m in reconciliation["modules"]
    ]

    require(
        len(module_ids) == len(set(module_ids)),
        "Duplicate selected module",
    )

    results = {}
    allocations = []

    for module in reconciliation["modules"]:

        mid = module["module_id"]

        prerequisites = module["prerequisite_ids"]

        require(
            all(p in results for p in prerequisites),
            "Invalid prerequisite ordering",
        )

        prerequisite_weeks = []

        blocked = False

        for prerequisite in prerequisites:

            previous = results[prerequisite]

            if (
                previous["unallocated_minutes"] > 0
                or previous["completion_week"] is None
                or previous["protected_timing_conflict"]
            ):
                blocked = True

            else:
                prerequisite_weeks.append(
                    previous["completion_week"]
                )

        earliest = (
            max(prerequisite_weeks)
            if prerequisite_weeks else None
        )

        protected_rows = sorted(
            protected_by_module[mid],
            key=lambda x: (
                x["week_start"],
                x["evidence_id"],
            ),
        )

        completed_rows = sorted(
            completed_by_module[mid],
            key=lambda x: (
                x["week_start"],
                x["evidence_id"],
            ),
        )

        timing_conflict = False

        for entry in protected_rows:

            week = entry["week_start"]

            if (
                blocked
                or (
                    earliest is not None
                    and week < earliest
                )
            ):

                timing_conflict = True

                exceptions.append({
                    "code":
                        "PROTECTED_PREREQUISITE_CONFLICT",
                    "module_id": mid,
                    "week_start": week,
                    "evidence_id":
                        entry["evidence_id"],
                })

            allocations.append({
                **entry,
                "allocation_kind": "PROTECTED",
                "conditional_only": True,
            })

        remaining = module["flexible_minutes"]

        allocated = 0
        flexible_weeks = []

        if not blocked and not timing_conflict:

            for week, row in weeks.items():

                if remaining == 0:
                    break

                if not row["eligible_for_new_work"]:
                    continue

                if (
                    earliest is not None
                    and week < earliest
                ):
                    continue

                available = row[
                    "unused_flexible_capacity_minutes"
                ]

                minutes = min(
                    available, remaining
                )

                if minutes == 0:
                    continue

                allocations.append({
                    "module_id": mid,
                    "week_start": week,
                    "minutes": minutes,
                    "allocation_kind": "FLEXIBLE",
                    "conditional_only": True,
                })

                row[
                    "flexible_allocated_minutes"
                ] += minutes

                row[
                    "unused_flexible_capacity_minutes"
                ] -= minutes

                remaining -= minutes
                allocated += minutes

                flexible_weeks.append(week)

        all_weeks = (
            [
                row["week_start"]
                for row in completed_rows
            ]
            + [
                row["week_start"]
                for row in protected_rows
            ]
            + flexible_weeks
        )

        if (
            remaining == 0
            and not blocked
            and not timing_conflict
            and all_weeks
        ):
            completion = max(all_weeks)

        else:
            completion = None

        if remaining:

            exceptions.append({
                "code": (
                    "PREREQUISITE_LEARNING_BLOCKED"
                    if blocked or timing_conflict
                    else "UNALLOCATED_LEARNING_EFFORT"
                ),
                "module_id": mid,
                "minutes": remaining,
            })

        results[mid] = {
            **module,

            "flexible_allocated_minutes":
                allocated,

            "unallocated_minutes": remaining,

            "first_week":
                min(all_weeks) if all_weeks else None,

            "completion_week": completion,

            "protected_timing_conflict":
                timing_conflict,

            "conditional_only": True,

            "eligible_for_execution": False,
        }

    # Stable ordering inside each weekly bucket.
    module_rank = {
        mid: index
        for index, mid in enumerate(module_ids)
    }

    allocations.sort(
        key=lambda x: (
            x["week_start"],
            module_rank[x["module_id"]],
            x["allocation_kind"],
            x.get("evidence_id", ""),
        )
    )

    sequence = defaultdict(int)

    for row in allocations:

        week = row["week_start"]

        sequence[week] += 1

        row["within_week_sequence"] = sequence[week]

    modules = list(results.values())

    unallocated = sum(
        row["unallocated_minutes"]
        for row in modules
    )

    flexible_allocated = sum(
        row["flexible_allocated_minutes"]
        for row in modules
    )

    protected_overload = sum(
        row["protected_overload_minutes"]
        for row in weeks.values()
    )

    eligible_capacity = sum(
        row["eligible_capacity_minutes"]
        for row in weeks.values()
    )

    protected_timing_conflict = any(
        m["protected_timing_conflict"]
        for m in modules
    )

    known_conflict = (
        protected_overload > 0
        or protected_timing_conflict
    )

    calendar_complete = capacity[
        "calendar_complete"
    ]

    unknown_assessment = reconciliation[
        "unknown_assessment_effort_count"
    ]

    if known_conflict:

        learning_status = "CONFLICT"
        feasibility = "INFEASIBLE"

    elif unallocated > 0:

        if calendar_complete:
            learning_status = "SHORTAGE"
            feasibility = "INFEASIBLE"

        else:
            learning_status = "UNKNOWN_CAPACITY"
            feasibility = "UNKNOWN"

    else:

        learning_status = "ALLOCATED"

        if (
            unknown_assessment > 0
            or not calendar_complete
        ):
            feasibility = "UNKNOWN"

        else:
            feasibility = "FEASIBLE"

    if baseline.get("coverage_status") == "UNCOVERED":
        feasibility = "INFEASIBLE"

    # Recalculate only the conditional learning anchors.
    # Original assessment specifications are retained.
    milestones = deepcopy(
        baseline.get(
            "module_evaluation_milestones", []
        )
    )

    for milestone in milestones:

        module = results[
            milestone["module_id"]
        ]

        milestone[
            "earliest_learning_completion_week"
        ] = module["completion_week"]

        milestone["scheduled_week"] = None

        milestone["timing_status"] = "PROVISIONAL"

        milestone["eligible_for_execution"] = False

        milestone[
            "conditional_planning_allowed"
        ] = True

    require(
        reconciliation["required_minutes"]
        == reconciliation["completed_minutes"]
        + reconciliation["protected_minutes"]
        + flexible_allocated
        + unallocated,
        "Remaining-work conservation failed",
    )

    for row in weeks.values():

        require(
            row["flexible_allocated_minutes"]
            <= max(
                0,
                row["eligible_capacity_minutes"]
                - row["protected_minutes"],
            ),
            "Flexible capacity exceeded",
        )

    output = {
        "contract_version":
            REPLAN_CONTRACT_VERSION,

        "journey_id": baseline["journey_id"],

        "employee_id": baseline["employee_id"],

        "decision_cutoff":
            payload["decision_cutoff"],

        "as_of": reconciliation["as_of"],

        "selection_mode": "SNAPSHOT_REPLAY",

        "baseline_schedule_sha256":
            draft.fingerprint,

        "capacity_overlay_sha256":
            overlay.fingerprint,

        "work_reconciliation_sha256":
            work.fingerprint,

        "status": "OK",

        "window_start":
            baseline["window_start"],

        "deadline_exclusive":
            baseline["deadline_exclusive"],

        "coverage_status":
            baseline.get("coverage_status"),

        "required_minutes":
            reconciliation["required_minutes"],

        "completed_minutes":
            reconciliation["completed_minutes"],

        "protected_minutes":
            reconciliation["protected_minutes"],

        "outstanding_minutes":
            reconciliation["outstanding_minutes"],

        "flexible_required_minutes":
            reconciliation["flexible_minutes"],

        "flexible_allocated_minutes":
            flexible_allocated,

        "allocated_minutes":
            reconciliation["protected_minutes"]
            + flexible_allocated,

        "unallocated_minutes":
            unallocated,

        "revised_capacity_minutes":
            capacity["revised_capacity_minutes"],

        "eligible_capacity_minutes":
            eligible_capacity,

        "excluded_capacity_minutes":
            capacity["revised_capacity_minutes"]
            - eligible_capacity,

        "protected_overload_minutes":
            protected_overload,

        "unknown_assessment_effort_count":
            unknown_assessment,

        "calendar_complete":
            calendar_complete,

        "missing_calendar_days":
            capacity["missing_calendar_days"],

        "partial_weeks":
            capacity["partial_weeks"],

        "learning_allocation_status":
            learning_status,

        "full_feasibility":
            feasibility,

        "modules":
            modules,

        "weeks":
            list(weeks.values()),

        "allocations":
            allocations,

        "completed_work": [
            row
            for mid in module_ids
            for row in sorted(
                completed_by_module[mid],
                key=lambda x: x["evidence_id"],
            )
        ],

        "module_evaluation_milestones":
            milestones,

        "independent_assessments":
            deepcopy(
                baseline.get(
                    "independent_assessments", []
                )
            ),

        "exceptions":
            exceptions,

        "conditional_only": True,

        "capacity_reserved": False,

        "assessment_pass_inferred": False,

        "eligible_for_execution": False,

        "approval_status": "NOT_PERSISTED",

        "protected_allocations_may_be_infeasible":
            known_conflict,
    }

    return ReplanDraft(canonical(output))
