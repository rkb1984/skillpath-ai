"""Journey-level approval and event-alignment tests."""

from dataclasses import FrozenInstanceError

import pytest

from src.planning.journey_projection import (
    JourneyProjectionError,
    reconcile_journey,
    project_journey_snapshot,
)

from test_event_repository import (
    event_case,
    operational_inputs,
    consume,
)

from test_plan_repository import (
    repo,
    context,
    review,
)


def revision(
    version=1,
    status="APPROVED",
    events=(),
    **overrides,
):

    value = {
        "revision_id": f"PLAN_{version}",

        "parent_id": (
            None
            if version == 1
            else f"PLAN_{version - 1}"
        ),

        "journey_id": "J001",

        "employee_id": "EMP001",

        "version": version,

        "review_status": status,

        "event_ids": list(events),

        "full_feasibility": "UNKNOWN",

        "unallocated_minutes": 0,

        "protected_overload_minutes": 0,

        "unknown_assessment_effort_count": 1,
    }

    value.update(overrides)

    return value


def project(revisions, events=()):

    return reconcile_journey(
        "J001",
        revisions,
        events,
    ).as_dict()


def test_approved_baseline():

    result = project([revision()])

    assert result["classification"] == (
        "APPROVED_BASELINE"
    )

    assert result["approval_event_aligned"] is True


def test_approved_replacement_event_aligned():

    result = project([
        revision(1, "SUPERSEDED"),
        revision(2, "APPROVED", ["EVT001"]),
    ], ["EVT001"])

    assert result["classification"] == (
        "APPROVED_EVENT_ALIGNED"
    )

    assert result["effective_approved_revision"][
        "version"
    ] == 2


def test_rejected_replacement_outdated_approval():

    result = project([
        revision(),
        revision(2, "REJECTED", ["EVT001"]),
    ], ["EVT001"])

    assert result["classification"] == (
        "APPROVED_EVENT_OUTDATED"
    )

    assert result["latest_revision"]["version"] == 2

    assert result["effective_approved_revision"][
        "version"
    ] == 1

    assert result["events_missing_from_approval"] == [
        "EVT001"
    ]

    assert result["management_intervention_required"]


def test_pending_replacement_outdated_approval():

    result = project([
        revision(),
        revision(2, "PENDING_REVIEW", ["EVT001"]),
    ], ["EVT001"])

    assert result["classification"] == (
        "APPROVED_EVENT_OUTDATED"
    )

    assert "LATEST_CANDIDATE_PENDING_REVIEW" in (
        result["alerts"]
    )


def test_no_approved_plan():

    result = project([
        revision(1, "REJECTED"),
        revision(2, "PENDING_REVIEW", ["EVT001"]),
    ], ["EVT001"])

    assert result["classification"] == (
        "NO_APPROVED_PLAN"
    )

    assert result["effective_approved_revision"] is None

    assert result["management_intervention_required"]


def test_infeasible_candidate_escalation():

    result = project([
        revision(
            status="DRAFT",
            full_feasibility="INFEASIBLE",
            unallocated_minutes=1500,
        ),
    ])

    assert "LATEST_CANDIDATE_INFEASIBLE" in (
        result["alerts"]
    )

    assert "UNALLOCATED_LEARNING_EFFORT" in (
        result["alerts"]
    )


def test_unknown_assessment_preserved():

    result = project([revision()])

    assert "UNKNOWN_ASSESSMENT_EFFORT" in (
        result["alerts"]
    )


def test_protected_overload_escalation():

    result = project([
        revision(
            status="DRAFT",
            full_feasibility="INFEASIBLE",
            protected_overload_minutes=120,
        )
    ])

    assert "PROTECTED_CAPACITY_OVERLOAD" in (
        result["alerts"]
    )


def test_multiple_approvals_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Multiple effective approved",
    ):

        project([
            revision(),
            revision(2, "APPROVED"),
        ])


def test_infeasible_approval_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Infeasible approved",
    ):

        project([
            revision(full_feasibility="INFEASIBLE")
        ])


def test_missing_journey_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="No persisted journey",
    ):

        project([])


def test_mixed_journey_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Mixed journey",
    ):

        project([
            revision(),
            revision(
                2,
                journey_id="J999",
            ),
        ])


def test_mixed_employee_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Mixed employee",
    ):

        project([
            revision(),
            revision(
                2,
                employee_id="EMP999",
            ),
        ])


def test_duplicate_revision_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Duplicate revision",
    ):

        project([
            revision(),
            revision(),
        ])


def test_missing_version_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="version sequence",
    ):

        project([
            revision(),
            revision(3, "DRAFT"),
        ])


def test_broken_lineage_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Broken revision lineage",
    ):

        project([
            revision(),
            revision(
                2,
                "DRAFT",
                parent_id="PLAN_WRONG",
            ),
        ])


def test_unconsumed_event_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="unconsumed event",
    ):

        project([
            revision(events=["EVT001"])
        ])


def test_consumed_event_missing_from_history():

    with pytest.raises(
        JourneyProjectionError,
        match="missing from revision history",
    ):

        project(
            [revision()],
            ["EVT001"],
        )


def test_duplicate_consumed_event_rejected():

    with pytest.raises(
        JourneyProjectionError,
        match="Duplicate consumed event",
    ):

        project(
            [revision(events=["EVT001"])],
            ["EVT001", "EVT001"],
        )


def test_deterministic_revision_order():

    revisions = [
        revision(),
        revision(2, "REJECTED", ["EVT001"]),
    ]

    assert project(
        revisions, ["EVT001"]
    ) == project(
        list(reversed(revisions)), ["EVT001"]
    )


def test_no_execution_authorization():

    result = project([revision()])

    for field in (
        "capacity_reserved",
        "learning_execution_authorized",
        "assessment_execution_authorized",
        "assessment_pass_inferred",
    ):

        assert result[field] is False


def test_projection_immutable():

    result = reconcile_journey(
        "J001",
        [revision()],
        [],
    )

    with pytest.raises(FrozenInstanceError):

        result.content = b"changed"


def test_persisted_journey_before_replacement_approval(
    event_case,
):

    repository, _, draft, journey, parent = event_case

    result = consume(
        repository,
        operational_inputs(draft),
        parent,
    )

    new_revision = result["revision_id"]

    projection = project_journey_snapshot(
        repository,
        journey,
        [parent, new_revision],
        ["EVT-TEST-001"],
    ).as_dict()

    assert projection["classification"] == (
        "APPROVED_EVENT_OUTDATED"
    )

    assert projection["latest_revision"][
        "revision_id"
    ] == new_revision

    assert projection["effective_approved_revision"][
        "revision_id"
    ] == parent


def test_persisted_journey_after_replacement_approval(
    event_case,
):

    repository, _, draft, journey, parent = event_case

    result = consume(
        repository,
        operational_inputs(draft),
        parent,
    )

    new_revision = result["revision_id"]

    review(repository, new_revision, "SUBMIT")

    review(repository, new_revision, "APPROVE")

    projection = project_journey_snapshot(
        repository,
        journey,
        [parent, new_revision],
        ["EVT-TEST-001"],
    ).as_dict()

    assert projection["classification"] == (
        "APPROVED_EVENT_ALIGNED"
    )

    assert projection["effective_approved_revision"][
        "revision_id"
    ] == new_revision
