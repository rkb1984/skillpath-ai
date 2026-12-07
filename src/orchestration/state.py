"""Durable workflow lifecycle contracts; no business writes."""

from enum import Enum
from types import MappingProxyType
from typing import Literal

from pydantic import Field, model_validator

from src.tools.contracts import (
    StrictContract, RequestId, Sha256, ReadRequestBase
)
from src.orchestration.contracts import (
    WorkflowRequest, workflow_fingerprint, digest
)


class RunState(str, Enum):
    REGISTERED = "REGISTERED"
    RUNNING = "RUNNING"
    CALCULATED = "CALCULATED"
    COMMIT_PENDING = "COMMIT_PENDING"
    COMMIT_UNKNOWN = "COMMIT_UNKNOWN"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    DENIED = "DENIED"
    CONFLICT = "CONFLICT"


TRANSITIONS = MappingProxyType({
    RunState.REGISTERED: frozenset({
        RunState.RUNNING, RunState.DENIED
    }),
    RunState.RUNNING: frozenset({
        RunState.CALCULATED, RunState.FAILED,
        RunState.DENIED
    }),
    RunState.CALCULATED: frozenset({
        RunState.COMPLETED, RunState.COMMIT_PENDING,
        RunState.FAILED
    }),
    RunState.COMMIT_PENDING: frozenset({
        RunState.COMPLETED, RunState.COMMIT_UNKNOWN,
        RunState.CONFLICT
    }),
    RunState.COMMIT_UNKNOWN: frozenset({
        RunState.COMPLETED, RunState.COMMIT_PENDING,
        RunState.CONFLICT
    }),
    RunState.COMPLETED: frozenset(),
    RunState.FAILED: frozenset(),
    RunState.DENIED: frozenset(),
    RunState.CONFLICT: frozenset(),
})


class StateContractError(ValueError):
    pass


def require_transition(
    previous: RunState,
    target: RunState,
) -> None:
    if (
        type(previous) is not RunState
        or type(target) is not RunState
        or target not in TRANSITIONS[previous]
    ):
        raise StateContractError(
            "Invalid workflow state transition"
        )


class RunIdentity(StrictContract):
    contract_version: Literal["1.0.0"] = "1.0.0"
    principal_id: RequestId
    request_id: RequestId
    operation: Literal["CALCULATE_PLAN"]
    intent: Literal["COMPUTE_ONLY", "SAVE_DRAFT"]

    @model_validator(mode="after")
    def check_identity(self):
        ReadRequestBase.check_request_id(self.principal_id)
        ReadRequestBase.check_request_id(self.request_id)
        return self

    @property
    def key(self) -> str:
        checked = RunIdentity.model_validate(
            self, strict=True
        )
        return digest(checked.model_dump(mode="json"))


def bind_request(
    identity: RunIdentity,
    request: WorkflowRequest,
) -> str:
    if type(identity) is not RunIdentity:
        raise StateContractError("Invalid run identity")

    identity = RunIdentity.model_validate(
        identity, strict=True
    )

    request_hash = workflow_fingerprint(request)

    if (
        identity.request_id != request.request_id
        or identity.operation != request.operation
    ):
        raise StateContractError(
            "Workflow identity mismatch"
        )

    return digest({
        "run_key": identity.key,
        "request_sha256": request_hash,
    })


class RunSnapshot(StrictContract):
    contract_version: Literal["1.0.0"] = "1.0.0"
    identity: RunIdentity
    request_binding_sha256: Sha256
    state: RunState
    version: int = Field(ge=0)
    validation_binding_sha256: Sha256 | None = None
    business_result_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def check_state(self):
        calculated_states = {
            RunState.CALCULATED,
            RunState.COMMIT_PENDING,
            RunState.COMMIT_UNKNOWN,
            RunState.COMPLETED,
            RunState.CONFLICT,
        }

        if (
            self.state in calculated_states
            and self.validation_binding_sha256 is None
        ):
            raise ValueError("Validation binding required")

        if (
            self.state in {
                RunState.REGISTERED,
                RunState.RUNNING,
                RunState.DENIED,
            }
            and self.validation_binding_sha256 is not None
        ):
            raise ValueError("Unexpected validation binding")

        if (
            self.state in {
                RunState.COMMIT_PENDING,
                RunState.COMMIT_UNKNOWN,
                RunState.CONFLICT,
            }
            and self.identity.intent != "SAVE_DRAFT"
        ):
            raise ValueError("Invalid commit intent")

        requires_business_result = (
            self.state is RunState.COMPLETED
            and self.identity.intent == "SAVE_DRAFT"
        )

        if requires_business_result != (
            self.business_result_sha256 is not None
        ):
            raise ValueError("Invalid business result binding")

        if (self.version == 0) != (
            self.state is RunState.REGISTERED
        ):
            raise ValueError("Invalid lifecycle version")

        return self
