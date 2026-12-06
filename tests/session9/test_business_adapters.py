import copy
import hashlib
import json
from types import SimpleNamespace

import pytest

from src.governance.principal import PrincipalContext, Purpose, Role
from src.tools import adapters
from src.tools.contracts import parse_tool_request

RELEASE = "FEAT_" + "a" * 64
CUTOFF = "2026-12-07T09:00:00+05:30"
TOOLS = frozenset({"get_journey", "get_planning_input"})


def payload(tool="get_journey", backend="online", journey="J001", cutoff=CUTOFF):
    return json.dumps(dict(contract_version="1.0.0", request_id="req-1", tool=tool,
                           arguments=dict(journey_id=journey, feature_release_id=RELEASE,
                                          decision_cutoff=cutoff, backend=backend,
                                          selection_mode="SNAPSHOT_REPLAY")))


def grant():
    return PrincipalContext("planner-1", Role.PLANNER, Purpose.PLANNING,
                            frozenset({"J001"}), TOOLS)


@pytest.fixture
def business(monkeypatch):
    # Synthetic OK rows intentionally omit full producer schema; the local live
    # verification exercises the actual inherited semantic validator separately.
    checks = []
    monkeypatch.setattr(adapters, "validate_envelope", lambda *args: checks.append(args))
    value = dict(feature_release_id=RELEASE, decision_cutoff=CUTOFF,
                 activated_at="2026-12-04T16:05:46+00:00", selection_mode="SNAPSHOT_REPLAY",
                 as_of=None, lineage={}, versions={}, family="journey", status="OK",
                 rows={"journey_contexts": [{"journey_id": "J001", "private": "secret"}]})
    calls = []
    session = SimpleNamespace(rid=RELEASE, backend="online", mode="SNAPSHOT_REPLAY",
                              marker={"decision_cutoff": CUTOFF})

    def journey(journey_id, purpose):
        calls.append(("journey", journey_id, purpose))
        return copy.deepcopy(value)

    session.journey = journey

    def open_store(**kwargs):
        calls.append(("open", kwargs))
        session.backend = kwargs["backend"]
        return session

    store = SimpleNamespace(open=open_store)
    changes = {}

    def load(release_id, journey_id, **kwargs):
        calls.append(("planning", release_id, journey_id, kwargs))
        rubrics = [{"rubric_id": "R1"}] if value["status"] == "OK" else []
        data = dict(copy.deepcopy(value), journey_id=journey_id, contract_version="1.0.0",
                    rubrics=rubrics, rubric_content_sha256=(hashlib.sha256(adapters.canonical(rubrics)).hexdigest()
                                                           if rubrics else None))
        data.update(changes)
        return adapters.PlanningInput(adapters.canonical(data))

    monkeypatch.setattr(adapters, "load_planning_input", load)
    return SimpleNamespace(value=value, changes=changes, session=session, store=store,
                           calls=calls, checks=checks, gateway=adapters.build_business_gateway(store))


@pytest.mark.parametrize("tool", sorted(TOOLS))
@pytest.mark.parametrize("backend", ["online", "offline"])
@pytest.mark.parametrize("status", ["OK", "BLOCKED", "NOT_FOUND"])
def test_read_outcome(business, tool, backend, status):
    business.value["status"] = status
    if status != "OK":
        business.value["rows"] = {}
    outcome = business.gateway.invoke(payload(tool, backend), grant())
    assert outcome.status == status
    assert outcome.evidence.backend == backend
    assert outcome.evidence.feature_release_id == RELEASE
    assert outcome.evidence.decision_cutoff == CUTOFF
    expected = business.value
    if tool == "get_planning_input":
        rubrics = [{"rubric_id": "R1"}] if status == "OK" else []
        expected = dict(expected, journey_id="J001", contract_version="1.0.0", rubrics=rubrics,
                        rubric_content_sha256=hashlib.sha256(adapters.canonical(rubrics)).hexdigest() if rubrics else None)
        assert business.calls == [("planning", RELEASE, "J001", {"backend": backend, "store": business.store})]
    else:
        assert business.calls == [("open", {"release_id": RELEASE, "backend": backend}),
                                  ("journey", "J001", "development planning only")]
    assert outcome.evidence.artifact_sha256 == hashlib.sha256(adapters.canonical(expected)).hexdigest()
    assert len(business.checks) == 1
    assert "secret" not in outcome.model_dump_json()
    assert "rows" not in outcome.model_dump_json()


@pytest.mark.parametrize("tool", sorted(TOOLS))
@pytest.mark.parametrize("key,value,code", [
    ("decision_cutoff", "2026-12-08T09:00:00+05:30", "CUTOFF_MISMATCH"),
    ("feature_release_id", "FEAT_" + "b" * 64, "INVALID_BUSINESS_RESULT"),
    ("selection_mode", "HISTORICAL", "INVALID_BUSINESS_RESULT"),
    ("status", "APPROVED", "INVALID_BUSINESS_RESULT"),
    ("unexpected", True, "INVALID_BUSINESS_RESULT"),
])
def test_bad_envelope(business, tool, key, value, code):
    business.value[key] = value
    result = business.gateway.invoke(payload(tool), grant())
    assert (result.status, result.error_code, result.evidence) == ("ERROR", code, None)


@pytest.mark.parametrize("key,value", [
    ("journey_id", "J999"), ("contract_version", "2.0.0"),
    ("rubrics", []), ("rubric_content_sha256", "b" * 64),
])
def test_bad_planning_fields(business, key, value):
    business.changes[key] = value
    result = business.gateway.invoke(payload("get_planning_input"), grant())
    assert (result.status, result.error_code, result.evidence) == ("ERROR", "INVALID_BUSINESS_RESULT", None)


def test_blocked_with_rubrics(business):
    business.value.update(status="BLOCKED", rows={})
    business.changes["rubrics"] = [{"rubric_id": "R1"}]
    assert business.gateway.invoke(payload("get_planning_input"), grant()).error_code == "INVALID_BUSINESS_RESULT"


def test_session_cutoff_prevents_read(business):
    business.session.marker["decision_cutoff"] = "2026-12-08T09:00:00+05:30"
    assert business.gateway.invoke(payload(), grant()).error_code == "CUTOFF_MISMATCH"
    assert [x[0] for x in business.calls] == ["open"]


@pytest.mark.parametrize("field,value", [("rid", "wrong"), ("mode", "HISTORICAL")])
def test_session_binding(business, field, value):
    setattr(business.session, field, value)
    assert business.gateway.invoke(payload(), grant()).error_code == "INVALID_BUSINESS_RESULT"
    assert [x[0] for x in business.calls] == ["open"]


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_denial_no_business_access(business, tool):
    result = business.gateway.invoke(payload(tool, journey="J002"), grant())
    assert (result.status, result.error_code) == ("DENIED", "POLICY_DENIED")
    assert business.calls == []


def test_direct_handler_denial(business):
    result = adapters.BusinessReadAdapters(business.store).handle(
        parse_tool_request(payload(journey="J002")), grant())
    assert result.status == "DENIED"
    assert business.calls == []


@pytest.mark.parametrize("tool", sorted(TOOLS))
@pytest.mark.parametrize("error,code", [
    (adapters.StoreError("UNAVAILABLE_RELEASE", "secret"), "UNAVAILABLE_RELEASE"),
    (adapters.StoreError("CORRUPT_STORE", "secret"), "BUSINESS_ERROR"),
    (adapters.PlanningInputError("secret"), "INVALID_BUSINESS_RESULT"),
    (OSError("secret"), "BUSINESS_ERROR"),
    (RuntimeError("secret"), "INTERNAL_ERROR"),
])
def test_safe_error(business, monkeypatch, tool, error, code):
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(business.store, "open", fail)
    monkeypatch.setattr(adapters, "load_planning_input", fail)
    result = business.gateway.invoke(payload(tool), grant())
    assert (result.status, result.error_code, result.evidence) == ("ERROR", code, None)
    assert "secret" not in result.model_dump_json()


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_inherited_validation_failure(business, monkeypatch, tool):
    def fail(*args):
        raise adapters.PlanningInputError("secret")
    monkeypatch.setattr(adapters, "validate_envelope", fail)
    result = business.gateway.invoke(payload(tool), grant())
    assert result.error_code == "INVALID_BUSINESS_RESULT"
    assert result.evidence is None


def test_noncanonical_planning_bytes(business, monkeypatch):
    original = adapters.load_planning_input
    def noncanonical(*args, **kwargs):
        return adapters.PlanningInput(original(*args, **kwargs).content + b" ")
    monkeypatch.setattr(adapters, "load_planning_input", noncanonical)
    assert business.gateway.invoke(payload("get_planning_input"), grant()).error_code == "INVALID_BUSINESS_RESULT"
