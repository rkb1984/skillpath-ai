"""Pure, fail-closed authorization for the two initial read tools."""
from dataclasses import dataclass
from enum import Enum

from src.tools.contracts import (
    GetJourneyRequest, GetPlanningInputRequest, parse_tool_request,
)
from .principal import PrincipalContext, Purpose, Role


class Reason(str, Enum):
    ALLOW = "ALLOW"
    INVALID_CONTEXT = "INVALID_CONTEXT"
    INVALID_REQUEST = "INVALID_REQUEST"
    TOOL_DENIED = "TOOL_DENIED"
    SCOPE_DENIED = "SCOPE_DENIED"
    PURPOSE_DENIED = "PURPOSE_DENIED"


@dataclass(frozen=True, slots=True)
class Decision:
    reason: Reason

    @property
    def allowed(self):
        return self.reason is Reason.ALLOW


PURPOSE_TOOLS = {
    Purpose.JOURNEY_VIEW: frozenset({"get_journey"}),
    Purpose.EXPLANATION: frozenset({"get_journey"}),
    Purpose.PLANNING: frozenset({"get_journey", "get_planning_input"}),
    Purpose.DISRUPTION_ANALYSIS: frozenset({"get_journey", "get_planning_input"}),
}


def authorize(request, context) -> Decision:
    if type(context) is not PrincipalContext:
        return Decision(Reason.INVALID_CONTEXT)
    try:
        context.__post_init__()
    except (ValueError, TypeError, AttributeError, KeyError):
        return Decision(Reason.INVALID_CONTEXT)
    if type(request) not in (GetJourneyRequest, GetPlanningInputRequest):
        return Decision(Reason.INVALID_REQUEST)
    try:
        request = parse_tool_request(request.model_dump_json())
    except (ValueError, TypeError, AttributeError, OverflowError):
        return Decision(Reason.INVALID_REQUEST)
    if request.tool not in context.tools:
        return Decision(Reason.TOOL_DENIED)
    if request.arguments.journey_id not in context.journey_ids:
        return Decision(Reason.SCOPE_DENIED)
    if request.tool not in PURPOSE_TOOLS[context.purpose]:
        return Decision(Reason.PURPOSE_DENIED)
    if context.role is Role.SERVICE and context.purpose not in (
        Purpose.PLANNING, Purpose.DISRUPTION_ANALYSIS
    ):
        return Decision(Reason.PURPOSE_DENIED)
    return Decision(Reason.ALLOW)
