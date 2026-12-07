"""Explicit reconciliation of durable draft intents; no blind retry."""
from dataclasses import dataclass
import json
import sqlite3

from src.features.publication import canonical
from .artifacts import authorize_draft, verify_batch
from .contracts import parse_workflow_request
from .draft_service import (DraftService, DraftReceipt, _read_record, _unpack,
                            _advance, business_payload, verify_receipt)
from .repository import require, sha256
from .state import RunIdentity, RunState, bind_request


@dataclass(frozen=True, slots=True)
class RecoveryReport:
    status: str
    receipt: DraftReceipt | None = None


def _probe(business, request_id, expected):
    """Read an atomic business request receipt. Missing row is not quiescence."""
    try:
        with business._transaction() as db:
            row = db.execute('SELECT * FROM requests WHERE request_id=?', (request_id,)).fetchone()
            if row is None:
                return 'ABSENT', None
            a, b = row['request_content'], row['result']
            if sha256(a) != row['request_sha256'] or sha256(b) != row['result_sha256']:
                return 'UNKNOWN', None
            request, result = json.loads(a), json.loads(b)
            if canonical(request) != a or canonical(result) != b:
                return 'UNKNOWN', None
            if a != canonical(expected):
                return 'CONFLICT', None
            return 'COMMITTED', result
    except Exception:
        return 'UNKNOWN', None


def reconcile(app, payload, context, *, expected_parents, reason,
              retry_absent=False, quiescent=False):
    """Trusted operator entry point. Quiescence is externally established,
    not inferred from a timeout or a missing request row. No model access.
    """
    require(type(app) is DraftService, 'Trusted draft service required')
    require(type(retry_absent) is bool and type(quiescent) is bool, 'Invalid recovery flags')
    require(not retry_absent or quiescent, 'Retry requires externally verified quiescence')
    request = parse_workflow_request(payload)
    principal_hash = authorize_draft(request, context, app.pin)
    identity = RunIdentity(principal_id=context.principal_id, request_id=request.request_id,
                           operation=request.operation, intent='SAVE_DRAFT')
    key = identity.key
    require(type(expected_parents) is dict and type(reason) is str, 'Invalid recovery command')
    command = dict(principal_sha256=principal_hash, actor=context.principal_id,
                   role=context.role.value, parents=dict(expected_parents), reason=reason,
                   business_path=str(app.business.path))
    repo = app.ledger
    with repo._transaction() as db:
        before = repo._read(db, key)
        require(before.request_binding_sha256 == bind_request(identity, request)
                and _read_record(db, 'draft_commands', key) == command, 'Conflicting draft request')
        if before.state not in (RunState.COMMIT_PENDING, RunState.COMMIT_UNKNOWN, RunState.COMPLETED):
            return RecoveryReport('CONFLICT' if before.state is RunState.CONFLICT else 'UNKNOWN')
        intent = _read_record(db, 'draft_intents', key)
        if before.state is RunState.COMPLETED:
            saved = _read_record(db, 'draft_results', key)
            require(sha256(canonical(saved)) == before.business_result_sha256, 'Draft result binding mismatch')
        else:
            saved = None
    batch = _unpack(intent['batch'])
    items, drafts = verify_batch(batch, request, context, approved_pin=app.pin)
    expected, values = business_payload(items, drafts, command)
    rid = 'S9_SAVE_' + key
    require(batch.binding_sha256 == before.validation_binding_sha256
            and expected == intent['business_payload'] and rid == intent['business_request_id'],
            'Draft intent binding mismatch')
    status, result = _probe(app.business, rid, expected)
    if status == 'COMMITTED':
        try:
            verify_receipt(app.business, result, values, command)
        except Exception:
            return RecoveryReport('UNKNOWN')
        if saved is not None:
            require(saved == result, 'Business receipt differs from durable result')
        else:
            # The original worker may have completed in the meantime.
            with repo._transaction() as db:
                current = repo._read(db, key)
                if current.state is RunState.COMPLETED:
                    existing = _read_record(db, 'draft_results', key)
                    require(existing == result and sha256(canonical(existing)) == current.business_result_sha256,
                            'Concurrent receipt mismatch')
                elif current == before:
                    from .draft_service import _record
                    _record(db, 'draft_results', key, result)
                    _advance(repo, db, current, RunState.COMPLETED, result_hash=sha256(canonical(result)))
                else:
                    return RecoveryReport('UNKNOWN')
        return RecoveryReport('COMMITTED', DraftReceipt(key, batch.outcome, result))
    if before.state is RunState.COMPLETED:
        return RecoveryReport('UNKNOWN')
    if status == 'CONFLICT':
        # Do not mutate an actively executing claim without quiescence.
        if quiescent:
            with repo._transaction() as db:
                current = repo._read(db, key)
                if current == before:
                    _advance(repo, db, current, RunState.CONFLICT)
        return RecoveryReport('CONFLICT')
    if status != 'ABSENT' or not quiescent:
        return RecoveryReport('UNKNOWN')
    if not retry_absent:
        return RecoveryReport('ABSENT')
    # Explicit operator-controlled retry. Same immutable payload and stable
    # business request ID; never issue a fresh revision identity on retry.
    with repo._transaction() as db:
        current = repo._read(db, key)
        if current != before:
            return RecoveryReport('UNKNOWN')
        if current.state is RunState.COMMIT_PENDING:
            current = _advance(repo, db, current, RunState.COMMIT_UNKNOWN)
        pending = _advance(repo, db, current, RunState.COMMIT_PENDING)
    try:
        items, drafts = verify_batch(batch, request, context, approved_pin=app.pin)
        require(business_payload(items, drafts, command)[0] == expected, 'Draft payload changed')
        result = app.business.save_batch(items, drafts, request_id=rid,
            expected_parents=command['parents'], actor=command['actor'],
            role=command['role'], reason=command['reason'])
        verify_receipt(app.business, result, values, command)
        app._finish(pending, result)
    except Exception:
        app._unknown(pending)
        return RecoveryReport('UNKNOWN')
    return RecoveryReport('COMMITTED', DraftReceipt(key, batch.outcome, result))
