"""Immutable employee-scoped operational capacity overlays."""

from dataclasses import dataclass
from datetime import timedelta
import json

from src.features.publication import canonical, digest

from .events import (
    VisibleScheduleEvent,
    parse_date,
    parse_timestamp,
    validate_visibility,
)
from .scheduler import ScheduleDraft


OVERLAY_CONTRACT_VERSION = "1.0.0"


class CapacityOverlayError(ValueError):
    """Invalid capacity adjustment or conflicting event."""


def require(condition, message):
    if not condition:
        raise CapacityOverlayError(message)


@dataclass(frozen=True)
class CapacityOverlay:
    """Deterministic operational capacity representation."""

    content: bytes

    def as_dict(self):
        return json.loads(self.content)

    @property
    def fingerprint(self):
        return digest(self.content)


def baseline_calendar(draft):
    """Read a validated baseline schedule without changing it."""

    require(
        isinstance(draft, ScheduleDraft),
        "ScheduleDraft required",
    )

    payload = draft.as_dict()

    require(
        canonical(payload) == draft.content,
        "Noncanonical schedule content",
    )

    schedule = payload["schedule"]

    require(
        digest(canonical(schedule))
        == payload["schedule_sha256"],
        "Baseline schedule digest mismatch",
    )

    require(
        schedule["status"] == "OK",
        "Ineligible journey",
    )

    calendar = {}

    start = parse_date(schedule["window_start"])
    deadline = parse_date(
        schedule["deadline_exclusive"]
    )

    for week in schedule["weeks"]:
        key = week["week_start"]
        day = parse_date(key)

        require(
            day.weekday() == 0,
            "Invalid weekly bucket",
        )

        require(
            start <= day
            and day + timedelta(days=7) <= deadline,
            "Weekly bucket outside planning window",
        )

        require(
            key not in calendar,
            "Duplicate weekly capacity bucket",
        )

        minutes = week["capacity_minutes"]

        require(
            type(minutes) is int and minutes >= 0,
            "Invalid baseline capacity minutes",
        )

        calendar[key] = minutes

    require(
        sum(calendar.values())
        == schedule["known_capacity_minutes"],
        "Baseline capacity total mismatch",
    )

    return payload, schedule, dict(
        sorted(calendar.items())
    )


def build_capacity_overlay(draft, events):
    """Build an overlay from an original accepted schedule.

    Events must include explicit simulated visibility context.
    No schedule allocation, progress or approval is changed.
    """

    payload, schedule, original = baseline_calendar(
        draft
    )

    revised = dict(original)
    touched = set()
    seen = {}
    applied = []
    changes = []

    previous_source = None
    previous_as_of = None

    cutoff = parse_timestamp(
        payload["decision_cutoff"]
    )

    for visible in events:

        require(
            isinstance(
                visible, VisibleScheduleEvent
            ),
            "VisibleScheduleEvent required",
        )

        checked = validate_visibility(
            visible.event,
            decision_cutoff=visible.decision_cutoff,
            received_at=visible.received_at,
            as_of=visible.as_of,
        )

        require(
            checked == visible,
            "Invalid visibility context",
        )

        require(
            parse_timestamp(
                visible.decision_cutoff
            ) == cutoff,
            "Decision cutoff mismatch",
        )

        event = visible.event
        event_data = event.as_dict()

        require(
            event.employee_id
            == schedule["employee_id"],
            "Employee identity mismatch",
        )

        if event.event_id in seen:
            require(
                seen[event.event_id]
                == event.fingerprint,
                "Conflicting event ID",
            )

            # Identical business event: no extra effect.
            continue

        source_time = parse_timestamp(
            event_data["event_timestamp"]
        )

        as_of = parse_timestamp(visible.as_of)

        require(
            previous_source is None
            or source_time >= previous_source,
            "Out-of-order source event",
        )

        require(
            previous_as_of is None
            or as_of >= previous_as_of,
            "Out-of-order evaluation time",
        )

        # Convert replay time to the pinned planning
        # timezone before comparing calendar dates.
        local_day = as_of.astimezone(
            cutoff.tzinfo
        ).date()

        for week in event.affected_weeks:

            require(
                week in original,
                "Event references unavailable week",
            )

            require(
                parse_date(week) > local_day,
                "Late capacity adjustment",
            )

            require(
                week not in touched,
                "Overlapping capacity events",
            )

            require(
                revised[week]
                == event.original_minutes,
                "Original capacity mismatch",
            )

        # Apply only after validating every affected week.
        for week in event.affected_weeks:
            before = revised[week]
            after = event.new_minutes

            revised[week] = after
            touched.add(week)

            changes.append({
                "event_id": event.event_id,
                "week_start": week,
                "original_minutes": before,
                "revised_minutes": after,
                "delta_minutes": after - before,
            })

        seen[event.event_id] = event.fingerprint
        previous_source = source_time
        previous_as_of = as_of

        applied.append(visible.as_dict())

    weeks = [
        {
            "week_start": week,
            "original_capacity_minutes": original[week],
            "revised_capacity_minutes": revised[week],
            "delta_minutes": (
                revised[week] - original[week]
            ),
            "changed": (
                revised[week] != original[week]
            ),
        }
        for week in sorted(original)
    ]

    original_total = sum(original.values())
    revised_total = sum(revised.values())

    output = {
        "contract_version":
            OVERLAY_CONTRACT_VERSION,

        "journey_id": schedule["journey_id"],

        "employee_id": schedule["employee_id"],

        "decision_cutoff":
            payload["decision_cutoff"],

        "baseline_schedule_sha256":
            draft.fingerprint,

        "baseline_nested_schedule_sha256":
            payload["schedule_sha256"],

        "selection_mode": "SNAPSHOT_REPLAY",

        "events": applied,

        "weeks": weeks,

        "changes": changes,

        "original_capacity_minutes":
            original_total,

        "revised_capacity_minutes":
            revised_total,

        "capacity_delta_minutes":
            revised_total - original_total,

        "required_learning_minutes":
            schedule["required_minutes"],

        "aggregate_learning_slack_minutes":
            revised_total
            - schedule["required_minutes"],

        "calendar_complete":
            schedule["calendar_complete"],

        "missing_calendar_days":
            schedule["missing_calendar_days"],

        "partial_weeks":
            schedule["partial_weeks"],

        "unknown_assessment_effort_count":
            schedule["unknown_effort_count"],

        "remaining_work_evaluated": False,

        "capacity_reserved": False,

        "authoritative_input_modified": False,
    }

    require(
        sum(
            change["delta_minutes"]
            for change in changes
        ) == output["capacity_delta_minutes"],
        "Capacity adjustment reconciliation failed",
    )

    return CapacityOverlay(canonical(output))
