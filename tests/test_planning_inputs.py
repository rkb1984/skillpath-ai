import copy
import json
import os
import pytest
from test_publication import fixture
from src.features.publication import assemble, canonical, digest
from src.ingestion.utils import canonical_json_bytes
from src.planning.inputs import load_planning_input, resolve_catalog
from src.planning.contracts import PlanningInputError

RID='FEAT_'+'a'*64

@pytest.fixture
def context(tmp_path):
    families, meta, _ = assemble(*fixture())
    rows={k:v for k,v in families.items() if k not in ('pending','blocked')}
    module=rows['modules'][0]
    rubric=dict(module_id='M',rubric_id='R',rubric_version='1',status='APPROVED',effective_from='2026-11-01',
                practical_task='Demo',criteria=[dict(criterion='Correctness',maximum_score=100)],pass_threshold=80,
                reviewer_role='SME',human_signoff_required=True,_lineage={'bronze_snapshot_id':'SNAP_'+'d'*64})
    selection=[{k:rubric[k] for k in ('module_id','rubric_id','rubric_version')}]
    master=[dict(module_id='M',module_name=module['module_name'],module_version='1',duration_hours=4,rubric_id='R',status='ACTIVE')]
    view=[dict(module_id='M',module_name=module['module_name'],duration_hours=4,**{k:rubric[k] for k in ('rubric_id','rubric_version','pass_threshold','reviewer_role','practical_task')})]
    qid='QUALITY_'+'b'*32
    root=tmp_path/'runs'/qid; (root/'master').mkdir(parents=True)
    files={'master/rubrics.json':[rubric],'selected_versions.json':{'rubrics':selection},'master/learning_modules.json':master}
    fingerprints={}
    for path,data in files.items():
        b=canonical(data); (root/path).write_bytes(b); fingerprints[path]=digest(b)
    lineage=dict(storage_release_id='STORE_'+'c'*32,quality_run_id=qid,bronze_snapshot_id='SNAP_'+'d'*64,
        dataset_version='1.0.0',quality_version='1.0.1',storage_version='1.0.0',decision_cutoff=meta['lineage']['decision_cutoff'],
        silver_content_sha256=digest(canonical_json_bytes(fingerprints)))
    envelope=dict(feature_release_id=RID,decision_cutoff=lineage['decision_cutoff'],activated_at='2026-12-04T16:05:45+00:00',
        selection_mode='SNAPSHOT_REPLAY',as_of=None,lineage=lineage,versions=meta['versions'],family='journey',status='OK',rows=rows)
    manifest=dict(lineage,status='SUCCESS',silver_fingerprints=fingerprints)
    tables=([rubric],selection,view)
    return envelope,manifest,tables,tmp_path

class Store:
    def __init__(self,result): self.result=result
    def open(self,*,release_id,backend):
        assert release_id==RID and backend in ('online','offline'); return self
    def journey(self,journey_id,purpose):
        assert purpose=='development planning only'; return copy.deepcopy(self.result)

def run(context,backend='online'):
    envelope,manifest,tables,root=context
    return load_planning_input(RID,'J',backend=backend,store=Store(envelope),catalog=lambda lineage,modules:resolve_catalog(lineage,modules,silver_root=root,release_lookup=lambda _: (root,manifest),table_reader=lambda _:copy.deepcopy(tables)))

def test_equivalence_and_isolation(context):
    a=run(context); b=run(context,'offline'); assert a==b
    d=a.as_dict(); assert d['rubrics'][0]['pass_threshold']==80
    assert d['rows']['competency'][0]['proficiency'] is None
    d['rubrics'].clear(); assert a.as_dict()['rubrics']
    assert a.fingerprint==digest(a.content)

@pytest.mark.parametrize('status',['BLOCKED','NOT_FOUND'])
def test_ineligible(context,status):
    envelope=context[0]; envelope.update(status=status,rows={})
    result=load_planning_input(RID,'J',store=Store(envelope),catalog=lambda *_:pytest.fail('catalog called'))
    assert result.as_dict()['rows']=={} and result.as_dict()['rubric_content_sha256'] is None

@pytest.mark.parametrize('mutation',['wrong_release','version','cutoff','employee','missing_family','duplicate','future','control','blocked_payload','mixed_storage','silver_map','silver_bytes','rubric_table','selection_table','view','wrong_module','future_activation','historical','missing_silver','future_jd','action_count'])
def test_reject(context,mutation):
    e,m,t,root=context
    if mutation=='wrong_release': e['feature_release_id']='FEAT_'+'b'*64
    elif mutation=='version': e['versions']['target']='2'
    elif mutation=='cutoff': e['decision_cutoff']='2026-12-08T09:00:00+05:30'
    elif mutation=='employee': e['rows']['competency'][0]['employee_id']='OTHER'
    elif mutation=='missing_family': del e['rows']['actions']
    elif mutation=='duplicate': e['rows']['modules'].append(copy.deepcopy(e['rows']['modules'][0]))
    elif mutation=='future':
        e['rows']['weekly_capacity'][0]['available_at']='2026-12-08T09:00:00+05:30'
    elif mutation=='control': e['rows']['pending']=[]
    elif mutation=='blocked_payload': e['status']='BLOCKED'
    elif mutation=='mixed_storage': m['storage_release_id']='STORE_'+'e'*32
    elif mutation=='silver_map': m['silver_fingerprints']['master/rubrics.json']='0'*64
    elif mutation=='silver_bytes': (root/'runs'/e['lineage']['quality_run_id']/'master/rubrics.json').write_text('[]')
    elif mutation=='rubric_table': t[0][0]['pass_threshold']=99
    elif mutation=='selection_table': t[1][0]['rubric_version']='2'
    elif mutation=='view': t[2][0]['reviewer_role']='OTHER'
    elif mutation=='wrong_module': e['rows']['modules'][0]['rubric_version']='2'
    elif mutation=='future_activation': e['activated_at']='2999-01-01T00:00:00Z'
    elif mutation=='historical': e['selection_mode']='HISTORICAL'
    elif mutation=='missing_silver': (root/'runs'/e['lineage']['quality_run_id']/'master/rubrics.json').unlink()
    elif mutation=='future_jd':
        # Keep all nested projections consistent so temporal consumer check is exercised.
        target=e['rows']['targets'][0]
        target['formal_lineage']['jd_available_at']='2026-12-08T09:00:00+05:30'
        for family in ('journey_features','actions'):
            e['rows'][family][0]['target_feature']=copy.deepcopy(target)
    elif mutation=='action_count': e['rows']['journey_contexts'][0]['assessment_count']=999
    with pytest.raises(PlanningInputError): run(context)

def test_release_integration():
    rid=os.environ['FEATURE_RELEASE_ID']
    for jid in ('J001','J002','J003','J004','J999'):
        a=load_planning_input(rid,jid,backend='online')
        b=load_planning_input(rid,jid,backend='offline')
        assert a==b
        data=a.as_dict()
        assert data['status']==({'J004':'BLOCKED','J999':'NOT_FOUND'}.get(jid,'OK'))
        if data['status']=='OK':
            assert len(data['rubrics'])==25
            assert set(data['rows'])=={'competency','targets','target_summaries','journey_features','journey_contexts','capacity','weekly_capacity','modules','actions','workloads'}
            if jid in ('J001','J003'):
                skill,expected = ('SK016',None) if jid=='J001' else ('SK011',0)
                row=next(r for r in data['rows']['competency'] if r['skill_id']==skill)
                assert row['proficiency']==expected and row['status']==('UNKNOWN' if expected is None else 'OBSERVED')
        else: assert not data['rows'] and not data['rubrics']

@pytest.mark.parametrize('mutation',['future','unapproved','signoff','total','threshold','lineage'])
def test_reject_coherent_but_invalid_catalog(context,mutation):
    # Re-anchor the fixture intentionally: test business policy independently of hashes.
    e,m,t,root=context
    r=t[0][0]
    if mutation=='future': r['effective_from']='2026-12-08'
    elif mutation=='unapproved': r['status']='DRAFT'
    elif mutation=='signoff': r['human_signoff_required']=False
    elif mutation=='total': r['criteria'][0]['maximum_score']=90
    elif mutation=='threshold': r['pass_threshold']=101
    elif mutation=='lineage': r['_lineage']['bronze_snapshot_id']='SNAP_'+'0'*64
    p=root/'runs'/e['lineage']['quality_run_id']/'master/rubrics.json'
    payload=canonical(t[0]); p.write_bytes(payload)
    m['silver_fingerprints']['master/rubrics.json']=digest(payload)
    e['lineage']['silver_content_sha256']=m['silver_content_sha256']=digest(canonical_json_bytes(m['silver_fingerprints']))
    with pytest.raises(PlanningInputError): run(context)


def test_context_change(context):
    e=context[0]
    store=Store(e)
    def catalog(*_):
        store.result=copy.deepcopy(e)
        store.result['activated_at']='2026-12-04T17:00:00+00:00'
        return []
    with pytest.raises(PlanningInputError,match='Pinned context changed'):
        load_planning_input(RID,'J',store=store,catalog=catalog)


@pytest.mark.parametrize('rid',[None,'latest','../FEAT_fake'])
def test_explicit_pin_required(rid):
    with pytest.raises(PlanningInputError): load_planning_input(rid,'J')


def test_duckdb_catalog_roundtrip(context):
    duckdb=pytest.importorskip('duckdb')
    e,m,t,root=context
    # Build only a disposable fixture DB, never an authoritative release.
    with duckdb.connect(str(root/'analytics.duckdb')) as con:
        for name,rows in zip(('rubrics','selected_rubrics','active_module_rubrics'),t):
            row=rows[0]
            values=[json.dumps(v) if isinstance(v,(dict,list)) else v for v in row.values()]
            con.execute('CREATE TABLE '+name+' AS SELECT '+','.join('? AS '+k for k in row),values)
    out=resolve_catalog(e['lineage'],e['rows']['modules'],silver_root=root,release_lookup=lambda _: (root,m))
    assert out==t[0]
    with duckdb.connect(str(root/'analytics.duckdb')) as con:
        con.execute('UPDATE rubrics SET pass_threshold=99')
    with pytest.raises(PlanningInputError,match='Rubric table differs'):
        resolve_catalog(e['lineage'],e['rows']['modules'],silver_root=root,release_lookup=lambda _: (root,m))


def test_store_error_propagates(context):
    from src.feature_store.unified import StoreError
    class Broken(Store):
        def journey(self,*args): raise StoreError('CORRUPT_STORE','fixture')
    with pytest.raises(StoreError,match='CORRUPT_STORE'):
        load_planning_input(RID,'J',store=Broken(context[0]),catalog=lambda *_:pytest.fail('catalog called'))
