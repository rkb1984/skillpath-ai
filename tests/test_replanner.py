"""Checkpoint 8.7.4 remaining-work scheduler tests."""

from dataclasses import FrozenInstanceError

import pytest

from src.features.publication import canonical, digest

from src.planning.scheduler import ScheduleDraft

from src.planning.events import (
    validate_event,
    validate_visibility,
)

from src.planning.capacity_overlay import (
    CapacityOverlay,
    build_capacity_overlay,
)

from src.planning.work_evidence import (
    WorkReconciliation,
    reconcile_work,
)

from src.planning.replanner import (
    ReplanError,
    build_replan,
)

from test_work_evidence import (
    make_draft,
    make_completed,
    make_protected,
    AS_OF,
    CUTOFF,
)


def make_overlay(
    draft,
    *,
    new_hours=2,
    original_hours=8,
):
    event = validate_event({
        "event_id": "EVT001",
        "employee_id": "EMP001",
        "event_type": "WORKLOAD_CHANGE",
        "reason_category": "OPERATIONAL_PEAK",
        "effective_from": "2026-12-14",
        "effective_to": "2026-12-27",
        "original_learning_hours":
            original_hours,
        "new_learning_hours":
            new_hours,
        "event_timestamp": AS_OF,
        "record_version": "1.0.0",
    })

    visible = validate_visibility(
        event,
        decision_cutoff=CUTOFF,
        received_at=AS_OF,
        as_of=AS_OF,
    )

    return build_capacity_overlay(
        draft, [visible]
    )


def make_plan(
    *,
    draft=None,
    evidence=(),
    new_hours=2,
    as_of=AS_OF,
):
    if draft is None:
        draft = make_draft()

    overlay = make_overlay(
        draft,
        new_hours=new_hours,
    )

    work = reconcile_work(
        draft,
        evidence,
        as_of=as_of,
    )

    return build_replan(
        draft, overlay, work
    )


def change_draft(draft, modify):
    payload = draft.as_dict()

    modify(payload["schedule"])

    payload["schedule_sha256"] = digest(
        canonical(payload["schedule"])
    )

    return ScheduleDraft(canonical(payload))


def test_no_progress_inferred():
    result = make_plan().as_dict()

    assert result["completed_minutes"] == 0
    assert result["outstanding_minutes"] == 600


def test_elapsed_capacity_excluded():
    result = make_plan().as_dict()

    assert result["revised_capacity_minutes"] == 1200
    assert result["excluded_capacity_minutes"] == 480
    assert result["eligible_capacity_minutes"] == 720


def test_all_new_allocations_are_future():
    result = make_plan().as_dict()

    assert all(
        a["week_start"] > "2026-12-11"
        for a in result["allocations"]
    )


def test_all_required_learning_allocated():
    result = make_plan().as_dict()

    assert result["allocated_minutes"] == 600
    assert result["unallocated_minutes"] == 0
    assert result["learning_allocation_status"] == "ALLOCATED"


def test_unknown_assessment_effort():
    result = make_plan().as_dict()

    assert result["full_feasibility"] == "UNKNOWN"
    assert result["unknown_assessment_effort_count"] == 3


def test_known_capacity_shortage():
    result = make_plan(new_hours=0).as_dict()

    assert result["allocated_minutes"] == 480
    assert result["unallocated_minutes"] == 120
    assert result["full_feasibility"] == "INFEASIBLE"


def test_completed_work_reduces_new_allocation():
    draft = make_draft()

    result = make_plan(
        draft=draft,
        evidence=[make_completed(draft)],
    ).as_dict()

    assert result["completed_minutes"] == 240
    assert result["allocated_minutes"] == 360
    assert result["outstanding_minutes"] == 360


def test_protected_work_preserved():
    draft = make_draft()

    result = make_plan(
        draft=draft,
        evidence=[make_protected(draft)],
    ).as_dict()

    protected = [
        row
        for row in result["allocations"]
        if row["allocation_kind"] == "PROTECTED"
    ]

    assert len(protected) == 1
    assert protected[0]["module_id"] == "M003"
    assert protected[0]["week_start"] == "2026-12-14"
    assert protected[0]["minutes"] == 120


def test_protected_overload_detected():
    draft = make_draft()

    result = make_plan(
        draft=draft,
        evidence=[make_protected(draft)],
        new_hours=1,
    ).as_dict()

    assert result["protected_overload_minutes"] == 60
    assert result["full_feasibility"] == "INFEASIBLE"

    assert any(
        e["code"] == "PROTECTED_CAPACITY_OVERLOAD"
        for e in result["exceptions"]
    )


def test_no_flexible_allocation_into_overload():
    draft = make_draft()

    result = make_plan(
        draft=draft,
        evidence=[make_protected(draft)],
        new_hours=1,
    ).as_dict()

    week = next(
        row for row in result["weeks"]
        if row["week_start"] == "2026-12-14"
    )

    assert week["protected_minutes"] == 120
    assert week["eligible_capacity_minutes"] == 60
    assert week["flexible_allocated_minutes"] == 0


def test_conservation_with_evidence():
    draft = make_draft()

    result = make_plan(
        draft=draft,
        evidence=[
            make_completed(draft),
            make_protected(draft),
        ],
    ).as_dict()

    assert result["required_minutes"] == (
        result["completed_minutes"]
        + result["protected_minutes"]
        + result["flexible_allocated_minutes"]
        + result["unallocated_minutes"]
    )


def test_prerequisite_order():
    result = make_plan().as_dict()

    modules = {
        m["module_id"]: m
        for m in result["modules"]
    }

    assert modules["M001"]["completion_week"] <= (
        modules["M002"]["first_week"]
    )


def test_protected_prerequisite_conflict():
    draft = make_draft()

    result = make_plan(
        draft=draft,
        evidence=[
            make_protected(
                draft,
                module_id="M002",
            )
        ],
    ).as_dict()

    assert result["full_feasibility"] == "INFEASIBLE"

    assert any(
        row["code"] ==
        "PROTECTED_PREREQUISITE_CONFLICT"
        for row in result["exceptions"]
    )


def test_missing_prerequisite_blocks_learning():
    def modify(schedule):

        schedule["modules"][0][
            "required_minutes"
        ] = 1000

        schedule["required_minutes"] = 1360

    draft = change_draft(
        make_draft(), modify
    )

    result = make_plan(draft=draft).as_dict()

    modules = {
        m["module_id"]: m
        for m in result["modules"]
    }

    assert modules["M001"]["unallocated_minutes"] > 0

    assert modules["M002"][
        "flexible_allocated_minutes"
    ] == 0


def test_weekly_flexible_capacity_constraint():
    result = make_plan().as_dict()

    for week in result["weeks"]:

        assert week["flexible_allocated_minutes"] <= max(
            0,
            week["eligible_capacity_minutes"]
            - week["protected_minutes"],
        )


def test_selected_module_order_unchanged():
    result = make_plan().as_dict()

    assert [
        m["module_id"]
        for m in result["modules"]
    ] == ["M001", "M002", "M003"]


def test_within_week_sequence():
    result = make_plan().as_dict()

    for week in result["weeks"]:

        sequence = [
            row["within_week_sequence"]
            for row in result["allocations"]
            if row["week_start"] == week["week_start"]
        ]

        assert sequence == list(
            range(1, len(sequence) + 1)
        )


def test_deterministic_replan():
    first = make_plan()
    second = make_plan()

    assert first.content == second.content
    assert first.fingerprint == second.fingerprint


def test_replan_immutable():
    result = make_plan()

    with pytest.raises(FrozenInstanceError):
        result.content = b"changed"


def test_no_approval_or_execution_claim():
    result = make_plan().as_dict()

    assert result["approval_status"] == "NOT_PERSISTED"
    assert result["eligible_for_execution"] is False
    assert result["capacity_reserved"] is False
    assert result["assessment_pass_inferred"] is False


def test_tampered_overlay_rejected():
    draft = make_draft()

    overlay = make_overlay(draft).as_dict()

    overlay["weeks"][0][
        "revised_capacity_minutes"
    ] = 99999

    work = reconcile_work(
        draft, [], as_of=AS_OF
    )

    with pytest.raises(
        ReplanError,
        match="overlay reconstruction mismatch",
    ):
        build_replan(
            draft,
            CapacityOverlay(canonical(overlay)),
            work,
        )


def test_tampered_work_rejected():
    draft = make_draft()

    overlay = make_overlay(draft)

    work = reconcile_work(
        draft, [], as_of=AS_OF
    ).as_dict()

    work["completed_minutes"] = 999

    with pytest.raises(
        ReplanError,
        match="reconciliation reconstruction mismatch",
    ):
        build_replan(
            draft,
            overlay,
            WorkReconciliation(canonical(work)),
        )


def test_future_event_context_rejected():
    draft = make_draft()

    overlay = make_overlay(draft)

    work = reconcile_work(
        draft,
        [],
        as_of="2026-12-10T10:00:00+05:30",
    )

    with pytest.raises(
        ReplanError,
        match="follows replanning time",
    ):
        build_replan(draft, overlay, work)


def test_baseline_schedule_unchanged():
    draft = make_draft()
    before = draft.content

    make_plan(draft=draft)

    assert draft.content == before


def test_missing_calendar_preserves_uncertainty():
    draft = change_draft(
        make_draft(),
        lambda schedule: schedule.update(
            calendar_complete=False
        ),
    )

    result = make_plan(
        draft=draft,
        new_hours=0,
    ).as_dict()

    assert result["unallocated_minutes"] == 120
    assert result["full_feasibility"] == "UNKNOWN"

    assert result["learning_allocation_status"] == (
        "UNKNOWN_CAPACITY"
    )


def test_provisional_assessment_anchor():
    milestone = {
        "module_id": "M001",
        "evaluation_id": "MODULE:M001",
        "assessment_duration_hours": None,
        "rubric_sha256": "a" * 64,
        "prerequisite_pass_evaluation_ids": [],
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

    result = make_plan(draft=draft).as_dict()

    updated = result[
        "module_evaluation_milestones"
    ][0]

    assert updated["rubric_sha256"] == "a" * 64
    assert updated["assessment_duration_hours"] is None
    assert updated["scheduled_week"] is None
    assert updated["eligible_for_execution"] is False
    assert updated["review_status"] == "NOT_STARTED"

    assert updated[
        "earliest_learning_completion_week"
    ] == result["modules"][0]["completion_week"]
