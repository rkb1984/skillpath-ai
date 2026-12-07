"""Adversarial tests across the governed human review boundary."""

import json
import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from src.governance.review_contracts import ReviewContractError
from src.governance.plan_currency import PlanCurrencyService
from src.governance.principal import Role
from src.planning.repository import RepositoryError
from src.features.publication import canonical, digest

from test_draft_service import app, count
from test_review_service import (
    case, call, command, status, inventory,
)
from test_review_authorization import principal, grant


@pytest.mark.parametrize(
    'field,value',
    [
        ('actor', 'administrator'),
        ('role', 'MANAGER'),
        ('principal_id', 'reviewer'),
        ('agent_chain', []),
        ('assessment_execution_authorized', True),
        ('approval_granted', True),
    ],
)
def test_authority_injection(case, field, value):
    before = inventory(case)

    payload = json.loads(command(case))
    payload[field] = value

    with pytest.raises(ReviewContractError):
        case[2].execute(json.dumps(payload), grant())

    assert inventory(case) == before
    assert status(case) == 'DRAFT'


def test_untrusted_principal_cannot_review(case):
    before = inventory(case)

    with pytest.raises(RepositoryError, match='denied'):
        case[2].execute(command(case), principal())

    assert inventory(case) == before


def test_revoked_journey_on_replay(case):
    call(case)
    before = inventory(case)

    with pytest.raises(RepositoryError, match='denied'):
        call(case, g=grant(
            journey_ids=frozenset({'J002'})
        ))

    assert inventory(case) == before


def test_creator_cannot_reject(case):
    call(case)

    creator = case[0].get(
        case[1]['J001']['revision_id']
    )['creator']

    before = inventory(case)

    with pytest.raises(RepositoryError, match='denied'):
        call(case, 'REJECT', g=grant(
            principal_id=creator
        ))

    assert inventory(case) == before
    assert status(case) == 'PENDING_REVIEW'


def test_planner_submit_only(case):
    g = grant(('SUBMIT',), role=Role.PLANNER)

    assert call(case, g=g).status == 'PENDING_REVIEW'

    before = inventory(case)

    for action in ('APPROVE', 'REJECT'):
        with pytest.raises(RepositoryError, match='denied'):
            call(case, action, g=g)

    assert inventory(case) == before


def test_concurrent_equivalent_approvals(case):
    call(case)
    before = inventory(case)

    barrier = Barrier(2)

    def worker(_):
        barrier.wait(timeout=10)
        return call(case, 'APPROVE')

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(worker, range(2)))

    assert first == second
    assert first.status == 'APPROVED'
    assert first.assessment_execution_authorized is False

    assert inventory(case) == (
        before[0], before[1],
        before[2] + 1, before[3] + 1
    )


def test_cross_principal_replay_is_not_authorized(case):
    call(case)
    before = inventory(case)

    with pytest.raises(
        RepositoryError,
        match='Stale expected review status',
    ):
        call(case, g=grant(principal_id='other-reviewer'))

    assert inventory(case) == before


def test_coherent_history_tampering_blocks_replay(case):
    call(case)

    with closing(sqlite3.connect(case[0].path)) as db:
        db.execute(
            'DROP TRIGGER immutable_review_history_update'
        )

        db.execute("""
            UPDATE review_history
            SET actor='another-reviewer'
            WHERE request_id LIKE 'S9_REVIEW_%'
        """)

        db.commit()

    before = inventory(case)

    with pytest.raises(
        RepositoryError,
        match='Review receipt history mismatch',
    ):
        call(case)

    assert inventory(case) == before


def test_currency_denied_to_service(case):
    before = inventory(case)

    g = principal(
        role=Role.SERVICE,
        tools=frozenset(),
    )

    with pytest.raises(RepositoryError, match='denied'):
        PlanCurrencyService(case[0]).read('J001', g)

    assert inventory(case) == before


def test_corrupt_revision_blocks_approval(case):
    call(case)
    rid = case[1]['J001']['revision_id']

    with closing(sqlite3.connect(case[0].path)) as db:
        db.execute(
            'DROP TRIGGER immutable_plan_revisions_update'
        )
        db.execute(
            "UPDATE plan_revisions SET content=x'7b7d' "
            "WHERE revision_id=?", (rid,)
        )
        db.commit()

    before = inventory(case)

    with pytest.raises(RepositoryError, match='corrupt'):
        call(case, 'APPROVE')

    assert inventory(case) == before


def test_approval_never_authorizes_execution(case):
    call(case)
    call(case, 'APPROVE')

    result = PlanCurrencyService(case[0]).read(
        'J001', principal()
    ).as_dict()

    assert result['classification'] == 'APPROVED_BASELINE'

    for field in (
        'capacity_reserved',
        'learning_execution_authorized',
        'assessment_execution_authorized',
        'assessment_pass_inferred',
    ):
        assert result[field] is False

    assert result['conditional_only'] is True

    with closing(sqlite3.connect(case[0].path)) as db:
        assert db.execute(
            'PRAGMA integrity_check'
        ).fetchone()[0] == 'ok'

        assert db.execute(
            'PRAGMA foreign_key_check'
        ).fetchall() == []
