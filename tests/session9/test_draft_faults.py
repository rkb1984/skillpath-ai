"""Adversarial and concurrent draft persistence tests."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
import sqlite3

import pytest

from src.orchestration.repository import WorkflowRepositoryError
from src.orchestration.service import WorkflowInProgress
from src.orchestration.state import RunState
from src.orchestration.recovery import reconcile

from test_draft_service import app, execute, count, key
from test_draft_recovery import recover, interrupted


def test_concurrent_equivalent_drafts(app):
    barrier = Barrier(2)

    def worker(_):
        barrier.wait(timeout=10)
        try:
            return execute(app)
        except WorkflowInProgress:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, range(2)))

    receipts = [r for r in results if r is not None]
    assert receipts
    assert all(r == receipts[0] for r in receipts)
    assert execute(app) == receipts[0]

    assert count(app.business, "plan_revisions") == 3
    assert count(app.business, "requests") == 1
    assert count(app.ledger, "workflow_runs") == 1
    assert count(app.ledger, "draft_intents") == 1
    assert count(app.ledger, "draft_results") == 1


def test_concurrent_conflicting_drafts(app):
    barrier = Barrier(2)

    def worker(reason):
        barrier.wait(timeout=10)
        try:
            execute(app, reason=reason)
            return "COMMITTED"
        except WorkflowRepositoryError as exc:
            assert "Conflicting" in str(exc)
            return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(
            worker,
            ["Development planning", "Alternative planning"],
        ))

    assert sorted(outcomes) == ["COMMITTED", "CONFLICT"]
    assert count(app.business, "plan_revisions") == 3
    assert count(app.business, "requests") == 1


def test_concurrent_committed_reconciliation(app, monkeypatch):
    interrupted(app, monkeypatch, True)
    barrier = Barrier(2)

    def worker(_):
        barrier.wait(timeout=10)
        return recover(app)

    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = list(pool.map(worker, range(2)))

    assert all(r.status == "COMMITTED" for r in reports)
    assert reports[0].receipt == reports[1].receipt
    assert count(app.ledger, "draft_results") == 1
    assert count(app.business, "plan_revisions") == 3
    assert count(app.business, "requests") == 1


def test_business_transaction_rollback(app):
    with closing(sqlite3.connect(app.business.path)) as db:
        db.execute("""
            CREATE TRIGGER fail_business_receipt
            BEFORE INSERT ON requests
            BEGIN
                SELECT RAISE(ABORT, 'Injected rollback');
            END
        """)
        db.commit()

    with pytest.raises(sqlite3.IntegrityError):
        execute(app)

    assert app.ledger.get(key()).state is RunState.COMMIT_UNKNOWN
    assert count(app.business, "plan_revisions") == 0
    assert count(app.business, "plan_state") == 0
    assert count(app.business, "review_history") == 0
    assert count(app.business, "requests") == 0

    assert recover(app, quiescent=True).status == "ABSENT"

    with closing(sqlite3.connect(app.business.path)) as db:
        db.execute("DROP TRIGGER fail_business_receipt")
        db.commit()

    report = recover(
        app,
        quiescent=True,
        retry_absent=True,
    )

    assert report.status == "COMMITTED"
    assert count(app.business, "plan_revisions") == 3
    assert count(app.business, "requests") == 1


def test_ledger_completion_rollback(app):
    with closing(sqlite3.connect(app.ledger.path)) as db:
        db.execute("""
            CREATE TRIGGER fail_final_history
            BEFORE INSERT ON workflow_history
            WHEN NEW.version=4
            BEGIN
                SELECT RAISE(ABORT, 'Injected ledger failure');
            END
        """)
        db.commit()

    with pytest.raises(sqlite3.IntegrityError):
        execute(app)

    assert count(app.business, "plan_revisions") == 3
    assert count(app.business, "requests") == 1
    assert count(app.ledger, "draft_results") == 0

    with closing(sqlite3.connect(app.ledger.path)) as db:
        db.execute("DROP TRIGGER fail_final_history")
        db.commit()

    assert recover(app).status == "COMMITTED"
    assert count(app.ledger, "draft_results") == 1
    assert count(app.business, "plan_revisions") == 3


def test_missing_completed_business_database(app):
    execute(app)
    app.business.path.unlink()

    report = recover(
        app,
        quiescent=True,
        retry_absent=True,
    )

    assert report.status == "UNKNOWN"
    assert not app.business.path.exists()


def test_corrupted_revision_blocks_recovery(app, monkeypatch):
    interrupted(app, monkeypatch, True)

    with closing(sqlite3.connect(app.business.path)) as db:
        db.execute("DROP TRIGGER immutable_plan_revisions_update")
        db.execute("UPDATE plan_revisions SET content=x'7b7d'")
        db.commit()

    report = recover(
        app,
        quiescent=True,
        retry_absent=True,
    )

    assert report.status == "UNKNOWN"
    assert count(app.ledger, "draft_results") == 0
    assert count(app.business, "plan_revisions") == 3


def test_successful_recovery_database_integrity(app, monkeypatch):
    interrupted(app, monkeypatch, False)

    assert recover(
        app,
        quiescent=True,
        retry_absent=True,
    ).status == "COMMITTED"

    for repo in (app.ledger, app.business):
        with closing(sqlite3.connect(repo.path)) as db:
            assert db.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0] == "ok"

            assert db.execute(
                "PRAGMA foreign_key_check"
            ).fetchall() == []
