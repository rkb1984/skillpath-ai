"""Sequential JSON-lines event listener for the synthetic academic replay.

Trusted host supplies the database, routing and explicit replay timestamps.
The existing transactional repository owns idempotency and draft persistence.
"""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

from src.features.publication import canonical
from src.planning.repository import PlanRepository
from src.planning.scheduler import ScheduleDraft
from src.planning.events import validate_event, validate_visibility
from src.planning.capacity_overlay import build_capacity_overlay
from src.planning.work_evidence import reconcile_work
from src.planning.replanner import build_replan


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError('Invalid JSON constant')


def process_event(repo, routes, message):
    if type(message) is not dict or set(message) != {
        'event', 'received_at', 'as_of', 'work_evidence'
    }:
        raise ValueError('Invalid message envelope')
    event = validate_event(message['event'])
    parent_id = routes[event.employee_id]
    parent = repo.get(parent_id)
    if parent['employee_id'] != event.employee_id:
        raise ValueError('Route identity mismatch')
    if 'replanning' in parent['content']:
        raise ValueError('Baseline route required')
    draft = ScheduleDraft(canonical(parent['content']['schedule']))
    visible = validate_visibility(event,
        decision_cutoff=draft.as_dict()['decision_cutoff'],
        received_at=message['received_at'], as_of=message['as_of'])
    if type(message['work_evidence']) is not list:
        raise ValueError('Explicit work evidence list required')
    # Existing reconciliation accepts validated WorkEvidence objects.
    from src.planning.work_evidence import validate_work_evidence
    evidence = [validate_work_evidence(x) for x in message['work_evidence']]
    overlay = build_capacity_overlay(draft, [visible])
    work = reconcile_work(draft, evidence, as_of=message['as_of'])
    candidate = build_replan(draft, overlay, work)
    receipt = repo.consume_event(draft, overlay, work, candidate,
        expected_parent=parent_id, actor='event-listener', role='PLANNER',
        reason='Validated schedule event replay')
    stored = repo.get(receipt['revision_id'])
    if (receipt['event_id'] != event.event_id or
        receipt['parent_id'] != parent_id or
        receipt['status'] != 'DRAFT' or
        receipt['approval_granted'] is not False or
        stored['content_sha256'] != receipt['content_sha256'] or
        stored['content']['replanning']['replan_sha256'] != candidate.fingerprint):
        raise ValueError('Event receipt binding mismatch')
    return receipt


def listen(repo, routes, stream, output):
    """Process each line independently; failures are logged without raw payloads."""
    failures = 0
    for number, line in enumerate(stream, 1):
        if not line.strip():
            continue
        started = perf_counter()
        record = {'line': number, 'operation': 'EVENT_REPLAN'}
        try:
            if len(line.encode('utf-8')) > 65536:
                raise ValueError('Message too large')
            message = json.loads(line, object_pairs_hook=unique_object,
                                 parse_constant=reject_constant)
            receipt = process_event(repo, routes, message)
            record.update(status='DRAFT_RECEIPT', receipt=receipt)
        except Exception as exc:
            failures += 1
            record.update(status='FAILED_OR_UNCONFIRMED', error_type=type(exc).__name__)
        record['duration_seconds'] = round(perf_counter() - started, 6)
        print(json.dumps(record, sort_keys=True), file=output, flush=True)
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database-dir', type=Path, required=True)
    parser.add_argument('--routes', type=Path, required=True)
    args = parser.parse_args()
    if not (args.database_dir / 'operational-plans.sqlite3').is_file():
        parser.error('Existing operational database required')
    routes = json.loads(args.routes.read_text(), object_pairs_hook=unique_object)
    if type(routes) is not dict or not all(type(k) is str and type(v) is str for k,v in routes.items()):
        parser.error('Invalid trusted route map')
    return int(bool(listen(PlanRepository(args.database_dir), routes, sys.stdin, sys.stdout)))


if __name__ == '__main__':
    raise SystemExit(main())
