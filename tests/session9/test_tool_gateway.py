import json

import pytest

from src.governance.principal import AgentRole, PrincipalContext, Purpose, Role, bind_agent
from src.tools.contracts import EvidenceReference, ReadToolOutcome
from src.tools.gateway import InvalidRequest, ToolGateway
from src.tools.registry import ToolRegistry

TOOLS = frozenset({"get_journey", "get_planning_input"})


def payload(tool="get_journey", journey="J001", **extra):
    return json.dumps({"contract_version": "1.0.0", "request_id": "req-1",
                       "tool": tool, "arguments": {"journey_id": journey,
                       "feature_release_id": "FEAT_" + "a" * 64,
                       "decision_cutoff": "2026-12-07T09:00:00+05:30",
                       "selection_mode": "SNAPSHOT_REPLAY", "backend": "online"}, **extra})


def grant(role=Role.PLANNER, purpose=Purpose.PLANNING, tools=TOOLS):
    return PrincipalContext("principal-1", role, purpose, frozenset({"J001"}), tools)


def outcome(request, status="OK", **changes):
    fields = dict(contract_version="1.0.0", request_id=request.request_id,
                  tool=request.tool, status=status,
                  evidence=EvidenceReference(**request.arguments.model_dump(), artifact_sha256="b" * 64))
    fields.update(changes)
    return ReadToolOutcome(**fields)


@pytest.mark.parametrize("tool", sorted(TOOLS))
@pytest.mark.parametrize("status", ["OK", "BLOCKED", "NOT_FOUND"])
def test_dispatch_and_domain_status(tool, status):
    calls = []
    context = grant()
    def handler(request, observed):
        calls.append((request.tool, observed))
        return outcome(request, status)
    result = ToolGateway(ToolRegistry({tool: handler})).invoke(payload(tool), context)
    assert result.status == status
    assert calls == [(tool, context)]
    assert result.evidence.journey_id == "J001"


@pytest.mark.parametrize("bad", [None, {}, b"\xff", "{", "[]", "{}", "x" * 8193,
                                  payload("approve_revision"), payload(role="MANAGER"),
                                  '{"tool":"get_journey","tool":"get_journey"}'])
def test_invalid_request_never_dispatches(bad):
    calls = []
    gateway = ToolGateway(ToolRegistry({"get_journey": lambda *a: calls.append(a)}))
    assert gateway.invoke(bad, grant()) == InvalidRequest()
    assert calls == []


@pytest.mark.parametrize("context,tool,journey", [
    (None, "get_journey", "J001"), ({"role": "MANAGER"}, "get_journey", "J001"),
    (grant(), "get_journey", "J002"),
    (grant(Role.ADMIN, tools=frozenset()), "get_journey", "J001"),
    (grant(Role.EMPLOYEE, tools=frozenset({"get_journey"})), "get_planning_input", "J001"),
    (grant(purpose=Purpose.EXPLANATION), "get_planning_input", "J001"),
    (bind_agent(grant(), AgentRole.EXPLANATION_AGENT, journey_ids=frozenset({"J001"}),
                tools=frozenset({"get_journey"})), "get_planning_input", "J001"),
])
def test_denial_never_dispatches(context, tool, journey):
    calls = []
    gateway = ToolGateway(ToolRegistry({t: lambda *a: calls.append(a) for t in TOOLS}))
    result = gateway.invoke(payload(tool, journey), context)
    assert (result.status, result.error_code, result.evidence) == ("DENIED", "POLICY_DENIED", None)
    assert calls == []


@pytest.mark.parametrize("name", ["approve_revision", "sql", "shell", "", 1])
def test_registry_rejects_unsupported(name):
    with pytest.raises(ValueError):
        ToolRegistry({name: lambda *a: None})


def test_registry_rejects_noncallable():
    with pytest.raises(ValueError):
        ToolRegistry({"get_journey": None})


def test_registry_copies_configuration():
    handler = lambda *a: None
    config = {"get_journey": handler}
    registry = ToolRegistry(config)
    config.clear()
    assert registry.names() == ("get_journey",)
    assert registry.resolve("get_journey") is handler
    assert registry.resolve("approve_revision") is None


def test_missing_handler_fails_closed():
    result = ToolGateway(ToolRegistry({})).invoke(payload(), grant())
    assert (result.status, result.error_code, result.evidence) == ("ERROR", "BUSINESS_ERROR", None)


def test_handler_exception_is_redacted():
    def handler(*args):
        raise RuntimeError("SECRET-EXAMPLE")
    result = ToolGateway(ToolRegistry({"get_journey": handler})).invoke(payload(), grant())
    assert result.error_code == "INTERNAL_ERROR"
    assert "SECRET-EXAMPLE" not in result.model_dump_json()
    assert result.evidence is None


@pytest.mark.parametrize("change", ["wrong_id", "wrong_tool", "wrong_journey", "wrong_release",
                                    "wrong_cutoff", "wrong_backend", "wrong_version", "missing_evidence",
                                    "dict", "none", "bad_digest", "bad_status"])
def test_invalid_handler_result(change):
    def handler(req, ctx):
        valid = outcome(req)
        if change == "dict":
            return valid.model_dump()
        if change == "none":
            return None
        updates = {"wrong_id": {"request_id": "other"}, "wrong_tool": {"tool": "get_planning_input"},
                   "wrong_version": {"contract_version": "2.0.0"}, "missing_evidence": {"evidence": None},
                   "bad_status": {"status": "APPROVED"}}
        if change in updates:
            return valid.model_copy(update=updates[change])
        fields = {"wrong_journey": {"journey_id": "J002"}, "wrong_release": {"feature_release_id": "FEAT_" + "c" * 64},
                  "wrong_cutoff": {"decision_cutoff": "2026-12-08T09:00:00+05:30"}, "wrong_backend": {"backend": "offline"},
                  "bad_digest": {"artifact_sha256": "wrong"}}
        return valid.model_copy(update={"evidence": valid.evidence.model_copy(update=fields[change])})
    result = ToolGateway(ToolRegistry({"get_journey": handler})).invoke(payload(), grant())
    assert (result.status, result.error_code, result.evidence) == ("ERROR", "INVALID_BUSINESS_RESULT", None)


@pytest.mark.parametrize("code", ["UNAVAILABLE_RELEASE", "CUTOFF_MISMATCH", "BUSINESS_ERROR"])
def test_controlled_business_error(code):
    def handler(req, ctx):
        return outcome(req, "ERROR", evidence=None, error_code=code)
    result = ToolGateway(ToolRegistry({"get_journey": handler})).invoke(payload(), grant())
    assert result.error_code == code
    assert result.evidence is None


def test_authorization_precedes_registry_resolution(monkeypatch):
    def unexpected(*args):
        pytest.fail("registry queried before authorization")
    monkeypatch.setattr(ToolRegistry, "resolve", unexpected)
    result = ToolGateway(ToolRegistry({})).invoke(payload(journey="J002"), grant())
    assert result.status == "DENIED"
