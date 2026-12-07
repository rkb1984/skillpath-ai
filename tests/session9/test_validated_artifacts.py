from dataclasses import replace
import json
from types import SimpleNamespace
import pytest
from src.governance.principal import PrincipalContext, Role, Purpose
from src.orchestration.artifacts import (calculate_batch, verify_batch, PinnedStore,
                                        ArtifactBindingError)
from src.orchestration.contracts import parse_workflow_request
from src.orchestration.service import APPROVED_PIN


def payload(backend='online', journeys=('J001','J002','J003','J004','J999')):
    return json.dumps(dict(contract_version='1.0.0',request_id='artifact-test',
        operation='CALCULATE_PLAN',mode='BATCH' if len(journeys)>1 else 'ON_DEMAND',
        inputs=[dict(journey_id=j,feature_release_id=APPROVED_PIN[0],decision_cutoff=APPROVED_PIN[1],
                     selection_mode='SNAPSHOT_REPLAY',backend=backend) for j in journeys]))


def grant(principal='planner',role=Role.PLANNER,scope=('J001','J002','J003','J004','J999')):
    return PrincipalContext(principal,role,Purpose.PLANNING,frozenset(scope),frozenset({'get_planning_input'}))


@pytest.fixture(scope='module')
def real_batch():
    return calculate_batch(payload(),grant())


def test_online_historical_batch(real_batch):
    from pathlib import Path
    baseline=json.loads(Path('docs/architecture/session8_schedule_baseline.json').read_text())
    items,drafts=verify_batch(real_batch,parse_workflow_request(payload()),grant())
    for (p,r,e),d,row in zip(items,drafts,baseline):
        assert (p.fingerprint,r.fingerprint,e.fingerprint,d.fingerprint)==tuple(row[k] for k in
            ('input_sha256','recommendation_sha256','evaluation_spec_sha256','schedule_draft_sha256'))
    assert len(items)==5
    assert [r.status for r in real_batch.outcome.results]==['OK','OK','OK','BLOCKED','NOT_FOUND']


def test_offline_parity(real_batch):
    offline=calculate_batch(payload('offline'),grant())
    assert offline.rows==real_batch.rows
    assert offline.binding_sha256!=real_batch.binding_sha256


@pytest.mark.parametrize('index',range(4))
def test_mutated_artifact(real_batch,index):
    rows=list(real_batch.rows); row=list(rows[0]); row[index]=b'{}'; rows[0]=tuple(row)
    with pytest.raises((ValueError,KeyError)):
        verify_batch(replace(real_batch,rows=tuple(rows)),parse_workflow_request(payload()),grant())


def test_principal_change(real_batch):
    with pytest.raises(ArtifactBindingError):
        verify_batch(real_batch,parse_workflow_request(payload()),grant('other'))


def test_role_change(real_batch):
    with pytest.raises(ArtifactBindingError):
        verify_batch(real_batch,parse_workflow_request(payload()),grant(role=Role.MANAGER))


def test_request_change(real_batch):
    with pytest.raises(ArtifactBindingError):
        verify_batch(real_batch,parse_workflow_request(payload('offline')),grant())


def test_wrong_binding(real_batch):
    with pytest.raises(ArtifactBindingError):
        verify_batch(replace(real_batch,binding_sha256='a'*64),parse_workflow_request(payload()),grant())


@pytest.mark.parametrize('context',[grant(scope=('J001',)),grant(role=Role.SERVICE),None])
def test_deny_before_store(context):
    class NoRead:
        def open(self,**kwargs):
            pytest.fail('Unauthorized store read')
    with pytest.raises(ArtifactBindingError):
        calculate_batch(payload(),context,store=NoRead())


@pytest.mark.parametrize('field,value',[('backend','offline'),('rid','wrong'),('mode','AS_OF'),('cutoff','wrong')])
def test_pin_before_journey(field,value):
    a=parse_workflow_request(payload()).inputs[0]
    class NoJourney:
        def journey(self,*args):
            pytest.fail('Mismatched session read')
    session=NoJourney(); session.rid=a.feature_release_id; session.backend=a.backend
    session.mode=a.selection_mode; session.marker={'decision_cutoff':a.decision_cutoff}
    if field=='cutoff': session.marker['decision_cutoff']=value
    else: setattr(session,field,value)
    store=SimpleNamespace(open=lambda **kw:session)
    with pytest.raises(ArtifactBindingError):
        PinnedStore(store,a).open(release_id=a.feature_release_id,backend=a.backend)


def test_non_none_validator_rejected(monkeypatch,real_batch):
    monkeypatch.setattr('src.orchestration.artifacts.validate_batch',lambda *args: True)
    with pytest.raises(ArtifactBindingError):
        verify_batch(real_batch,parse_workflow_request(payload()),grant())
