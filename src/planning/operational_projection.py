"""Governed read projections for baseline and event-revised plans."""

from dataclasses import dataclass
import json

from src.features.publication import canonical, digest

from .repository import require


PROJECTION_VERSION = "1.0.0"


@dataclass(frozen=True)
class OperationalPlanProjection:
    """Immutable read-side representation of a plan revision."""

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


def project_revision(repo, revision_id):
    """Read an independently verified revision.

    Repository state is authoritative for approval.
    Operational artifacts are authoritative for revised
    learning allocations when an event bundle exists.
    """

    row = repo.get(revision_id)

    content = row["content"]

    baseline = content["schedule"]["schedule"]

    operational = "replanning" in content

    if operational:

        bundle = content["replanning"]

        schedule = bundle["replan"]

        schedule_source = "OPERATIONAL_REPLAN"

        schedule_sha256 = bundle["replan_sha256"]

        event_ids = [
            item["event"]["event_id"]
            for item in bundle["capacity_overlay"]["events"]
        ]

        timeline = bundle["timeline_diff"]

        timeline_sha256 = bundle[
            "timeline_diff_sha256"
        ]

        completed = schedule["completed_minutes"]

        protected = schedule["protected_minutes"]

        capacity = schedule[
            "revised_capacity_minutes"
        ]

        eligible_capacity = schedule[
            "eligible_capacity_minutes"
        ]

        overload = schedule[
            "protected_overload_minutes"
        ]

        unknown_count = schedule[
            "unknown_assessment_effort_count"
        ]

    else:

        schedule = baseline

        schedule_source = "BASELINE_SCHEDULE"

        schedule_sha256 = content["schedule"][
            "schedule_sha256"
        ]

        event_ids = []

        timeline = None

        timeline_sha256 = None

        completed = 0

        protected = 0

        capacity = schedule["known_capacity_minutes"]

        # The original schedule was calculated at the
        # original planning cutoff, not the event time.
        eligible_capacity = capacity

        overload = 0

        unknown_count = schedule[
            "unknown_effort_count"
        ]

    require(
        schedule["journey_id"] == row["journey_id"],
        "Projection journey identity mismatch",
    )

    require(
        schedule["employee_id"] == row["employee_id"],
        "Projection employee identity mismatch",
    )

    required = schedule["required_minutes"]

    allocated = schedule["allocated_minutes"]

    unallocated = schedule["unallocated_minutes"]

    require(
        required == completed + allocated + unallocated,
        "Projection work conservation mismatch",
    )

    require(
        sum(
            a["minutes"]
            for a in schedule["allocations"]
        ) == allocated,
        "Projection allocation total mismatch",
    )

    require(
        row["status"] != "APPROVED"
        or schedule["full_feasibility"] != "INFEASIBLE",
        "Infeasible revision cannot be approved",
    )

    output = {
        "contract_version": PROJECTION_VERSION,

        "revision_id": row["revision_id"],

        "parent_id": row["parent_id"],

        "version": row["version"],

        "journey_id": row["journey_id"],

        "employee_id": row["employee_id"],

        "revision_content_sha256":
            row["content_sha256"],

        "review_status": row["status"],

        "schedule_source": schedule_source,

        "schedule_sha256": schedule_sha256,

        "event_ids": event_ids,

        "timeline_diff_sha256": timeline_sha256,

        "timeline_diff": timeline,

        "window_start": schedule["window_start"],

        "deadline_exclusive":
            schedule["deadline_exclusive"],

        "required_minutes": required,

        "completed_minutes": completed,

        "protected_minutes": protected,

        "outstanding_minutes":
            required - completed,

        "allocated_minutes": allocated,

        "unallocated_minutes": unallocated,

        "capacity_minutes": capacity,

        "eligible_capacity_minutes":
            eligible_capacity,

        "protected_overload_minutes":
            overload,

        "unknown_assessment_effort_count":
            unknown_count,

        "learning_allocation_status":
            schedule["learning_allocation_status"],

        "full_feasibility":
            schedule["full_feasibility"],

        "modules": schedule["modules"],

        "weeks": schedule["weeks"],

        "allocations": schedule["allocations"],

        "module_evaluation_milestones":
            schedule["module_evaluation_milestones"],

        "independent_assessments":
            schedule["independent_assessments"],

        "exceptions": schedule["exceptions"],

        "conditional_only": True,

        "capacity_reserved": False,

        "assessment_execution_authorized": False,

        "assessment_pass_inferred": False,
    }

    return OperationalPlanProjection(
        canonical(output)
    )
