"""Commit-time approval currency and integrity tests."""

import sqlite3
from contextlib import closing

import pytest

from src.planning.repository import RepositoryError
from src.governance.plan_currency import PlanCurrencyService
from src.governance.review_service import ReviewService
from src.features.publication import canonical, digest

from test_review_authorization import principal, grant
from test_review_service import case, call
from test_draft_service import app
from test_event_repository import (
    event_case, consume, operational_inputs,
)
from test_plan_repository import repo, context, review


def test_baseline_approval_currency(case):
    call(case)
    call(case, 'APPROVE')

    result = PlanCurrencyService(case[0]).read(
        'J001', principal()
    ).as_dict()

    assert result['classification'] == 'APPROVED_BASELINE'
    assert result['approval_event_aligned'] is True
    assert result['assessment_execution_authorized'] is False


def test_event_aligned_approval(event_case):
    repository, _, draft, journey, parent = event_case

    result = consume(
        repository, operational_inputs(draft), parent
    )

    rid = result['revision_id']

    review(repository, rid, 'SUBMIT')

    before = PlanCurrencyService(repository).read(
        journey,
        principal(journey_ids=frozenset({journey})),
    ).as_dict()

    assert before['classification'] == 'APPROVED_EVENT_OUTDATED'

    review(repository, rid, 'APPROVE')

    after = PlanCurrencyService(repository).read(
        journey,
        principal(journey_ids=frozenset({journey})),
    ).as_dict()

    assert after['classification'] == 'APPROVED_EVENT_ALIGNED'
    assert repository.get(parent)['status'] == 'SUPERSEDED'
    assert repository.get(rid)['status'] == 'APPROVED'


def test_corrupt_event_receipt_blocks_approval(event_case):
    repository, _, draft, journey, parent = event_case

    result = consume(
        repository, operational_inputs(draft), parent
    )

    rid = result['revision_id']
    review(repository, rid, 'SUBMIT')

    with closing(sqlite3.connect(repository.path)) as db:
        db.execute('DROP TRIGGER immutable_requests_update')
        db.execute("""
            UPDATE requests
            SET result=x'7b7d'
            WHERE request_id LIKE 'EVENT_REPLAN:%'
        """)
        db.commit()

    with pytest.raises(RepositoryError, match='Event ledger corrupt'):
        review(repository, rid, 'APPROVE')

    assert repository.get(parent)['status'] == 'APPROVED'
    assert repository.get(rid)['status'] == 'PENDING_REVIEW'


def test_missing_event_ledger_blocks_approval(event_case):
    repository, _, draft, journey, parent = event_case

    result = consume(
        repository, operational_inputs(draft), parent
    )

    rid = result['revision_id']
    review(repository, rid, 'SUBMIT')

    # Change the event ledger key and references together,
    # simulating loss of the authoritative event inventory.
    with closing(sqlite3.connect(repository.path)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA defer_foreign_keys=ON')
        db.execute('DROP TRIGGER immutable_requests_update')
        db.execute('DROP TRIGGER immutable_review_history_update')

        old = 'EVENT_REPLAN:EVT-TEST-001'
        new = 'MISSING_EVENT_RECEIPT'

        db.execute(
            'UPDATE requests SET request_id=? WHERE request_id=?',
            (new, old),
        )

        db.execute(
            'UPDATE review_history SET request_id=? WHERE request_id=?',
            (new, old),
        )

        db.commit()

    with pytest.raises(ValueError, match='unconsumed event'):
        review(repository, rid, 'APPROVE')

    assert repository.get(parent)['status'] == 'APPROVED'
    assert repository.get(rid)['status'] == 'PENDING_REVIEW'


def test_approval_currency_failure_rolls_back(event_case):
    repository, _, draft, journey, parent = event_case

    result = consume(
        repository, operational_inputs(draft), parent
    )

    rid = result['revision_id']
    review(repository, rid, 'SUBMIT')

    with closing(sqlite3.connect(repository.path)) as db:
        db.execute("""
            CREATE TRIGGER injected_approval_failure
            BEFORE UPDATE ON plan_state
            WHEN NEW.status='APPROVED'
            BEGIN
                SELECT RAISE(ABORT, 'Injected failure');
            END
        """)
        db.commit()

    with pytest.raises(sqlite3.IntegrityError):
        review(repository, rid, 'APPROVE')

    assert repository.get(parent)['status'] == 'APPROVED'
    assert repository.get(rid)['status'] == 'PENDING_REVIEW'

    with closing(sqlite3.connect(repository.path)) as db:
        db.execute('DROP TRIGGER injected_approval_failure')
        db.commit()

    review(repository, rid, 'APPROVE')

    assert repository.get(parent)['status'] == 'SUPERSEDED'
    assert repository.get(rid)['status'] == 'APPROVED'


def test_rejection_preserves_outdated_approval(event_case):
    repository, _, draft, journey, parent = event_case

    result = consume(
        repository, operational_inputs(draft), parent
    )

    rid = result['revision_id']

    review(repository, rid, 'SUBMIT')
    review(repository, rid, 'REJECT')

    projection = PlanCurrencyService(repository).read(
        journey,
        principal(journey_ids=frozenset({journey})),
    ).as_dict()

    assert projection['classification'] == 'APPROVED_EVENT_OUTDATED'
    assert projection['effective_approved_revision']['revision_id'] == parent
    assert projection['latest_revision']['review_status'] == 'REJECTED'
