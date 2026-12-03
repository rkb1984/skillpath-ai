import copy
import os
import pytest
from src.features.planning import graph_features, capacity_features, build_planning_features

CUT='2026-12-07T09:00:00+05:30'


def fixtures():
    modules=[dict(module_id=m,module_name=m,duration_hours=h,module_version='1',rubric_id='R'+m,status='ACTIVE') for m,h in [('A',2),('B',3),('C',4),('D',5)]]
    mappings=[dict(module_id=m,skill_id=m,expected_exit_level=3) for m in 'ABCD']
    edges=[dict(module_id=m,prerequisite_module_id=p) for m,p in [('B','A'),('C','A'),('D','B'),('D','C')]]
    rubrics=[dict(module_id=m,rubric_id='R'+m,rubric_version='1') for m in 'ABCD']
    context=dict(journey_id='J',employee_id='E',start_date='2026-12-07',target_date='2026-12-21',target_summary={'attainment_lower':0.5})
    availability=[dict(employee_id='E',week_number=i,week_start=a,week_end=b,learning_hours=6,available_at=CUT,record_version='1') for i,a,b in [(1,'2026-12-07','2026-12-13'),(2,'2026-12-14','2026-12-20'),(3,'2026-12-21','2026-12-27')]]
    features=[dict(journey_id='J',employee_id='E',skill_id=s,skill_name=s,development_action=act,target_feature=dict(target_level=3,weighted_shortfall=w)) for s,act,w in [('D','DEVELOP',2),('C','ASSESS',None)]]
    base=dict(lineage=dict(decision_cutoff=CUT),journey_contexts=[context],journey_features=features,blocked_journeys=[dict(journey_id='BLOCK')],pending_requirements=[])
    return base,availability,modules,mappings,edges,rubrics


def test_diamond_closure():
    r=graph_features(*fixtures()[2:])[-1]
    assert r['prerequisite_depth']==2 and r['closure_hours']==14
    assert r['prerequisite_hours']==9 and r['critical_path_hours']==11
    assert r['prerequisite_order']==list('ABCD')


def test_root():
    r=graph_features(*fixtures()[2:])[0]
    assert r['prerequisite_depth']==0 and r['closure_hours']==r['critical_path_hours']==2


@pytest.mark.parametrize('kind',['cycle','unknown','duplicate','inactive','rubric','duration','mapping'])
def test_invalid_graph(kind):
    _,_,m,s,e,r=fixtures()
    if kind=='cycle': e.append(dict(module_id='A',prerequisite_module_id='D'))
    elif kind=='unknown': e[0]['prerequisite_module_id']='X'
    elif kind=='duplicate': e.append(e[0])
    elif kind=='inactive': m[0]['status']='INACTIVE'
    elif kind=='rubric': r.pop()
    elif kind=='duration': m[0]['duration_hours']=0
    else: s.pop()
    with pytest.raises(ValueError): graph_features(m,s,e,r)


def test_deadline_exclusive_and_cumulative():
    b,a,*_=fixtures(); r,total=capacity_features(b['journey_contexts'],a,CUT)
    assert total==18 and r[0]['deadline_capacity_hours']==12
    assert [x['cumulative_hours'] for x in r[0]['weekly_capacity']]==[6,12]


def test_future_availability_is_unknown_not_zero():
    b,a,*_=fixtures(); a[1]['available_at']='2026-12-07T09:00:01+05:30'
    r,total=capacity_features(b['journey_contexts'],a,CUT)
    assert total==12 and r[0]['deadline_capacity_hours'] is None and r[0]['missing_calendar_days']==7


def test_partial_week_no_proration():
    b,a,*_=fixtures(); b['journey_contexts'][0]['target_date']='2026-12-18'
    r,_=capacity_features(b['journey_contexts'],a,CUT)
    assert r[0]['deadline_capacity_hours'] is None and r[0]['full_bucket_capacity_hours']==6
    assert r[0]['partial_weeks'][0]['overlap_days']==4


def test_zero_capacity_observed():
    b,a,*_=fixtures()
    for row in a: row['learning_hours']=0
    r,_=capacity_features(b['journey_contexts'],a,CUT)
    assert r[0]['deadline_capacity_hours']==0 and r[0]['calendar_complete']


def test_overlap_rejected():
    b,a,*_=fixtures(); a[1].update(week_start='2026-12-08',week_end='2026-12-14')
    with pytest.raises(ValueError,match='Overlapping'): capacity_features(b['journey_contexts'],a,CUT)


def test_past_due():
    b,a,*_=fixtures(); b['journey_contexts'][0]['target_date']='2026-12-06'
    r,_=capacity_features(b['journey_contexts'],a,CUT)
    assert r[0]['deadline_state']=='PAST_DUE' and r[0]['deadline_capacity_hours']==0


def test_reference_not_assessment_plan():
    r=build_planning_features(*fixtures()); s=r['reference_workloads'][0]
    assert s['reference_workload_hours']==14 and s['reference_slack_hours']==-2
    assert s['assessment_count']==1 and not s['assessment_hours_included']
    assert s['schedule_feasibility']=='NOT_EVALUATED'
    assert r['action_features'][0]['reference_module_id'] is None


def test_uncovered_skill():
    b,a,m,s,e,r=fixtures(); s[-1]['expected_exit_level']=2
    result=build_planning_features(b,a,m,s,e,r)['reference_workloads'][0]
    assert result['uncovered_development_skills']==['D'] and result['reference_slack_hours'] is None


def test_capacity_does_not_modify_competency():
    f=fixtures(); before=copy.deepcopy(f[0]); r=build_planning_features(*f)
    for a in f[1]: a['learning_hours']=0
    s=build_planning_features(*f)
    assert r['action_features']==s['action_features'] and f[0]==before
    assert r['journey_contexts']==s['journey_contexts']


def test_order_independent():
    f=fixtures(); r=build_planning_features(*f)
    for x in f[1:]: x.reverse()
    f[0]['journey_features'].reverse()
    assert r==build_planning_features(*f)


def test_blocked_injection():
    f=fixtures(); f[0]['journey_features'][0]['journey_id']='BLOCK'
    with pytest.raises(ValueError,match='Ineligible'): build_planning_features(*f)


def test_release_integration():
    from src.features.planning_cli import preview
    r=preview(os.environ['STORAGE_RELEASE_ID'])
    assert r['lineage']['quality_run_id']==os.environ['QUALITY_RUN_ID']
    assert r['enterprise_visible_capacity_hours']==312
    assert len(r['module_features'])==25 and len(r['action_features'])==14
    assert sum(len(m['direct_prerequisite_ids']) for m in r['module_features'])==16
    assert [x['deadline_capacity_hours'] for x in r['capacity_features']]==[96,72,36]
    assert [x['reference_workload_hours'] for x in r['reference_workloads']]==[24,20,46]
    assert [x['reference_slack_hours'] for x in r['reference_workloads']]==[72,52,-10]
    assert len(r['pending_requirements'])==2 and len(r['blocked_journeys'])==1
    assert r['event_policy']=='BASELINE_ONLY_NO_EVENT_BACKLOG_READ'
