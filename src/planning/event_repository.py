"""Transactional consumption of validated learning schedule events."""

from datetime import datetime, timezone
import uuid

from src.features.publication import canonical, digest

from .repository import (
    RepositoryError,
    require,
)

from .scheduler import ScheduleDraft

from .capacity_overlay import CapacityOverlay

from .work_evidence import WorkReconciliation

from .replanner import ReplanDraft

from .replan_validation import validate_replan

from .timeline_diff import build_timeline_diff


EVENT_REPOSITORY_VERSION = "1.0.0"

EVENT_REQUEST_PREFIX = "EVENT_REPLAN:"


def event_request_id(event_id):
    """Stable repository key for durable event identity."""

    return EVENT_REQUEST_PREFIX + event_id


def build_operational_bundle(
    draft,
    overlay,
    work,
    candidate,
):
    """Validate and package the complete operational evidence."""

    validation = validate_replan(
        draft,
        overlay,
        work,
        candidate,
    )

    timeline = build_timeline_diff(
        draft,
        overlay,
        work,
        candidate,
    )

    artifacts = {
        "baseline_schedule": draft,
        "capacity_overlay": overlay,
        "work_reconciliation": work,
        "replan": candidate,
        "validation": validation,
        "timeline_diff": timeline,
    }

    bundle = {
        "contract_version":
            EVENT_REPOSITORY_VERSION,
    }

    for name, artifact in artifacts.items():

        bundle[name] = artifact.as_dict()

        bundle[name + "_sha256"] = (
            artifact.fingerprint
        )

    return bundle


def verify_operational_bundle(value):
    """Revalidate persisted operational artifacts.

    Existing authoritative input, recommendation and
    evaluation artifacts remain unchanged.
    """

    bundle = value["replanning"]

    require(
        bundle["contract_version"]
        == EVENT_REPOSITORY_VERSION,
        "Unsupported operational bundle version",
    )

    artifact_types = {
        "baseline_schedule": ScheduleDraft,
        "capacity_overlay": CapacityOverlay,
        "work_reconciliation": WorkReconciliation,
        "replan": ReplanDraft,
    }

    artifacts = {}

    for name, artifact_type in artifact_types.items():

        artifact = artifact_type(
            canonical(bundle[name])
        )

        require(
            artifact.fingerprint
            == bundle[name + "_sha256"],
            "Operational artifact digest mismatch: "
            + name,
        )

        artifacts[name] = artifact

    expected = build_operational_bundle(
        artifacts["baseline_schedule"],
        artifacts["capacity_overlay"],
        artifacts["work_reconciliation"],
        artifacts["replan"],
    )

    require(
        canonical(expected) == canonical(bundle),
        "Operational bundle verification failed",
    )

    source = bundle["baseline_schedule"]

    stored = value["schedule"]

    # Batch scope can differ between historical revisions.
    # The underlying planning decisions must not differ.

    for key in (
        "input_sha256",
        "recommendation_sha256",
        "evaluation_spec_sha256",
        "schedule_sha256",
    ):

        require(
            source[key] == stored[key],
            "Operational baseline provenance mismatch: "
            + key,
        )

    return bundle


def consume_schedule_event(
    repo,
    draft,
    overlay,
    work,
    candidate,
    *,
    expected_parent,
    actor,
    reason,
    role="PLANNER",
):
    """Atomically persist an event and its revised plan.

    This first implementation supports one operational
    event per journey. Subsequent distinct events fail
    closed until cumulative revision-aware processing
    is explicitly supported.

    Exact event replay returns the original result.
    """

    repo._actor(
        actor,
        role,
        reason,
        ("PLANNER", "MANAGER", "L_AND_D"),
    )

    capacity = overlay.as_dict()

    events = capacity["events"]

    require(
        len(events) == 1,
        "Exactly one operational event required",
    )

    event_context = events[0]

    event = event_context["event"]

    event_id = event["event_id"]

    request_id = event_request_id(event_id)

    journey_id = capacity["journey_id"]

    employee_id = event["employee_id"]

    request = {
        "operation": "EVENT_REPLAN",

        "contract_version":
            EVENT_REPOSITORY_VERSION,

        "event": event,

        "event_sha256":
            event_context["event_sha256"],

        "event_context":
            event_context,

        "journey_id":
            journey_id,

        "employee_id":
            employee_id,

        "expected_parent":
            expected_parent,

        "baseline_schedule_sha256":
            draft.fingerprint,

        "capacity_overlay_sha256":
            overlay.fingerprint,

        "work_reconciliation_sha256":
            work.fingerprint,

        "replan_sha256":
            candidate.fingerprint,

        "actor": actor,

        "role": role,

        "reason": reason,
    }

    with repo._transaction() as db:

        # Idempotency precedes parent and state checks.
        # A committed event can safely be replayed even
        # after the journey has progressed to another state.

        previous = repo._request(
            db,
            request_id,
            request,
        )

        if previous is not None:
            return previous

        latest = repo._latest(
            db,
            journey_id,
        )

        require(
            latest is not None,
            "Unknown operational journey",
        )

        require(
            latest["revision_id"]
            == expected_parent,
            "Stale expected parent",
        )

        require(
            latest["employee_id"]
            == employee_id,
            "Event employee identity mismatch",
        )

        require(
            latest["status"]
            in ("APPROVED", "REJECTED"),
            "Resolve latest draft/review before event replacement",
        )

        parent_value = repo._content(latest)

        require(
            "replanning" not in parent_value,
            "Additional events require cumulative replanning",
        )

        # Protect against a historical event being bypassed
        # by an ordinary baseline revision.

        prior_event = db.execute("""
            SELECT request_id
            FROM requests
            WHERE json_extract(
                CAST(request_content AS TEXT),
                '$.operation'
            ) = 'EVENT_REPLAN'
            AND json_extract(
                CAST(request_content AS TEXT),
                '$.journey_id'
            ) = ?
        """, (journey_id,)).fetchone()

        require(
            prior_event is None,
            "Journey already has an operational event",
        )

        # Establish that the supplied baseline schedule
        # exists in immutable operational history.

        historical = db.execute("""
            SELECT r.*, s.status
            FROM plan_revisions r
            JOIN plan_state s USING(revision_id)
            WHERE r.journey_id=?
            ORDER BY r.version
        """, (journey_id,)).fetchall()

        matched = False

        for row in historical:

            stored = repo._content(row)

            if canonical(
                stored["schedule"]
            ) == draft.content:

                matched = True
                break

        require(
            matched,
            "Baseline schedule not found in revision history",
        )

        source = draft.as_dict()

        parent_schedule = parent_value["schedule"]

        for key in (
            "input_sha256",
            "recommendation_sha256",
            "evaluation_spec_sha256",
            "schedule_sha256",
        ):

            require(
                source[key]
                == parent_schedule[key],
                "Parent planning provenance mismatch: "
                + key,
            )

        # Preserve the existing employee-window guard.

        overlap = db.execute("""
            SELECT 1
            FROM plan_revisions r
            JOIN plan_state s USING(revision_id)
            WHERE r.employee_id=?
              AND r.journey_id<>?
              AND s.status IN (
                  'DRAFT',
                  'PENDING_REVIEW',
                  'APPROVED'
              )
              AND r.window_start<r.deadline_exclusive
              AND ?<?
              AND r.window_start<?
              AND ?<r.deadline_exclusive
        """, (
            employee_id,
            journey_id,
            latest["window_start"],
            latest["deadline_exclusive"],
            latest["deadline_exclusive"],
            latest["window_start"],
        )).fetchone()

        require(
            not overlap,
            "Overlapping persisted employee journeys",
        )

        # Independently validate the candidate within the
        # transaction before making operational changes.

        bundle = build_operational_bundle(
            draft,
            overlay,
            work,
            candidate,
        )

        value = {
            **parent_value,
            "replanning": bundle,
        }

        verify_operational_bundle(value)

        raw = canonical(value)

        sha = digest(raw)

        revision_id = "PLAN_" + uuid.uuid4().hex

        version = latest["version"] + 1

        created_at = datetime.now(
            timezone.utc
        ).isoformat()

        db.execute("""
            INSERT INTO plan_revisions
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (
            revision_id,
            journey_id,
            employee_id,
            version,
            expected_parent,
            latest["window_start"],
            latest["deadline_exclusive"],
            raw,
            sha,
            created_at,
            actor,
        ))

        db.execute("""
            INSERT INTO plan_state
            VALUES (?,?)
        """, (
            revision_id,
            "DRAFT",
        ))

        repo._history(
            db,
            revision_id,
            None,
            "DRAFT",
            actor,
            role,
            reason,
            request_id,
        )

        revised = candidate.as_dict()

        result = {
            "event_id": event_id,

            "event_sha256":
                event_context["event_sha256"],

            "journey_id":
                journey_id,

            "employee_id":
                employee_id,

            "revision_id":
                revision_id,

            "parent_id":
                expected_parent,

            "version": version,

            "status": "DRAFT",

            "content_sha256": sha,

            "replan_sha256":
                candidate.fingerprint,

            "validation_sha256":
                bundle["validation_sha256"],

            "timeline_diff_sha256":
                bundle["timeline_diff_sha256"],

            "full_feasibility":
                revised["full_feasibility"],

            "unallocated_minutes":
                revised["unallocated_minutes"],

            "protected_overload_minutes":
                revised["protected_overload_minutes"],

            "approval_granted": False,
        }

        # Request and result are inserted into the existing
        # immutable ledger in the SAME transaction.

        repo._remember(
            db,
            request_id,
            request,
            result,
        )

        return result
