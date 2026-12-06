import json
from dataclasses import FrozenInstanceError

import pytest

from src.governance.authorization import Reason, authorize
from src.governance.principal import (
    AgentRole, PrincipalContext, Purpose, Role, bind_agent,
)
from src.tools.contracts import parse_tool_request, ToolContractError

JOURNEY = frozenset({"J001"})
BOTH = frozenset({"get_journey", "get_planning_input"})
READ = frozenset({"get_journey"})


def request(tool="get_journey", journey="J001"):
    return parse_tool_request(json.dumps({
        "contract_version": "1.0.0", "request_id": "req-1", "tool": tool,
        "arguments": {"journey_id": journey, "feature_release_id": "FEAT_" + "a"*64,
                      "decision_cutoff": "2026-12-07T09:00:00+05:30",
                      "selection_mode": "SNAPSHOT_REPLAY", "backend": "online"},
    }))


def grant(role=Role.PLANNER, purpose=Purpose.PLANNING, tools=BOTH, journeys=JOURNEY):
    return PrincipalContext("principal-1", role, purpose, journeys, tools)


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("purpose", list(Purpose))
@pytest.mark.parametrize("tool", sorted(BOTH))
def test_role_purpose_matrix(role, purpose, tool):
    tools = frozenset() if role is Role.ADMIN else READ if role is Role.EMPLOYEE else BOTH
    expected = (tool in tools and (tool == "get_journey" or purpose in
                (Purpose.PLANNING, Purpose.DISRUPTION_ANALYSIS)) and
                (role is not Role.SERVICE or purpose in
                 (Purpose.PLANNING, Purpose.DISRUPTION_ANALYSIS)))
    assert authorize(request(tool), grant(role, purpose, tools)).allowed is expected


@pytest.mark.parametrize("journey", ["J002", "J003", "J999"])
@pytest.mark.parametrize("tool", sorted(BOTH))
def test_cross_scope(journey, tool):
    assert authorize(request(tool, journey), grant()).reason is Reason.SCOPE_DENIED


@pytest.mark.parametrize("bad", [None, {}, "MANAGER", 1])
def test_untrusted_context(bad):
    assert authorize(request(), bad).reason is Reason.INVALID_CONTEXT


@pytest.mark.parametrize("bad", [None, {}, "get_journey", 1])
def test_invalid_request(bad):
    assert authorize(bad, grant()).reason is Reason.INVALID_REQUEST


@pytest.mark.parametrize("scope", [frozenset(), frozenset({"*"}), frozenset({"../J001"}), {"J001"}, frozenset({1})])
def test_invalid_scope(scope):
    with pytest.raises(ValueError):
        grant(journeys=scope)


@pytest.mark.parametrize("tool", ["approve_revision", "reject_revision", "execute_assessment", "sql", "shell"])
def test_prohibited_capability(tool):
    with pytest.raises(ValueError):
        grant(tools=frozenset({tool}))
    with pytest.raises(ToolContractError):
        request(tool)


def test_admin_cannot_grant_business_capability():
    with pytest.raises(ValueError):
        grant(role=Role.ADMIN)


def test_employee_cannot_grant_planning_input():
    with pytest.raises(ValueError):
        grant(role=Role.EMPLOYEE)


def test_role_string_not_identity():
    with pytest.raises(ValueError):
        grant(role="MANAGER")


def test_immutable_context():
    ctx = grant()
    with pytest.raises(FrozenInstanceError):
        ctx.role = Role.MANAGER


def test_attenuation():
    parent = grant(journeys=frozenset({"J001", "J002"}))
    agent = bind_agent(parent, AgentRole.COORDINATOR, journey_ids=JOURNEY, tools=READ)
    child = bind_agent(agent, AgentRole.EXPLANATION_AGENT, journey_ids=JOURNEY, tools=READ)
    assert child.principal_id == parent.principal_id
    assert child.role == parent.role and child.purpose == parent.purpose
    assert child.delegation_depth == 1
    assert authorize(request(), child).allowed
    assert authorize(request("get_planning_input"), child).reason is Reason.TOOL_DENIED
    assert authorize(request(journey="J002"), child).reason is Reason.SCOPE_DENIED


@pytest.mark.parametrize("scope,tools", [(frozenset({"J002"}), READ), (JOURNEY, BOTH)])
def test_delegation_cannot_expand(scope, tools):
    with pytest.raises(ValueError):
        bind_agent(grant(tools=READ), AgentRole.COORDINATOR, journey_ids=scope, tools=tools)


def test_explanation_agent_cannot_read_full_planning_input():
    with pytest.raises(ValueError):
        bind_agent(grant(), AgentRole.EXPLANATION_AGENT, journey_ids=JOURNEY, tools=BOTH)


def test_depth_and_recursion():
    ctx = bind_agent(grant(), AgentRole.COORDINATOR, journey_ids=JOURNEY, tools=READ)
    with pytest.raises(ValueError):
        bind_agent(ctx, AgentRole.COORDINATOR, journey_ids=JOURNEY, tools=READ)
    for role in (AgentRole.PLANNING_ADVISOR, AgentRole.DISRUPTION_ANALYST):
        ctx = bind_agent(ctx, role, journey_ids=JOURNEY, tools=READ)
    assert ctx.delegation_depth == 2
    with pytest.raises(ValueError):
        bind_agent(ctx, AgentRole.EXPLANATION_AGENT, journey_ids=JOURNEY, tools=READ)


def test_forged_typed_request():
    bad = request().model_copy(update={"tool": "approve_revision"})
    assert not authorize(bad, grant()).allowed


def test_payload_role_injection():
    value = request().model_dump()
    value["role"] = "MANAGER"
    with pytest.raises(ToolContractError):
        parse_tool_request(json.dumps(value))
