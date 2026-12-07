import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from src.orchestration.event_listener import listen, process_event
from src.planning.repository import PlanRepository
from test_event_repository import event_case, operational_inputs, inventory
from test_plan_repository import repo, context
import pytest


def setup(case):
    repository, _, draft, journey, parent = case
    visible = operational_inputs(draft)[1].as_dict()['events'][0]
    message = {k: visible[k] for k in ('event', 'received_at', 'as_of')}
    message['work_evidence'] = []
    return repository, {message['event']['employee_id']: parent}, message, parent


def run(repository, routes, *lines):
    out = io.StringIO()
    failures = listen(repository, routes, io.StringIO('\n'.join(lines)), out)
    return failures, [json.loads(x) for x in out.getvalue().splitlines()]


def test_listener_replan(event_case):
    r, routes, message, parent = setup(event_case)
    before = inventory(r)
    failures, logs = run(r, routes, json.dumps(message))
    assert failures == 0
    receipt = logs[0]['receipt']
    assert receipt['status'] == 'DRAFT'
    assert receipt['approval_granted'] is False
    assert r.get(parent)['status'] == 'APPROVED'
    assert inventory(r) == tuple(x+1 for x in before)


def test_listener_restart_replay(event_case):
    r, routes, message, _ = setup(event_case)
    first = process_event(r, routes, message)
    before = inventory(r)
    assert process_event(PlanRepository(r.path.parent), routes, message) == first
    assert inventory(r) == before


def test_listener_bad_line_then_valid(event_case):
    r, routes, message, _ = setup(event_case)
    failures, logs = run(r, routes, '{bad', json.dumps(message))
    assert failures == 1
    assert logs[0]['status'] == 'FAILED_OR_UNCONFIRMED'
    assert logs[1]['status'] == 'DRAFT_RECEIPT'


def test_listener_unknown_route(event_case):
    r, _, message, _ = setup(event_case)
    before = inventory(r)
    failures, _ = run(r, {}, json.dumps(message))
    assert failures == 1
    assert inventory(r) == before


def test_listener_conflicting_duplicate(event_case):
    r, routes, message, _ = setup(event_case)
    process_event(r, routes, message)
    before = inventory(r)
    message['event']['new_learning_hours'] = 3
    failures, _ = run(r, routes, json.dumps(message))
    assert failures == 1
    assert inventory(r) == before


def test_listener_concurrent_duplicate(event_case):
    r, routes, message, _ = setup(event_case)
    before = inventory(r)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: process_event(r, routes, message), range(2)))
    assert results[0] == results[1]
    assert inventory(r) == tuple(x+1 for x in before)


def test_listener_transaction_failure(event_case):
    r, routes, message, parent = setup(event_case)
    with sqlite3.connect(r.path) as db:
        db.execute("""CREATE TRIGGER injected_failure BEFORE INSERT ON requests
            WHEN NEW.request_id LIKE 'EVENT_REPLAN:%'
            BEGIN SELECT RAISE(ABORT, 'injected'); END""")
    before = inventory(r)
    failures, _ = run(r, routes, json.dumps(message))
    assert failures == 1
    assert inventory(r) == before
    assert r.get(parent)['status'] == 'APPROVED'
