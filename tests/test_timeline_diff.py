"""Structured timeline differences and reconciliation tests."""

from dataclasses import FrozenInstanceError
from unittest.mock import patch

import pytest

from src.planning.timeline_diff import (
    anchor_difference,
    build_timeline_diff,
)

from src.planning.replan_validation import (
    ReplanValidationError,
)

from test_replan_validation import (
    scenario,
    tamper,
)

from test_replanner import change_draft

from test_work_evidence import (
    make_draft,
    make_completed,
    make_protected,
)


@pytest.mark.parametrize(
    "before,after,movement,days",
    [
        (
            "2026-12-07",
            "2026-12-21",
            "DELAYED",
            14,
        ),
        (
            "2026-12-21",
            "2026-12-07",
            "ADVANCED",
            -14,
        ),
        (
            "2026-12-07",
            "2026-12-07",
            "UNCHANGED",
            0,
        ),
        (
            "2026-12-07",
            None,
            "ANCHOR_LOST",
            None,
        ),
        (
            None,
            "2026-12-07",
            "ANCHOR_GAINED",
            None,
        ),
        (
            None,
            None,
            "BOTH_UNSCHEDULED",
            None,
        ),
    ],
)
def test_anchor_classification(
    before, after, movement, days
):
    result = anchor_difference(
        before, after
    )

    assert result["movement"] == movement
    assert result["delta_days"] == days


def test_valid_comparison():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert result["journey_id"] == "J001"

    assert result["event_ids"] == ["EVT001"]


def test_capacity_delta():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    summary = result["summary"]

    assert summary["capacity_delta_minutes"] == -720


def test_excluded_capacity():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert result["summary"][
        "excluded_capacity_minutes"
    ] == 480


def test_weekly_capacity_reconciliation():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert sum(
        row["capacity_delta_minutes"]
        for row in result["weekly_changes"]
    ) == result["summary"][
        "capacity_delta_minutes"
    ]


def test_weekly_allocation_reconciliation():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert sum(
        row["allocation_delta_minutes"]
        for row in result["weekly_changes"]
    ) == result["summary"][
        "allocation_delta_minutes"
    ]


def test_module_week_reconciliation():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert sum(
        row["delta_allocated_minutes"]
        for row in result["allocation_changes"]
    ) == result["summary"][
        "allocation_delta_minutes"
    ]


def test_module_shortage_reconciliation():

    result = build_timeline_diff(
        *scenario(new_hours=0)
    ).as_dict()

    assert sum(
        row["unallocated_delta_minutes"]
        for row in result["module_changes"]
    ) == result["summary"][
        "unallocated_delta_minutes"
    ]


def test_additional_shortage():

    result = build_timeline_diff(
        *scenario(new_hours=0)
    ).as_dict()

    summary = result["summary"]

    assert summary["before_unallocated_minutes"] == 0

    assert summary["after_unallocated_minutes"] == 120

    assert summary["unallocated_delta_minutes"] == 120


def test_completed_work_not_classified_as_shortage():

    draft = make_draft()

    context = scenario(
        draft=draft,
        evidence=[make_completed(draft)],
    )

    result = build_timeline_diff(
        *context
    ).as_dict()

    summary = result["summary"]

    assert summary["completed_minutes"] == 240

    assert summary["allocation_delta_minutes"] == -240

    assert summary["unallocated_delta_minutes"] == 0


def test_completed_work_evidence_retained():

    draft = make_draft()

    result = build_timeline_diff(
        *scenario(
            draft=draft,
            evidence=[make_completed(draft)],
        )
    ).as_dict()

    assert len(result["completed_work"]) == 1

    assert result["completed_work"][0][
        "evidence_id"
    ] == "EVD001"


def test_protected_work_retained():

    draft = make_draft()

    result = build_timeline_diff(
        *scenario(
            draft=draft,
            evidence=[make_protected(draft)],
        )
    ).as_dict()

    assert len(
        result["protected_allocations"]
    ) == 1

    assert result["protected_allocations"][0][
        "week_start"
    ] == "2026-12-14"


def test_protected_overload_explained():

    draft = make_draft()

    result = build_timeline_diff(
        *scenario(
            draft=draft,
            evidence=[make_protected(draft)],
            new_hours=1,
        )
    ).as_dict()

    assert result["summary"][
        "protected_overload_minutes"
    ] == 60

    assert any(
        row["code"] == "PROTECTED_CAPACITY_OVERLOAD"
        for row in result["after_exceptions"]
    )


def test_protected_overload_not_hidden_by_zero_shortage():

    draft = make_draft()

    result = build_timeline_diff(
        *scenario(
            draft=draft,
            evidence=[make_protected(draft)],
            new_hours=1,
        )
    ).as_dict()

    assert result["summary"][
        "after_full_feasibility"
    ] == "INFEASIBLE"


def test_event_lineage_for_affected_week():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    changed = [
        row
        for row in result["weekly_changes"]
        if row["capacity_delta_minutes"] != 0
    ]

    assert len(changed) == 2

    assert all(
        row["event_ids"] == ["EVT001"]
        for row in changed
    )


def test_time_fence_reason():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    week = result["weekly_changes"][0]

    assert week["week_start"] == "2026-12-07"

    assert "TIME_FENCE_EXCLUSION" in (
        week["reason_codes"]
    )


def test_module_order_preserved():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert [
        row["module_id"]
        for row in result["module_changes"]
    ] == ["M001", "M002", "M003"]


def test_prerequisites_preserved():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert result["module_changes"][1][
        "prerequisite_ids"
    ] == ["M001"]


def test_no_unauthorized_claims():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    for key in (
        "approval_granted",
        "capacity_reserved",
        "assessment_pass_inferred",
        "causal_attribution_certified",
    ):
        assert result[key] is False


def test_independent_assessments_unchanged():

    result = build_timeline_diff(
        *scenario()
    ).as_dict()

    assert result[
        "independent_assessments_unchanged"
    ] is True


def test_assessment_anchor_difference():

    milestone = {
        "module_id": "M001",

        "evaluation_id": "MODULE:M001",

        "assessment_duration_hours": None,

        "rubric_sha256": "a" * 64,

        "prerequisite_pass_evaluation_ids": [],

        "earliest_learning_completion_week":
            "2026-12-07",

        "scheduled_week": None,

        "review_status": "NOT_STARTED",
    }

    draft = change_draft(
        make_draft(),
        lambda schedule: schedule.update(
            module_evaluation_milestones=[
                milestone
            ]
        ),
    )

    result = build_timeline_diff(
        *scenario(draft=draft)
    ).as_dict()

    row = result["assessment_changes"][0]

    assert row["rubric_sha256"] == "a" * 64

    assert row["assessment_duration_hours"] is None

    assert row["after_scheduled_week"] is None

    assert row["eligible_for_execution"] is False

    assert row["learning_anchor_change"][
        "movement"
    ] == "DELAYED"

    assert row["learning_anchor_change"][
        "delta_days"
    ] == 14


def test_invalid_candidate_rejected():

    draft, overlay, work, candidate = scenario()

    changed = tamper(
        candidate,
        lambda row: row.update(
            approval_status="APPROVED"
        ),
    )

    with pytest.raises(ReplanValidationError):

        build_timeline_diff(
            draft,
            overlay,
            work,
            changed,
        )


def test_allocation_algorithm_not_called():

    context = scenario()

    with patch(
        "src.planning.replanner.build_replan",
        side_effect=AssertionError(
            "Replanner must not execute"
        ),
    ):

        result = build_timeline_diff(*context)

    assert result.as_dict()["journey_id"] == "J001"


def test_deterministic_comparison():

    context = scenario()

    first = build_timeline_diff(*context)

    second = build_timeline_diff(*context)

    assert first.content == second.content

    assert first.fingerprint == second.fingerprint


def test_immutable_comparison():

    result = build_timeline_diff(
        *scenario()
    )

    with pytest.raises(FrozenInstanceError):

        result.content = b"changed"


def test_inputs_not_modified():

    context = scenario()

    before = [
        artifact.content
        for artifact in context
    ]

    build_timeline_diff(*context)

    assert before == [
        artifact.content
        for artifact in context
    ]


def test_candidate_lineage():

    context = scenario()

    result = build_timeline_diff(
        *context
    ).as_dict()

    assert result[
        "baseline_schedule_sha256"
    ] == context[0].fingerprint

    assert result[
        "replan_sha256"
    ] == context[3].fingerprint


def test_protected_and_flexible_reconcile():

    draft = make_draft()

    result = build_timeline_diff(
        *scenario(
            draft=draft,
            evidence=[make_protected(draft)],
        )
    ).as_dict()

    for row in result["allocation_changes"]:

        assert row["after_allocated_minutes"] == (
            row["protected_minutes"]
            + row["flexible_minutes"]
        )
