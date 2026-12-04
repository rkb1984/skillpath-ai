import copy
import json
import os
from datetime import timedelta

import pytest
from src.feature_store import audit, offline, online, unified as u
from src.features.publication import assemble, canonical, publish
from src.features.competency import estimate
from src.features.planning import build_planning_features
from test_publication import fixture, CUT
from test_competency_features import row
from test_planning_features import fixtures as planning_fixture


def competency():
    return assemble(*fixture())[0]['competency']


def test_reconciliation():
    rows = competency()
    assert audit.reconcile('competency', rows, copy.deepcopy(rows), copy.deepcopy(rows))['records'] == 1


@pytest.mark.parametrize('side', ['offline', 'online'])
@pytest.mark.parametrize('mutation', ['missing', 'extra', 'duplicate', 'null_to_zero', 'nested', 'numeric_type'])
def test_reconciliation_rejects(side, mutation):
    rows = competency()
    # A valid numeric field whose canonical integer/float representation matters.
    if mutation == 'numeric_type':
        rows[0]['freshness'] = 0
    other = copy.deepcopy(rows)
    if mutation == 'missing': other.clear()
    elif mutation == 'extra': other.append(dict(other[0], employee_id='OTHER'))
    elif mutation == 'duplicate': other.append(other[0])
    elif mutation == 'null_to_zero': other[0]['proficiency'] = 0
    elif mutation == 'nested': other[0]['evidence_lineage'] = [{'changed': True}]
    elif mutation == 'numeric_type': other[0]['freshness'] = 0.0
    with pytest.raises(ValueError):
        audit.reconcile('competency', rows, other if side == 'offline' else rows, other if side == 'online' else rows)


@pytest.mark.parametrize('changes', [dict(available_at='2026-12-07T09:00:00.000001+05:30'), dict(effective_at='2026-12-08T00:00:00Z', available_at='2026-12-08T00:00:00Z'), dict(review_status='PENDING')])
def test_evidence_noninterference(changes):
    visible = row(proficiency_level=0)
    future = row(evidence_id='OTHER', proficiency_level=5, **changes)
    assert estimate('EMP001','SK001',[visible],CUT) == estimate('EMP001','SK001',[visible,future],CUT)


def test_timezone_boundary():
    result = estimate('EMP001','SK001',[row(proficiency_level=0, available_at='2026-12-07T03:30:00Z')],CUT)
    assert result.status == 'OBSERVED' and result.proficiency == 0


def test_capacity_counterfactual():
    args = planning_fixture()
    original = copy.deepcopy(args[0])
    before = build_planning_features(*args)
    for item in args[1]: item['learning_hours'] = 0
    after = build_planning_features(*args)
    assert canonical(args[0]) == canonical(original)
    assert canonical(before['action_features']) == canonical(after['action_features'])
    assert before['capacity_features'][0]['deadline_capacity_hours'] == 12
    assert after['capacity_features'][0]['deadline_capacity_hours'] == 0
    assert before['reference_workloads'][0]['reference_slack_hours'] == -2
    assert after['reference_workloads'][0]['reference_slack_hours'] == -14


@pytest.fixture
def pair(tmp_path):
    pytest.importorskip('duckdb')
    s = u.FeatureStore(*(tmp_path/n for n in ('s','o','n','a')))
    rid = add_release(s, CUT)
    return s, rid


def add_release(s, cutoff, variant='fixture'):
    f = fixture()
    for part in f:
        part['lineage'] = dict(part['lineage'], decision_cutoff=cutoff, storage_release_id=variant)
    rid = publish(s.source,*f)['feature_release_id']
    offline.materialize(s.source/rid,s.offline)
    online.materialize(s.source/rid,s.online)
    s.activate(rid)
    return rid


def test_fixture_audit(pair):
    s,rid = pair
    before = audit.fingerprints(s,rid)
    result = audit.audit(s,rid)
    assert result['status']=='PASS' and result['registered_fields']==151
    assert result['protected_files']==34 and result['fingerprints']==before
    assert audit.fingerprints(s,rid)==before


def test_real_multiple_release_selection(pair):
    s,a = pair
    pinned = s.open(release_id=a)
    b = add_release(s,'2026-12-08T09:00:00+05:30')
    assert a != b
    boundary = max(u.instant(s._marker(b)[0]['activated_at']),u.instant('2026-12-08T09:00:00+05:30'))
    assert s.open(as_of=boundary.isoformat()).rid==b
    assert pinned.describe()['feature_release_id']==a
    c = add_release(s,'2026-12-08T09:00:00+05:30','different')
    assert c != b
    boundary=max(boundary,u.instant(s._marker(c)[0]['activated_at']))
    with pytest.raises(u.StoreError,match='AMBIGUOUS_RELEASE'): s.open(as_of=boundary.isoformat())
    assert s.open(release_id=b,as_of=boundary.isoformat()).rid==b


@pytest.mark.parametrize('field', ['pair','decision_cutoff','feature_release_id','contract_version','activated_at'])
def test_marker_tampering(pair,field):
    s,rid=pair
    path=s.active/(rid+'.json')
    marker=json.loads(path.read_bytes())
    marker[field]={'pair':{},'decision_cutoff':'2026-12-09T00:00:00Z','feature_release_id':'FEAT_'+'a'*64,'contract_version':'99','activated_at':'9999-01-01T00:00:00Z'}[field]
    path.write_bytes(canonical(marker))
    with pytest.raises(u.StoreError): s.open(release_id=rid)


def test_baseline_release_integration():
    pytest.importorskip('duckdb')
    s=u.FeatureStore(); rid=os.environ['FEATURE_RELEASE_ID']
    before=audit.fingerprints(s,rid)
    result=audit.audit(s,rid)
    assert result['total_records']==202 and result['registered_fields']==151
    assert result['protected_files']==34
    a=s.open(release_id=rid); b=s.open(release_id=rid,backend='offline')
    for j in ('J001','J002','J003','J004'):
        x=a.journey(j,'development planning only')
        assert x==b.journey(j,'development planning only')
        assert x['status']==('BLOCKED' if j=='J004' else 'OK')
        assert not u.CONTROLS.intersection(x['rows'])
    assert audit.fingerprints(s,rid)==before


def test_late_activation_actual_pair(tmp_path):
    pytest.importorskip('duckdb')
    s=u.FeatureStore(*(tmp_path/n for n in ('s','o','n','a')))
    # Shift every fixture date together; no actual release or clock is modified.
    f=json.loads(canonical(fixture()).decode().replace('2026-', '2020-'))
    rid=publish(s.source,*f)['feature_release_id']
    offline.materialize(s.source/rid,s.offline)
    online.materialize(s.source/rid,s.online)
    marker=s.activate(rid)
    activated=u.instant(marker['activated_at'])
    before=activated-timedelta(microseconds=1)
    assert u.instant(marker['decision_cutoff']) < before
    with pytest.raises(u.StoreError,match='UNAVAILABLE_RELEASE'): s.open(as_of=before.isoformat())
    assert s.open(as_of=activated.isoformat()).rid==rid


def test_pinned_marker_change(pair):
    s,rid=pair
    session=s.open(release_id=rid)
    path=s.active/(rid+'.json')
    marker=json.loads(path.read_bytes())
    marker['activated_at']=(u.instant(marker['activated_at'])-timedelta(seconds=1)).isoformat()
    path.write_bytes(canonical(marker))
    with pytest.raises(u.StoreError,match='CORRUPT_STORE'): session.describe()


def test_publication_rejects_future_lineage():
    from dataclasses import asdict
    from src.features.publication import validate
    families,meta,_=assemble(*fixture())
    observed=asdict(estimate('E','S',[row(employee_id='E',skill_id='S')],CUT))
    observed=json.loads(canonical(observed))
    observed['evidence_lineage'][0]['available_at']='2026-12-08T00:00:00Z'
    families['competency']=[observed]
    with pytest.raises(ValueError,match='Future evidence'): validate(families,meta['lineage'])
