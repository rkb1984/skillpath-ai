import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from src.orchestration.contracts import parse_workflow_request
from src.orchestration.repository import WorkflowRepository, WorkflowRepositoryError
from src.orchestration.state import RunIdentity, RunState
from test_workflow_repository import request_value, identity, advance, calculate


def changed(request, **updates):
    value = request.model_dump(mode="json")
    value["inputs"][0].update(updates)
    return parse_workflow_request(json.dumps(value))


def counts(repo):
    with closing(sqlite3.connect(repo.path)) as db:
        return tuple(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                     for table in ("workflow_runs", "workflow_history"))


def test_create_and_replay(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    a = repo.register_or_replay(identity(), request_value)
    b = repo.register_or_replay(identity(), request_value)
    assert a.created is True and b.created is False
    assert a.snapshot == b.snapshot
    assert counts(repo) == (1, 1)


def test_equivalent_wire_json(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    a = repo.register_or_replay(identity(), request_value)
    equivalent = parse_workflow_request(json.dumps(request_value.model_dump(mode="json"),
                                                  sort_keys=True, indent=2))
    b = repo.register_or_replay(identity(), equivalent)
    assert not b.created and a.snapshot == b.snapshot


@pytest.mark.parametrize("updates", [{"backend": "offline"}, {"journey_id": "J002"},
                                    {"feature_release_id": "FEAT_" + "b" * 64},
                                    {"decision_cutoff": "2026-12-08T09:00:00+05:30"}])
def test_conflict(tmp_path, request_value, updates):
    repo = WorkflowRepository(tmp_path)
    a = repo.register_or_replay(identity(), request_value)
    with pytest.raises(WorkflowRepositoryError, match="Conflicting"):
        repo.register_or_replay(identity(), changed(request_value, **updates))
    assert repo.get(a.snapshot.identity.key) == a.snapshot
    assert counts(repo) == (1, 1)


def test_principal_and_intent_scope(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    other = RunIdentity(principal_id="other", request_id="workflow-001",
                        operation="CALCULATE_PLAN", intent="COMPUTE_ONLY")
    results = [repo.register_or_replay(i, request_value)
               for i in (identity(), other, identity("SAVE_DRAFT"))]
    assert all(r.created for r in results)
    assert len({r.snapshot.identity.key for r in results}) == 3
    assert counts(repo) == (3, 3)


def test_replay_after_completion_and_restart(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    initial = repo.register_or_replay(identity(), request_value).snapshot
    done = advance(repo, calculate(repo, initial), RunState.COMPLETED)
    reopened = WorkflowRepository(tmp_path)
    result = reopened.register_or_replay(identity(), request_value)
    assert not result.created and result.snapshot == done
    assert counts(repo) == (1, 4)


def test_concurrent_equivalent(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: repo.register_or_replay(identity(), request_value), range(8)))
    assert sum(r.created for r in results) == 1
    assert all(r.snapshot == results[0].snapshot for r in results)
    assert counts(repo) == (1, 1)


def test_concurrent_conflict(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    def worker(req):
        try:
            return repo.register_or_replay(identity(), req)
        except WorkflowRepositoryError as e:
            assert "Conflicting" in str(e)
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, (request_value, changed(request_value, backend="offline"))))
    assert sum(r is None for r in results) == 1
    assert all(r.created for r in results if r is not None)
    assert counts(repo) == (1, 1)


def test_replay_checks_corruption(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    repo.register_or_replay(identity(), request_value)
    with closing(sqlite3.connect(repo.path)) as db:
        db.execute("UPDATE workflow_runs SET snapshot=x'7b7d'")
        db.commit()
    with pytest.raises(WorkflowRepositoryError, match="corrupt"):
        repo.register_or_replay(identity(), request_value)


def test_replay_existing_strict_registration(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    initial = repo.register(identity(), request_value)
    replay = repo.register_or_replay(identity(), request_value)
    assert not replay.created and replay.snapshot == initial
