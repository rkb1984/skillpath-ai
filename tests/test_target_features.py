import os
import pytest
from src.features.targets import build_target_features

CUTOFF='2026-12-07T09:00:00+05:30'


def fixture():
    current=[dict(employee_id='E',skill_id=s,proficiency=p,evidence_confidence=None if p is None else .9,
                  freshness=None if p is None else 1.,evidence_ids=(),evidence_lineage=()) for s,p in [('A',2),('B',None),('C',0),('D',5)]]
    gates=[dict(journey_id='J',employee_id='E',planning_status='READY_FOR_REVIEW')]
    formal=[dict(journey_id='J',employee_id='E',skill_id=s,target_level=4,importance_weight=w,
                 target_role_id='R',jd_version='1.0',journey_type='ONBOARDING',effective_from='2026-11-01',jd_id='JD1',jd_available_at=CUTOFF) for s,w in [('A',2),('B',1)]]
    return current,gates,formal


def extra(**changes):
    return dict(dict(requirement_id='R1',employee_id='E',journey_id='J',skill_id='C',required_level=3,
                     source_id='DOC',record_version='1',requirement_type='WEEK1_UNSAID',review_status='APPROVED',
                     effective_at=CUTOFF,available_at=CUTOFF),**changes)


def calc(extras=(),modify=None):
    c,g,f=fixture()
    if modify: modify(c,g,f)
    return build_target_features(c,g,f,extras,CUTOFF,{s:s for s in 'ABCD'})


def test_bounds_and_unknown():
    r=calc(); a,b=r['target_features']; s=r['journey_summaries'][0]
    assert a['gap']==2 and a['weighted_shortfall']==1
    assert b['gap'] is None and b['status']=='ASSESSMENT_REQUIRED'
    assert s['weighted_coverage']==pytest.approx(2/3)
    assert s['attainment_lower']==pytest.approx(1/3)
    assert s['attainment_upper']==pytest.approx(2/3)
    assert s['complete_evidence_attainment'] is None


def test_approved_new_and_zero():
    r=calc([extra()]); c=r['target_features'][2]
    assert c['proficiency']==0 and c['gap']==3 and c['status']=='DEVELOPMENT_GAP'
    assert c['importance_weight']==1 and c['formal_target'] is None
    assert c['additional_lineage'][0]['source_id']=='DOC'


@pytest.mark.parametrize('required,expected',[(5,5),(2,4)])
def test_overlap(required,expected):
    a=calc([extra(skill_id='A',required_level=required)])['target_features'][0]
    assert a['target_level']==expected and a['importance_weight']==2 and a['formal_target']==4


def test_pending_noninterference():
    a=calc(); b=calc([extra(review_status='PENDING')]); assert len(b['pending_requirements'])==1
    assert a['target_features']==b['target_features'] and a['journey_summaries']==b['journey_summaries']


def test_future_noninterference():
    assert calc()==calc([extra(available_at='2026-12-07T09:00:01+05:30')])


def test_blocked():
    r=calc([extra()],lambda c,g,f:g[0].update(planning_status='BLOCKED'))
    assert not r['target_features'] and not r['journey_summaries'] and len(r['blocked_journeys'])==1


def test_no_cross_skill_compensation():
    r=calc(modify=lambda c,g,f:c[0].update(proficiency=5))
    assert r['target_features'][0]['attainment']==1
    assert r['target_features'][0]['status']=='ABOVE_TARGET'
    assert r['journey_summaries'][0]['attainment_lower']==pytest.approx(2/3)


def test_complete_coverage():
    r=calc(modify=lambda c,g,f:c[1].update(proficiency=4))['journey_summaries'][0]
    assert r['complete_evidence_attainment']==pytest.approx(2/3)
    assert r['attainment_lower']==r['attainment_upper']


def test_zero_target_excluded():
    r=calc(modify=lambda c,g,f:f[1].update(target_level=0))
    assert r['target_features'][1]['status']=='NO_POSITIVE_TARGET'
    assert r['journey_summaries'][0]['weighted_coverage']==1


def test_schedule_noninterference():
    assert calc()==calc(modify=lambda c,g,f:c[0].update(learning_hours=0,shift='ROTATIONAL',approved_leave=True))


def test_missing_formal_fails():
    with pytest.raises(ValueError,match='Missing formal'):
        calc(modify=lambda c,g,f:f.clear())


def test_duplicate_formal_fails():
    with pytest.raises(ValueError,match='Duplicate formal'):
        calc(modify=lambda c,g,f:f.append(f[0]))


def test_wrong_employee_fails():
    with pytest.raises(ValueError,match='identity mismatch'):
        calc([extra(employee_id='OTHER')])


def test_future_formal_noninterference():
    def add_future(c,g,f):
        f.append(dict(f[0],skill_id='C',effective_from='2026-12-08'))
        f.append(dict(f[0],skill_id='D',jd_available_at='2026-12-07T09:00:01+05:30'))
    assert calc()==calc(modify=add_future)


def test_multiple_approved_requirements_order_independent():
    a=extra(skill_id='A',required_level=5)
    b=extra(requirement_id='R2',skill_id='A',required_level=3)
    assert calc([a,b])==calc([b,a])
    assert len(calc([a,b])['target_features'][0]['additional_lineage'])==2


def test_release_integration():
    from src.features.target_cli import preview
    r=preview(os.environ['STORAGE_RELEASE_ID'])
    assert r['lineage']['quality_run_id']==os.environ['QUALITY_RUN_ID']
    assert len(r['target_features'])==18 and len(r['journey_summaries'])==3
    assert len(r['pending_requirements'])==2 and len(r['blocked_journeys'])==1
    assert all(x['journey_id']!='J004' for x in r['target_features'])
    assert not any(x['journey_id']=='J001' and x['skill_id']=='SK016' for x in r['target_features'])
    expected={'J001':(5,4,12,10, (2*2/3+3*3/4+3+2/3)/12),
              'J002':(6,5,14,13,(2+3*.5+3*.5+3*2/3+2/3)/14),
              'J003':(7,6,18,16,(2+2+3*2/3+3/3)/18)}
    for s in r['journey_summaries']:
        n,k,w,c,l=expected[s['journey_id']]
        assert (s['required_skills'],s['observed_skills'],s['total_weight'],s['observed_weight'])==(n,k,w,c)
        assert s['attainment_lower']==pytest.approx(l)
        assert s['attainment_upper']==pytest.approx(l+1-c/w)


def test_invalid_requirement_chronology():
    with pytest.raises(ValueError, match='chronology'):
        calc([extra(available_at='2026-12-06T09:00:00+05:30')])


def test_all_unknown_bounds():
    r=calc(modify=lambda c,g,f:c[0].update(proficiency=None))['journey_summaries'][0]
    assert r['weighted_coverage']==0 and r['attainment_lower']==0 and r['attainment_upper']==1
    assert r['complete_evidence_attainment'] is None


def test_no_positive_targets():
    def clear_targets(c,g,f):
        for row in f:
            row['target_level']=0
    s=calc(modify=clear_targets)['journey_summaries'][0]
    assert s['required_skills']==0 and s['weighted_coverage'] is None
    assert s['attainment_lower'] is None and s['attainment_upper'] is None
