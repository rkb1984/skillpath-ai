import json
import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from src.features.publication import canonical,digest
from src.governance.review_service import ReviewService
from src.governance.principal import Role
from src.planning.repository import PlanRepository,RepositoryError
from test_draft_service import app,execute,count
from test_review_authorization import grant

@pytest.fixture
def case(app):
    result=execute(app).business_result
    return app.business,result,ReviewService(app.business)

def command(case,action='SUBMIT',journey='J001',**changes):
    repo,result,_=case
    row=result[journey]
    data=dict(contract_version='1.0.0',request_id='review-'+action+'-'+journey,
        action=action,journey_id=journey,revision_id=row['revision_id'],
        expected_content_sha256=row['content_sha256'],
        expected_status='DRAFT' if action=='SUBMIT' else 'PENDING_REVIEW',
        reason='Human review',acknowledge_unknown=action=='APPROVE')
    data.update(changes)
    return json.dumps(data)

def call(case,action='SUBMIT',journey='J001',g=None,**changes):
    return case[2].execute(command(case,action,journey,**changes),g if g is not None else grant(journey_ids=frozenset({journey})))

def status(case,journey='J001'):
    return case[0].get(case[1][journey]['revision_id'])['status']

def inventory(case):
    return tuple(count(case[0],t) for t in ('plan_revisions','plan_state','review_history','requests'))

def test_lifecycle_restart_replay(case):
    a=call(case)
    b=call(case,'APPROVE')
    assert status(case)=='APPROVED' and b.assessment_execution_authorized is False
    reopened=ReviewService(PlanRepository(case[0].path.parent))
    before=inventory(case)
    assert reopened.execute(command(case),grant())==a
    assert reopened.execute(command(case,'APPROVE'),grant())==b
    assert inventory(case)==before

def test_rejection(case):
    call(case)
    assert call(case,'REJECT').status=='REJECTED'
    assert status(case)=='REJECTED'

def test_revoked_replay(case):
    call(case)
    before=inventory(case)
    with pytest.raises(RepositoryError,match='denied'):
        call(case,g=grant(('APPROVE',)))
    assert inventory(case)==before

def test_cross_journey_binding(case):
    before=inventory(case)
    with pytest.raises(RepositoryError,match='denied'):
        call(case,revision_id=case[1]['J002']['revision_id'])
    assert inventory(case)==before

def test_wrong_content_hash(case):
    before=inventory(case)
    with pytest.raises(RepositoryError,match='denied'):
        call(case,expected_content_sha256='0'*64)
    assert inventory(case)==before

def test_self_review(case):
    call(case)
    before=inventory(case)
    creator=case[0].get(case[1]['J001']['revision_id'])['creator']
    with pytest.raises(RepositoryError,match='denied'):
        call(case,'APPROVE',g=grant(principal_id=creator))
    assert inventory(case)==before

def test_feasibility_predicates(case):
    call(case)
    call(case,journey='J003')
    before=inventory(case)
    with pytest.raises(RepositoryError,match='acknowledgement'):
        call(case,'APPROVE',acknowledge_unknown=False)
    with pytest.raises(RepositoryError,match='Infeasible'):
        call(case,'APPROVE',journey='J003')
    assert inventory(case)==before

def test_conflicting_replay(case):
    call(case)
    before=inventory(case)
    with pytest.raises(RepositoryError,match='Conflicting'):
        call(case,reason='Changed reason')
    assert inventory(case)==before

def test_concurrent_review_race(case):
    call(case)
    barrier=Barrier(2)
    def worker(action):
        barrier.wait(timeout=10)
        try:
            return call(case,action).status
        except RepositoryError as exc:
            assert 'Stale expected review status' in str(exc)
            return 'STALE'
    before=inventory(case)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(worker,['APPROVE','REJECT']))
    assert results.count('STALE')==1
    assert status(case) in results and status(case) in ('APPROVED','REJECTED')
    assert inventory(case)==(before[0],before[1],before[2]+1,before[3]+1)

def test_atomic_review_rollback(case):
    call(case)
    before=inventory(case)
    with closing(sqlite3.connect(case[0].path)) as db:
        db.execute("CREATE TRIGGER injected_review BEFORE INSERT ON requests BEGIN SELECT RAISE(ABORT,'injected'); END")
        db.commit()
    with pytest.raises(sqlite3.IntegrityError,match='injected'):
        call(case,'APPROVE')
    assert status(case)=='PENDING_REVIEW' and inventory(case)==before

def test_coherent_receipt_corruption(case):
    call(case)
    with closing(sqlite3.connect(case[0].path)) as db:
        db.execute('DROP TRIGGER immutable_requests_update')
        raw=canonical(dict(revision_id=case[1]['J001']['revision_id'],status='APPROVED'))
        db.execute("UPDATE requests SET result=?,result_sha256=? WHERE request_id LIKE 'S9_REVIEW_%'",(raw,digest(raw)))
        db.commit()
    with pytest.raises(RepositoryError,match='receipt mismatch'):
        call(case)

def test_state_corruption(case):
    call(case)
    with closing(sqlite3.connect(case[0].path)) as db:
        db.execute("UPDATE plan_state SET status='APPROVED' WHERE revision_id=?",(case[1]['J001']['revision_id'],))
        db.commit()
    with pytest.raises(RepositoryError,match='Review state mismatch'):
        call(case)
