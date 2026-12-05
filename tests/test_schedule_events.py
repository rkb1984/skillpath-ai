"""Checkpoint 8.7.1 event contract and temporal tests."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from src.planning.events import (
    EventError,
    hours_to_minutes,
    load_schedule_events,
    validate_event,
    validate_visibility,
)


CUTOFF = "2026-12-07T09:00:00+05:30"

SOURCE = (
    Path(__file__).resolve().parents[1]
    / "data/source/schedules/schedule_events.json"
)


@pytest.fixture
def payload():
    return {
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


def test_valid_event(payload):
    event = validate_event(payload)

    assert event.event_id == "EVT001"
    assert event.employee_id == "EMP001"
    assert event.original_minutes == 480
    assert event.new_minutes == 120


def test_affected_weeks(payload):
    event = validate_event(payload)

    assert event.affected_weeks == (
        "2026-12-14",
        "2026-12-21",
    )


def test_deterministic_fingerprint(payload):
    first = validate_event(payload)

    reversed_payload = dict(
        reversed(list(payload.items()))
    )

    second = validate_event(reversed_payload)

    assert first.content == second.content
    assert first.fingerprint == second.fingerprint


def test_changed_content_changes_fingerprint(payload):
    first = validate_event(payload)

    payload["new_learning_hours"] = 3.0

    second = validate_event(payload)

    assert first.event_id == second.event_id
    assert first.fingerprint != second.fingerprint


def test_event_immutable(payload):
    event = validate_event(payload)

    with pytest.raises(FrozenInstanceError):
        event.content = b"changed"


def test_deserialized_copy_is_independent(payload):
    event = validate_event(payload)

    copy = event.as_dict()
    copy["employee_id"] = "EMP999"

    assert event.employee_id == "EMP001"


def test_missing_field(payload):
    del payload["employee_id"]

    with pytest.raises(EventError):
        validate_event(payload)


def test_unexpected_field(payload):
    payload["unknown_field"] = True

    with pytest.raises(EventError):
        validate_event(payload)


@pytest.mark.parametrize(
    "field,value",
    [
        ("event_id", ""),
        ("employee_id", None),
        ("event_id", "EVT 001"),
        ("employee_id", " EMP001"),
        ("event_type", "UNKNOWN_EVENT"),
        ("event_type", []),
        ("record_version", "9.0.0"),
        ("reason_category", ""),
        ("reason_category", "  "),
        ("original_learning_hours", -1),
        ("new_learning_hours", -1),
        ("new_learning_hours", True),
        ("new_learning_hours", "2"),
        ("new_learning_hours", float("inf")),
        ("new_learning_hours", float("nan")),
        ("new_learning_hours", 1.001),
        ("new_learning_hours", 8.0),
        ("effective_from", "2026-12-15"),
        ("effective_to", "2026-12-26"),
        ("effective_to", "2026-12-06"),
        ("effective_from", "invalid-date"),
        ("effective_from", "2026-02-30"),
        ("event_timestamp", "2026-12-11T10:00:00"),
        ("event_timestamp", "not-a-timestamp"),
    ],
)
def test_invalid_event_fields(payload, field, value):
    payload[field] = value

    with pytest.raises(EventError):
        validate_event(payload)


@pytest.mark.parametrize(
    "hours,minutes",
    [
        (8, 480),
        (6.0, 360),
        (2.0, 120),
        (1.5, 90),
        (0, 0),
    ],
)
def test_exact_minute_conversion(hours, minutes):
    assert hours_to_minutes(hours) == minutes


def test_visible_event(payload):
    event = validate_event(payload)

    visible = validate_visibility(
        event,
        decision_cutoff=CUTOFF,
        received_at="2026-12-11T10:00:00+05:30",
        as_of="2026-12-11T11:00:00+05:30",
    )

    assert visible.event == event

    assert (
        visible.as_dict()["selection_mode"]
        == "SNAPSHOT_REPLAY"
    )


def test_future_event_not_visible(payload):
    event = validate_event(payload)

    with pytest.raises(EventError, match="not visible"):
        validate_visibility(
            event,
            decision_cutoff=CUTOFF,
            received_at="2026-12-11T10:00:00+05:30",
            as_of="2026-12-10T10:00:00+05:30",
        )


def test_receipt_before_event_rejected(payload):
    event = validate_event(payload)

    with pytest.raises(EventError, match="before source"):
        validate_visibility(
            event,
            decision_cutoff=CUTOFF,
            received_at="2026-12-10T10:00:00+05:30",
            as_of="2026-12-12T10:00:00+05:30",
        )


def test_event_before_cutoff_rejected(payload):
    payload["event_timestamp"] = (
        "2026-12-06T10:00:00+05:30"
    )

    event = validate_event(payload)

    with pytest.raises(EventError, match="cutoff"):
        validate_visibility(
            event,
            decision_cutoff=CUTOFF,
            received_at="2026-12-11T10:00:00+05:30",
            as_of="2026-12-11T10:00:00+05:30",
        )


def test_event_at_cutoff_rejected(payload):
    payload["event_timestamp"] = CUTOFF

    event = validate_event(payload)

    with pytest.raises(EventError, match="cutoff"):
        validate_visibility(
            event,
            decision_cutoff=CUTOFF,
            received_at=CUTOFF,
            as_of=CUTOFF,
        )


def test_timezone_equivalent_visibility(payload):
    event = validate_event(payload)

    visible = validate_visibility(
        event,
        decision_cutoff=CUTOFF,
        received_at="2026-12-11T04:30:00+00:00",
        as_of="2026-12-11T04:30:00+00:00",
    )

    assert visible.event.event_id == "EVT001"


def test_actual_three_event_source():
    events = load_schedule_events(SOURCE)

    assert [e.event_id for e in events] == [
        "EVT001",
        "EVT002",
        "EVT003",
    ]

    reductions = [
        (e.original_minutes - e.new_minutes)
        * len(e.affected_weeks)
        for e in events
    ]

    assert reductions == [720, 720, 540]


def test_duplicate_source_event_rejected(
    payload, tmp_path
):
    import json

    path = tmp_path / "duplicate_events.json"

    path.write_text(
        json.dumps([payload, payload]),
        encoding="utf-8",
    )

    with pytest.raises(EventError, match="Duplicate"):
        load_schedule_events(path)
