"""Validated schedule events for operational learning replanning."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction
import json
import re

from src.features.publication import canonical, digest


EVENT_CONTRACT_VERSION = "1.0.0"

SUPPORTED_EVENT_TYPES = frozenset({
    "WORKLOAD_CHANGE",
    "AVAILABILITY_CHANGE",
})

REQUIRED_FIELDS = frozenset({
    "event_id",
    "employee_id",
    "event_type",
    "reason_category",
    "effective_from",
    "effective_to",
    "original_learning_hours",
    "new_learning_hours",
    "event_timestamp",
    "record_version",
})


class EventError(ValueError):
    """Invalid event contract or temporal visibility."""


def require(condition, message):
    if not condition:
        raise EventError(message)


def parse_timestamp(value):
    """Parse a timezone-aware ISO-8601 timestamp."""

    require(
        isinstance(value, str),
        "Timestamp must be a string",
    )

    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise EventError("Invalid timestamp") from exc

    require(
        result.tzinfo is not None
        and result.utcoffset() is not None,
        "Timezone-aware timestamp required",
    )

    return result


def parse_date(value):
    """Parse an exact ISO calendar date."""

    require(
        isinstance(value, str)
        and re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", value
        ) is not None,
        "Invalid date format",
    )

    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise EventError("Invalid calendar date") from exc


def hours_to_minutes(value):
    """Convert decimal hours into exact integer minutes."""

    require(
        type(value) in (int, float),
        "Learning hours must be numeric",
    )

    try:
        minutes = Fraction(str(value)) * 60
    except (ValueError, OverflowError) as exc:
        raise EventError("Invalid learning hours") from exc

    require(minutes >= 0, "Negative learning hours")

    require(
        minutes.denominator == 1,
        "Learning hours must resolve to whole minutes",
    )

    return int(minutes)


@dataclass(frozen=True)
class ScheduleEvent:
    """Immutable validated event content."""

    content: bytes

    @property
    def fingerprint(self):
        return digest(self.content)

    def as_dict(self):
        return json.loads(self.content)

    @property
    def event_id(self):
        return self.as_dict()["event_id"]

    @property
    def employee_id(self):
        return self.as_dict()["employee_id"]

    @property
    def original_minutes(self):
        return hours_to_minutes(
            self.as_dict()["original_learning_hours"]
        )

    @property
    def new_minutes(self):
        return hours_to_minutes(
            self.as_dict()["new_learning_hours"]
        )

    @property
    def affected_weeks(self):
        """Return affected Monday-start weekly buckets."""

        payload = self.as_dict()

        start = parse_date(payload["effective_from"])
        end = parse_date(payload["effective_to"])

        return tuple(
            (start + timedelta(days=offset)).isoformat()
            for offset in range(
                0, (end - start).days + 1, 7
            )
        )


@dataclass(frozen=True)
class VisibleScheduleEvent:
    """Validated event plus explicit replay-time context."""

    event: ScheduleEvent
    decision_cutoff: str
    received_at: str
    as_of: str

    def as_dict(self):
        return {
            "contract_version": EVENT_CONTRACT_VERSION,
            "event": self.event.as_dict(),
            "event_sha256": self.event.fingerprint,
            "decision_cutoff": self.decision_cutoff,
            "received_at": self.received_at,
            "as_of": self.as_of,
            "selection_mode": "SNAPSHOT_REPLAY",
        }

    @property
    def fingerprint(self):
        return digest(canonical(self.as_dict()))


def validate_event(payload):
    """Validate raw event data without changing upstream state."""

    require(
        isinstance(payload, dict),
        "Event payload must be a dictionary",
    )

    require(
        set(payload) == REQUIRED_FIELDS,
        "Event schema mismatch",
    )

    for field in ("event_id", "employee_id"):
        value = payload[field]

        require(
            isinstance(value, str)
            and re.fullmatch(
                r"[A-Za-z0-9_-]+", value
            ) is not None,
            f"Invalid {field}",
        )

    require(
        isinstance(payload["event_type"], str)
        and payload["event_type"] in SUPPORTED_EVENT_TYPES,
        "Unsupported event type",
    )

    require(
        payload["record_version"] == EVENT_CONTRACT_VERSION,
        "Unsupported event record version",
    )

    reason = payload["reason_category"]

    require(
        isinstance(reason, str)
        and bool(reason.strip())
        and reason == reason.strip(),
        "Reason category required",
    )

    start = parse_date(payload["effective_from"])
    end = parse_date(payload["effective_to"])

    require(
        start <= end,
        "Invalid effective date range",
    )

    require(
        start.weekday() == 0,
        "Effective start must be Monday",
    )

    require(
        end.weekday() == 6,
        "Effective end must be Sunday",
    )

    require(
        end < date.max,
        "Effective end outside supported range",
    )

    original = hours_to_minutes(
        payload["original_learning_hours"]
    )

    revised = hours_to_minutes(
        payload["new_learning_hours"]
    )

    require(
        original != revised,
        "Event must change learning capacity",
    )

    parse_timestamp(payload["event_timestamp"])

    return ScheduleEvent(canonical(payload))


def validate_visibility(
    event,
    *,
    decision_cutoff,
    received_at,
    as_of,
):
    """Apply explicit simulated event visibility rules."""

    require(
        isinstance(event, ScheduleEvent),
        "Validated ScheduleEvent required",
    )

    # Revalidate the immutable payload at the consumer boundary.
    checked = validate_event(event.as_dict())

    require(
        checked.content == event.content,
        "Noncanonical event content",
    )

    cutoff = parse_timestamp(decision_cutoff)

    source_time = parse_timestamp(
        event.as_dict()["event_timestamp"]
    )

    received = parse_timestamp(received_at)
    evaluation_time = parse_timestamp(as_of)

    require(
        cutoff < source_time,
        "Event is not after the pinned decision cutoff",
    )

    require(
        source_time <= received,
        "Event received before source timestamp",
    )

    require(
        received <= evaluation_time,
        "Event not visible at evaluation time",
    )

    return VisibleScheduleEvent(
        event=event,
        decision_cutoff=decision_cutoff,
        received_at=received_at,
        as_of=as_of,
    )


def load_schedule_events(path):
    """Read and validate an explicitly selected event source."""

    with open(path, encoding="utf-8") as handle:
        records = json.load(handle)

    require(
        isinstance(records, list),
        "Event source must contain a list",
    )

    events = []
    seen = {}

    for record in records:
        event = validate_event(record)

        require(
            event.event_id not in seen,
            "Duplicate event ID in source",
        )

        seen[event.event_id] = event.fingerprint
        events.append(event)

    return tuple(events)
