"""Transactional event consumption and governance tests."""

from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest

from src.features.publication import canonical

from src.planning.repository import (
    PlanRepository,
    RepositoryError,
)

from src.planning.scheduler import schedule_batch

from src.planning.events import (
    validate_event,
    validate_visibility,
)

from src.planning.capacity_overlay import (
    build_capacity_overlay,
)

from src.planning.work_evidence import (
    reconcile_work,
)

from src.planning.replanner import (
    ReplanDraft,
    build_replan,
)

from src.planning.replan_validation import (
    ReplanValidationError,
)

from test_plan_repository import (
    repo,
    inputs,
    context,
    save,
    review,
    approve,
    count,
)

from test_scheduler import (
    calendar,
    item,
)

from test_learning_recommender import example


def inventory(repository):

    return tuple(
        count(repository, table)
        for table in (
            "plan_revisions",
            "plan_state",
            "review_history",
            "requests",
        )
    )


@pytest.fixture
def event_case(repo, context):

    items = [
        item(
            calendar(
                example(context),
                (6, 6, 6, 6),
                end="2027-01-04",
            )
        )
    ]

    draft = schedule_batch(items)[0]

    schedule = draft.as_dict()["schedule"]

    initial = save(repo, items)

    journey = schedule["journey_id"]

    parent = initial[journey]["revision_id"]

    approve(repo, parent)

    return repo, items, draft, journey, parent


def operational_inputs(
    draft,
    *,
    event_id="EVT-TEST-001",
    new_hours=2,
):

    schedule = draft.as_dict()["schedule"]

    cutoff = draft.as_dict()["decision_cutoff"]

    as_of = "2026-12-11T10:00:00+05:30"

    event = validate_event({
        "event_id": event_id,

        "employee_id":
            schedule["employee_id"],

        "event_type":
            "WORKLOAD_CHANGE",

        "reason_category":
            "SYNTHETIC_TEST",

        "effective_from":
            "2026-12-14",

        "effective_to":
            "2026-12-20",

        "original_learning_hours": 6,

        "new_learning_hours":
            new_hours,

        "event_timestamp": as_of,

        "record_version": "1.0.0",
    })

    visible = validate_visibility(
        event,
        decision_cutoff=cutoff,
        received_at=as_of,
        as_of=as_of,
    )

    overlay = build_capacity_overlay(
        draft,
        [visible],
    )

    work = reconcile_work(
        draft,
        [],
        as_of=as_of,
    )

    candidate = build_replan(
        draft,
        overlay,
        work,
    )

    return draft, overlay, work, candidate


def consume(repository, artifacts, parent):

    return repository.consume_event(
        *artifacts,
        expected_parent=parent,
        actor="event-planner",
        role="PLANNER",
        reason="Synthetic operational disruption",
    )


def test_event_creates_draft(event_case):

    repo, _, draft, _, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    assert result["version"] == 2

    assert result["parent_id"] == parent

    assert result["status"] == "DRAFT"

    assert result["approval_granted"] is False


def test_previous_approval_preserved(event_case):

    repo, _, draft, _, parent = event_case

    consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    assert repo.get(parent)["status"] == "APPROVED"


def test_original_revision_content_unchanged(event_case):

    repo, _, draft, _, parent = event_case

    before = repo.get(parent)["content"]

    consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    assert repo.get(parent)["content"] == before


def test_operational_bundle_roundtrip(event_case):

    repo, _, draft, _, parent = event_case

    artifacts = operational_inputs(draft)

    result = consume(
        repo,
        artifacts,
        parent,
    )

    persisted = repo.get(
        result["revision_id"]
    )["content"]

    bundle = persisted["replanning"]

    assert canonical(
        bundle["replan"]
    ) == artifacts[3].content

    assert bundle["replan_sha256"] == (
        artifacts[3].fingerprint
    )

    assert bundle["timeline_diff_sha256"] == (
        result["timeline_diff_sha256"]
    )

    assert bundle["validation"]["validation_status"] == (
        "VALID"
    )


def test_authoritative_artifacts_unchanged(event_case):

    repo, _, draft, _, parent = event_case

    original = repo.get(parent)["content"]

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    revised = repo.get(
        result["revision_id"]
    )["content"]

    for key in (
        "input",
        "recommendation",
        "evaluation",
        "schedule",
        "batch_scope",
    ):

        assert original[key] == revised[key]


def test_duplicate_event_idempotent(event_case):

    repo, _, draft, _, parent = event_case

    artifacts = operational_inputs(draft)

    first = consume(
        repo, artifacts, parent
    )

    before = inventory(repo)

    second = consume(
        repo, artifacts, parent
    )

    assert first == second

    assert inventory(repo) == before


def test_idempotency_survives_repository_restart(event_case):

    repo, _, draft, _, parent = event_case

    artifacts = operational_inputs(draft)

    first = consume(
        repo, artifacts, parent
    )

    reopened = PlanRepository(
        repo.path.parent
    )

    second = consume(
        reopened,
        artifacts,
        parent,
    )

    assert first == second


def test_conflicting_event_content(event_case):

    repo, _, draft, _, parent = event_case

    consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    before = inventory(repo)

    with pytest.raises(
        RepositoryError,
        match="Conflicting request ID",
    ):

        consume(
            repo,
            operational_inputs(
                draft,
                new_hours=3,
            ),
            parent,
        )

    assert inventory(repo) == before


def test_stale_parent_rejected(event_case):

    repo, _, draft, _, _ = event_case

    before = inventory(repo)

    with pytest.raises(
        RepositoryError,
        match="Stale expected parent",
    ):

        consume(
            repo,
            operational_inputs(draft),
            "PLAN-NOT-CURRENT",
        )

    assert inventory(repo) == before


def test_unresolved_draft_rejected(repo, context):

    items = [
        item(
            calendar(
                example(context),
                (6, 6, 6, 6),
                end="2027-01-04",
            )
        )
    ]

    draft = schedule_batch(items)[0]

    initial = save(repo, items)

    parent = next(
        iter(initial.values())
    )["revision_id"]

    before = inventory(repo)

    with pytest.raises(
        RepositoryError,
        match="Resolve latest draft",
    ):

        consume(
            repo,
            operational_inputs(draft),
            parent,
        )

    assert inventory(repo) == before


def test_tampered_candidate_not_persisted(event_case):

    repo, _, draft, _, parent = event_case

    a, b, c, candidate = operational_inputs(
        draft
    )

    changed = candidate.as_dict()

    changed["approval_status"] = "APPROVED"

    invalid = ReplanDraft(
        canonical(changed)
    )

    before = inventory(repo)

    with pytest.raises(ReplanValidationError):

        consume(
            repo,
            (a, b, c, invalid),
            parent,
        )

    assert inventory(repo) == before


def test_atomic_record_inventory(event_case):

    repo, _, draft, _, parent = event_case

    before = inventory(repo)

    consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    after = inventory(repo)

    assert after == tuple(
        x + 1 for x in before
    )


def test_event_history_link(event_case):

    repo, _, draft, _, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    history = repo.get(
        result["revision_id"]
    )["history"]

    assert len(history) == 1

    assert history[0]["to_status"] == "DRAFT"

    assert history[0]["request_id"] == (
        "EVENT_REPLAN:EVT-TEST-001"
    )


def test_transaction_rollback_on_ledger_failure(event_case):

    repo, _, draft, _, parent = event_case

    with sqlite3.connect(repo.path) as db:

        db.execute("""
            CREATE TRIGGER injected_event_failure
            BEFORE INSERT ON requests
            WHEN NEW.request_id LIKE 'EVENT_REPLAN:%'
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'injected event ledger failure'
                );
            END
        """)

    before = inventory(repo)

    with pytest.raises(
        sqlite3.IntegrityError,
        match="injected event ledger failure",
    ):

        consume(
            repo,
            operational_inputs(draft),
            parent,
        )

    assert inventory(repo) == before

    assert repo.get(parent)["status"] == "APPROVED"


def test_rollback_then_retry_succeeds(event_case):

    repo, _, draft, _, parent = event_case

    artifacts = operational_inputs(draft)

    with sqlite3.connect(repo.path) as db:

        db.execute("""
            CREATE TRIGGER fail_event
            BEFORE INSERT ON requests
            WHEN NEW.request_id LIKE 'EVENT_REPLAN:%'
            BEGIN
                SELECT RAISE(ABORT, 'retry-test');
            END
        """)

    with pytest.raises(sqlite3.IntegrityError):

        consume(
            repo, artifacts, parent
        )

    with sqlite3.connect(repo.path) as db:

        db.execute(
            "DROP TRIGGER fail_event"
        )

    result = consume(
        repo, artifacts, parent
    )

    assert result["version"] == 2


def test_concurrent_duplicate_event(event_case):

    repo, _, draft, _, parent = event_case

    artifacts = operational_inputs(draft)

    before = inventory(repo)

    def worker(_):

        return consume(
            repo,
            artifacts,
            parent,
        )

    with ThreadPoolExecutor(
        max_workers=2
    ) as pool:

        outcomes = list(
            pool.map(worker, range(2))
        )

    assert outcomes[0] == outcomes[1]

    assert inventory(repo) == tuple(
        x + 1 for x in before
    )


def test_ordinary_save_cannot_bypass_event(event_case):

    repo, items, draft, journey, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    revision = result["revision_id"]

    review(repo, revision, "SUBMIT")

    review(repo, revision, "REJECT")

    with pytest.raises(
        RepositoryError,
        match="Event-revised plans",
    ):

        save(
            repo,
            items,
            request="bypass",
            parents={journey: revision},
        )


def test_second_distinct_event_rejected(event_case):

    repo, _, draft, _, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    revision = result["revision_id"]

    review(repo, revision, "SUBMIT")
    review(repo, revision, "REJECT")

    before = inventory(repo)

    with pytest.raises(
        RepositoryError,
        match="cumulative replanning",
    ):

        consume(
            repo,
            operational_inputs(
                draft,
                event_id="EVT-TEST-002",
            ),
            revision,
        )

    assert inventory(repo) == before


def test_unknown_requires_acknowledgement(event_case):

    repo, _, draft, _, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    revision = result["revision_id"]

    assert result["full_feasibility"] == "UNKNOWN"

    review(repo, revision, "SUBMIT")

    with pytest.raises(
        RepositoryError,
        match="acknowledgement",
    ):

        review(
            repo,
            revision,
            "APPROVE",
            acknowledge_unknown=False,
        )

    assert repo.get(parent)["status"] == "APPROVED"


def test_replacement_approval(event_case):

    repo, _, draft, _, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    revision = result["revision_id"]

    review(repo, revision, "SUBMIT")

    assert repo.get(parent)["status"] == "APPROVED"

    review(repo, revision, "APPROVE")

    assert repo.get(parent)["status"] == "SUPERSEDED"

    assert repo.get(revision)["status"] == "APPROVED"


def test_rejected_replan_preserves_approval(event_case):

    repo, _, draft, _, parent = event_case

    result = consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    revision = result["revision_id"]

    review(repo, revision, "SUBMIT")
    review(repo, revision, "REJECT")

    assert repo.get(revision)["status"] == "REJECTED"

    assert repo.get(parent)["status"] == "APPROVED"


def test_event_ledger_append_only(event_case):

    repo, _, draft, _, parent = event_case

    consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    with sqlite3.connect(repo.path) as db:

        with pytest.raises(
            sqlite3.IntegrityError,
            match="Append-only",
        ):

            db.execute("""
                DELETE FROM requests
                WHERE request_id =
                    'EVENT_REPLAN:EVT-TEST-001'
            """)


def test_database_foreign_keys(event_case):

    repo, _, draft, _, parent = event_case

    consume(
        repo,
        operational_inputs(draft),
        parent,
    )

    with sqlite3.connect(repo.path) as db:

        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
