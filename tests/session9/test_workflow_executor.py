import hashlib
import json
from dataclasses import dataclass

import pytest

from src.governance.principal import PrincipalContext, Purpose, Role, AgentRole
from src.orchestration.contracts import STAGES, parse_workflow_request, verify_workflow_outcome
from src.orchestration.executor import PlanningPorts, WorkflowExecutor

RELEASE = 'FEAT_' + 'a'*64
CUTOFF = '2026-12-07T09:00:00+05:30'


def payload(journeys=('J001',), backend='online'):
    return json.dumps(dict(contract_version='1.0.0', request_id='workflow-1',
        operation='CALCULATE_PLAN', mode='ON_DEMAND' if len(journeys)==1 else 'BATCH',
        inputs=[dict(journey_id=j, feature_release_id=RELEASE, decision_cutoff=CUTOFF,
                     selection_mode='SNAPSHOT_REPLAY', backend=backend) for j in journeys]))


def grant(role=Role.PLANNER, purpose=Purpose.PLANNING, scope=('J001','J002','J004','J999'),
          tools=frozenset({'get_planning_input'}), chain=()):
    return PrincipalContext('planner', role, purpose, frozenset(scope), tools, chain)


@dataclass(frozen=True)
class Artifact:
    content: bytes

    @property
    def fingerprint(self):
        return hashlib.sha256(self.content).hexdigest()

    def as_dict(self):
        return json.loads(self.content)


def artifact(value):
    return Artifact(json.dumps(value, sort_keys=True).encode())


def fixture_ports(fail=None, invalid=None):
    calls=[]
    def record(stage):
        calls.append(stage)
        if fail == stage:
            raise RuntimeError('private failure details')
    def load(rid,jid,*,backend):
        record('INPUT')
        return artifact(dict(journey_id=jid, feature_release_id=rid,
            decision_cutoff='wrong' if invalid=='INPUT' else CUTOFF,
            selection_mode='SNAPSHOT_REPLAY', status={'J004':'BLOCKED','J999':'NOT_FOUND'}.get(jid,'OK')))
    def rec(p):
        record('RECOMMENDATION')
        return artifact(dict(input_sha256='wrong' if invalid=='RECOMMENDATION' else p.fingerprint,
                             decision=dict(status=p.as_dict()['status'])))
    def ev(p,r):
        record('EVALUATION')
        return artifact(dict(evaluation=dict(status='wrong' if invalid=='EVALUATION' else p.as_dict()['status'])))
    def sched(items):
        record('SCHEDULE')
        if invalid=='SCHEDULE':
            return []
        return [artifact(dict(schedule=dict(full_feasibility='UNKNOWN' if p.as_dict()['status']=='OK'
                        else 'NOT_APPLICABLE'))) for p,r,e in items]
    def validate(items,drafts):
        record('VALIDATION')
        if invalid=='VALIDATION':
            return False
    return PlanningPorts(load,rec,ev,sched,validate),calls


@pytest.mark.parametrize('backend',['online','offline'])
@pytest.mark.parametrize('journeys',[('J001',),('J004',),('J999',),('J001','J002','J004','J999')])
def test_success(backend,journeys):
    ports,calls=fixture_ports()
    raw=payload(journeys,backend)
    outcome=WorkflowExecutor(ports).execute(raw,grant())
    assert outcome.status=='CALCULATED'
    assert outcome.completed_stages==STAGES
    assert not outcome.persisted and not outcome.execution_authorized
    assert calls==[s for s in STAGES[:3] for _ in journeys]+list(STAGES[3:])
    assert [x.status for x in outcome.results]==[{'J004':'BLOCKED','J999':'NOT_FOUND'}.get(j,'OK') for j in journeys]
    verify_workflow_outcome(parse_workflow_request(raw),outcome)


@pytest.mark.parametrize('stage',STAGES)
def test_stage_failure(stage):
    ports,calls=fixture_ports(fail=stage)
    result=WorkflowExecutor(ports).execute(payload(),grant())
    assert result.status=='ERROR' and result.failed_stage==stage
    assert result.completed_stages==STAGES[:STAGES.index(stage)]
    assert not result.results and result.validation_binding_sha256 is None
    assert 'private failure' not in result.model_dump_json()
    assert calls==list(STAGES[:STAGES.index(stage)+1])


@pytest.mark.parametrize('stage',STAGES)
def test_invalid_result(stage):
    ports,calls=fixture_ports(invalid=stage)
    result=WorkflowExecutor(ports).execute(payload(),grant())
    assert result.status=='ERROR' and result.failed_stage==stage
    assert result.error_code=='INVALID_RESULT'
    assert not result.results


@pytest.mark.parametrize('context',[None,{},grant(scope=('J001',)),grant(purpose=Purpose.EXPLANATION),
    grant(role=Role.EMPLOYEE,tools=frozenset({'get_journey'})),grant(role=Role.ADMIN,tools=frozenset()),
    grant(chain=(AgentRole.COORDINATOR,)),grant(tools=frozenset())])
def test_denied_batch_before_access(context):
    ports,calls=fixture_ports()
    result=WorkflowExecutor(ports).execute(payload(('J001','J002')),context)
    assert result.status=='DENIED' and result.error_code=='POLICY_DENIED'
    assert not calls


@pytest.mark.parametrize('raw',[None,'{}','{','[]',b'\xff'])
def test_malformed(raw):
    ports,calls=fixture_ports()
    result=WorkflowExecutor(ports).execute(raw,grant())
    assert result.error_code=='INVALID_REQUEST' and not calls


def test_repeatability():
    ports,_=fixture_ports()
    executor=WorkflowExecutor(ports)
    assert executor.execute(payload(),grant())==executor.execute(payload(),grant())
