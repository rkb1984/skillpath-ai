"""Compute-only workflow contracts. No persistence or authorization implied."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, ValidationError, field_validator, model_validator
from src.tools.contracts import (
    StrictContract, PinnedReadArguments, RequestId, JourneyId, Sha256,
    ReadRequestBase, EvidenceReference, MAX_REQUEST_BYTES,
)

STAGES = ("INPUT", "RECOMMENDATION", "EVALUATION", "SCHEDULE", "VALIDATION")
Stage = Literal["INPUT", "RECOMMENDATION", "EVALUATION", "SCHEDULE", "VALIDATION"]


class WorkflowContractError(ValueError):
    """Redacted wire-contract failure."""


class WorkflowRequest(StrictContract):
    contract_version: Literal["1.0.0"]
    request_id: RequestId
    mode: Literal["BATCH", "ON_DEMAND"]
    operation: Literal["CALCULATE_PLAN"]
    inputs: tuple[PinnedReadArguments, ...] = Field(min_length=1, max_length=20)

    @field_validator("request_id")
    @classmethod
    def check_id(cls, value):
        return ReadRequestBase.check_request_id(value)

    @model_validator(mode="after")
    def check_batch(self):
        if self.mode == "ON_DEMAND" and len(self.inputs) != 1:
            raise ValueError("On-demand requires exactly one journey")
        if len({a.journey_id for a in self.inputs}) != len(self.inputs):
            raise ValueError("Duplicate journey")
        if len({(a.feature_release_id, a.decision_cutoff, a.backend,
                 a.selection_mode) for a in self.inputs}) != 1:
            raise ValueError("Mixed batch context")
        return self


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise WorkflowContractError("Duplicate JSON field")
        result[key] = value
    return result


def _constant(_):
    raise WorkflowContractError("Non-finite JSON constant")


def parse_workflow_request(payload: str | bytes) -> WorkflowRequest:
    try:
        if type(payload) not in (str, bytes):
            raise ValueError
        raw = payload.encode("utf-8") if type(payload) is str else payload
        if not raw or len(raw) > MAX_REQUEST_BYTES:
            raise ValueError
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                           parse_constant=_constant)
        if type(value) is not dict or type(value.get("inputs")) is not list:
            raise ValueError
        value["inputs"] = tuple(value["inputs"])
        return WorkflowRequest.model_validate(value, strict=True)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise WorkflowContractError("Invalid workflow request") from None


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def workflow_fingerprint(request: WorkflowRequest) -> str:
    if type(request) is not WorkflowRequest:
        raise WorkflowContractError("Invalid workflow request")
    checked = parse_workflow_request(request.model_dump_json())
    return digest(checked.model_dump(mode="json"))


class JourneyCalculation(StrictContract):
    input_evidence: EvidenceReference
    status: Literal["OK", "BLOCKED", "NOT_FOUND"]
    recommendation_sha256: Sha256
    evaluation_sha256: Sha256
    schedule_sha256: Sha256
    feasibility: Literal["FEASIBLE", "UNKNOWN", "INFEASIBLE", "NOT_APPLICABLE"]

    @model_validator(mode="after")
    def check_status(self):
        if (self.status == "OK") == (self.feasibility == "NOT_APPLICABLE"):
            raise ValueError("Inconsistent domain status and feasibility")
        return self


class WorkflowOutcome(StrictContract):
    contract_version: Literal["1.0.0"]
    request_id: RequestId
    request_sha256: Sha256
    status: Literal["CALCULATED", "DENIED", "ERROR"]
    completed_stages: tuple[Stage, ...] = ()
    results: tuple[JourneyCalculation, ...] = ()
    validation_binding_sha256: Sha256 | None = None
    failed_stage: Stage | None = None
    error_code: Literal["POLICY_DENIED", "STAGE_FAILED", "INVALID_RESULT", "INTERNAL_ERROR"] | None = None
    persisted: Literal[False] = False
    execution_authorized: Literal[False] = False

    @field_validator("request_id")
    @classmethod
    def check_id(cls, value):
        return ReadRequestBase.check_request_id(value)

    @field_validator("persisted", "execution_authorized", mode="before")
    @classmethod
    def check_false(cls, value):
        if value is not False:
            raise ValueError("Expected explicit false")
        return value

    @model_validator(mode="after")
    def check_outcome(self):
        n = len(self.completed_stages)
        if self.completed_stages != STAGES[:n]:
            raise ValueError("Invalid stage order")
        if self.status == "CALCULATED":
            if (self.completed_stages != STAGES or not self.results
                    or self.error_code is not None or self.failed_stage is not None):
                raise ValueError("Incomplete calculation")
            if self.validation_binding_sha256 != validation_binding(self.request_sha256, self.results):
                raise ValueError("Invalid validation binding")
        else:
            if self.results or self.validation_binding_sha256 is not None:
                raise ValueError("Failure cannot expose calculation results")
            if self.status == "DENIED":
                if n or self.failed_stage is not None or self.error_code != "POLICY_DENIED":
                    raise ValueError("Invalid denial")
            elif (n >= len(STAGES) or self.failed_stage != STAGES[n]
                  or self.error_code not in ("STAGE_FAILED", "INVALID_RESULT", "INTERNAL_ERROR")):
                raise ValueError("Invalid stage failure")
        return self


def validation_binding(request_sha256, results):
    """Bind metadata after independent validation; digest alone is not proof."""
    return digest({"request_sha256": request_sha256,
                   "results": [r.model_dump(mode="json") for r in results]})


def verify_workflow_outcome(request, outcome):
    if type(outcome) is not WorkflowOutcome:
        raise WorkflowContractError("Invalid workflow outcome")
    try:
        checked = WorkflowOutcome.model_validate(outcome, strict=True)
        request = parse_workflow_request(request.model_dump_json())
        if (checked.request_id != request.request_id
                or checked.request_sha256 != workflow_fingerprint(request)):
            raise ValueError
        if checked.status == "CALCULATED":
            observed = [r.input_evidence.model_dump(exclude={"artifact_sha256"})
                        for r in checked.results]
            if observed != [a.model_dump() for a in request.inputs]:
                raise ValueError
    except (ValidationError, ValueError, TypeError, AttributeError):
        raise WorkflowContractError("Invalid workflow outcome binding") from None
