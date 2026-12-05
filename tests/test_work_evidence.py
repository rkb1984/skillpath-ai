"""Checkpoint 8.7.3 work evidence verification."""

from dataclasses import FrozenInstanceError

import pytest

from src.features.publication import canonical, digest
from src.planning.scheduler import ScheduleDraft

from src.planning.work_evidence import (
    WorkEvidenceError,
    validate_work_evidence,
    reconcile_work,
)


CUTOFF = "2026-12-07T09:00:00+05:30"
AS_OF = "2026-12-11T10:00:00+05:30"


def make_draft():
    schedule = {
        "journey_id": "J001",
        "employee_id": "EMP001",
        "status": "OK",
        "window_start": "2026-12-07",
        "deadline_exclusive": "2027-01-04",
        "known_capacity_minutes": 1920,
        "required_minutes": 600,
        "unknown_effort_count": 3,
        "calendar_complete": True,
        "missing_calendar_days": [],
        "partial_weeks": [],
        "weeks": [
            {
                "week_start": week,
                "capacity_minutes": 480,
            }
            for week in (
                "2026-12-07",
                "2026-12-14",
                "2026-12-21",
                "2026-12-28",
            )
        ],
        "modules": [
            {
                "module_id": "M001",
                "required_minutes": 240,
                "prerequisite_ids": [],
            },
            {
                "module_id": "M002",
                "required_minutes": 240,
                "prerequisite_ids": ["M001"],
            },
            {
                "module_id": "M003",
                "required_minutes": 120,
                "prerequisite_ids": [],
            },
        ],
        "allocations": [
            {
                "module_id": "M001",
                "week_start": "2026-12-07",
                "minutes": 240,
            },
            {
                "module_id": "M002",
                "week_start": "2026-12-07",
                "minutes": 120,
            },
            {
                "module_id": "M002",
                "week_start": "2026-12-14",
                "minutes": 120,
            },
            {
                "module_id": "M003",
                "week_start": "2026-12-14",
                "minutes": 120,
            },
        ],
    }

    return ScheduleDraft(canonical({
        "decision_cutoff": CUTOFF,
        "schedule": schedule,
        "schedule_sha256":
            digest(canonical(schedule)),
    }))


def make_record(draft, **overrides):
    payload = {
        "evidence_id": "EVD001",
        "kind": "COMPLETED",
        "journey_id": "J001",
        "employee_id": "EMP001",
        "module_id": "M001",
        "baseline_schedule_sha256":
            draft.fingerprint,
        "week_start": "2026-12-07",
        "minutes": 240,
        "recorded_at":
            "2026-12-11T09:00:00+05:30",
        "completed_at":
            "2026-12-10T16:00:00+05:30",
        "actor": "synthetic-manager",
        "role": "MANAGER",
        "evidence_reference": "SYNTHETIC-001",
        "record_version": "1.0.0",
    }

    payload.update(overrides)

    return payload


def make_completed(draft, **overrides):
    return validate_work_evidence(
        make_record(draft, **overrides)
    )


def make_protected(draft, **overrides):
    fields = {
        "evidence_id": "EVD002",
        "kind": "PROTECTED",
        "module_id": "M003",
        "week_start": "2026-12-14",
        "minutes": 120,
        "completed_at": None,
        "evidence_reference": "SYNTHETIC-002",
    }

    fields.update(overrides)

    return validate_work_evidence(
        make_record(draft, **fields)
    )


def reconcile(draft, declarations):
    return reconcile_work(
        draft,
        declarations,
        as_of=AS_OF,
    ).as_dict()


def test_no_evidence_no_completed_work():
    draft = make_draft()
    result = reconcile(draft, [])

    assert result["required_minutes"] == 600
    assert result["completed_minutes"] == 0
    assert result["protected_minutes"] == 0
    assert result["flexible_minutes"] == 600
    assert result["outstanding_minutes"] == 600


def test_elapsed_time_does_not_imply_completion():
    result = reconcile_work(
        make_draft(),
        [],
        as_of="2026-12-20T12:00:00+05:30",
    ).as_dict()

    assert result["completed_minutes"] == 0

    assert result[
        "progress_inferred_from_elapsed_time"
    ] is False


def test_completed_work_reduces_outstanding():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_completed(draft)],
    )

    assert result["completed_minutes"] == 240
    assert result["outstanding_minutes"] == 360
    assert result["flexible_minutes"] == 360


def test_partial_learning_completion():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_completed(draft, minutes=120)],
    )

    assert result["completed_minutes"] == 120

    assert result["modules"][0][
        "learning_completion_evidenced"
    ] is False


def test_full_module_learning_completion():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_completed(draft)],
    )

    assert result["modules"][0][
        "learning_completion_evidenced"
    ] is True


def test_learning_completion_not_assessment_pass():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_completed(draft)],
    )

    assert result["assessment_pass_inferred"] is False

    assert result["modules"][0][
        "assessment_pass_inferred"
    ] is False


def test_protected_work_remains_outstanding():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_protected(draft)],
    )

    assert result["completed_minutes"] == 0
    assert result["protected_minutes"] == 120
    assert result["outstanding_minutes"] == 600
    assert result["flexible_minutes"] == 480


def test_completed_and_protected_conservation():
    draft = make_draft()

    result = reconcile(
        draft,
        [
            make_completed(draft),
            make_protected(draft),
        ],
    )

    assert result["completed_minutes"] == 240
    assert result["protected_minutes"] == 120
    assert result["flexible_minutes"] == 240
    assert result["outstanding_minutes"] == 360

    assert result["required_minutes"] == (
        result["completed_minutes"]
        + result["protected_minutes"]
        + result["flexible_minutes"]
    )


def test_protected_week_preserved():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_protected(draft)],
    )

    assert result["protected_by_week"] == {
        "2026-12-14": 120
    }


def test_dependent_protected_work_is_conditional():
    draft = make_draft()

    result = reconcile(
        draft,
        [
            make_protected(
                draft,
                module_id="M002",
            )
        ],
    )

    assert result["protected_minutes"] == 120

    assert result[
        "assessment_execution_authorized"
    ] is False


def test_duplicate_evidence_is_idempotent():
    draft = make_draft()
    evidence = make_completed(draft)

    first = reconcile(draft, [evidence])

    second = reconcile(
        draft,
        [evidence, evidence],
    )

    assert first == second


def test_conflicting_evidence_id():
    draft = make_draft()

    first = make_completed(draft)
    second = make_completed(draft, minutes=120)

    with pytest.raises(
        WorkEvidenceError,
        match="Conflicting evidence ID",
    ):
        reconcile(draft, [first, second])


def test_duplicate_reference_different_id():
    draft = make_draft()

    first = make_completed(draft, minutes=60)

    second = make_completed(
        draft,
        evidence_id="EVD999",
        minutes=60,
    )

    with pytest.raises(
        WorkEvidenceError,
        match="Duplicate evidence reference",
    ):
        reconcile(draft, [first, second])


@pytest.mark.parametrize(
    "overrides,message",
    [
        (
            {"employee_id": "EMP999"},
            "Employee identity",
        ),
        (
            {"journey_id": "J999"},
            "Journey identity",
        ),
        (
            {"baseline_schedule_sha256": "a" * 64},
            "fingerprint mismatch",
        ),
        (
            {"module_id": "M999"},
            "unknown module",
        ),
        (
            {"minutes": 241},
            "exceeds source allocation",
        ),
        (
            {
                "recorded_at":
                    "2026-12-12T09:00:00+05:30"
            },
            "not visible",
        ),
        (
            {"week_start": "2026-12-28"},
            "unallocated work",
        ),
        (
            {
                "completed_at":
                    "2026-12-06T16:00:00+05:30"
            },
            "outside evidence window",
        ),
        (
            {
                "module_id": "M002",
                "minutes": 120,
            },
            "Signed prerequisite PASS",
        ),
    ],
)
def test_invalid_evidence_reconciliation(
    overrides, message
):
    draft = make_draft()

    evidence = make_completed(
        draft,
        **overrides,
    )

    with pytest.raises(
        WorkEvidenceError,
        match=message,
    ):
        reconcile(draft, [evidence])


def test_completion_outside_allocated_week():
    draft = make_draft()

    evidence = make_completed(
        draft,
        module_id="M003",
        week_start="2026-12-14",
        minutes=120,
    )

    with pytest.raises(
        WorkEvidenceError,
        match="outside allocation week",
    ):
        reconcile(draft, [evidence])


def test_protected_current_week_rejected():
    draft = make_draft()

    evidence = make_protected(
        draft,
        module_id="M001",
        week_start="2026-12-07",
    )

    with pytest.raises(
        WorkEvidenceError,
        match="future week",
    ):
        reconcile(draft, [evidence])


def test_combined_claim_exceeds_allocation():
    draft = make_draft()

    first = make_completed(draft, minutes=180)

    second = make_completed(
        draft,
        evidence_id="EVD003",
        evidence_reference="SYNTHETIC-003",
        minutes=120,
    )

    with pytest.raises(
        WorkEvidenceError,
        match="exceeds source allocation",
    ):
        reconcile(draft, [first, second])


@pytest.mark.parametrize(
    "overrides",
    [
        {"minutes": 0},
        {"minutes": -1},
        {"minutes": True},
        {"minutes": 1.5},
        {"kind": "UNKNOWN"},
        {"role": "PLANNER"},
        {"actor": ""},
        {"evidence_reference": ""},
        {"record_version": "9.0.0"},
        {"completed_at": None},
        {
            "completed_at":
                "2026-12-11T09:30:00+05:30"
        },
        {"kind": "PROTECTED"},
    ],
)
def test_invalid_structural_evidence(overrides):
    draft = make_draft()

    with pytest.raises(WorkEvidenceError):
        validate_work_evidence(
            make_record(draft, **overrides)
        )


def test_missing_evidence_field():
    payload = make_record(make_draft())

    del payload["employee_id"]

    with pytest.raises(
        WorkEvidenceError,
        match="schema mismatch",
    ):
        validate_work_evidence(payload)


def test_evidence_immutable():
    evidence = make_completed(make_draft())

    with pytest.raises(FrozenInstanceError):
        evidence.content = b"changed"


def test_reconciliation_immutable():
    result = reconcile_work(
        make_draft(),
        [],
        as_of=AS_OF,
    )

    with pytest.raises(FrozenInstanceError):
        result.content = b"changed"


def test_source_schedule_unchanged():
    draft = make_draft()
    before = draft.content

    reconcile(
        draft,
        [make_completed(draft)],
    )

    assert draft.content == before


def test_deterministic_evidence_order():
    draft = make_draft()

    first = make_completed(draft)
    second = make_protected(draft)

    a = reconcile_work(
        draft,
        [first, second],
        as_of=AS_OF,
    )

    b = reconcile_work(
        draft,
        [second, first],
        as_of=AS_OF,
    )

    assert a.content == b.content
    assert a.fingerprint == b.fingerprint


def test_unknown_assessment_effort_preserved():
    draft = make_draft()

    result = reconcile(
        draft,
        [make_completed(draft)],
    )

    assert result[
        "unknown_assessment_effort_count"
    ] == 3


def test_selected_modules_and_prerequisites_preserved():
    result = reconcile(make_draft(), [])

    assert [
        m["module_id"]
        for m in result["modules"]
    ] == ["M001", "M002", "M003"]

    assert result["modules"][1][
        "prerequisite_ids"
    ] == ["M001"]


def test_no_capacity_or_execution_claim():
    result = reconcile(make_draft(), [])

    assert result["capacity_reserved"] is False

    assert result[
        "assessment_execution_authorized"
    ] is False

    assert result[
        "evidence_authentication"
    ] == "CALLER_ATTESTED"
