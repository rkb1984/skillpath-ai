from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest
from src.orchestration.service import DurableWorkflowService, WorkflowInProgress
from src.orchestration.repository import WorkflowRepository, WorkflowRepositoryError
from src.orchestration.executor import WorkflowExecutor
from src.orchestration.contracts import parse_workflow_request
from src.orchestration.state import RunIdentity, RunState
from test_workflow_executor import payload, grant, fixture_ports, RELEASE, CUTOFF


def service(repo, **kwargs):
    ports, calls = fixture_ports(**kwargs)
    return DurableWorkflowService(repo, WorkflowExecutor(ports), approved_pin=(RELEASE,CUTOFF)), calls


def count(repo, table):
    with closing(sqlite3.connect(repo.path)) as db:
        return db.execute('SELECT count(*) FROM '+table).fetchone()[0]


def key():
    return RunIdentity(principal_id='planner',request_id='workflow-1',operation='CALCULATE_PLAN',intent='COMPUTE_ONLY').key


def test_persist_and_replay(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    first=app.execute(payload(),grant())
    assert first.status=='CALCULATED' and not first.persisted
    assert repo.get(key()).state is RunState.COMPLETED
    assert count(repo,'workflow_history')==4 and count(repo,'workflow_outcomes')==1
    other,other_calls=service(WorkflowRepository(tmp_path))
    assert other.execute(payload(),grant())==first and not other_calls and len(calls)==5


@pytest.mark.parametrize('context',[None,grant(scope=('J002',)),grant(tools=frozenset())])
def test_denial_before_registration(tmp_path,context):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    assert app.execute(payload(),context).status=='DENIED'
    assert not calls and count(repo,'workflow_runs')==0


def test_revocation_on_replay(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    app.execute(payload(),grant()); calls.clear()
    assert app.execute(payload(),grant(tools=frozenset())).status=='DENIED' and not calls


def test_unapproved_pin(tmp_path):
    repo=WorkflowRepository(tmp_path); ports,calls=fixture_ports()
    app=DurableWorkflowService(repo,WorkflowExecutor(ports))
    assert app.execute(payload(),grant()).status=='DENIED' and not calls
    assert count(repo,'workflow_runs')==0


def test_conflict(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    app.execute(payload(),grant()); calls.clear()
    with pytest.raises(WorkflowRepositoryError,match='Conflicting'):
        app.execute(payload(backend='offline'),grant())
    assert not calls


def test_failure_replay(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo,fail='EVALUATION')
    first=app.execute(payload(),grant()); assert first.status=='ERROR'
    assert repo.get(key()).state is RunState.FAILED
    calls.clear(); assert app.execute(payload(),grant())==first and not calls


def test_interrupted_claim(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    request=parse_workflow_request(payload()); identity=RunIdentity(principal_id='planner',request_id=request.request_id,operation=request.operation,intent='COMPUTE_ONLY')
    repo.register(identity,request); repo.transition(key(),expected_version=0,target=RunState.RUNNING)
    with pytest.raises(WorkflowInProgress): app.execute(payload(),grant())
    assert not calls


def test_atomic_finish_rollback(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    with closing(sqlite3.connect(repo.path)) as db:
        db.execute("CREATE TRIGGER fail_finish BEFORE INSERT ON workflow_history WHEN NEW.version=3 BEGIN SELECT RAISE(ABORT,'injected'); END"); db.commit()
    with pytest.raises(sqlite3.IntegrityError): app.execute(payload(),grant())
    assert repo.get(key()).state is RunState.RUNNING
    assert count(repo,'workflow_outcomes')==0 and count(repo,'workflow_history')==2


def test_concurrent_duplicate(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    def worker(_):
        try: return app.execute(payload(),grant())
        except WorkflowInProgress: return None
    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(worker,range(8)))
    assert any(r is not None for r in results) and len(calls)==5
    assert count(repo,'workflow_outcomes')==1


def test_corrupt_outcome(tmp_path):
    repo=WorkflowRepository(tmp_path); app,calls=service(repo)
    app.execute(payload(),grant())
    with closing(sqlite3.connect(repo.path)) as db:
        db.execute('DROP TRIGGER outcomes_no_update'); db.execute("UPDATE workflow_outcomes SET content=x'7b7d'"); db.commit()
    with pytest.raises(WorkflowRepositoryError,match='corrupt'): app.execute(payload(),grant())
