"""Single in-process boundary for untrusted JSON and trusted read handlers."""
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from src.governance.authorization import authorize
from src.governance.principal import PrincipalContext
from .contracts import (
    ReadToolOutcome, ToolContractError, ToolRequest,
    parse_tool_request, verify_outcome_binding,
)
from .registry import ToolRegistry


@dataclass(frozen=True, slots=True)
class InvalidRequest:
    """Uncorrelated rejection: never echo unvalidated request metadata."""

    status: Literal["ERROR"] = "ERROR"
    error_code: Literal["INVALID_REQUEST"] = "INVALID_REQUEST"


def _failure(request: ToolRequest, code: str) -> ReadToolOutcome:
    return ReadToolOutcome(
        contract_version=request.contract_version,
        request_id=request.request_id, tool=request.tool,
        status="DENIED" if code == "POLICY_DENIED" else "ERROR",
        error_code=code,
    )


class ToolGateway:
    """Parse, authorize, dispatch and verify. No direct database access."""

    def __init__(self, registry: ToolRegistry):
        if type(registry) is not ToolRegistry:
            raise TypeError("Expected application tool registry")
        self._registry = registry

    def invoke(self, payload: str | bytes,
               context: PrincipalContext) -> ReadToolOutcome | InvalidRequest:
        try:
            request = parse_tool_request(payload)
        except ToolContractError:
            return InvalidRequest()

        # Authorization precedes handler lookup and execution. The context
        # is supplied independently by the application, never by tool JSON.
        try:
            decision = authorize(request, context)
        except Exception:
            return _failure(request, "INTERNAL_ERROR")
        if not decision.allowed:
            return _failure(request, "POLICY_DENIED")

        handler = self._registry.resolve(request.tool)
        if handler is None:
            return _failure(request, "BUSINESS_ERROR")
        try:
            result = handler(request, context)
        except Exception:
            # No exception text, raw input or partial result crosses the boundary.
            return _failure(request, "INTERNAL_ERROR")

        try:
            verify_outcome_binding(request, result)
            # Return a fresh validated model, not the handler's original object.
            return ReadToolOutcome.model_validate(result, strict=True)
        except (ToolContractError, ValidationError, ValueError, TypeError,
                AttributeError, OverflowError, RecursionError):
            return _failure(request, "INVALID_BUSINESS_RESULT")
