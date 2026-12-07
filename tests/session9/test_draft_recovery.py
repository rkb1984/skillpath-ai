from contextlib import closing
import sqlite3
import pytest
from src.orchestration.recovery import reconcile
from src.orchestration.state import RunState
from src.orchestration.repository import WorkflowRepositoryError
from src.orchestration.artifacts import ArtifactBindingError
from src.orchestration.draft_service import DraftService
from src.orchestration.repository import WorkflowRepository
from src.planning.repository import PlanRepository
from src.governance.principal import Role
from test_draft_service import app, execute, count, key
from test_validated_artifacts import payload, grant


def recover(app, **kwargs):
    args = dict(expected_parents={'J001':None,'J002':None,'J003':None}, reason='Development planning')
    args.update(kwargs)
    return reconcile(app, payload(), grant(), **args)


def interrupted(app, monkeypatch, after):
    with monkeypatch.context() as m:
        def fail(*args, **kwargs): raise RuntimeError('injected')
        if after: m.setattr(app, '_finish', fail)
        else: m.setattr(app.business, 'save_batch', fail)
        with pytest.raises(RuntimeError, match='injected'): execute(app)
    assert app.ledger.get(key()).state is RunState.COMMIT_UNKNOWN


def test_recover_committed_after_restart(app, monkeypatch):
    interrupted(app, monkeypatch, True)
    other = DraftService(WorkflowRepository(app.ledger.path.parent), PlanRepository(app.business.path.parent))
    result = recover(other)
    assert result.status == 'COMMITTED' and result.receipt == execute(other)
    assert count(app.business, 'plan_revisions') == 3
    assert count(app.ledger, 'draft_results') == 1


def test_absence_requires_quiescence(app, monkeypatch):
    interrupted(app, monkeypatch, False)
    assert recover(app).status == 'UNKNOWN'
    assert recover(app, quiescent=True).status == 'ABSENT'
    with pytest.raises(WorkflowRepositoryError, match='quiescence'):
        recover(app, retry_absent=True)
    assert count(app.business, 'requests') == 0


def test_controlled_retry(app, monkeypatch):
    interrupted(app, monkeypatch, False)
    result = recover(app, quiescent=True, retry_absent=True)
    assert result.status == 'COMMITTED'
    assert recover(app).receipt == result.receipt
    assert count(app.business, 'plan_revisions') == 3
    assert count(app.business, 'requests') == 1


def test_unavailable_database_not_absent(app, monkeypatch):
    interrupted(app, monkeypatch, False)
    app.business.path.unlink()
    assert recover(app, quiescent=True, retry_absent=True).status == 'UNKNOWN'
    assert not app.business.path.exists()


def test_corrupt_request_not_absent(app, monkeypatch):
    interrupted(app, monkeypatch, True)
    with closing(sqlite3.connect(app.business.path)) as db:
        db.execute('DROP TRIGGER immutable_requests_update')
        db.execute("UPDATE requests SET result=x'7b7d'")
        db.commit()
    assert recover(app, quiescent=True, retry_absent=True).status == 'UNKNOWN'
    assert count(app.business, 'plan_revisions') == 3


def test_revoked_recovery(app, monkeypatch):
    interrupted(app, monkeypatch, True)
    with pytest.raises(ArtifactBindingError):
        reconcile(app, payload(), grant(role=Role.SERVICE), expected_parents={}, reason='test')
    assert app.ledger.get(key()).state is RunState.COMMIT_UNKNOWN


def test_conflicting_command(app, monkeypatch):
    interrupted(app, monkeypatch, False)
    with pytest.raises(WorkflowRepositoryError, match='Conflicting'):
        recover(app, reason='different', quiescent=True, retry_absent=True)
    assert count(app.business, 'requests') == 0


def test_pending_crash(app, monkeypatch):
    with monkeypatch.context() as m:
        def fail(*args, **kwargs): raise KeyboardInterrupt()
        m.setattr(app, '_finish', fail)
        with pytest.raises(KeyboardInterrupt): execute(app)
    assert app.ledger.get(key()).state is RunState.COMMIT_PENDING
    assert recover(app).status == 'COMMITTED'
    assert count(app.business, 'plan_revisions') == 3
