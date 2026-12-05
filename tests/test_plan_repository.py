"""Operational transaction, revision and governance tests using disposable SQLite."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3

import pytest
from src.features.publication import canonical, digest
from src.planning.repository import PlanRepository, RepositoryError
from src.planning.scheduler import schedule_batch, ScheduleDraft
from src.planning.schedule_validation import ScheduleError
from src.planning.inputs import load_planning_input
from src.planning.recommender import recommend
from src.planning.evaluation import build_evaluation
from test_planning_inputs import context
from test_learning_recommender import example
from test_scheduler import calendar, item, rename


@pytest.fixture
def repo(tmp_path):
    return PlanRepository(tmp_path/'operational')


@pytest.fixture
def inputs(context):
    return [item(calendar(example(context)))]


def save(repo, items, request='create', parents=None, **kwargs):
    drafts=schedule_batch(items)
    parents=parents if parents is not None else {d.as_dict()['schedule']['journey_id']:None for d in drafts if d.as_dict()['schedule']['status']=='OK'}
    return repo.save_batch(items,drafts,request_id=request,expected_parents=parents,actor='planner',reason='Development planning',**kwargs)


def review(repo,rid,action,request=None,**kwargs):
    fields=dict(actor='reviewer',role='MANAGER',reason='Reviewed development plan',acknowledge_unknown=action=='APPROVE')
    fields.update(kwargs)
    return repo.transition(rid,action=action,request_id=request or action+rid,**fields)


def first(repo,inputs):
    result=save(repo,inputs); j=next(iter(result)); return j,result[j]['revision_id']


def approve(repo,rid):
    review(repo,rid,'SUBMIT'); review(repo,rid,'APPROVE')


def count(repo,table):
    with sqlite3.connect(repo.path) as db:
        return db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]


def test_roundtrip(repo,inputs):
    j,rid=first(repo,inputs); row=repo.get(rid)
    assert row['version']==1 and row['parent_id'] is None and row['status']=='DRAFT'
    assert row['content_sha256']==digest(canonical(row['content']))
    assert canonical(row['content']['schedule'])==schedule_batch(inputs)[0].content
    assert row['content']['evaluation']['evaluation']['assessment_duration_hours'] is None
    assert len(row['history'])==1 and row['history'][0]['actor']=='planner'
    assert count(repo,'plan_modules')==3 and count(repo,'weekly_allocations')==4
    assert count(repo,'evaluation_specs')==len(row['content']['evaluation']['evaluation']['module_evaluations'])+len(row['content']['evaluation']['evaluation']['independent_assessments'])
    assert PlanRepository(repo.path.parent).get(rid)==row


def test_idempotent_save_after_approval(repo,inputs):
    a=save(repo,inputs); rid=next(iter(a.values()))['revision_id']; approve(repo,rid)
    assert save(repo,inputs)==a and count(repo,'plan_revisions')==1
    assert repo.get(rid)['status']=='APPROVED'


def test_conflicting_request(repo,inputs):
    j,rid=first(repo,inputs)
    with pytest.raises(RepositoryError,match='Conflicting'): save(repo,inputs,parents={j:rid})
    assert count(repo,'plan_revisions')==1


def test_stale_parent(repo,inputs):
    j,rid=first(repo,inputs); approve(repo,rid)
    with pytest.raises(RepositoryError,match='Stale'): save(repo,inputs,'new')
    assert count(repo,'plan_revisions')==1


def test_replacement_approval(repo,inputs):
    j,rid=first(repo,inputs); approve(repo,rid); original=repo.get(rid)
    new=save(repo,inputs,'new',{j:rid})[j]; new_id=new['revision_id']
    assert new['version']==2 and new['parent_id']==rid and new['content_sha256']==original['content_sha256']
    assert repo.get(rid)['status']=='APPROVED'
    review(repo,new_id,'SUBMIT'); assert repo.get(rid)['status']=='APPROVED'
    review(repo,new_id,'APPROVE'); assert repo.get(rid)['status']=='SUPERSEDED' and repo.get(new_id)['status']=='APPROVED'
    assert repo.get(rid)['content']==original['content']
    assert [h['to_status'] for h in repo.get(rid)['history']]==['DRAFT','PENDING_REVIEW','APPROVED','SUPERSEDED']


def test_rejection_preserves_approval(repo,inputs):
    j,rid=first(repo,inputs); approve(repo,rid)
    new=save(repo,inputs,'new',{j:rid})[j]['revision_id']; review(repo,new,'SUBMIT'); review(repo,new,'REJECT')
    assert repo.get(rid)['status']=='APPROVED' and repo.get(new)['status']=='REJECTED'
    third=save(repo,inputs,'third',{j:new})[j]; assert third['version']==3
    approve(repo,third['revision_id']); assert repo.get(rid)['status']=='SUPERSEDED' and repo.get(new)['status']=='REJECTED'


def test_unresolved_draft(repo,inputs):
    j,rid=first(repo,inputs)
    with pytest.raises(RepositoryError,match='Resolve'): save(repo,inputs,'new',{j:rid})


@pytest.mark.parametrize('action,role,actor,ack', [('APPROVE','PLANNER','reviewer',True),('APPROVE','MANAGER','planner',True),('APPROVE','MANAGER','reviewer',False),('REJECT','PLANNER','reviewer',False),('REJECT','MANAGER','planner',False),('REJECT','MANAGER','reviewer',True),('SUBMIT','MANAGER','reviewer',False),('DELETE','MANAGER','reviewer',False)])
def test_forbidden_transition(repo,inputs,action,role,actor,ack):
    _,rid=first(repo,inputs); review(repo,rid,'SUBMIT')
    with pytest.raises(RepositoryError): review(repo,rid,action,'bad',role=role,actor=actor,acknowledge_unknown=ack)
    assert repo.get(rid)['status']=='PENDING_REVIEW' and count(repo,'review_history')==2 and count(repo,'requests')==2


def test_review_replay_and_conflict(repo,inputs):
    _,rid=first(repo,inputs); a=review(repo,rid,'SUBMIT','submit'); review(repo,rid,'APPROVE')
    assert review(repo,rid,'SUBMIT','submit')==a
    with pytest.raises(RepositoryError,match='Conflicting'): review(repo,rid,'SUBMIT','submit',reason='Different')
    assert count(repo,'review_history')==3


def test_infeasible_persist_not_approve(repo,context):
    items=[item(calendar(example(context),(5,),end='2026-12-14'))]
    _,rid=first(repo,items); s=repo.get(rid)['content']['schedule']['schedule']; assert s['full_feasibility']=='INFEASIBLE'
    review(repo,rid,'SUBMIT')
    with pytest.raises(RepositoryError,match='Infeasible'): review(repo,rid,'APPROVE')
    review(repo,rid,'REJECT'); assert repo.get(rid)['status']=='REJECTED'


def test_cross_request_overlap(repo,inputs):
    first(repo,inputs); other=[item(rename(inputs[0][0].as_dict(),'J2'))]
    with pytest.raises(RepositoryError,match='Overlapping persisted'): save(repo,other,'other')
    assert count(repo,'plan_revisions')==1


def test_nonoverlapping_allowed(repo,context):
    a=calendar(example(context),(6,),end='2026-12-14'); b=calendar(rename(copy.deepcopy(a),'J2'),(None,6),start='2026-12-14',end='2026-12-21')
    first(repo,[item(a)]); save(repo,[item(b)],'other'); assert count(repo,'plan_revisions')==2


def test_rejected_releases_overlap_guard(repo,inputs):
    _,rid=first(repo,inputs); review(repo,rid,'SUBMIT'); review(repo,rid,'REJECT')
    save(repo,[item(rename(inputs[0][0].as_dict(),'J2'))],'other'); assert count(repo,'plan_revisions')==2


def test_approved_overlap_survives_rejected_replacement(repo,inputs):
    j,rid=first(repo,inputs); approve(repo,rid)
    new=save(repo,inputs,'new',{j:rid})[j]['revision_id']; review(repo,new,'SUBMIT'); review(repo,new,'REJECT')
    with pytest.raises(RepositoryError,match='Overlapping'): save(repo,[item(rename(inputs[0][0].as_dict(),'J2'))],'other')


def test_batch_rollback(repo,context):
    a=calendar(example(context),(6,),end='2026-12-14'); b=calendar(rename(copy.deepcopy(a),'Z'),(None,6),start='2026-12-14',end='2026-12-21')
    # First new row is written, second fails stale-parent check; all writes roll back.
    items=[item(a),item(b)]; j=a['journey_id']
    with pytest.raises(RepositoryError,match='Stale'): save(repo,items,parents={j:None,'Z':'missing'})
    assert all(count(repo,t)==0 for t in ('plan_revisions','plan_state','review_history','requests'))


def test_review_rollback(repo,inputs):
    j,rid=first(repo,inputs); approve(repo,rid)
    new=save(repo,inputs,'new',{j:rid})[j]['revision_id']; review(repo,new,'SUBMIT')
    with sqlite3.connect(repo.path) as db:
        db.execute("CREATE TRIGGER reject_approval BEFORE UPDATE ON plan_state WHEN NEW.status='APPROVED' BEGIN SELECT RAISE(ABORT,'injected'); END")
    with pytest.raises(sqlite3.IntegrityError,match='injected'): review(repo,new,'APPROVE')
    assert repo.get(rid)['status']=='APPROVED' and repo.get(new)['status']=='PENDING_REVIEW'
    assert len(repo.get(rid)['history'])==3


def test_concurrent_stale_parent(repo,inputs):
    j,rid=first(repo,inputs); approve(repo,rid)
    def worker(n):
        try: return save(repo,inputs,f'worker{n}',{j:rid})[j]['version']
        except RepositoryError as e: return str(e)
    with ThreadPoolExecutor(max_workers=2) as pool: outcomes=list(pool.map(worker,range(2)))
    assert sorted(map(str,outcomes))==['2','Stale expected parent'] and count(repo,'plan_revisions')==2


def test_concurrent_same_request(repo,inputs):
    with ThreadPoolExecutor(max_workers=2) as pool: a,b=list(pool.map(lambda _:save(repo,inputs),range(2)))
    assert a==b and count(repo,'plan_revisions')==1


@pytest.mark.parametrize('table',['plan_revisions','review_history','requests'])
@pytest.mark.parametrize('operation',['UPDATE','DELETE'])
def test_append_only(repo,inputs,table,operation):
    first(repo,inputs)
    with sqlite3.connect(repo.path) as db, pytest.raises(sqlite3.IntegrityError,match='Append-only'):
        db.execute(f'DELETE FROM {table}' if operation=='DELETE' else f'UPDATE {table} SET rowid=rowid')


def test_corrupt_content_detected(repo,inputs):
    _,rid=first(repo,inputs)
    with sqlite3.connect(repo.path) as db:
        db.execute('DROP TRIGGER immutable_plan_revisions_update'); db.execute("UPDATE plan_revisions SET content=x'7b7d'")
    with pytest.raises(RepositoryError,match='corrupt'): repo.get(rid)


def test_foreign_database_unchanged(tmp_path):
    path=tmp_path/'operational-plans.sqlite3'
    with sqlite3.connect(path) as db: db.execute('CREATE TABLE release_metadata(x)')
    before=path.read_bytes()
    with pytest.raises(RepositoryError,match='Foreign'): PlanRepository(tmp_path)
    assert path.read_bytes()==before


def test_symlink_rejected(tmp_path):
    target=tmp_path/'other'; target.write_bytes(b'protected'); (tmp_path/'operational-plans.sqlite3').symlink_to(target)
    with pytest.raises(RepositoryError,match='symlink'): PlanRepository(tmp_path)
    assert target.read_bytes()==b'protected'


def test_hardlink_rejected(tmp_path):
    target=tmp_path/'other'; target.write_bytes(b'protected'); os.link(target,tmp_path/'operational-plans.sqlite3')
    with pytest.raises(RepositoryError,match='separate'): PlanRepository(tmp_path)
    assert target.read_bytes()==b'protected'


def test_forged_schedule(repo,inputs):
    d=schedule_batch(inputs)[0].as_dict(); d['schedule']['full_feasibility']='FEASIBLE'; d['schedule_sha256']=digest(canonical(d['schedule']))
    with pytest.raises(ScheduleError): repo.save_batch(inputs,[ScheduleDraft(canonical(d))],request_id='bad',expected_parents={d['schedule']['journey_id']:None},actor='planner',reason='test')
    assert count(repo,'plan_revisions')==0


@pytest.mark.parametrize('status',['BLOCKED','NOT_FOUND'])
def test_noneligible(repo,inputs,status):
    d=inputs[0][0].as_dict(); d.update(status=status,rows={},rubrics=[],rubric_content_sha256=None)
    result=save(repo,[item(d)]); assert next(iter(result.values()))==dict(status=status,revision_id=None)
    assert count(repo,'plan_revisions')==0 and count(repo,'review_history')==0


def test_release_integration(tmp_path):
    root=Path('docs/architecture'); baseline=json.loads((root/'session8_schedule_baseline.json').read_text())
    rid='FEAT_698ac7f04f6d5f3d8c79f2cdd737194a2aa9490daef23fcb0c2a2c38acf1d05d'
    batches=[]
    for backend in ('online','offline'):
        items=[]
        for row in baseline:
            p=load_planning_input(rid,row['journey_id'],backend=backend); r=recommend(p); e=build_evaluation(p,r); items.append((p,r,e))
        drafts=schedule_batch(items)
        for (p,r,e),d,row in zip(items,drafts,baseline):
            assert (p.fingerprint,r.fingerprint,e.fingerprint,d.fingerprint)==tuple(row[k] for k in ('input_sha256','recommendation_sha256','evaluation_spec_sha256','schedule_draft_sha256'))
            assert d.as_dict()['schedule_sha256']==row['schedule_sha256']
        batches.append((items,drafts))
    repo=PlanRepository(tmp_path/'real'); parents={j:None for j in ('J001','J002','J003')}
    a=repo.save_batch(*batches[0],request_id='real',expected_parents=parents,actor='planner',reason='test')
    b=repo.save_batch(*batches[1],request_id='real',expected_parents=parents,actor='planner',reason='test')
    assert a==b and count(repo,'plan_revisions')==3
    assert repo.get(a['J003']['revision_id'])['content']['schedule']['schedule']['unallocated_minutes']==600


def test_state_tamper_detected(repo,inputs):
    _,rid=first(repo,inputs)
    with sqlite3.connect(repo.path) as db: db.execute("UPDATE plan_state SET status='APPROVED'")
    with pytest.raises(RepositoryError,match='Review state mismatch'): repo.get(rid)


def test_unsupported_schema(repo):
    with sqlite3.connect(repo.path) as db: db.execute('PRAGMA user_version=99')
    with pytest.raises(RepositoryError,match='unsupported'): PlanRepository(repo.path.parent)


def test_missing_file_no_silent_reset(repo,inputs):
    _,rid=first(repo,inputs); repo.path.unlink()
    with pytest.raises(sqlite3.OperationalError): repo.get(rid)
    assert not repo.path.exists()


def test_concurrent_overlap(repo,inputs):
    other=[item(rename(inputs[0][0].as_dict(),'J2'))]
    def worker(pair):
        n,batch=pair
        try: save(repo,batch,f'create{n}'); return 'saved'
        except RepositoryError as e: return str(e)
    with ThreadPoolExecutor(max_workers=2) as pool: outcomes=list(pool.map(worker,enumerate((inputs,other))))
    assert sorted(outcomes)==['Overlapping persisted employee journeys','saved'] and count(repo,'plan_revisions')==1


def test_request_scope_order_independent(repo,context):
    a=calendar(example(context),(6,),end='2026-12-14'); b=calendar(rename(copy.deepcopy(a),'J2'),(None,6),start='2026-12-14',end='2026-12-21')
    items=[item(a),item(b)]; assert save(repo,items)==save(repo,items[::-1]); assert count(repo,'plan_revisions')==2


def test_request_parent_coverage(repo,inputs):
    with pytest.raises(RepositoryError,match='Expected parent'): save(repo,inputs,parents={})


def test_foreign_key_integrity(repo,inputs):
    first(repo,inputs)
    with sqlite3.connect(repo.path) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
