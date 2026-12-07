import sqlite3
from contextlib import closing
import pytest
from src.governance.plan_currency import PlanCurrencyService
from src.planning.repository import RepositoryError
from src.planning.journey_projection import JourneyProjectionError
from test_review_authorization import principal
from test_review_service import case, call
from test_draft_service import app


def read(case, journey='J001', **changes):
    return PlanCurrencyService(case[0]).read(journey,principal(**changes)).as_dict()


def test_no_approval(case):
    p=read(case)
    assert p['classification']=='NO_APPROVED_PLAN'
    assert p['latest_revision']['review_status']=='DRAFT'
    assert p['read_consistency']=='SINGLE_SQLITE_TRANSACTION'


def test_approved_baseline(case):
    call(case)
    call(case,'APPROVE')
    p=read(case)
    assert p['classification']=='APPROVED_BASELINE'
    assert p['approval_event_aligned'] is True
    assert p['assessment_execution_authorized'] is False
    assert p['learning_execution_authorized'] is False


def test_rejected(case):
    call(case)
    call(case,'REJECT')
    p=read(case)
    assert p['classification']=='NO_APPROVED_PLAN'
    assert p['latest_revision']['review_status']=='REJECTED'


def test_scope(case):
    with pytest.raises(RepositoryError,match='denied'):
        read(case,'J002')


def test_corrupt_state(case):
    with closing(sqlite3.connect(case[0].path)) as db:
        db.execute("UPDATE plan_state SET status='APPROVED' WHERE revision_id=?",(case[1]['J001']['revision_id'],))
        db.commit()
    with pytest.raises(RepositoryError,match='Review state mismatch'):
        read(case)


def test_missing_journey(case):
    with pytest.raises(RepositoryError,match='Unknown journey'):
        read(case,'J999',journey_ids=frozenset({'J999'}))

from test_event_repository import event_case, consume, operational_inputs
from test_plan_repository import repo, context, review


def test_event_alignment(event_case):
    repository, _, draft, journey, parent = event_case
    service=PlanCurrencyService(repository)
    g=principal(journey_ids=frozenset({journey}))
    result=consume(repository,operational_inputs(draft),parent)
    p=service.read(journey,g).as_dict()
    assert p['classification']=='APPROVED_EVENT_OUTDATED'
    assert p['effective_approved_revision']['revision_id']==parent
    rid=result['revision_id']
    review(repository,rid,'SUBMIT')
    review(repository,rid,'APPROVE')
    assert service.read(journey,g).as_dict()['classification']=='APPROVED_EVENT_ALIGNED'


def test_event_ledger_corruption(event_case):
    repository, _, draft, journey, parent=event_case
    consume(repository,operational_inputs(draft),parent)
    with closing(sqlite3.connect(repository.path)) as db:
        db.execute('DROP TRIGGER immutable_requests_update')
        db.execute("UPDATE requests SET result=x'7b7d' WHERE request_id LIKE 'EVENT_REPLAN:%'")
        db.commit()
    with pytest.raises(RepositoryError,match='Event ledger corrupt'):
        PlanCurrencyService(repository).read(journey,principal(journey_ids=frozenset({journey})))
