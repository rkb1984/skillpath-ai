import copy
import json
import os
from pathlib import Path
import pytest
from src.features.publication import canonical, digest
from src.planning.contracts import PlanningInput
from src.planning.recommender import Recommendation, recommend
from src.planning.evaluation import build_evaluation, EvaluationError
from src.planning.inputs import load_planning_input
from test_planning_inputs import context, run
from test_learning_recommender import example


def build(d):
    p = PlanningInput(canonical(d))
    return build_evaluation(p, recommend(p))


def test_module_binding(context):
    d = example(context); e = build(d).as_dict()['evaluation']
    assert len(e['module_evaluations']) == 3 and e['learning_hours'] == 12
    for row in e['module_evaluations']:
        r = next(r for r in d['rubrics'] if r['module_id']==row['module_id'])
        assert row['rubric']==r and row['rubric_sha256']==digest(canonical(r))
        assert row['score'] is None and row['signoff'] is None
        assert row['review_status']=='NOT_STARTED' and row['requires_learning_completion']
        assert not row['eligible_for_execution']
    assert e['unknown_effort_count']==3 and e['assessment_duration_hours'] is None
    assert e['timing_status']=='PROVISIONAL' and e['schedule_feasibility']=='NOT_EVALUATED'


def test_gate_edges(context):
    e = build(example(context)).as_dict()['evaluation']['module_evaluations']
    assert [r['prerequisite_pass_evaluation_ids'] for r in e]==[[],['MODULE:A'],['MODULE:A']]
    assert all(r['gate_policy']=='HUMAN_SIGNED_PASS_REQUIRED' for r in e)
    assert [r['learning_progression_status'] for r in e]==['NO_PREREQUISITE_GATE','AWAITING_PREREQUISITE_SIGNOFF','AWAITING_PREREQUISITE_SIGNOFF']
    assert all(r['conditional_planning_allowed'] and r['reviewer_assignment_status']=='UNASSIGNED' for r in e)


def test_assess_only(context):
    p=run(context); e=build_evaluation(p,recommend(p)).as_dict()['evaluation']
    assert not e['module_evaluations'] and len(e['independent_assessments'])==1
    a=e['independent_assessments'][0]
    assert a['rubric'] is None and a['reviewer_role'] is None and a['review_status']=='DESIGN_REQUIRED'
    assert a['assessment_duration_hours'] is None and a['human_signoff_required']
    assert not a['eligible_for_execution'] and a['score'] is None and a['signoff'] is None


def test_incidental(context):
    d=example(context,edges=(),mappings={'A':{'S':3,'T':3}}); rows=d['rows']; t=rows['targets'][1]
    t['proficiency']=None; rows['competency'][1]['proficiency']=None
    rows['journey_features'][1]['development_action']='ASSESS'; rows['actions'][1]['development_action']='ASSESS'
    rows['journey_contexts'][0].update(development_count=1,assessment_count=1)
    e=build(d).as_dict()['evaluation']; a=e['independent_assessments'][0]
    assert a['incidental_selected_module_ids']==['A'] and a['rubric'] is None
    assert e['unknown_effort_count']==2


@pytest.mark.parametrize('status',['BLOCKED','NOT_FOUND'])
def test_ineligible(context,status):
    d=run(context).as_dict(); d.update(status=status,rows={},rubrics=[],rubric_content_sha256=None)
    e=build(d).as_dict()['evaluation']
    assert e['status']==status and not e['module_evaluations'] and not e['independent_assessments']
    assert e['learning_hours'] is None and e['assessment_duration_hours'] is None


def test_no_work(context):
    d=example(context,skills=('S',)); rows=d['rows']; rows['targets'][0]['proficiency']=3; rows['competency'][0]['proficiency']=3
    rows['journey_features'][0]['development_action']='NO_GAP'; rows['actions']=[]; rows['journey_contexts'][0]['development_count']=0
    e=build(d).as_dict()['evaluation']; assert e['assessment_duration_hours']==0 and e['unknown_effort_count']==0


def test_uncovered(context):
    e=build(example(context,skills=('S','T','Z'))).as_dict()['evaluation']
    assert e['coverage_status']=='PARTIAL' and len(e['module_evaluations'])==3


@pytest.mark.parametrize('mutation',['unapproved','future','wrong_snapshot','no_signoff','blank_role','blank_task','empty_criteria','negative_score','bool_score','total','duplicate_criterion','zero_threshold','high_threshold','bool_threshold'])
def test_invalid_rubric(context,mutation):
    d=example(context); r=d['rubrics'][0]
    if mutation=='unapproved': r['status']='PENDING'
    elif mutation=='future': r['effective_from']='2099-01-01'
    elif mutation=='wrong_snapshot': r['_lineage']['bronze_snapshot_id']='wrong'
    elif mutation=='no_signoff': r['human_signoff_required']=False
    elif mutation=='blank_role': r['reviewer_role']=' '
    elif mutation=='blank_task': r['practical_task']=' '
    elif mutation=='empty_criteria': r['criteria']=[]
    elif mutation=='negative_score': r['criteria'][0]['maximum_score']=-1
    elif mutation=='bool_score': r['criteria'][0]['maximum_score']=True
    elif mutation=='total': r['criteria'][0]['maximum_score']=99
    elif mutation=='duplicate_criterion': r['criteria']=[dict(criterion='Same',maximum_score=50),dict(criterion=' same ',maximum_score=50)]
    elif mutation=='zero_threshold': r['pass_threshold']=0
    elif mutation=='high_threshold': r['pass_threshold']=101
    elif mutation=='bool_threshold': r['pass_threshold']=True
    d['rubric_content_sha256']=digest(canonical(d['rubrics']))
    with pytest.raises(EvaluationError): build(d)


@pytest.mark.parametrize('mutation',['wrong_input','wrong_decision','injected_pass','wrong_version','noncanonical','missing_module','missing_assess'])
def test_forged_recommendation(context,mutation):
    p=PlanningInput(canonical(example(context))); r=recommend(p).as_dict()
    if mutation=='wrong_input': r['input_sha256']='0'*64
    elif mutation=='wrong_decision': r['decision']['learning_hours']=0
    elif mutation=='injected_pass': r['decision']['selected_modules'][0]['status']='PASSED'
    elif mutation=='wrong_version': r['contract_version']='9'
    elif mutation=='missing_module': r['decision']['selected_modules'].pop()
    elif mutation=='missing_assess':
        p=run(context); r=recommend(p).as_dict(); r['decision']['assessment_requests']=[]
    r['decision_sha256']=digest(canonical(r['decision']))
    with pytest.raises(EvaluationError): build_evaluation(p,Recommendation(canonical(r)+(b' ' if mutation=='noncanonical' else b'')))


def test_immutable_and_replay(context):
    d=example(context); e=build(d); data=e.as_dict(); data['evaluation']['module_evaluations'].clear()
    assert e.content==build(d).content and e.fingerprint==digest(e.content)
    assert e.as_dict()['evaluation_sha256']==digest(canonical(e.as_dict()['evaluation']))


def test_bad_type():
    with pytest.raises(EvaluationError): build_evaluation({}, {})


def test_capacity_noninterference(context):
    d=example(context); a=build(d).as_dict(); d['rows']['capacity']=[]; d['rows']['weekly_capacity']=[]; d['rows']['workloads']=[]
    b=build(d).as_dict(); assert a['evaluation_sha256']==b['evaluation_sha256'] and a['input_sha256']!=b['input_sha256']


def test_release_integration():
    baseline=json.loads(Path('docs/architecture/session8_recommendation_baseline.json').read_text())
    totals=[0,0]
    for row in baseline:
        jid=row['journey_id']; rid=os.environ.get('FEATURE_RELEASE_ID') or json.loads(Path('docs/architecture/session8_input_baseline.json').read_text())[0]['feature_release_id']
        p=load_planning_input(rid,jid,backend='online'); q=load_planning_input(rid,jid,backend='offline')
        assert p.content==q.content and p.fingerprint==row['input_sha256']
        r=recommend(p); assert r.fingerprint==row['recommendation_sha256'] and r.as_dict()['decision_sha256']==row['decision_sha256']
        e=build_evaluation(p,r); assert e.content==build_evaluation(q,recommend(q)).content
        v=e.as_dict()['evaluation']; assert v['status']==row['status']
        assert [m['module_id'] for m in v['module_evaluations']]==row['selected_module_order']
        assert [a['requirement']['skill_id'] for a in v['independent_assessments']]==row['assessment_skill_ids']
        totals[0]+=len(v['module_evaluations']); totals[1]+=len(v['independent_assessments'])
    assert totals==[19,3]
