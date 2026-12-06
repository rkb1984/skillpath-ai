"""Strict, release-pinned read-tool contracts (Session 9.2.2).

No business reads, writes, authority decisions or provider calls occur here.
The gateway must independently bind trusted identity, purpose and scope;
read adapters must verify the requested release and cutoff against the
actual authoritative result before constructing a response.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

CONTRACT_VERSION = "1.0.0"
MAX_REQUEST_BYTES = 8192

# Restricted ASCII identifiers; these validate syntax, not existence or scope.
RequestId = Annotated[str, StringConstraints(
    min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$"
)]
JourneyId = Annotated[str, StringConstraints(
    min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$"
)]
ReleaseId = Annotated[str, StringConstraints(pattern=r"^FEAT_[0-9a-f]{64}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Cutoff = Annotated[str, StringConstraints(
    min_length=20, max_length=40,
    pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-][0-9]{2}:[0-9]{2})$",
)]
Backend = Literal["online", "offline"]
ToolName = Literal["get_journey", "get_planning_input"]
DomainStatus = Literal["OK", "BLOCKED", "NOT_FOUND"]
ErrorCode = Literal["POLICY_DENIED", "UNAVAILABLE_RELEASE", "CUTOFF_MISMATCH",
                    "INVALID_BUSINESS_RESULT", "BUSINESS_ERROR", "INTERNAL_ERROR"]


class ToolContractError(ValueError):
    """Safe boundary error: never includes untrusted raw input or secrets."""


class StrictContract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True,
        revalidate_instances="always", hide_input_in_errors=True,
    )


class PinnedReadArguments(StrictContract):
    journey_id: JourneyId
    feature_release_id: ReleaseId
    decision_cutoff: Cutoff
    selection_mode: Literal["SNAPSHOT_REPLAY"]
    backend: Backend

    @field_validator("journey_id")
    @classmethod
    def check_journey_id(cls, value: str) -> str:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value) is None:
            raise ValueError("Invalid journey identifier")
        return value

    @field_validator("feature_release_id")
    @classmethod
    def check_release_id(cls, value: str) -> str:
        if re.fullmatch(r"FEAT_[0-9a-f]{64}", value) is None:
            raise ValueError("Invalid feature release identifier")
        return value

    @field_validator("decision_cutoff")
    @classmethod
    def check_cutoff(cls, value: str) -> str:
        # Preserve the inherited cutoff text; do not select an implicit latest
        # release or silently convert SNAPSHOT_REPLAY into HISTORICAL mode.
        if not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
            r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
            value,
        ):
            raise ValueError("Expected timezone-aware ISO timestamp")
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.utcoffset() is None:
                raise ValueError
        except (ValueError, OverflowError):
            raise ValueError("Invalid decision cutoff") from None
        return value


class ReadRequestBase(StrictContract):
    contract_version: Literal["1.0.0"]
    request_id: RequestId
    arguments: PinnedReadArguments

    @field_validator("request_id")
    @classmethod
    def check_request_id(cls, value: str) -> str:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value) is None:
            raise ValueError("Invalid request identifier")
        return value


class GetJourneyRequest(ReadRequestBase):
    tool: Literal["get_journey"]


class GetPlanningInputRequest(ReadRequestBase):
    tool: Literal["get_planning_input"]


ToolRequest = Annotated[
    GetJourneyRequest | GetPlanningInputRequest,
    Field(discriminator="tool"),
]
_REQUEST_ADAPTER = TypeAdapter(ToolRequest)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ToolContractError("Duplicate JSON field")
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ToolContractError("Non-finite JSON constant")


def parse_tool_request(payload: str | bytes) -> ToolRequest:
    """Parse untrusted UTF-8 JSON, with bounded size and no duplicate keys.

    No caller-supplied role, purpose, identity, filesystem path or arbitrary
    tool arguments are accepted. Authorization remains a separate boundary.
    """
    try:
        if type(payload) is str:
            raw = payload.encode("utf-8", errors="strict")
        elif type(payload) is bytes:
            raw = payload
        else:
            raise ToolContractError("Expected JSON text or UTF-8 bytes")
        if not raw or len(raw) > MAX_REQUEST_BYTES:
            raise ToolContractError("Request size outside permitted limits")
        value = json.loads(raw.decode("utf-8", errors="strict"),
                           object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
        if type(value) is not dict:
            raise ToolContractError("Expected JSON object")
        return _REQUEST_ADAPTER.validate_python(value, strict=True)
    except ToolContractError:
        raise
    except (ValidationError, ValueError, UnicodeError, RecursionError, OverflowError):
        raise ToolContractError("Invalid tool request contract") from None


def request_schema() -> dict:
    """Return the versioned discriminated JSON schema for read requests."""
    return _REQUEST_ADAPTER.json_schema()


def request_fingerprint(request: ToolRequest) -> str:
    """SHA-256 of validated request content, including correlation ID.

    This is a content fingerprint, not a durable idempotency identity or
    authorization token. Idempotency is defined in the workflow layer.
    """
    if type(request) not in (GetJourneyRequest, GetPlanningInputRequest):
        raise ToolContractError("Invalid typed request")
    # Revalidate even Python-side model_construct/model_copy inputs.
    checked = parse_tool_request(request.model_dump_json())
    payload = json.dumps(checked.model_dump(mode="json"), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False,
                         allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class EvidenceReference(PinnedReadArguments):
    """Lineage metadata, not proof that evidence is authentic or accessible."""
    artifact_sha256: Sha256

    @field_validator("artifact_sha256")
    @classmethod
    def check_digest(cls, value: str) -> str:
        if re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise ValueError("Invalid artifact fingerprint")
        return value


class ReadToolOutcome(StrictContract):
    """Typed outcome metadata only; domain payload projections come later.

    Domain outcomes include evidence. Denials/errors contain no business
    evidence or unrestricted exception messages. No approval or execution
    authority can be expressed by this contract.
    """
    contract_version: Literal["1.0.0"]
    request_id: RequestId
    tool: ToolName
    status: Literal["OK", "BLOCKED", "NOT_FOUND", "DENIED", "ERROR"]
    evidence: EvidenceReference | None = None
    error_code: ErrorCode | None = None

    @field_validator("request_id")
    @classmethod
    def check_request_id(cls, value: str) -> str:
        return ReadRequestBase.check_request_id(value)

    @model_validator(mode="after")
    def check_outcome(self) -> ReadToolOutcome:
        if self.status in ("OK", "BLOCKED", "NOT_FOUND"):
            if self.evidence is None or self.error_code is not None:
                raise ValueError("Domain outcome requires evidence and no error")
        elif self.evidence is not None or self.error_code is None:
            raise ValueError("Failure outcome requires an error and no evidence")
        elif (self.status == "DENIED") != (self.error_code == "POLICY_DENIED"):
            raise ValueError("Policy-denial status and reason must match")
        return self


def verify_outcome_binding(request: ToolRequest, outcome: ReadToolOutcome) -> None:
    """Verify response correlation and lineage; not independent business validation."""
    if type(request) not in (GetJourneyRequest, GetPlanningInputRequest):
        raise ToolContractError("Invalid typed request")
    if type(outcome) is not ReadToolOutcome:
        raise ToolContractError("Invalid typed outcome")
    try:
        request = parse_tool_request(request.model_dump_json())
        outcome = ReadToolOutcome.model_validate(outcome, strict=True)
    except (ValidationError, ValueError, TypeError):
        raise ToolContractError("Invalid request or outcome contract") from None
    if (outcome.request_id, outcome.tool, outcome.contract_version) != (
        request.request_id, request.tool, request.contract_version
    ):
        raise ToolContractError("Outcome correlation mismatch")
    if outcome.evidence is not None:
        observed = outcome.evidence.model_dump(exclude={"artifact_sha256"})
        if observed != request.arguments.model_dump():
            raise ToolContractError("Outcome lineage mismatch")
