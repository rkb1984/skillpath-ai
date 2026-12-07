import sqlite3
from contextlib import closing
import pytest
from src.orchestration.draft_service import DraftService
from src.orchestration.repository import WorkflowRepository, WorkflowRepositoryError
from src.orchestration.state import RunIdentity, RunState
from src.orchestration.service import WorkflowInProgress
from src.orchestration.artifacts import ArtifactBindingError
from src.planning.repository import PlanRepository
from src.governance.principal import Role
from test_validated_artifacts import payload, grant


@pytest.fixture
def app(tmp_path):
    return DraftService(WorkflowRepository(tmp_path/'ledger'),PlanRepository(tmp_path/'business'))


def execute(app, **kwargs):
    args=dict(expected_parents={'J001':None,'J002':None,'J003':None},reason='Development planning')
    args.update(kwargs)
    return app.execute(payload(),grant(),**args)


def count(repo,table):
    with closing(sqlite3.connect(repo.path)) as db:
        return db.execute('SELECT count(*) FROM '+table).fetchone()[0]


def key():
    return RunIdentity(principal_id='planner',request_id='artifact-test',operation='CALCULATE_PLAN',intent='SAVE_DRAFT').key


def test_live_save_and_replay(app):
    receipt=execute(app)
    assert app.ledger.get(key()).state is RunState.COMPLETED
    assert count(app.business,'plan_revisions')==3
    assert count(app.ledger,'draft_intents')==1 and count(app.ledger,'draft_results')==1
    assert receipt.business_result['J004']['revision_id'] is None
    assert receipt.business_result['J999']['revision_id'] is None
    for j in ('J001','J002','J003'):
        row=app.business.get(receipt.business_result[j]['revision_id'])
        assert row['status']=='DRAFT'
    other=DraftService(WorkflowRepository(app.ledger.path.parent),PlanRepository(app.business.path.parent))
    assert execute(other)==receipt and count(app.business,'plan_revisions')==3


def test_conflicting_command(app):
    execute(app)
    with pytest.raises(WorkflowRepositoryError,match='Conflicting'):
        execute(app,reason='Changed reason')
    assert count(app.business,'plan_revisions')==3


def test_unauthorized_before_writes(app):
    with pytest.raises(ArtifactBindingError):
        app.execute(payload(),grant(role=Role.SERVICE),expected_parents={},reason='test')
    assert count(app.ledger,'workflow_runs')==0 and count(app.business,'requests')==0


def test_parent_coverage(app):
    with pytest.raises(WorkflowRepositoryError,match='coverage'):
        execute(app,expected_parents={})
    assert count(app.business,'requests')==0 and count(app.ledger,'draft_intents')==0


def test_unknown_after_business_commit(app,monkeypatch):
    def fail(*args): raise RuntimeError('injected after commit')
    monkeypatch.setattr(app,'_finish',fail)
    with pytest.raises(RuntimeError,match='injected'):
        execute(app)
    assert app.ledger.get(key()).state is RunState.COMMIT_UNKNOWN
    assert count(app.business,'plan_revisions')==3
    with pytest.raises(WorkflowInProgress): execute(app)
    assert count(app.business,'plan_revisions')==3


def test_pending_before_business_save(app,monkeypatch):
    def fail(*args,**kwargs):
        assert app.ledger.get(key()).state is RunState.COMMIT_PENDING
        assert count(app.ledger,'draft_intents')==1
        raise RuntimeError('before commit')
    monkeypatch.setattr(app.business,'save_batch',fail)
    with pytest.raises(RuntimeError,match='before commit'): execute(app)
    assert app.ledger.get(key()).state is RunState.COMMIT_UNKNOWN
    assert count(app.business,'requests')==0
    with pytest.raises(WorkflowInProgress): execute(app)


def test_atomic_prepare_rollback(app):
    with closing(sqlite3.connect(app.ledger.path)) as db:
        db.execute("CREATE TRIGGER fail_prepare BEFORE INSERT ON workflow_history WHEN NEW.version=3 BEGIN SELECT RAISE(ABORT,'prepare'); END")
        db.commit()
    with pytest.raises(sqlite3.IntegrityError,match='prepare'): execute(app)
    assert app.ledger.get(key()).state is RunState.RUNNING
    assert count(app.ledger,'draft_intents')==0 and count(app.business,'requests')==0
