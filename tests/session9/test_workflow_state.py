import pytest
from pydantic import ValidationError

from src.orchestration.state import (
    RunState, RunIdentity, RunSnapshot,
    TRANSITIONS, require_transition,
    StateContractError,
)


def identity(intent="COMPUTE_ONLY", principal="planner"):
    return RunIdentity(
        principal_id=principal,
        request_id="request-001",
        operation="CALCULATE_PLAN",
        intent=intent,
    )


def snapshot(state, **changes):
    fields = dict(
        identity=identity(),
        request_binding_sha256="a" * 64,
        state=state,
        version=0 if state is RunState.REGISTERED else 1,
    )
    fields.update(changes)
    return RunSnapshot(**fields)


@pytest.mark.parametrize("previous", list(RunState))
@pytest.mark.parametrize("target", list(RunState))
def test_transition_matrix(previous, target):
    if target in TRANSITIONS[previous]:
        require_transition(previous, target)
    else:
        with pytest.raises(StateContractError):
            require_transition(previous, target)


def test_scoped_identity():
    assert identity().key != identity(principal="other").key
    assert identity().key != identity("SAVE_DRAFT").key
    assert identity().key == identity().key


def test_registered():
    assert snapshot(RunState.REGISTERED).version == 0


def test_calculated_requires_validation():
    with pytest.raises(ValidationError):
        snapshot(RunState.CALCULATED)


def test_calculated_valid():
    assert snapshot(
        RunState.CALCULATED,
        validation_binding_sha256="b" * 64,
    ).state is RunState.CALCULATED


@pytest.mark.parametrize("state", [
    RunState.COMMIT_PENDING,
    RunState.COMMIT_UNKNOWN,
    RunState.CONFLICT,
])
def test_compute_only_cannot_commit(state):
    with pytest.raises(ValidationError):
        snapshot(
            state,
            validation_binding_sha256="b" * 64,
        )


def test_unknown_commit():
    value = snapshot(
        RunState.COMMIT_UNKNOWN,
        identity=identity("SAVE_DRAFT"),
        validation_binding_sha256="b" * 64,
    )
    assert value.business_result_sha256 is None


def test_commit_completion_requires_result():
    with pytest.raises(ValidationError):
        snapshot(
            RunState.COMPLETED,
            identity=identity("SAVE_DRAFT"),
            validation_binding_sha256="b" * 64,
        )


def test_commit_completion():
    value = snapshot(
        RunState.COMPLETED,
        identity=identity("SAVE_DRAFT"),
        validation_binding_sha256="b" * 64,
        business_result_sha256="c" * 64,
    )
    assert value.state is RunState.COMPLETED


def test_compute_completion():
    value = snapshot(
        RunState.COMPLETED,
        validation_binding_sha256="b" * 64,
    )
    assert value.business_result_sha256 is None


def test_denial_cannot_have_validation():
    with pytest.raises(ValidationError):
        snapshot(
            RunState.DENIED,
            validation_binding_sha256="b" * 64,
        )


def test_negative_version():
    with pytest.raises(ValidationError):
        snapshot(RunState.RUNNING, version=-1)


def test_registered_version():
    with pytest.raises(ValidationError):
        snapshot(RunState.REGISTERED, version=1)


def test_raw_string_transition_rejected():
    with pytest.raises(StateContractError):
        require_transition("RUNNING", RunState.CALCULATED)
