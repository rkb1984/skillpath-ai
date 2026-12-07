"""Trusted, transaction-consistent currency projection of consumed events."""
import json
from src.features.publication import canonical, digest
from src.planning.repository import PlanRepository, require
from src.planning.operational_projection import project_revision
from src.planning.journey_projection import reconcile_journey, JourneyProjection
from src.governance.principal import PrincipalContext, Purpose, Role


class _Snapshot:
    def __init__(self, rows):
        self.rows = rows

    def get(self, revision_id):
        return self.rows[revision_id]


def project_in_transaction(repo, db, journey_id):
    """Internal helper: caller owns the repository transaction."""
    rows = {}
    for row in db.execute('''SELECT r.*,s.status FROM plan_revisions r
            LEFT JOIN plan_state s USING(revision_id)
            WHERE journey_id=? ORDER BY version''', (journey_id,)):
        value = dict(row)
        value['content'] = repo._content(row)
        previous = None
        for h in db.execute('SELECT * FROM review_history WHERE revision_id=? ORDER BY history_id', (row['revision_id'],)):
            require(h['from_status']==previous and (previous,h['to_status']) in (
                (None,'DRAFT'),('DRAFT','PENDING_REVIEW'),('PENDING_REVIEW','APPROVED'),
                ('PENDING_REVIEW','REJECTED'),('APPROVED','SUPERSEDED')), 'Review history mismatch')
            previous = h['to_status']
        require(previous is not None and previous==row['status'], 'Review state mismatch')
        rows[row['revision_id']] = value
    require(bool(rows), 'Unknown journey')
    events = []
    for record in db.execute("SELECT * FROM requests WHERE request_id LIKE 'EVENT_REPLAN:%'"):
        raw = record['request_content']; result_raw = record['result']
        require(digest(raw)==record['request_sha256'] and digest(result_raw)==record['result_sha256'], 'Event ledger corrupt')
        request, result = json.loads(raw), json.loads(result_raw)
        require(canonical(request)==raw and canonical(result)==result_raw, 'Noncanonical event ledger')
        require(request['operation']=='EVENT_REPLAN' and record['request_id']=='EVENT_REPLAN:'+request['event']['event_id'], 'Event ledger identity mismatch')
        if request['journey_id'] != journey_id:
            continue
        row = rows.get(result['revision_id'])
        require(row is not None and 'replanning' in row['content'], 'Event revision missing')
        bundle = row['content']['replanning']
        require(result['journey_id']==journey_id and result['employee_id']==row['employee_id'] and request['employee_id']==row['employee_id'] and result['content_sha256']==row['content_sha256'] and result['parent_id']==row['parent_id']==request['expected_parent'] and result['version']==row['version'] and result['status']=='DRAFT', 'Event receipt mismatch')
        require(bundle['capacity_overlay']['events']==[request['event_context']] and request['event_context']['event']==request['event'] and result['event_id']==request['event']['event_id'] and result['event_sha256']==request['event_sha256']==request['event_context']['event_sha256'], 'Event evidence mismatch')
        for field in ('baseline_schedule_sha256','capacity_overlay_sha256','work_reconciliation_sha256','replan_sha256'):
            require(request[field]==bundle[field], 'Event artifact mismatch')
        for field in ('replan_sha256','validation_sha256','timeline_diff_sha256'):
            require(result[field]==bundle[field], 'Event receipt artifact mismatch')
        events.append(result['event_id'])
    projections = [project_revision(_Snapshot(rows), rid).as_dict() for rid in rows]
    result = reconcile_journey(journey_id, projections, events).as_dict()
    result['read_consistency'] = 'SINGLE_SQLITE_TRANSACTION'
    return JourneyProjection(canonical(result))


class PlanCurrencyService:
    def __init__(self, repository):
        require(type(repository) is PlanRepository, 'Trusted repository required')
        self.repository = repository

    def read(self, journey_id, context):
        require(type(context) is PrincipalContext, 'Currency read denied')
        context.__post_init__()
        require(type(journey_id) is str and journey_id in context.journey_ids
                and context.purpose is Purpose.PLANNING and not context.agent_chain
                and context.role in (Role.PLANNER,Role.MANAGER,Role.L_AND_D), 'Currency read denied')
        with self.repository._transaction() as db:
            return project_in_transaction(self.repository, db, journey_id)
