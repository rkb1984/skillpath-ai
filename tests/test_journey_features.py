import os
from copy import deepcopy
import pytest
from src.features.journeys import build_journey_features, transition

CUTOFF='2026-12-07T09:00:00+05:30'


def fixture(kind='PROMOTION'):
    def target(s, formal, resolved, p, extras=()):
        return dict(journey_id='J',employee_id='E',skill_id=s,formal_target=formal,target_level=resolved,
            formal_lineage=None if formal is None else dict(target_role_id='NEW',jd_version='1',journey_type=kind),
            additional_lineage=list(extras),proficiency=p,gap=None if p is None else max(0,resolved-p),
            status='ASSESSMENT_REQUIRED' if p is None else 'DEVELOPMENT_GAP' if p<resolved else 'MEETS_TARGET')
    base=dict(lineage=dict(decision_cutoff=CUTOFF),journey_summaries=[dict(journey_id='J',employee_id='E')],
              blocked_journeys=[dict(journey_id='BLOCK',employee_id='B')],pending_requirements=[],
              target_features=[target('A',4,4,4),target('B',3,3,None),target('C',3,3,0)])
    journeys=[dict(journey_id='J',employee_id='E',journey_type=kind,target_role_id='NEW',jd_version='1',start_date='2026-12-07',target_date='2027-01-18')]
    employees=[dict(employee_id='E',current_role_id='OLD')]
    matrix=[dict(role_id='OLD',skill_id=s,target_level=v,jd_version='1',jd_id='JDOLD',importance_weight=2,
                 effective_from='2026-11-01',jd_effective_from='2026-11-01',jd_available_at=CUTOFF) for s,v in [('A',2),('B',3),('D',3)]]
    skills=[dict(skill_id=s,skill_name=s,category='AI',taxonomy_version='1') for s in 'ABCDE']
    return base,journeys,employees,matrix,skills,[],[]


def calc(kind='PROMOTION', modify=None):
    args=fixture(kind)
    if modify: modify(*args)
    return build_journey_features(*args)


@pytest.mark.parametrize('old,new,status,delta',[(None,3,'NEW_REQUIREMENT',None),(3,None,'REMOVED_REQUIREMENT',None),
    (2,4,'INCREASED_REQUIREMENT',2),(4,2,'DECREASED_REQUIREMENT',-2),(3,3,'UNCHANGED_REQUIREMENT',0),(0,3,'INCREASED_REQUIREMENT',3)])
def test_transition(old,new,status,delta):
    assert transition(old,new)==(status,delta)


def test_role_delta_distinct_from_gap():
    a,b,c,d=calc()['journey_features']
    assert a['requirement_delta']==2 and a['target_feature']['gap']==0 and a['development_action']=='NO_GAP'
    assert b['requirement_delta']==0 and b['development_action']=='ASSESS'
    assert c['requirement_delta'] is None and c['target_feature']['gap']==3
    assert d['target_feature'] is None and d['development_action']=='NOT_REQUIRED'


def test_onboarding_no_role_only_rows():
    r=calc('ONBOARDING'); assert len(r['journey_features'])==3
    assert all(x['transition_status']=='UNCHANGED_REQUIREMENT' for x in r['journey_features'])


def test_approved_week1_delta():
    def change(b,*_):
        b['target_features'][0].update(target_level=5,additional_lineage=[dict(requirement_type='WEEK1_UNSAID',required_level=5,requirement_id='REQ')])
    r=calc('ONBOARDING',change)['journey_features'][0]
    assert r['requirement_delta']==1 and r['week1_requirement_delta']==1 and r['week1_approved_requirement_ids']==['REQ']


def test_new_approved_week1_skill():
    def change(b,*_):
        b['target_features'].append(dict(b['target_features'][0],skill_id='E',formal_target=None,formal_lineage=None,
            target_level=3,additional_lineage=[dict(requirement_type='WEEK1_UNSAID',required_level=3,requirement_id='REQ')]))
    r=calc('ONBOARDING',change)['journey_features'][-1]
    assert r['transition_status']=='NEW_REQUIREMENT' and r['week1_resolved_target']==3 and r['week1_requirement_delta'] is None


def test_pending_noninterference():
    def change(b,j,e,m,s,t,d):
        b['pending_requirements'].append(dict(journey_id='J',employee_id='E',skill_id='E',requirement_id='REQ',required_level=3))
        t.append(dict(requirement_id='REQ',requirement_type='WEEK1_UNSAID'))
    a=calc('ONBOARDING'); b=calc('ONBOARDING',change)
    assert a['journey_features']==b['journey_features'] and a['journey_contexts']==b['journey_contexts']
    assert b['pending_requirements'][0]['active_target'] is None and not b['pending_requirements'][0]['modifies_active_target']


def test_future_role_noninterference():
    def change(b,j,e,m,s,t,d):
        m.append(dict(m[0],skill_id='E',jd_available_at='2026-12-07T09:00:01+05:30'))
        m.append(dict(m[0],skill_id='E',effective_from='2026-12-08'))
        m.append(dict(m[0],skill_id='E',jd_effective_from='2026-12-08'))
    assert calc()==calc(modify=change)


def test_poc_brief_visibility_and_deadline():
    def change(b,j,e,m,s,t,d):
        doc=dict(source_id='DOC',employee_id='E',source_type='POC_BRIEF',record_version='1',effective_at=CUTOFF,available_at=CUTOFF)
        d.extend([doc,dict(doc,source_id='FUTURE',available_at='2026-12-07T09:00:01+05:30'),dict(doc,source_id='OTHER',employee_id='OTHER')])
    c=calc('POC',change)['journey_contexts'][0]
    assert c['calendar_days_to_target']==42 and [x['source_id'] for x in c['poc_brief_lineage']]==['DOC']


def test_schedule_noninterference():
    def change(b,j,e,m,s,t,d):
        e[0].update(shift_type='ROTATIONAL',learning_hours=0,approved_leave=True)
    assert calc()==calc(modify=change)


def test_missing_current_role_fails():
    with pytest.raises(ValueError,match='Missing selected'):
        calc(modify=lambda b,j,e,m,s,t,d:m.clear())


def test_duplicate_role_skill_fails():
    with pytest.raises(ValueError,match='Duplicate selected'):
        calc(modify=lambda b,j,e,m,s,t,d:m.append(m[0]))


def test_blocked_target_fails():
    with pytest.raises(ValueError,match='Ineligible'):
        calc(modify=lambda b,*_:b['target_features'].append(dict(b['target_features'][0],journey_id='BLOCK',employee_id='B')))


def test_jd_identity_fails():
    with pytest.raises(ValueError,match='JD identity'):
        calc(modify=lambda b,*_:b['target_features'][0]['formal_lineage'].update(jd_version='9'))


def test_order_independent():
    def change(b,j,e,m,s,t,d):
        b['target_features'].reverse(); m.reverse(); s.reverse()
    assert calc()==calc(modify=change)


def test_release_integration():
    from src.features.journey_cli import preview
    r=preview(os.environ['STORAGE_RELEASE_ID'])
    assert r['lineage']['quality_run_id']==os.environ['QUALITY_RUN_ID']
    assert len(r['journey_features'])==20 and len(r['journey_contexts'])==3
    assert len(r['pending_requirements'])==2 and len(r['blocked_journeys'])==1
    assert not any(x['journey_id']=='J004' for x in r['journey_features'])
    c={x['journey_id']:x for x in r['journey_contexts']}
    assert c['J001']['week1_approved_skill_count']==0
    assert c['J002']['transition_counts']==dict(NEW_REQUIREMENT=3,INCREASED_REQUIREMENT=1,UNCHANGED_REQUIREMENT=2,DECREASED_REQUIREMENT=0,REMOVED_REQUIREMENT=0)
    assert c['J003']['transition_counts']==dict(NEW_REQUIREMENT=5,INCREASED_REQUIREMENT=0,UNCHANGED_REQUIREMENT=2,DECREASED_REQUIREMENT=0,REMOVED_REQUIREMENT=2)
    assert c['J003']['calendar_days_to_target']==42
    assert [x['source_id'] for x in c['J003']['poc_brief_lineage']]==['DOC008']
