import copy
import os
import json
from pathlib import Path
import pytest
from src.features.publication import canonical,digest
from src.features.planning import graph_features
from src.planning.contracts import PlanningInput
from src.planning.recommender import recommend,RecommendationError
from src.planning.inputs import load_planning_input
from test_planning_inputs import context,run


def example(context, skills=('S','T'), edges=(('B','A'),('C','A')), mappings=None, durations=None):
    d=run(context).as_dict(); rows=d['rows']; base=rows['targets'][0]; f=rows['journey_features'][0]; a=rows['actions'][0]; c=rows['competency'][0]
    mappings=mappings or {'A':{'FOUNDATION':1},'B':{'S':3},'C':{'T':3}}
    durations=durations or {mid:4 for mid in mappings}
    mods=[dict(module_id=mid,module_name=mid,module_version='1',duration_hours=durations[mid],rubric_id='R'+mid,status='ACTIVE') for mid in mappings]
    rows['modules']=graph_features(mods,[dict(module_id=mid,skill_id=s,expected_exit_level=v) for mid,ms in mappings.items() for s,v in ms.items()],
        [dict(module_id=mid,prerequisite_module_id=p) for mid,p in edges], [dict(module_id=mid,rubric_id='R'+mid,rubric_version='1') for mid in mappings])
    prototype=d['rubrics'][0]
    d['rubrics']=[dict(prototype,module_id=mid,rubric_id='R'+mid,rubric_version='1') for mid in sorted(mappings)]
    d['rubric_content_sha256']=digest(canonical(d['rubrics']))
    for k in ('targets','journey_features','actions','competency'): rows[k]=[]
    for sid in skills:
        t=dict(copy.deepcopy(base),skill_id=sid,skill_name=sid,proficiency=1,status='OBSERVED',target_level=3)
        rows['targets'].append(t); rows['competency'].append(dict(copy.deepcopy(c),skill_id=sid,proficiency=1,status='OBSERVED'))
        rows['journey_features'].append(dict(copy.deepcopy(f),skill_id=sid,skill_name=sid,development_action='DEVELOP',target_feature=t))
        rows['actions'].append(dict(copy.deepcopy(a),skill_id=sid,skill_name=sid,development_action='DEVELOP',target_feature=t,catalog_candidate_ids=[mid for mid,ms in mappings.items() if ms.get(sid,0)>=3]))
    rows['journey_contexts'][0].update(development_count=len(skills),assessment_count=0)
    return d


def result(d): return recommend(PlanningInput(canonical(d))).as_dict()


def test_shared_prerequisite(context):
    r=result(example(context))['decision']; assert [m['module_id'] for m in r['selected_modules']]==['A','B','C']; assert r['learning_hours']==12; assert r['coverage_ratio']==1
    assert [x['incremental_hours'] for x in r['selection_steps']]==[8,4]


def test_multiskill_and_tie(context):
    d=example(context,edges=(),mappings={'B':{'S':3,'T':3},'A':{'S':3,'T':3},'C':{'S':3}})
    assert [m['module_id'] for m in result(d)['decision']['selected_modules']]==['A']


def test_prerequisite_coverage(context):
    d=example(context,edges=(('B','A'),),mappings={'A':{'S':3},'B':{'T':3}},durations={'A':4,'B':1})
    r=result(d)['decision']; assert r['selection_steps'][0]['root_module_id']=='B'; assert r['covered_skill_ids']==['S','T']


def test_uncovered(context):
    r=result(example(context,skills=('S','T','Z')))['decision']; assert r['uncovered_skill_ids']==['Z']; assert r['coverage_status']=='PARTIAL'; assert r['coverage_ratio']==2/3


def test_assess_only(context):
    r=recommend(run(context)).as_dict()['decision']; assert len(r['assessment_requests'])==1; assert not r['selected_modules']; assert r['coverage_ratio'] is None


def test_no_gap(context):
    d=example(context,skills=('S',)); rows=d['rows']; rows['targets'][0]['proficiency']=3; rows['competency'][0]['proficiency']=3; rows['journey_features'][0]['development_action']='NO_GAP'; rows['actions']=[]; rows['journey_contexts'][0]['development_count']=0
    r=result(d)['decision']; assert r['excluded_requirements']==[{'skill_id':'S','action':'NO_GAP'}]; assert r['learning_hours']==0


@pytest.mark.parametrize('status',['BLOCKED','NOT_FOUND'])
def test_ineligible(context,status):
    d=run(context).as_dict(); d.update(status=status,rows={},rubrics=[],rubric_content_sha256=None); r=result(d)['decision']; assert r['status']==status and not r['selected_modules'] and r['coverage_ratio'] is None


def test_capacity_noninterference(context):
    d=example(context); a=result(d); d['rows']['capacity']=[]; d['rows']['weekly_capacity']=[]; d['rows']['workloads']=[]
    for row in d['rows']['actions']: row.update(planning_days=0,weighted_shortfall_per_week=None)
    b=result(d); assert a['decision']==b['decision'] and a['decision_sha256']==b['decision_sha256']; assert a['input_sha256']!=b['input_sha256']


def test_permutation(context):
    d=example(context); a=result(d)
    for rows in d['rows'].values(): rows.reverse()
    assert a['decision_sha256']==result(d)['decision_sha256']


def test_immutable(context):
    r=recommend(PlanningInput(canonical(example(context)))); a=r.fingerprint; r.as_dict()['decision']['selected_modules'].clear(); assert r.fingerprint==a and r.as_dict()['decision']['selected_modules']


@pytest.mark.parametrize('mutation',['cycle','unknown_parent','closure','duration','duplicate','candidate','candidate_missing','pending','wrong_employee','wrong_action','missing_action','extra_action','unapproved','version','blocked_payload','graph_hours','mapping_duplicate','wrong_proficiency','rubric_digest','rubric_reference','bad_selection_mode'])
def test_reject(context,mutation):
    d=example(context); rows=d['rows']; m=rows['modules'][0]
    if mutation=='cycle': m['direct_prerequisite_ids']=['B']
    elif mutation=='unknown_parent': m['direct_prerequisite_ids']=['X']
    elif mutation=='closure': rows['modules'][1]['transitive_prerequisite_ids']=[]
    elif mutation=='duration': m['duration_hours']=0
    elif mutation=='duplicate': rows['modules'].append(m)
    elif mutation=='candidate': rows['actions'][0]['catalog_candidate_ids']=['C']
    elif mutation=='candidate_missing': rows['actions'][0]['catalog_candidate_ids']=[]
    elif mutation=='pending': rows['pending']=[]
    elif mutation=='wrong_employee': rows['actions'][0]['employee_id']='OTHER'
    elif mutation=='wrong_action': rows['journey_features'][0]['development_action']='ASSESS'
    elif mutation=='missing_action': rows['actions'].pop()
    elif mutation=='extra_action': rows['actions'].append(dict(rows['actions'][0],skill_id='Z'))
    elif mutation=='unapproved': rows['targets'][0]['additional_lineage']=[{'review_status':'PENDING'}]
    elif mutation=='version': d['contract_version']='2'
    elif mutation=='blocked_payload': d['status']='BLOCKED'
    elif mutation=='graph_hours': m['closure_hours']=999
    elif mutation=='mapping_duplicate': m['skill_mappings'].append(m['skill_mappings'][0])
    elif mutation=='wrong_proficiency': rows['competency'][0]['proficiency']=0
    elif mutation=='rubric_digest': d['rubric_content_sha256']='0'*64
    elif mutation=='rubric_reference': d['rubrics'][0]['rubric_version']='9'; d['rubric_content_sha256']=digest(canonical(d['rubrics']))
    elif mutation=='bad_selection_mode': d['selection_mode']='HISTORICAL'
    with pytest.raises(RecommendationError): result(d)


def test_release_integration():
    rid=os.environ['FEATURE_RELEASE_ID']
    baseline={r['journey_id']:r for r in json.loads(Path('docs/architecture/session8_input_baseline.json').read_text())}
    for jid in ('J001','J002','J003','J004','J999'):
        a=load_planning_input(rid,jid); b=load_planning_input(rid,jid,backend='offline')
        assert a==b and a.fingerprint==baseline[jid]['planning_input_sha256']
        assert a.as_dict()['rubric_content_sha256']==baseline[jid]['rubric_content_sha256']
        ra=recommend(a); rb=recommend(b); assert ra==rb
        r=ra.as_dict()['decision']; assert r['status']==a.as_dict()['status']
        if r['status']=='OK':
            rows=a.as_dict()['rows']; assert not r['uncovered_skill_ids']; assert r['coverage_ratio']==1
            assert len(r['assessment_requests'])==rows['journey_contexts'][0]['assessment_count']==1
            assert len(r['development_requirements'])==rows['journey_contexts'][0]['development_count']
            independent_check(r,rows)
            assert ra.as_dict()['input_sha256']==a.fingerprint
            # Test capacity noninterference against the actual accepted data, in memory only.
            counterfactual=a.as_dict(); counterfactual['rows']['capacity']=[]; counterfactual['rows']['weekly_capacity']=[]
            counterfactual['rows']['workloads']=[]
            for action in counterfactual['rows']['actions']: action.update(planning_days=0,weighted_shortfall_per_week=None)
            assert result(counterfactual)['decision_sha256']==ra.as_dict()['decision_sha256']
        else: assert not r['selected_modules'] and r['learning_hours'] is None and not r['assessment_requests']


def independent_check(decision,rows):
    """Recalculate decision properties using only catalog and active actions."""
    import math
    catalog={m['module_id']:m for m in rows['modules']}
    required={a['skill_id']:a['target_feature']['target_level'] for a in rows['actions'] if a['development_action']=='DEVELOP'}
    seen=set(); coverage=set(); durations=[]
    for i,chosen in enumerate(decision['selected_modules'],1):
        mid=chosen['module_id']; assert mid not in seen and chosen['sequence']==i
        m=catalog[mid]; assert set(m['direct_prerequisite_ids'])<=seen
        seen.add(mid); durations.append(m['duration_hours'])
        covered={s['skill_id'] for s in m['skill_mappings'] if s['skill_id'] in required and s['expected_exit_level']>=required[s['skill_id']]}
        assert set(chosen['covered_skill_ids'])==covered; coverage.update(covered)
    assert math.isclose(math.fsum(durations),decision['learning_hours'])
    assert set(decision['covered_skill_ids'])==coverage
    assert set(decision['uncovered_skill_ids'])==required.keys()-coverage
    assert math.isclose(math.fsum(s['incremental_hours'] for s in decision['selection_steps']),decision['learning_hours'])
    assert {a['skill_id'] for a in decision['assessment_requests']}=={a['skill_id'] for a in rows['actions'] if a['development_action']=='ASSESS'}


def test_lower_exit_level(context):
    d=example(context,skills=('S',),edges=(),mappings={'A':{'S':2}})
    r=result(d)['decision']; assert r['coverage_status']=='UNCOVERED' and r['coverage_ratio']==0
    assert r['uncovered_requirements']==[{'skill_id':'S','reason':'NO_ELIGIBLE_MODULE'}]


def test_not_required(context):
    d=example(context,skills=('S',)); rows=d['rows']; rows['targets'][0]['target_level']=0
    rows['journey_features'][0]['development_action']='NOT_REQUIRED'; rows['actions']=[]; rows['journey_contexts'][0]['development_count']=0
    assert result(d)['decision']['excluded_requirements']==[{'skill_id':'S','action':'NOT_REQUIRED'}]


def test_observed_zero(context):
    d=example(context,skills=('S',)); d['rows']['targets'][0]['proficiency']=0; d['rows']['competency'][0]['proficiency']=0
    r=result(d)['decision']; assert len(r['development_requirements'])==1 and not r['assessment_requests']


def test_incidental_assessment_not_closed(context):
    d=example(context,edges=(),mappings={'A':{'S':3,'T':3}}); rows=d['rows']; t=rows['targets'][1]
    t['proficiency']=None; rows['competency'][1]['proficiency']=None
    rows['journey_features'][1]['development_action']='ASSESS'; rows['actions'][1]['development_action']='ASSESS'
    rows['journey_contexts'][0].update(development_count=1,assessment_count=1)
    r=result(d)['decision']; assert r['covered_skill_ids']==['S']; assert r['assessment_requests'][0]['skill_id']=='T'


def test_heuristic_not_global_optimum(context):
    d=example(context,skills=('S','T','U','V'),edges=(),mappings={'A':{'S':3,'T':3},'B':{'S':3,'U':3},'C':{'T':3,'V':3}},durations={'A':3,'B':4,'C':4})
    r=result(d)['decision']; assert r['learning_hours']==11 and r['coverage_ratio']==1
    assert sum(m['duration_hours'] for m in d['rows']['modules'] if m['module_id'] in ('B','C'))==8
    independent_check(r,d['rows'])


def test_exact_fraction_tie(context):
    d=example(context,skills=('S','T'),edges=(),mappings={'A':{'S':3},'B':{'S':3,'T':3}},durations={'A':0.1,'B':0.2})
    r=result(d)['decision']; assert r['selection_steps'][0]['root_module_id']=='A' # same ratio, smaller incremental cost
    independent_check(r,d['rows'])


def test_permutation_graph_edges(context):
    d=example(context,edges=(('C','A'),('C','B')),mappings={'A':{'S':3},'B':{'FOUNDATION':1},'C':{'T':3}})
    a=result(d); d['rows']['modules'][-1]['direct_prerequisite_ids'].reverse()
    assert result(d)['decision_sha256']==a['decision_sha256']


def test_reference_is_not_a_prescription(context):
    d=example(context); a=result(d)
    for action in d['rows']['actions']: action['reference_module_id']='C'
    assert result(d)['decision_sha256']==a['decision_sha256']


def test_bad_input_type():
    with pytest.raises(RecommendationError): recommend({})


def test_output_provenance(context):
    p=PlanningInput(canonical(example(context))); r=recommend(p); data=r.as_dict()
    assert data['input_sha256']==p.fingerprint
    assert data['decision_sha256']==digest(canonical(data['decision']))
    assert r.fingerprint==digest(r.content)
    assert data['lineage']==p.as_dict()['lineage'] and data['activated_at']==p.as_dict()['activated_at']
    assert data['schedule_feasibility']=='NOT_EVALUATED' and data['assessment_hours_included'] is False
    independent_check(data['decision'],p.as_dict()['rows'])
