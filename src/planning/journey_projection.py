"""Journey-level planning and approval reconciliation.

This is a prototype read-side contract intended for
quiescent operational snapshots.

It distinguishes approval status from event alignment
and never grants learning or assessment execution rights.
"""

from dataclasses import dataclass
import json

from src.features.publication import canonical, digest

from .operational_projection import project_revision


JOURNEY_PROJECTION_VERSION = "1.0.0"

SUPPORTED_STATES = frozenset({
    "DRAFT",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "SUPERSEDED",
})


class JourneyProjectionError(ValueError):
    """Inconsistent journey-level operational state."""


def require(condition, message):

    if not condition:
        raise JourneyProjectionError(message)


@dataclass(frozen=True)
class JourneyProjection:

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


def reconcile_journey(
    journey_id,
    revisions,
    consumed_event_ids,
):
    """Reconcile verified revision projections.

    This function does not mutate repository state.
    It does not certify execution feasibility.
    """

    revisions = list(revisions)

    events = list(consumed_event_ids)

    require(
        bool(revisions),
        "No persisted journey revisions",
    )

    require(
        all(
            isinstance(e, str) and bool(e)
            for e in events
        ),
        "Invalid consumed event identity",
    )

    require(
        len(events) == len(set(events)),
        "Duplicate consumed event identity",
    )

    require(
        all(
            r["journey_id"] == journey_id
            for r in revisions
        ),
        "Mixed journey identities",
    )

    require(
        len({
            r["employee_id"]
            for r in revisions
        }) == 1,
        "Mixed employee identities",
    )

    require(
        all(
            type(r["version"]) is int
            and r["version"] > 0
            for r in revisions
        ),
        "Invalid revision version",
    )

    ordered = sorted(
        revisions,
        key=lambda r: r["version"],
    )

    require(
        len({
            r["revision_id"]
            for r in ordered
        }) == len(ordered),
        "Duplicate revision identity",
    )

    require(
        [r["version"] for r in ordered]
        == list(range(1, len(ordered) + 1)),
        "Invalid revision version sequence",
    )

    require(
        ordered[0]["parent_id"] is None,
        "Invalid original revision parent",
    )

    for previous, current in zip(
        ordered, ordered[1:]
    ):

        require(
            current["parent_id"]
            == previous["revision_id"],
            "Broken revision lineage",
        )

    consumed = set(events)

    for row in ordered:

        require(
            row["review_status"] in SUPPORTED_STATES,
            "Unsupported review status",
        )

        represented = row["event_ids"]

        require(
            len(represented) == len(set(represented)),
            "Duplicate event in revision",
        )

        require(
            set(represented) <= consumed,
            "Revision references unconsumed event",
        )

    represented_events = {
        event
        for row in ordered
        for event in row["event_ids"]
    }

    require(
        represented_events == consumed,
        "Consumed event missing from revision history",
    )

    approved_rows = [
        row for row in ordered
        if row["review_status"] == "APPROVED"
    ]

    require(
        len(approved_rows) <= 1,
        "Multiple effective approved revisions",
    )

    latest = ordered[-1]

    approved = (
        approved_rows[0]
        if approved_rows else None
    )

    if approved is not None:

        require(
            approved["full_feasibility"]
            != "INFEASIBLE",
            "Infeasible approved revision",
        )

    missing_events = (
        sorted(
            consumed - set(approved["event_ids"])
        )
        if approved is not None
        else sorted(consumed)
    )

    alerts = []

    if approved is None:

        classification = "NO_APPROVED_PLAN"

        alerts.append("NO_EFFECTIVE_APPROVAL")

    elif missing_events:

        classification = "APPROVED_EVENT_OUTDATED"

        alerts.append(
            "APPROVED_PLAN_MISSING_CONSUMED_EVENTS"
        )

    elif consumed:

        classification = "APPROVED_EVENT_ALIGNED"

    else:

        classification = "APPROVED_BASELINE"

    if latest["review_status"] == "REJECTED":

        alerts.append("LATEST_CANDIDATE_REJECTED")

    if latest["review_status"] == "PENDING_REVIEW":

        alerts.append("LATEST_CANDIDATE_PENDING_REVIEW")

    if latest["review_status"] == "DRAFT":

        alerts.append("LATEST_CANDIDATE_DRAFT")

    if latest["full_feasibility"] == "INFEASIBLE":

        alerts.append("LATEST_CANDIDATE_INFEASIBLE")

    if latest["unallocated_minutes"] > 0:

        alerts.append("UNALLOCATED_LEARNING_EFFORT")

    if latest["protected_overload_minutes"] > 0:

        alerts.append("PROTECTED_CAPACITY_OVERLOAD")

    if latest["unknown_assessment_effort_count"] > 0:

        alerts.append("UNKNOWN_ASSESSMENT_EFFORT")

    output = {
        "contract_version":
            JOURNEY_PROJECTION_VERSION,

        "journey_id": journey_id,

        "employee_id": latest["employee_id"],

        "revision_count": len(ordered),

        "classification": classification,

        "latest_revision": latest,

        "effective_approved_revision": approved,

        "consumed_event_ids": sorted(consumed),

        "events_missing_from_approval": missing_events,

        "approval_event_aligned": (
            approved is not None
            and not missing_events
        ),

        "alerts": alerts,

        "management_intervention_required": (
            approved is None
            or bool(missing_events)
            or latest["full_feasibility"] == "INFEASIBLE"
        ),

        "conditional_only": True,

        "capacity_reserved": False,

        "learning_execution_authorized": False,

        "assessment_execution_authorized": False,

        "assessment_pass_inferred": False,

        "read_consistency":
            "QUIESCENT_OPERATIONAL_SNAPSHOT",
    }

    return JourneyProjection(canonical(output))


def project_journey_snapshot(
    repo,
    journey_id,
    revision_ids,
    consumed_event_ids,
):
    """Read verified revision projections.

    The caller must provide a complete journey inventory
    from a quiescent operational snapshot.
    """

    revisions = [
        project_revision(
            repo, revision_id
        ).as_dict()
        for revision_id in revision_ids
    ]

    return reconcile_journey(
        journey_id,
        revisions,
        consumed_event_ids,
    )
