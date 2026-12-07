"""Trusted draft write path. Unknown commits are deliberately not retried."""
from dataclasses import dataclass
import json
from src.features.publication import canonical, digest
from src.planning.repository import PlanRepository
from .artifacts import calculate_batch, verify_batch, authorize_draft, ValidatedBatch
from .contracts import parse_workflow_request, WorkflowOutcome
from .repository import WorkflowRepository, require, sha256
from .state import RunIdentity, RunSnapshot, RunState, require_transition, bind_request
from .service import APPROVED_PIN, WorkflowInProgress


@dataclass(frozen=True, slots=True)
class DraftReceipt:
    run_key: str
    outcome: WorkflowOutcome
    business_result: dict


def _record(db, table, key, value):
    raw = canonical(value)
    db.execute(f'INSERT INTO {table} VALUES (?,?,?)', (key, raw, sha256(raw)))


def _read_record(db, table, key):
    row = db.execute(f'SELECT * FROM {table} WHERE run_key=?', (key,)).fetchone()
    require(row is not None and sha256(row['content']) == row['content_sha256'], 'Draft record missing or corrupt')
    value = json.loads(row['content'])
    require(canonical(value) == row['content'], 'Noncanonical draft record')
    return value


def _advance(repo, db, before, target, binding=None, result_hash=None):
    require_transition(before.state, target)
    existing = before.validation_binding_sha256
    require(existing is None or binding in (None, existing), 'Validation binding changed')
    after = RunSnapshot(identity=before.identity, request_binding_sha256=before.request_binding_sha256,
        state=target, version=before.version+1, validation_binding_sha256=existing or binding,
        business_result_sha256=result_hash)
    raw = repo._encode(after)
    changed = db.execute('UPDATE workflow_runs SET snapshot=?,snapshot_sha256=?,version=? WHERE run_key=? AND version=?',
        (raw,sha256(raw),after.version,before.identity.key,before.version))
    require(changed.rowcount == 1, 'Stale workflow version')
    repo._append(db,after)
    return after


def _pack(batch):
    return dict(request_sha256=batch.request_sha256, principal_sha256=batch.principal_sha256,
        outcome=batch.outcome.model_dump(mode='json'), rows=[[b.hex() for b in row] for row in batch.rows],
        binding_sha256=batch.binding_sha256)


def _unpack(value):
    return ValidatedBatch(value['request_sha256'],value['principal_sha256'],
        WorkflowOutcome.model_validate_json(json.dumps(value['outcome'])),
        tuple(tuple(bytes.fromhex(b) for b in row) for row in value['rows']),value['binding_sha256'])


def business_payload(items, drafts, command):
    scope = sorted((p.as_dict()['journey_id'],p.fingerprint) for p,_,_ in items)
    values = {d.as_dict()['schedule']['journey_id']:dict(contract_version='1.0.0',
        input=p.as_dict(),recommendation=r.as_dict(),evaluation=e.as_dict(),schedule=d.as_dict(),batch_scope=scope)
        for (p,r,e),d in zip(items,drafts)}
    eligible = {j for j,v in values.items() if v['schedule']['schedule']['status']=='OK'}
    require(set(command['parents']) == eligible, 'Expected parent coverage mismatch')
    payload = dict(operation='SAVE',content_hashes={j:digest(canonical(v)) for j,v in values.items()},
        expected_parents=command['parents'],actor=command['actor'],role=command['role'],reason=command['reason'])
    return payload,values


def verify_receipt(business, result, values, command):
    require(type(result) is dict and set(result)==set(values), 'Business result coverage mismatch')
    for j,v in values.items():
        s=v['schedule']['schedule']; r=result[j]
        if s['status'] != 'OK':
            require(r==dict(status=s['status'],revision_id=None),'Noneligible revision returned')
            continue
        require(type(r) is dict and set(r)=={'revision_id','version','parent_id','status','content_sha256'},'Invalid draft receipt')
        require(r['status']=='DRAFT' and r['parent_id']==command['parents'][j] and r['content_sha256']==digest(canonical(v)), 'Draft receipt mismatch')
        row=business.get(r['revision_id'])
        require(canonical(row['content'])==canonical(v) and row['journey_id']==j and row['creator']==command['actor']
            and row['version']==r['version'] and row['parent_id']==r['parent_id'] and row['content_sha256']==r['content_sha256'], 'Persisted draft mismatch')


class DraftService:
    def __init__(self, ledger, business, *, approved_pin=APPROVED_PIN):
        require(type(ledger) is WorkflowRepository and type(business) is PlanRepository,'Trusted repositories required')
        require(ledger.path != business.path,'Separate databases required')
        self.ledger,self.business,self.pin=ledger,business,tuple(approved_pin)

    def _start(self, identity, request, command):
        repo=self.ledger; key=identity.key
        with repo._transaction() as db:
            row=db.execute('SELECT run_key FROM workflow_runs WHERE run_key=?',(key,)).fetchone()
            if row:
                before=repo._read(db,key)
                require(before.request_binding_sha256==bind_request(identity,request) and
                    _read_record(db,'draft_commands',key)==command,'Conflicting draft request')
                return before,False
            raw=request.model_dump_json().encode()
            before=RunSnapshot(identity=identity,request_binding_sha256=bind_request(identity,request),state=RunState.REGISTERED,version=0)
            snapshot=repo._encode(before)
            db.execute('INSERT INTO workflow_runs VALUES (?,?,?,?,?,?)',(key,raw,sha256(raw),snapshot,sha256(snapshot),0))
            repo._append(db,before)
            _record(db,'draft_commands',key,command)
            return _advance(repo,db,before,RunState.RUNNING),True

    def _prepare(self, claim, command, batch, payload):
        repo=self.ledger; key=claim.identity.key
        with repo._transaction() as db:
            before=repo._read(db,key)
            require(before==claim and before.state is RunState.RUNNING,'Draft claim lost')
            require(_read_record(db,'draft_commands',key)==command,'Draft command changed')
            intent=dict(batch=_pack(batch),business_payload=payload,business_request_id='S9_SAVE_'+key)
            _record(db,'draft_intents',key,intent)
            calculated=_advance(repo,db,before,RunState.CALCULATED,binding=batch.binding_sha256)
            return _advance(repo,db,calculated,RunState.COMMIT_PENDING)

    def _finish(self, pending, result):
        repo=self.ledger; key=pending.identity.key
        with repo._transaction() as db:
            before=repo._read(db,key)
            require(before==pending,'Draft commit claim lost')
            _record(db,'draft_results',key,result)
            _advance(repo,db,before,RunState.COMPLETED,result_hash=sha256(canonical(result)))

    def _unknown(self, pending):
        repo=self.ledger; key=pending.identity.key
        with repo._transaction() as db:
            before=repo._read(db,key)
            if before==pending:
                _advance(repo,db,before,RunState.COMMIT_UNKNOWN)

    def execute(self, payload, context, *, expected_parents, reason):
        request=parse_workflow_request(payload)
        principal_hash=authorize_draft(request,context,self.pin)
        require(type(expected_parents) is dict and all(type(j) is str and (v is None or (type(v) is str and v.strip()==v and bool(v))) for j,v in expected_parents.items()),'Invalid expected parents')
        require(type(reason) is str and bool(reason) and reason.strip()==reason and len(reason)<=256,'Invalid reason')
        identity=RunIdentity(principal_id=context.principal_id,request_id=request.request_id,operation=request.operation,intent='SAVE_DRAFT')
        key=identity.key
        command=dict(principal_sha256=principal_hash,actor=context.principal_id,role=context.role.value,
            parents=dict(expected_parents),reason=reason,business_path=str(self.business.path))
        claim,created=self._start(identity,request,command)
        if not created:
            if claim.state is not RunState.COMPLETED:
                raise WorkflowInProgress('Draft run requires reconciliation')
            with self.ledger._transaction() as db:
                current=self.ledger._read(db,key)
                intent=_read_record(db,'draft_intents',key)
                result=_read_record(db,'draft_results',key)
                require(current==claim and sha256(canonical(result))==claim.business_result_sha256,'Draft result binding mismatch')
            batch=_unpack(intent['batch'])
            items,drafts=verify_batch(batch,request,context,approved_pin=self.pin)
            expected,values=business_payload(items,drafts,command)
            require(batch.binding_sha256==claim.validation_binding_sha256 and expected==intent['business_payload'] and intent['business_request_id']=='S9_SAVE_'+key,'Draft intent binding mismatch')
            verify_receipt(self.business,result,values,command)
            return DraftReceipt(key,batch.outcome,result)
        batch=calculate_batch(request.model_dump_json(),context,approved_pin=self.pin)
        items,drafts=verify_batch(batch,request,context,approved_pin=self.pin)
        expected,values=business_payload(items,drafts,command)
        pending=self._prepare(claim,command,batch,expected)
        try:
            # Revalidate exact bytes and current supplied grant before business save.
            items,drafts=verify_batch(batch,request,context,approved_pin=self.pin)
            require(business_payload(items,drafts,command)[0]==expected,'Draft payload changed')
            result=self.business.save_batch(items,drafts,request_id='S9_SAVE_'+key,
                expected_parents=command['parents'],actor=command['actor'],role=command['role'],reason=command['reason'])
            verify_receipt(self.business,result,values,command)
            self._finish(pending,result)
        except Exception:
            self._unknown(pending)
            raise
        return DraftReceipt(key,batch.outcome,result)
