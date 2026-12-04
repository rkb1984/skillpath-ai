import os
import json
from pathlib import Path
import pytest
from src.feature_store import unified as u, offline, online
from src.features.publication import publish, canonical, registry
from test_publication import fixture


def marker(rid, cutoff='2026-12-07T03:30:00Z', activated='2026-12-04T10:00:00Z'):
    return dict(feature_release_id=rid, decision_cutoff=cutoff, activated_at=activated)


@pytest.mark.parametrize('value', ['2026-12-07', 'bad', None])
def test_naive_time(value):
    with pytest.raises(u.StoreError, match='INVALID_TIME'): u.instant(value)


def test_time_equivalence():
    assert u.instant('2026-12-07T09:00:00+05:30') == u.instant('2026-12-07T03:30:00Z')


@pytest.mark.parametrize('m', [marker('a',cutoff='2026-12-08T00:00:00Z'), marker('a',activated='2026-12-08T00:00:00Z')])
def test_future_or_late(m):
    with pytest.raises(u.StoreError, match='UNAVAILABLE_RELEASE'): u.choose([m], '2026-12-07T04:00:00Z')


def test_latest_and_tie():
    a=marker('a',cutoff='2026-12-06T00:00:00Z'); b=marker('b')
    assert u.choose([a,b], '2026-12-07T04:00:00Z') == b
    with pytest.raises(u.StoreError, match='AMBIGUOUS_RELEASE'): u.choose([a,b,marker('c')], '2026-12-07T04:00:00Z')


@pytest.mark.parametrize('name,purpose,control,code', [('bad','x',False,'UNKNOWN_FAMILY'),('pending','human review only',False,'PROHIBITED_USE'),('blocked','eligibility control',False,'PROHIBITED_USE'),('competency','employment scoring',False,'PROHIBITED_USE'),('competency','development evidence',True,'PROHIBITED_USE')])
def test_policy(name,purpose,control,code):
    with pytest.raises(u.StoreError, match=code): u.policy(name,purpose,control)


def test_no_implicit_latest(tmp_path):
    s=u.FeatureStore(*(tmp_path/n for n in ('s','o','n','a')))
    with pytest.raises(u.StoreError, match='INVALID_SELECTION'): s.open()
    with pytest.raises(u.StoreError, match='UNAVAILABLE_RELEASE'): s.open(release_id='FEAT_'+'a'*64)
    with pytest.raises(u.StoreError, match='UNAVAILABLE_RELEASE'): s.activate('FEAT_'+'a'*64)
    assert not list(s.active.iterdir())


def test_overlap(tmp_path):
    with pytest.raises(u.StoreError, match='INVALID_ROOT'): u.FeatureStore(tmp_path,tmp_path/'o',tmp_path/'n',tmp_path/'a')


@pytest.fixture
def pair(tmp_path):
    pytest.importorskip('duckdb')
    s=u.FeatureStore(*(tmp_path/n for n in ('s','o','n','a')))
    rid=publish(s.source,*fixture())['feature_release_id']
    offline.materialize(s.source/rid,s.offline)
    online.materialize(s.source/rid,s.online)
    return s,rid


def test_activation_and_pin(pair):
    s,rid=pair
    with pytest.raises(u.StoreError,match='UNAVAILABLE_RELEASE'): s.open(release_id=rid)
    m=s.activate(rid); assert s.activate(rid)==m
    for backend in ('online','offline'):
        session=s.open(release_id=rid,backend=backend)
        assert session.describe()['selection_mode']=='SNAPSHOT_REPLAY'
        assert session.point('competency',['E','S'],'development evidence')['rows'][0]['proficiency'] is None
        assert session.point('competency',['E','X'],'development evidence')['status']=='NOT_FOUND'
        assert session.control('pending',['X'],'human review only')['status']=='NOT_FOUND'
    with pytest.raises(u.StoreError,match='UNAVAILABLE_RELEASE'): s.open(release_id=rid,as_of='2020-01-01T00:00:00Z')
    assert s.open(as_of='2099-01-01T00:00:00Z').rid==rid


def test_bundle_and_scan(pair):
    s,rid=pair; s.activate(rid)
    a=s.open(release_id=rid); b=s.open(release_id=rid,backend='offline')
    assert a.journey('J','development planning only')==b.journey('J','development planning only')
    assert a.journey('missing','development planning only')['status']=='NOT_FOUND'
    assert not u.CONTROLS.intersection(a.journey('J','development planning only')['rows'])
    assert b.scan('competency','development evidence',{'employee_id':'E'})['rows']==a.point('competency',['E','S'],'development evidence')['rows']
    with pytest.raises(u.StoreError,match='INVALID_KEY'): b.scan('competency','development evidence',{'status':'UNKNOWN'})
    with pytest.raises(u.StoreError,match='INVALID_BACKEND'): a.scan('competency','development evidence')


def test_corruption_after_open(pair):
    s,rid=pair; s.activate(rid); session=s.open(release_id=rid)
    (s.online/rid/online.DB).write_bytes(b'broken')
    with pytest.raises(u.StoreError,match='CORRUPT_STORE'): session.describe()


def test_partial_pair(pair):
    s,rid=pair
    (s.online/rid).rename(s.online/'hidden')
    with pytest.raises(u.StoreError,match='UNAVAILABLE_RELEASE'): s.activate(rid)
    assert not list(s.active.iterdir())


def test_baseline_release_integration(tmp_path):
    s=u.FeatureStore(active_root=tmp_path/'active')
    rid=os.environ['FEATURE_RELEASE_ID']; s.activate(rid)
    a=s.open(release_id=rid); b=s.open(release_id=rid,backend='offline')
    assert a.describe()==b.describe()
    for k, expected in [(['EMP001','SK016'],None),(['EMP003','SK011'],0)]:
        result=a.point('competency',k,'development evidence')
        assert result==b.point('competency',k,'development evidence')
        assert result['rows'][0]['proficiency']==expected
    for j in ('J001','J002','J003'):
        assert a.journey(j,'development planning only')==b.journey(j,'development planning only')
    _, families=offline.load_source(s.source/rid)
    for row in families['blocked']:
        result=a.journey(row['journey_id'],'development planning only')
        assert result['status']=='BLOCKED' and result['rows']=={}
    for row in families['pending']:
        assert a.control('pending',[row['requirement_id']],'human review only')['rows']==[row]
