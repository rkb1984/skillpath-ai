import json

import pytest
from pydantic import ValidationError

from src.tools.contracts import (
    MAX_REQUEST_BYTES,
    EvidenceReference,
    GetJourneyRequest,
    GetPlanningInputRequest,
    ReadToolOutcome,
    ToolContractError,
    parse_tool_request,
    request_fingerprint,
    request_schema,
    verify_outcome_binding,
)

RELEASE = "FEAT_" + "a" * 64
CUTOFF = "2026-12-07T09:00:00+05:30"


def payload(tool="get_planning_input", **arguments):
    return {
        "contract_version": "1.0.0",
        "request_id": "request-001:read",
        "tool": tool,
        "arguments": {
            "journey_id": "J001",
            "feature_release_id": RELEASE,
            "decision_cutoff": CUTOFF,
            "selection_mode": "SNAPSHOT_REPLAY",
            "backend": "online",
            **arguments,
        },
    }


def parse(value):
    return parse_tool_request(json.dumps(value))


def make_outcome(request, status="OK", **changes):
    fields = dict(
        contract_version="1.0.0", request_id=request.request_id,
        tool=request.tool, status=status,
        evidence=EvidenceReference(**request.arguments.model_dump(), artifact_sha256="b" * 64),
    )
    fields.update(changes)
    return ReadToolOutcome(**fields)


@pytest.mark.parametrize("tool,model", [("get_journey", GetJourneyRequest),
                                      ("get_planning_input", GetPlanningInputRequest)])
@pytest.mark.parametrize("backend", ["online", "offline"])
def test_supported_reads(tool, model, backend):
    req = parse(payload(tool, backend=backend))
    assert type(req) is model
    assert req.arguments.backend == backend
    assert req.arguments.decision_cutoff == CUTOFF


@pytest.mark.parametrize("journey", ["J001", "J002", "J003", "J004", "J999"])
def test_valid_journey_syntax_does_not_imply_eligibility(journey):
    assert parse(payload(journey_id=journey)).arguments.journey_id == journey


@pytest.mark.parametrize("tool", ["approve_revision", "reject_revision", "request_learning_plan", "sql", "unknown"])
def test_unregistered_tool_rejected(tool):
    with pytest.raises(ToolContractError):
        parse(payload(tool))


@pytest.mark.parametrize("name", ["role", "principal", "actor", "purpose", "authorization_context", "path", "assessment_execution_authorized"])
@pytest.mark.parametrize("nested", [False, True])
def test_authority_and_extra_fields_rejected(name, nested):
    value = payload()
    (value["arguments"] if nested else value)[name] = "untrusted"
    with pytest.raises(ToolContractError):
        parse(value)


@pytest.mark.parametrize("key", ["journey_id", "feature_release_id", "decision_cutoff", "selection_mode", "backend"])
def test_missing_pinned_arguments(key):
    value = payload()
    del value["arguments"][key]
    with pytest.raises(ToolContractError):
        parse(value)


@pytest.mark.parametrize("key", ["contract_version", "request_id", "tool", "arguments"])
def test_missing_envelope_fields(key):
    value = payload()
    del value[key]
    with pytest.raises(ToolContractError):
        parse(value)


@pytest.mark.parametrize("field,value", [
    ("journey_id", ""), ("journey_id", "../J001"), ("journey_id", 1),
    ("journey_id", "J001\n"), ("journey_id", "J 001"),
    ("journey_id", "J" * 65), ("feature_release_id", "latest"),
    ("feature_release_id", "FEAT_" + "A" * 64),
    ("feature_release_id", RELEASE + "\n"),
    ("feature_release_id", "FEAT_" + "a" * 63),
    ("feature_release_id", None), ("decision_cutoff", "2026-12-07T09:00:00"),
    ("decision_cutoff", "2026-02-30T09:00:00Z"),
    ("decision_cutoff", "2026-12-07T09:00:00+05:99"),
    ("decision_cutoff", "2026-12-07T09:00:00+24:00"),
    ("decision_cutoff", 123), ("selection_mode", "HISTORICAL"),
    ("backend", "latest"), ("backend", True),
])
def test_invalid_argument(field, value):
    with pytest.raises(ToolContractError):
        parse(payload(**{field: value}))


@pytest.mark.parametrize("field,value", [("contract_version", "2.0.0"),
                                        ("contract_version", 1),
                                        ("request_id", ""),
                                        ("request_id", "x\n"),
                                        ("request_id", 12),
                                        ("request_id", "x" * 129)])
def test_invalid_envelope(field, value):
    body = payload()
    body[field] = value
    with pytest.raises(ToolContractError):
        parse(body)


@pytest.mark.parametrize("raw", ["", "{}", "[]", "null", "{", b"\xff", "\ufeff{}",
                                '{"a":1,"a":2}', '{"x":{"a":1,"a":2}}',
                                '{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}',
                                " " * (MAX_REQUEST_BYTES + 1),
                                "[" * 2000 + "]" * 2000, "\ud800"])
def test_invalid_json_boundary(raw):
    with pytest.raises(ToolContractError):
        parse_tool_request(raw)


def test_redacted_error_and_no_raw_input_leak():
    value = payload(role="SECRET_TEST_MARKER")
    with pytest.raises(ToolContractError) as exc:
        parse(value)
    assert "SECRET_TEST_MARKER" not in str(exc.value)


def test_request_is_frozen():
    req = parse(payload())
    with pytest.raises(ValidationError):
        req.arguments.journey_id = "J002"
    with pytest.raises(ValidationError):
        req.request_id = "replacement"


def test_canonical_fingerprint_independent_of_json_key_order():
    body = payload()
    first = parse_tool_request(json.dumps(body))
    second = parse_tool_request(json.dumps(body, sort_keys=True, indent=4).encode())
    assert request_fingerprint(first) == request_fingerprint(second)
    assert len(request_fingerprint(first)) == 64
    assert request_fingerprint(first) != request_fingerprint(parse(payload(journey_id="J002")))


def test_constructed_invalid_model_cannot_be_fingerprinted():
    req = parse(payload()).model_copy(update={"contract_version": "9.9.9"})
    with pytest.raises(ToolContractError):
        request_fingerprint(req)


def test_discriminated_schema_has_exactly_two_tools():
    mapping = request_schema()["discriminator"]["mapping"]
    assert set(mapping) == {"get_journey", "get_planning_input"}


@pytest.mark.parametrize("status,journey", [("OK", "J001"), ("BLOCKED", "J004"), ("NOT_FOUND", "J999")])
def test_domain_outcomes_bind_to_request(status, journey):
    req = parse(payload(journey_id=journey))
    verify_outcome_binding(req, make_outcome(req, status=status))


@pytest.mark.parametrize("status,code", [("DENIED", "POLICY_DENIED"), ("ERROR", "UNAVAILABLE_RELEASE")])
def test_failure_outcomes_do_not_carry_evidence(status, code):
    req = parse(payload())
    result = make_outcome(req, status=status, evidence=None, error_code=code)
    verify_outcome_binding(req, result)
    assert result.evidence is None


@pytest.mark.parametrize("changes", [
    {"evidence": None}, {"error_code": "BUSINESS_ERROR"},
    {"status": "DENIED", "error_code": "POLICY_DENIED"},
    {"status": "ERROR", "evidence": None, "error_code": "POLICY_DENIED"},
    {"status": "DENIED", "evidence": None, "error_code": "BUSINESS_ERROR"},
    {"status": "APPROVED"}, {"assessment_execution_authorized": True},
])
def test_invalid_outcome_contract(changes):
    req = parse(payload())
    fields = dict(contract_version="1.0.0", request_id=req.request_id,
                  tool=req.tool, status="OK",
                  evidence=EvidenceReference(**req.arguments.model_dump(), artifact_sha256="b"*64))
    fields.update(changes)
    with pytest.raises(ValidationError):
        ReadToolOutcome(**fields)


@pytest.mark.parametrize("field,value", [("journey_id", "J002"),
                                        ("feature_release_id", "FEAT_" + "c" * 64),
                                        ("decision_cutoff", "2026-12-08T09:00:00+05:30"),
                                        ("backend", "offline")])
def test_evidence_lineage_mismatch_rejected(field, value):
    req = parse(payload())
    args = req.arguments.model_dump()
    args[field] = value
    result = make_outcome(req, evidence=EvidenceReference(**args, artifact_sha256="b" * 64))
    with pytest.raises(ToolContractError, match="lineage mismatch"):
        verify_outcome_binding(req, result)


@pytest.mark.parametrize("changes", [{"request_id": "other"}, {"tool": "get_journey"}])
def test_response_correlation_mismatch_rejected(changes):
    req = parse(payload())
    with pytest.raises(ToolContractError, match="correlation mismatch"):
        verify_outcome_binding(req, make_outcome(req, **changes))


def test_constructed_invalid_outcome_rejected():
    req = parse(payload())
    result = make_outcome(req).model_copy(update={"evidence": None})
    with pytest.raises(ToolContractError):
        verify_outcome_binding(req, result)
