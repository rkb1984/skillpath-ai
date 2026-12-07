import json
import pytest
from src.orchestration.contracts import (
    STAGES, WorkflowContractError, WorkflowOutcome, JourneyCalculation,
    parse_workflow_request, workflow_fingerprint, validation_binding,
    verify_workflow_outcome,
)
from src.tools.contracts import EvidenceReference


def payload():
    return dict(contract_version="1.0.0", request_id="run-1", mode="BATCH",
                operation="CALCULATE_PLAN", inputs=[dict(journey_id="J001",
                feature_release_id="FEAT_"+"a"*64, decision_cutoff="2026-12-07T09:00:00+05:30",
                selection_mode="SNAPSHOT_REPLAY", backend="online")])


def request(value=None):
    return parse_workflow_request(json.dumps(payload() if value is None else value))


def result(req, status="OK", feasibility="UNKNOWN"):
    return JourneyCalculation(input_evidence=EvidenceReference(**req.inputs[0].model_dump(),
                              artifact_sha256="a"*64), status=status, feasibility=feasibility,
                              recommendation_sha256="b"*64, evaluation_sha256="c"*64,
                              schedule_sha256="d"*64)


def outcome(req, **changes):
    data = dict(contract_version="1.0.0", request_id=req.request_id,
                request_sha256=workflow_fingerprint(req), status="CALCULATED",
                completed_stages=STAGES, results=(result(req),))
    data["validation_binding_sha256"] = validation_binding(data["request_sha256"], data["results"])
    data.update(changes)
    return WorkflowOutcome(**data)


@pytest.mark.parametrize("mode", ["BATCH", "ON_DEMAND"])
@pytest.mark.parametrize("backend", ["online", "offline"])
def test_request(mode, backend):
    p=payload(); p["mode"]=mode; p["inputs"][0]["backend"]=backend
    r=request(p); assert r.mode == mode and r.inputs[0].backend == backend
    assert workflow_fingerprint(r)==workflow_fingerprint(parse_workflow_request(r.model_dump_json()))


@pytest.mark.parametrize("key,value", [("role","MANAGER"),("purpose","PLANNING"),
    ("principal_id","x"),("persisted",True),("operation","APPROVE"),("mode","EVENT"),
    ("contract_version","2.0.0"),("request_id","bad\n"),("inputs",[]),("inputs",None)])
def test_invalid_request(key,value):
    p=payload(); p[key]=value
    with pytest.raises(WorkflowContractError): request(p)


@pytest.mark.parametrize("raw", [b"\xff", "{}", "[]", "null", '{"x":1,"x":2}',
                                '{"x":NaN}', "x"*8193, "\ud800"])
def test_wire(raw):
    with pytest.raises(WorkflowContractError): parse_workflow_request(raw)


@pytest.mark.parametrize("key,value", [("journey_id","J001"),("backend","offline"),
    ("feature_release_id","FEAT_"+"b"*64),("decision_cutoff","2026-12-08T09:00:00+05:30")])
def test_batch_mismatch(key,value):
    p=payload(); p["inputs"].append(dict(p["inputs"][0],journey_id="J002")); p["inputs"][1][key]=value
    with pytest.raises(WorkflowContractError): request(p)


def test_on_demand_multiple():
    p=payload(); p["mode"]="ON_DEMAND"; p["inputs"].append(dict(p["inputs"][0],journey_id="J002"))
    with pytest.raises(WorkflowContractError): request(p)


@pytest.mark.parametrize("status,feasibility", [("OK","UNKNOWN"),("OK","INFEASIBLE"),
    ("OK","FEASIBLE"),("BLOCKED","NOT_APPLICABLE"),("NOT_FOUND","NOT_APPLICABLE")])
def test_success(status,feasibility):
    r=request(); rows=(result(r,status,feasibility),)
    o=outcome(r,results=rows,validation_binding_sha256=validation_binding(workflow_fingerprint(r),rows))
    verify_workflow_outcome(r,o); assert not o.persisted and not o.execution_authorized


@pytest.mark.parametrize("n",range(5))
def test_failure(n):
    r=request(); o=outcome(r,status="ERROR",completed_stages=STAGES[:n],results=(),
                          validation_binding_sha256=None,failed_stage=STAGES[n],error_code="STAGE_FAILED")
    verify_workflow_outcome(r,o)


def test_denial():
    r=request(); o=outcome(r,status="DENIED",completed_stages=(),results=(),
                          validation_binding_sha256=None,error_code="POLICY_DENIED")
    verify_workflow_outcome(r,o)


@pytest.mark.parametrize("changes", [dict(persisted=True),dict(execution_authorized=True),dict(persisted=0),dict(execution_authorized=0),
    dict(completed_stages=STAGES[:-1]),dict(validation_binding_sha256="e"*64),
    dict(status="DENIED"),dict(results=()),dict(error_code="INTERNAL_ERROR")])
def test_bad_outcome(changes):
    with pytest.raises(ValueError): outcome(request(),**changes)


def test_correlation():
    r=request(); o=outcome(r,request_id="other")
    with pytest.raises(WorkflowContractError): verify_workflow_outcome(r,o)


def test_scope_binding():
    r=request(); p=payload(); p["inputs"][0]["journey_id"]="J002"; rows=(result(request(p)),)
    o=outcome(r,results=rows,validation_binding_sha256=validation_binding(workflow_fingerprint(r),rows))
    with pytest.raises(WorkflowContractError): verify_workflow_outcome(r,o)
