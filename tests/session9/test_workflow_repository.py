import os
import sqlite3
from contextlib import closing

import pytest

from src.orchestration.contracts import parse_workflow_request
from src.orchestration.state import RunIdentity, RunState
from src.orchestration.repository import (
    WorkflowRepository, WorkflowRepositoryError,
)


@pytest.fixture
def request_value():
    import json

    return parse_workflow_request(json.dumps({
        "contract_version": "1.0.0",
        "request_id": "workflow-001",
        "operation": "CALCULATE_PLAN",
        "mode": "ON_DEMAND",
        "inputs": [{
            "journey_id": "J001",
            "feature_release_id": "FEAT_" + "a" * 64,
            "decision_cutoff": "2026-12-07T09:00:00+05:30",
            "selection_mode": "SNAPSHOT_REPLAY",
            "backend": "online",
        }],
    }))


def identity(intent="COMPUTE_ONLY"):
    return RunIdentity(
        principal_id="planner",
        request_id="workflow-001",
        operation="CALCULATE_PLAN",
        intent=intent,
    )


@pytest.fixture
def registered(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path / "ledger")
    initial = repo.register(identity(), request_value)
    return repo, initial


def advance(repo, snapshot, target, **kwargs):
    return repo.transition(
        snapshot.identity.key,
        expected_version=snapshot.version,
        target=target,
        **kwargs,
    )


def calculate(repo, initial):
    running = advance(repo, initial, RunState.RUNNING)
    return advance(
        repo,
        running,
        RunState.CALCULATED,
        validation_binding_sha256="b" * 64,
    )


def test_registration(registered):
    repo, initial = registered
    assert initial.state is RunState.REGISTERED
    assert initial.version == 0
    assert repo.get(initial.identity.key) == initial


def test_restart(registered):
    repo, initial = registered
    result = calculate(repo, initial)

    reopened = WorkflowRepository(repo.path.parent)
    assert reopened.get(initial.identity.key) == result


def test_complete_compute(registered):
    repo, initial = registered
    calculated = calculate(repo, initial)
    result = advance(repo, calculated, RunState.COMPLETED)

    assert result.version == 3
    assert result.business_result_sha256 is None
    assert result.validation_binding_sha256 == "b" * 64


def test_stale_version(registered):
    repo, initial = registered
    running = advance(repo, initial, RunState.RUNNING)

    with pytest.raises(WorkflowRepositoryError, match="Stale"):
        advance(repo, initial, RunState.RUNNING)

    assert repo.get(initial.identity.key) == running


def test_unknown_run(registered):
    repo, _ = registered

    with pytest.raises(WorkflowRepositoryError, match="Unknown"):
        repo.get("a" * 64)


def test_duplicate_registration(registered, request_value):
    repo, initial = registered

    with pytest.raises(sqlite3.IntegrityError):
        repo.register(identity(), request_value)

    assert repo.get(initial.identity.key) == initial


def test_skip_state(registered):
    repo, initial = registered

    with pytest.raises(ValueError):
        advance(repo, initial, RunState.COMPLETED)


def test_terminal_state(registered):
    repo, initial = registered
    denied = advance(repo, initial, RunState.DENIED)

    with pytest.raises(ValueError):
        advance(repo, denied, RunState.RUNNING)


def test_failed_run(registered):
    repo, initial = registered
    running = advance(repo, initial, RunState.RUNNING)
    failed = advance(repo, running, RunState.FAILED)

    assert repo.get(initial.identity.key) == failed


@pytest.mark.parametrize("target", [
    RunState.COMMIT_PENDING,
    RunState.COMMIT_UNKNOWN,
    RunState.CONFLICT,
])
def test_commit_commands_disabled(registered, target):
    repo, initial = registered
    calculated = calculate(repo, initial)

    with pytest.raises(WorkflowRepositoryError):
        advance(repo, calculated, target)

    assert repo.get(initial.identity.key) == calculated


def test_save_cannot_complete(tmp_path, request_value):
    repo = WorkflowRepository(tmp_path)
    initial = repo.register(identity("SAVE_DRAFT"), request_value)
    calculated = calculate(repo, initial)

    with pytest.raises(WorkflowRepositoryError, match="commit"):
        advance(repo, calculated, RunState.COMPLETED)


def test_validation_binding_immutable(registered):
    repo, initial = registered
    calculated = calculate(repo, initial)

    with pytest.raises(WorkflowRepositoryError):
        advance(
            repo,
            calculated,
            RunState.COMPLETED,
            validation_binding_sha256="c" * 64,
        )


@pytest.mark.parametrize("sql", [
    "DELETE FROM workflow_history",
    "UPDATE workflow_history SET version=version",
    "DELETE FROM workflow_runs",
    "UPDATE workflow_runs SET request_sha256='changed'",
])
def test_immutable_records(registered, sql):
    repo, _ = registered

    with closing(sqlite3.connect(repo.path)) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)


def test_atomic_rollback(registered):
    repo, initial = registered

    with closing(sqlite3.connect(repo.path)) as db:
        db.execute("""
            CREATE TRIGGER injected_failure
            BEFORE INSERT ON workflow_history
            BEGIN SELECT RAISE(ABORT, 'Injected'); END
        """)
        db.commit()

    with pytest.raises(sqlite3.IntegrityError):
        advance(repo, initial, RunState.RUNNING)

    assert repo.get(initial.identity.key) == initial


def test_corruption_detected(registered):
    repo, initial = registered

    with closing(sqlite3.connect(repo.path)) as db:
        db.execute("UPDATE workflow_runs SET snapshot=x'7b7d'")
        db.commit()

    with pytest.raises(WorkflowRepositoryError, match="corrupt"):
        repo.get(initial.identity.key)


def test_missing_db_no_reset(registered):
    repo, initial = registered
    repo.path.unlink()

    with pytest.raises(sqlite3.OperationalError):
        repo.get(initial.identity.key)

    assert not repo.path.exists()


def test_foreign_database(tmp_path):
    path = tmp_path / "workflow-runs.sqlite3"

    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE unrelated(x)")
        db.commit()

    before = path.read_bytes()

    with pytest.raises(WorkflowRepositoryError, match="Foreign"):
        WorkflowRepository(tmp_path)

    assert path.read_bytes() == before


def test_unsupported_version(registered):
    repo, _ = registered

    with closing(sqlite3.connect(repo.path)) as db:
        db.execute("PRAGMA user_version=99")

    with pytest.raises(WorkflowRepositoryError, match="unsupported"):
        WorkflowRepository(repo.path.parent)


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_unsafe_file(tmp_path, kind):
    target = tmp_path / "protected"
    target.write_bytes(b"protected")

    path = tmp_path / "workflow-runs.sqlite3"

    if kind == "symlink":
        path.symlink_to(target)
    else:
        os.link(target, path)

    with pytest.raises(WorkflowRepositoryError):
        WorkflowRepository(tmp_path)

    assert target.read_bytes() == b"protected"


def test_sqlite_integrity(registered):
    repo, initial = registered
    calculate(repo, initial)

    with closing(sqlite3.connect(repo.path)) as db:
        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
