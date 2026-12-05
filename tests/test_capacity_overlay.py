"""Checkpoint 8.7.2 capacity overlay verification."""

from copy import deepcopy
from dataclasses import FrozenInstanceError

import pytest

from src.features.publication import canonical, digest

from src.planning.scheduler import ScheduleDraft

from src.planning.events import (
    validate_event,
    validate_visibility,
)

from src.planning.capacity_overlay import (
    CapacityOverlayError,
    build_capacity_overlay,
)


CUTOFF = "2026-12-07T09:00:00+05:30"


def make_draft(
    *,
    employee="EMP001",
    status="OK",
    capacity=480,
):
    weeks = [
        {
            "week_start": day,
            "capacity_minutes": capacity,
        }
        for day in (
            "2026-12-07",
            "2026-12-14",
            "2026-12-21",
            "2026-12-28",
        )
    ]

    schedule = {
        "journey_id": "J001",
        "employee_id": employee,
        "status": status,
        "window_start": "2026-12-07",
        "deadline_exclusive": "2027-01-04",
        "weeks": weeks,
        "known_capacity_minutes": capacity * 4,
        "required_minutes": 1440,
        "unknown_effort_count": 6,
        "calendar_complete": True,
        "missing_calendar_days": [],
        "partial_weeks": [],
    }

    return ScheduleDraft(canonical({
        "decision_cutoff": CUTOFF,
        "schedule": schedule,
        "schedule_sha256":
            digest(canonical(schedule)),
    }))


def make_event(**overrides):
    payload = {
        "event_id": "EVT001",
        "employee_id": "EMP001",
        "event_type": "WORKLOAD_CHANGE",
        "reason_category": "OPERATIONAL_PEAK",
        "effective_from": "2026-12-14",
        "effective_to": "2026-12-27",
        "original_learning_hours": 8.0,
        "new_learning_hours": 2.0,
        "event_timestamp":
            "2026-12-11T10:00:00+05:30",
        "record_version": "1.0.0",
    }

    payload.update(overrides)

    event = validate_event(payload)

    return validate_visibility(
        event,
        decision_cutoff=CUTOFF,
        received_at=payload["event_timestamp"],
        as_of=payload["event_timestamp"],
    )


def alter_draft(draft, mutate, rehash=True):
    payload = draft.as_dict()

    mutate(payload["schedule"])

    if rehash:
        payload["schedule_sha256"] = digest(
            canonical(payload["schedule"])
        )

    return ScheduleDraft(canonical(payload))


def test_capacity_reduction():
    result = build_capacity_overlay(
        make_draft(), [make_event()]
    ).as_dict()

    assert result["original_capacity_minutes"] == 1920
    assert result["revised_capacity_minutes"] == 1200
    assert result["capacity_delta_minutes"] == -720


def test_unchanged_week_preserved():
    result = build_capacity_overlay(
        make_draft(), [make_event()]
    ).as_dict()

    assert result["weeks"][0][
        "revised_capacity_minutes"
    ] == 480

    assert result["weeks"][3][
        "revised_capacity_minutes"
    ] == 480


def test_affected_weeks_changed():
    result = build_capacity_overlay(
        make_draft(), [make_event()]
    ).as_dict()

    assert [
        w["revised_capacity_minutes"]
        for w in result["weeks"]
    ] == [480, 120, 120, 480]


def test_zero_capacity_is_valid():
    event = make_event(new_learning_hours=0)

    result = build_capacity_overlay(
        make_draft(), [event]
    ).as_dict()

    assert result["revised_capacity_minutes"] == 960


def test_capacity_increase_is_valid():
    event = make_event(new_learning_hours=10)

    result = build_capacity_overlay(
        make_draft(), [event]
    ).as_dict()

    assert result["capacity_delta_minutes"] == 240


def test_empty_overlay():
    result = build_capacity_overlay(
        make_draft(), []
    ).as_dict()

    assert result["capacity_delta_minutes"] == 0
    assert result["changes"] == []
    assert result["events"] == []


def test_wrong_employee_rejected():
    event = make_event(employee_id="EMP999")

    with pytest.raises(
        CapacityOverlayError,
        match="Employee identity",
    ):
        build_capacity_overlay(
            make_draft(), [event]
        )


def test_original_capacity_mismatch():
    event = make_event(original_learning_hours=6)

    with pytest.raises(
        CapacityOverlayError,
        match="Original capacity",
    ):
        build_capacity_overlay(
            make_draft(), [event]
        )


def test_unknown_week_rejected():
    event = make_event(
        effective_from="2027-01-04",
        effective_to="2027-01-10",
    )

    with pytest.raises(
        CapacityOverlayError,
        match="unavailable week",
    ):
        build_capacity_overlay(
            make_draft(), [event]
        )


def test_duplicate_identical_event():
    draft = make_draft()
    event = make_event()

    first = build_capacity_overlay(
        draft, [event]
    )

    second = build_capacity_overlay(
        draft, [event, event]
    )

    assert first.content == second.content


def test_conflicting_event_id():
    first = make_event()
    second = make_event(new_learning_hours=3)

    with pytest.raises(
        CapacityOverlayError,
        match="Conflicting event ID",
    ):
        build_capacity_overlay(
            make_draft(), [first, second]
        )


def test_overlapping_event_rejected():
    first = make_event()

    second = make_event(
        event_id="EVT002",
        new_learning_hours=3,
    )

    with pytest.raises(
        CapacityOverlayError,
        match="Overlapping",
    ):
        build_capacity_overlay(
            make_draft(), [first, second]
        )


def test_nonoverlapping_events():
    first = make_event()

    second = make_event(
        event_id="EVT002",
        effective_from="2026-12-28",
        effective_to="2027-01-03",
        new_learning_hours=4,
        event_timestamp=
            "2026-12-12T10:00:00+05:30",
    )

    result = build_capacity_overlay(
        make_draft(), [first, second]
    ).as_dict()

    assert result["revised_capacity_minutes"] == 960
    assert len(result["events"]) == 2
    assert len(result["changes"]) == 3


def test_out_of_order_event():
    first = make_event()

    second = make_event(
        event_id="EVT002",
        effective_from="2026-12-28",
        effective_to="2027-01-03",
        event_timestamp=
            "2026-12-10T10:00:00+05:30",
    )

    with pytest.raises(
        CapacityOverlayError,
        match="Out-of-order source",
    ):
        build_capacity_overlay(
            make_draft(), [first, second]
        )


def test_late_event_rejected():
    event = make_event(
        event_timestamp=
            "2026-12-15T10:00:00+05:30",
    )

    with pytest.raises(
        CapacityOverlayError,
        match="Late capacity",
    ):
        build_capacity_overlay(
            make_draft(), [event]
        )


def test_event_on_week_start_rejected():
    event = make_event(
        event_timestamp=
            "2026-12-14T00:00:00+05:30",
    )

    with pytest.raises(
        CapacityOverlayError,
        match="Late capacity",
    ):
        build_capacity_overlay(
            make_draft(), [event]
        )


@pytest.mark.parametrize(
    "status", ["BLOCKED", "NOT_FOUND"]
)
def test_ineligible_journey(status):
    with pytest.raises(
        CapacityOverlayError,
        match="Ineligible",
    ):
        build_capacity_overlay(
            make_draft(status=status), []
        )


def test_original_schedule_immutable():
    draft = make_draft()
    before = draft.content

    build_capacity_overlay(
        draft, [make_event()]
    )

    assert draft.content == before


def test_overlay_immutable():
    overlay = build_capacity_overlay(
        make_draft(), [make_event()]
    )

    with pytest.raises(FrozenInstanceError):
        overlay.content = b"changed"


def test_overlay_deserialized_copy():
    overlay = build_capacity_overlay(
        make_draft(), [make_event()]
    )

    copy = overlay.as_dict()
    copy["weeks"][0]["revised_capacity_minutes"] = 0

    assert overlay.as_dict()["weeks"][0][
        "revised_capacity_minutes"
    ] == 480


def test_deterministic_overlay():
    first = build_capacity_overlay(
        make_draft(), [make_event()]
    )

    second = build_capacity_overlay(
        make_draft(), [make_event()]
    )

    assert first.fingerprint == second.fingerprint


def test_baseline_digest_mismatch():
    draft = alter_draft(
        make_draft(),
        lambda s: s.update(required_minutes=999),
        rehash=False,
    )

    with pytest.raises(
        CapacityOverlayError,
        match="digest mismatch",
    ):
        build_capacity_overlay(draft, [])


def test_duplicate_baseline_week():
    draft = alter_draft(
        make_draft(),
        lambda s: s["weeks"].append(
            deepcopy(s["weeks"][0])
        ),
    )

    with pytest.raises(
        CapacityOverlayError,
        match="Duplicate weekly",
    ):
        build_capacity_overlay(draft, [])


def test_baseline_total_mismatch():
    draft = alter_draft(
        make_draft(),
        lambda s: s.update(
            known_capacity_minutes=999
        ),
    )

    with pytest.raises(
        CapacityOverlayError,
        match="total mismatch",
    ):
        build_capacity_overlay(draft, [])


def test_unknown_assessment_preserved():
    result = build_capacity_overlay(
        make_draft(), [make_event()]
    ).as_dict()

    assert result[
        "unknown_assessment_effort_count"
    ] == 6


def test_no_execution_or_reservation_claim():
    result = build_capacity_overlay(
        make_draft(), [make_event()]
    ).as_dict()

    assert result["capacity_reserved"] is False
    assert result["remaining_work_evaluated"] is False
    assert result[
        "authoritative_input_modified"
    ] is False


def test_delta_reconciliation():
    result = build_capacity_overlay(
        make_draft(), [make_event()]
    ).as_dict()

    assert sum(
        x["delta_minutes"]
        for x in result["changes"]
    ) == result["capacity_delta_minutes"]


def test_cutoff_mismatch_rejected():
    visible = make_event()

    different = validate_visibility(
        visible.event,
        decision_cutoff=
            "2026-12-08T09:00:00+05:30",
        received_at=visible.received_at,
        as_of=visible.as_of,
    )

    with pytest.raises(
        CapacityOverlayError,
        match="cutoff mismatch",
    ):
        build_capacity_overlay(
            make_draft(), [different]
        )


def test_missing_capacity_not_invented():
    def remove_week(schedule):
        schedule["weeks"].pop(1)
        schedule["known_capacity_minutes"] -= 480
        schedule["calendar_complete"] = False
        schedule["missing_calendar_days"] = [
            "2026-12-14"
        ]

    draft = alter_draft(
        make_draft(), remove_week
    )

    with pytest.raises(
        CapacityOverlayError,
        match="unavailable week",
    ):
        build_capacity_overlay(
            draft, [make_event()]
        )
