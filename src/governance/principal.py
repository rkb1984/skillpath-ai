"""Trusted in-process principal grants. Never deserialize these from tool JSON.

The application is responsible for binding a simulated identity to a grant.
Python objects are not credentials or an isolation boundary.
"""
from dataclasses import dataclass
from enum import Enum
import re


class Role(str, Enum):
    EMPLOYEE = "EMPLOYEE"
    PLANNER = "PLANNER"
    MANAGER = "MANAGER"
    L_AND_D = "L_AND_D"
    ADMIN = "ADMIN"
    SERVICE = "SERVICE"


class Purpose(str, Enum):
    JOURNEY_VIEW = "JOURNEY_VIEW"
    PLANNING = "PLANNING"
    DISRUPTION_ANALYSIS = "DISRUPTION_ANALYSIS"
    EXPLANATION = "EXPLANATION"


class AgentRole(str, Enum):
    COORDINATOR = "COORDINATOR"
    PLANNING_ADVISOR = "PLANNING_ADVISOR"
    DISRUPTION_ANALYST = "DISRUPTION_ANALYST"
    EXPLANATION_AGENT = "EXPLANATION_AGENT"


TOOLS = frozenset({"get_journey", "get_planning_input"})
ROLE_TOOLS = {
    Role.EMPLOYEE: frozenset({"get_journey"}),
    Role.PLANNER: TOOLS,
    Role.MANAGER: TOOLS,
    Role.L_AND_D: TOOLS,
    Role.ADMIN: frozenset(),
    Role.SERVICE: TOOLS,
}
AGENT_TOOLS = {role: TOOLS for role in AgentRole}
AGENT_TOOLS[AgentRole.EXPLANATION_AGENT] = frozenset({"get_journey"})
MAX_DELEGATION_DEPTH = 2


def _identifier(value, limit):
    return type(value) is str and re.fullmatch(
        rf"[A-Za-z0-9][A-Za-z0-9_-]{{0,{limit-1}}}", value
    ) is not None


def _scope(values):
    if type(values) is not frozenset or not values or not all(
        _identifier(v, 64) for v in values
    ):
        raise ValueError("Invalid explicit journey scope")


@dataclass(frozen=True, slots=True)
class PrincipalContext:
    principal_id: str
    role: Role
    purpose: Purpose
    journey_ids: frozenset[str]
    tools: frozenset[str]
    agent_chain: tuple[AgentRole, ...] = ()

    def __post_init__(self):
        if not _identifier(self.principal_id, 128):
            raise ValueError("Invalid principal identifier")
        if type(self.role) is not Role or type(self.purpose) is not Purpose:
            raise ValueError("Invalid role or purpose")
        _scope(self.journey_ids)
        if type(self.tools) is not frozenset or not all(type(t) is str for t in self.tools):
            raise ValueError("Invalid tool scope")
        if not self.tools <= ROLE_TOOLS[self.role]:
            raise ValueError("Role capability exceeded")
        if (type(self.agent_chain) is not tuple
                or len(self.agent_chain) > MAX_DELEGATION_DEPTH + 1
                or any(type(a) is not AgentRole for a in self.agent_chain)):
            raise ValueError("Invalid agent chain")
        for role in self.agent_chain:
            if not self.tools <= AGENT_TOOLS[role]:
                raise ValueError("Agent capability exceeded")

    @property
    def delegation_depth(self):
        return max(0, len(self.agent_chain) - 1)


def bind_agent(parent: PrincipalContext, agent: AgentRole, *,
               journey_ids: frozenset[str], tools: frozenset[str]) -> PrincipalContext:
    """Narrow an application grant; first agent is depth zero, then two edges."""
    if type(parent) is not PrincipalContext or type(agent) is not AgentRole:
        raise ValueError("Invalid delegation context")
    parent.__post_init__()
    _scope(journey_ids)
    if type(tools) is not frozenset or not all(type(t) is str for t in tools):
        raise ValueError("Invalid tool scope")
    if not journey_ids <= parent.journey_ids or not tools <= parent.tools:
        raise ValueError("Delegation scope exceeded")
    if not tools <= AGENT_TOOLS[agent]:
        raise ValueError("Agent capability exceeded")
    if agent in parent.agent_chain:
        raise ValueError("Recursive delegation prohibited")
    return PrincipalContext(parent.principal_id, parent.role, parent.purpose,
                            journey_ids, tools, parent.agent_chain + (agent,))
