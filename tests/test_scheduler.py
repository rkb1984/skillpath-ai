"""Finite-capacity policy and independent adversarial output validation."""
import copy
from datetime import date,timedelta
import json
import os
from pathlib import Path
import pytest
from src.features.planning import capacity_features
from src.features.publication import canonical,digest
from src.planning.contracts import PlanningInput
from src.planning.inputs import load_planning_input
from src.planning.recommender import recommend
from src.planning.evaluation import build_evaluation,EvaluationSpec
from src.planning.scheduler import ScheduleDraft,schedule_batch
from src.planning.schedule_validation import ScheduleError,minutes,validate_batch
from test_planning_inputs import context,run
from test_learning_recommender import example


def item(d):
    p=PlanningInput(canonical(d)); r=recommend(p)
    return p,r,build_evaluation(p,r)


def calendar(d, hours=(6,6), start='2026-12-07', end='2026-12-21'):
    """Recompute coherent capacity projections in disposable synthetic fixtures."""
    rows=d['rows']; j=rows['journey_contexts'][0]; j.update(start_date=start,target_date=end)
    avail=[]
    for i,h in enumerate(hours):
        a=date(2026,12,7)+timedelta(days=i*7)
        if h is not None:
            avail.append(dict(employee_id=j['employee_id'],week_number=i+1,week_start=str(a),week_end=str(a+timedelta(days=6)),learning_hours=h,available_at=d['decision_cutoff'],record_version='1'))
    rows['capacity'],_=capacity_features({j['journey_id']:j}.values(),avail,d['decision_cutoff'])
    c=rows['capacity'][0]
    rows['weekly_capacity']=[dict(w,journey_id=j['journey_id'],employee_id=j['employee_id']) for w in c['weekly_capacity']]
    return d


def result(d):
    return schedule_batch([item(d)])[0].as_dict()['schedule']


def test_serial_split(context):
    s=result(calendar(example(context)))
    assert [(a['module_id'],a['minutes'],a['within_week_sequence']) for a in s['allocations']]==[('A',240,1),('B',120,2),('B',120,1),('C',240,2)]
    assert s['required_minutes']==s['allocated_minutes']==720 and s['unallocated_minutes']==0
    assert s['full_feasibility']=='UNKNOWN' and s['learning_allocation_status']=='ALLOCATED'


def test_shortage(context):
    s=result(calendar(example(context),(5,)))
    assert s['allocated_minutes']==300 and s['unallocated_minutes']==420
    assert s['learning_allocation_status']=='UNKNOWN_CAPACITY' and s['full_feasibility']=='UNKNOWN'
    s=result(calendar(example(context),(5,),end='2026-12-14'))
    assert s['full_feasibility']=='INFEASIBLE' and s['learning_allocation_status']=='SHORTAGE'
    assert s['modules'][1]['completion_week'] is None and s['modules'][2]['first_week'] is None
    assert s['module_evaluation_milestones'][1]['earliest_learning_completion_week'] is None


def test_known_zero(context):
    s=result(calendar(example(context),(0,6)))
    assert s['weeks'][0]['capacity_status']=='OBSERVED_ZERO' and s['missing_calendar_days']==0
    assert s['allocated_minutes']==360 and s['full_feasibility']=='INFEASIBLE'
    assert all(a['week_start']=='2026-12-14' for a in s['allocations'])


def test_missing_vs_zero(context):
    s=result(calendar(example(context),(None,6)))
    assert s['missing_calendar_days']==7 and len(s['weeks'])==1
    assert s['allocated_minutes']==360 and s['full_feasibility']=='UNKNOWN'
    assert 'MISSING_CAPACITY_DAYS' in s['exceptions']


def test_partial_edges(context):
    s=result(calendar(example(context),(6,6,6),start='2026-12-09',end='2026-12-24'))
    assert [p['overlap_days'] for p in s['partial_weeks']]==[5,3]
    assert len(s['weeks'])==1 and s['allocated_minutes']==360 and s['unallocated_minutes']==360
    assert s['missing_calendar_days']==0 and s['full_feasibility']=='INFEASIBLE'
    assert 'PARTIAL_WEEKS_EXCLUDED' in s['exceptions']


def test_deadline_exclusive(context):
    s=result(calendar(example(context),(6,6),end='2026-12-14'))
    assert [w['week_start'] for w in s['weeks']]==['2026-12-07']
    assert all(a['week_start']<'2026-12-14' for a in s['allocations'])


@pytest.mark.parametrize('end',['2026-12-06','2026-12-07'])
def test_expired_or_due_today(context,end):
    s=result(calendar(example(context),(6,),end=end))
    assert not s['allocations'] and s['unallocated_minutes']==720 and s['full_feasibility']=='INFEASIBLE'


def test_fractional_effort(context):
    s=result(calendar(example(context,durations={'A':0.25,'B':1.5,'C':0.5}),(1.5,1.5)))
    assert s['required_minutes']==135 and s['allocated_minutes']==135
    assert sum(a['minutes'] for a in s['allocations'])==135


@pytest.mark.parametrize('value',[0,0.25,1.5,6])
def test_exact_minutes(value):
    assert minutes(value)==value*60


@pytest.mark.parametrize('value',[True,-1,0.01,float('inf'),float('nan'),'2',None])
def test_invalid_minutes(value):
    with pytest.raises(ScheduleError): minutes(value)


def test_nonrepresentable_duration(context):
    with pytest.raises(ScheduleError): result(calendar(example(context,durations={'A':0.01,'B':4,'C':4})))


def test_nonrepresentable_capacity(context):
    with pytest.raises(ScheduleError): result(calendar(example(context),(0.01,6)))


def test_assessment_milestones(context):
    s=result(calendar(example(context)))
    assert s['unknown_effort_count']==3 and s['assessment_duration_hours'] is None
    assert s['conditional_only'] and not s['capacity_reserved']
    assert all(m['scheduled_week'] is None and m['assessment_duration_hours'] is None and not m['eligible_for_execution'] for m in s['module_evaluation_milestones'])
    assert s['module_evaluation_milestones'][1]['prerequisite_pass_evaluation_ids']==['MODULE:A']


def test_assess_only(context):
    s=result(run(context).as_dict()); assert s['required_minutes']==0 and s['allocated_minutes']==0
    assert len(s['independent_assessments'])==1 and s['full_feasibility']=='UNKNOWN'
    assert s['independent_assessments'][0]['review_status']=='DESIGN_REQUIRED'


def test_uncovered(context):
    s=result(calendar(example(context,skills=('S','T','Z'))))
    assert s['unallocated_minutes']==0 and s['coverage_status']=='PARTIAL' and s['full_feasibility']=='INFEASIBLE'


def test_empty_eligible(context):
    d=example(context,skills=('S',)); rows=d['rows']; rows['targets'][0]['proficiency']=3; rows['competency'][0]['proficiency']=3
    rows['journey_features'][0]['development_action']='NO_GAP'; rows['actions']=[]; rows['journey_contexts'][0]['development_count']=0
    s=result(d); assert s['required_minutes']==0 and s['assessment_duration_hours']==0 and s['full_feasibility']=='FEASIBLE'


@pytest.mark.parametrize('status',['BLOCKED','NOT_FOUND'])
def test_ineligible(context,status):
    d=run(context).as_dict(); d.update(status=status,rows={},rubrics=[],rubric_content_sha256=None)
    s=result(d); assert s['status']==status and s['allocated_minutes'] is None and not s['allocations'] and s['full_feasibility']=='NOT_APPLICABLE'


def rename(d,jid):
    old=d['journey_id']; d['journey_id']=jid
    def walk(v):
        if isinstance(v,dict):
            for k,x in v.items():
                if k=='journey_id' and x==old: v[k]=jid
                else: walk(x)
        elif isinstance(v,list):
            for x in v: walk(x)
    walk(d['rows']); return d


def test_overlap(context):
    d=calendar(example(context)); other=rename(copy.deepcopy(d),'J2')
    with pytest.raises(ScheduleError,match='Overlapping employee'): schedule_batch([item(d),item(other)])


def test_touching_windows(context):
    d=calendar(example(context),(6,),end='2026-12-14'); other=calendar(rename(copy.deepcopy(d),'J2'),(None,6),start='2026-12-14',end='2026-12-21')
    items=[item(d),item(other)]; a=schedule_batch(items); b=schedule_batch(items[::-1]); assert [x.content for x in a]==[x.content for x in b[::-1]]


def test_duplicate(context):
    i=item(calendar(example(context)))
    with pytest.raises(ScheduleError,match='Duplicate journey'): schedule_batch([i,i])


def test_empty_batch():
    with pytest.raises(ScheduleError): schedule_batch([])


@pytest.mark.parametrize('mutation',['window','projection','future','overlap','subtotal','missing','cumulative','week_length','partial','deadline'])
def test_bad_calendar(context,mutation):
    d=calendar(example(context)); c=d['rows']['capacity'][0]; w=c['weekly_capacity']; projection=d['rows']['weekly_capacity']
    if mutation=='window': c['window_start']='2026-12-08'
    elif mutation=='projection': projection[0]['learning_hours']=1
    elif mutation=='future': w[0]['available_at']='2026-12-08T09:00:00+05:30'
    elif mutation=='overlap': w[1].update(week_start='2026-12-10',week_end='2026-12-16')
    elif mutation=='subtotal': c['full_bucket_capacity_hours']=999
    elif mutation=='missing': c['missing_calendar_days']=7
    elif mutation=='cumulative': w[0]['cumulative_hours']=99
    elif mutation=='week_length': w[0]['week_end']='2026-12-12'
    elif mutation=='partial': w[0].update(week_start='2026-12-06',week_end='2026-12-12')
    elif mutation=='deadline': w[1].update(week_start='2026-12-21',week_end='2026-12-27')
    if mutation!='projection': d['rows']['weekly_capacity']=[dict(x,journey_id=c['journey_id'],employee_id=c['employee_id']) for x in w]
    with pytest.raises(ScheduleError): result(d)


@pytest.mark.parametrize('mutation',['overload','precedence','missing_work','week','sequence','fake_pass','fake_duration','fake_date','false_feasible','total','duplicate','reserved','provenance','idle','scope','bool'])
def test_independent_validator(context,mutation):
    i=item(calendar(example(context))); d=schedule_batch([i])[0].as_dict(); s=d['schedule']; a=s['allocations']
    if mutation=='overload': a[0]['minutes']+=1
    elif mutation=='precedence': a[0]['module_id']='B'
    elif mutation=='missing_work': a.pop()
    elif mutation=='week': a[0]['week_start']='2026-12-21'
    elif mutation=='sequence': a[0]['within_week_sequence']=2
    elif mutation=='fake_pass': s['module_evaluation_milestones'][0]['review_status']='PASS'
    elif mutation=='fake_duration': s['assessment_duration_hours']=0
    elif mutation=='fake_date': s['module_evaluation_milestones'][0]['scheduled_week']='2026-12-07'
    elif mutation=='false_feasible': s['full_feasibility']='FEASIBLE'
    elif mutation=='total': s['allocated_minutes']=0
    elif mutation=='duplicate': a.insert(1,copy.deepcopy(a[0]))
    elif mutation=='reserved': s['capacity_reserved']=True
    elif mutation=='provenance': d['input_sha256']='0'*64
    elif mutation=='idle': a[0]['minutes']-=60
    elif mutation=='scope': d['batch_scope_sha256']='0'*64
    elif mutation=='bool': a[0]['within_week_sequence']=True
    d['schedule_sha256']=digest(canonical(s))
    with pytest.raises(ScheduleError): validate_batch([i],[ScheduleDraft(canonical(d))])


def test_tampered_evaluation(context):
    p,r,e=item(calendar(example(context))); d=e.as_dict(); d['evaluation']['assessment_duration_hours']=0; d['evaluation_sha256']=digest(canonical(d['evaluation']))
    with pytest.raises(ScheduleError,match='Evaluation mismatch'): schedule_batch([(p,r,EvaluationSpec(canonical(d)))])


def test_repeatability(context):
    i=item(calendar(example(context))); a=schedule_batch([i])[0]; b=schedule_batch([i])[0]
    assert a.content==b.content; a.as_dict()['schedule']['allocations'].clear(); assert a.as_dict()['schedule']['allocations']


def test_release_integration():
    root=Path('docs/architecture'); accepted=json.loads((root/'session8_evaluation_baseline.json').read_text()); items=[]; alt=[]
    for row in accepted:
        for backend,target in [('online',items),('offline',alt)]:
            p=load_planning_input(os.environ.get('FEATURE_RELEASE_ID','FEAT_698ac7f04f6d5f3d8c79f2cdd737194a2aa9490daef23fcb0c2a2c38acf1d05d'),row['journey_id'],backend=backend)
            r=recommend(p); e=build_evaluation(p,r)
            assert p.fingerprint==row['input_sha256'] and r.fingerprint==row['recommendation_sha256'] and e.fingerprint==row['evaluation_spec_sha256']
            assert r.as_dict()['decision_sha256']==row['decision_sha256'] and e.as_dict()['evaluation_sha256']==row['evaluation_sha256'] and p.as_dict()['rubric_content_sha256']==row['rubric_content_sha256']
            target.append((p,r,e))
    drafts=schedule_batch(items); assert [d.content for d in drafts]==[d.content for d in schedule_batch(alt)]
    validate_batch(items,drafts)
    assert [(s['required_minutes'],s['allocated_minutes'],s['unallocated_minutes'],s['full_feasibility']) for s in (d.as_dict()['schedule'] for d in drafts)]==[(1440,1440,0,'UNKNOWN'),(1200,1200,0,'UNKNOWN'),(2760,2160,600,'INFEASIBLE'),(None,None,None,'NOT_APPLICABLE'),(None,None,None,'NOT_APPLICABLE')]


def test_mixed_release(context):
    d=calendar(example(context)); other=rename(copy.deepcopy(d),'J2'); other['feature_release_id']='FEAT_'+'f'*64
    with pytest.raises(ScheduleError,match='Mixed feature releases'): schedule_batch([item(d),item(other)])


def test_mixed_snapshot(context):
    d=calendar(example(context)); other=rename(copy.deepcopy(d),'J2'); other['activated_at']='2026-12-04T17:00:00+00:00'
    with pytest.raises(ScheduleError,match='Mixed snapshot context'): schedule_batch([item(d),item(other)])


def test_validator_cardinality(context):
    i=item(calendar(example(context)))
    with pytest.raises(ScheduleError,match='cardinality'): validate_batch([i],[])


def test_validator_does_not_call_allocator(context,monkeypatch):
    i=item(calendar(example(context))); drafts=schedule_batch([i])
    import src.planning.scheduler as scheduler
    monkeypatch.setattr(scheduler,'_allocate',lambda *_:pytest.fail('allocator called'))
    validate_batch([i],drafts)
