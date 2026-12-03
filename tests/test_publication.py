import copy
import json
import os
import pytest
from src.features.publication import assemble, canonical, publish, verify, registry, validate_rows

CUT='2026-12-07T09:00:00+05:30'

def fixture():
    # A minimal real transformation chain, independent of DuckDB.
    from src.features.competency import build_features
    from src.features.targets import build_target_features
    from src.features.journeys import build_journey_features
    from src.features.planning import build_planning_features
    lineage={'decision_cutoff':CUT,'storage_release_id':'fixture'}
    gates=[dict(journey_id='J',employee_id='E',planning_status='READY_FOR_REVIEW')]
    c=dict(lineage=lineage,feature_version='1.0.0',half_life_days=180.0,planning_status=gates,features=build_features(['E'],['S'],[],CUT))
    formal=[dict(journey_id='J',employee_id='E',skill_id='S',target_level=3,importance_weight=2,target_role_id='R',jd_version='1',journey_type='ONBOARDING',effective_from='2026-11-01',jd_id='JD',jd_available_at=CUT)]
    t=dict(lineage=lineage,competency_feature_version='1.0.0',half_life_days=180.0,target_feature_version='1.0.0',additional_default_weight=1,**build_target_features(c['features'],gates,formal,[],CUT,{'S':'Skill'}))
    journeys=[dict(journey_id='J',employee_id='E',journey_type='ONBOARDING',target_role_id='R',jd_version='1',start_date='2026-12-07',target_date='2026-12-14')]
    j=dict(lineage=lineage,competency_feature_version='1.0.0',half_life_days=180.0,target_feature_version='1.0.0',additional_default_weight=1,journey_feature_version='1.0.0',**build_journey_features(t,journeys,[dict(employee_id='E',current_role_id='R')],[],[dict(skill_id='S',skill_name='Skill',category='AI',taxonomy_version='1')],[],[]))
    p=dict(lineage=lineage,competency_feature_version='1.0.0',half_life_days=180.0,target_feature_version='1.0.0',additional_default_weight=1,journey_feature_version='1.0.0',planning_feature_version='1.0.0',**build_planning_features(j,[dict(employee_id='E',week_number=1,week_start='2026-12-07',week_end='2026-12-13',learning_hours=6,available_at=CUT,record_version='1')],[dict(module_id='M',module_name='Module',duration_hours=4,module_version='1',rubric_id='R',status='ACTIVE')],[dict(module_id='M',skill_id='S',expected_exit_level=3)],[],[dict(module_id='M',rubric_id='R',rubric_version='1')]))
    return copy.deepcopy((c,t,j,p))

def test_publish_verify(tmp_path):
    m=publish(tmp_path,*fixture()); assert verify(tmp_path/m['feature_release_id'])==m
    assert len(m['counts'])==12 and m['counts']['weekly_capacity']==1

def test_idempotence(tmp_path):
    a=publish(tmp_path,*fixture()); b=publish(tmp_path,*fixture()); assert a==b and len(list(tmp_path.iterdir()))==1

def test_independent_roots(tmp_path):
    assert publish(tmp_path/'a',*fixture())==publish(tmp_path/'b',*fixture())

def test_changed_capacity_new_id(tmp_path):
    a=publish(tmp_path,*fixture()); f=fixture(); p=f[3]; p['enterprise_visible_capacity_hours']=7
    assert publish(tmp_path,*f)['feature_release_id']!=a['feature_release_id']

@pytest.mark.parametrize('kind',['lineage','version','duplicate','type','competency','action','weekly','workload','blocked','event'])
def test_invalid_bundle(tmp_path,kind):
    c,t,j,p=fixture()
    if kind=='lineage': p['lineage']=dict(p['lineage'],decision_cutoff='2026-12-08T09:00:00+05:30')
    elif kind=='version': p['planning_feature_version']=None; p['journey_feature_version']='2'
    elif kind=='duplicate': c['features'].append(c['features'][0])
    elif kind=='type': c['features'][0]['evidence_count']=False
    elif kind=='competency': t['target_features'][0]['proficiency']=2
    elif kind=='action': p['action_features'].clear()
    elif kind=='weekly': p['capacity_features'][0]['weekly_capacity'][0]['available_at']='2026-12-08T09:00:00+05:30'
    elif kind=='workload': p['reference_workloads'][0]['reference_workload_hours']=99
    elif kind=='blocked': j['blocked_journeys'].append(dict(journey_id='J',employee_id='E',planning_status='BLOCKED'))
    else: p['event_policy']='APPLIED'
    with pytest.raises(ValueError): publish(tmp_path,c,t,j,p)
    assert not list(tmp_path.iterdir())

@pytest.mark.parametrize('kind',['corruption','missing','extra','manifest'])
def test_verify_rejects_tampering(tmp_path,kind):
    m=publish(tmp_path,*fixture()); d=tmp_path/m['feature_release_id']
    if kind=='corruption': (d/'competency.json').write_text('[]')
    elif kind=='missing': (d/'modules.json').unlink()
    elif kind=='extra': (d/'unexpected').touch()
    else:
        m['counts']['competency']=999; (d/'manifest.json').write_bytes(canonical(m))
    with pytest.raises(ValueError): verify(d)

def test_failed_write_cleanup(tmp_path,monkeypatch):
    from pathlib import Path
    original=Path.write_bytes
    def fail(self,data):
        if self.name=='manifest.json': raise OSError('simulated failure')
        return original(self,data)
    monkeypatch.setattr(Path,'write_bytes',fail)
    with pytest.raises(OSError): publish(tmp_path,*fixture())
    assert not list(tmp_path.iterdir())

def test_release_integration(tmp_path):
    from src.features.publication_cli import build
    m=build(os.environ['STORAGE_RELEASE_ID'],tmp_path)
    assert m['counts']==dict(competency=80,targets=18,target_summaries=3,journey_features=20,journey_contexts=3,capacity=3,weekly_capacity=30,modules=25,actions=14,workloads=3,pending=2,blocked=1)
    assert m==build(os.environ['STORAGE_RELEASE_ID'],tmp_path)
