"""Local transactional plan revisions; approval is not execution authorization."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

from src.features.publication import canonical, digest
from .schedule_validation import validate_batch

VERSION = 1
APP_ID = 0x534B5038
ACTIVE = ('DRAFT', 'PENDING_REVIEW', 'APPROVED')


class RepositoryError(ValueError):
    """Invalid operational request or inconsistent persisted record."""


def require(ok, message):
    if not ok:
        raise RepositoryError(message)


def nonblank(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


SCHEMA = (
    """CREATE TABLE plan_revisions (
        revision_id TEXT PRIMARY KEY, journey_id TEXT NOT NULL, employee_id TEXT NOT NULL,
        version INTEGER NOT NULL CHECK(version>=1), parent_id TEXT REFERENCES plan_revisions(revision_id),
        window_start TEXT NOT NULL, deadline_exclusive TEXT NOT NULL,
        content BLOB NOT NULL, content_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL, creator TEXT NOT NULL, UNIQUE(journey_id,version))""",
    """CREATE TABLE plan_state (
        revision_id TEXT PRIMARY KEY REFERENCES plan_revisions(revision_id),
        status TEXT NOT NULL CHECK(status IN ('DRAFT','PENDING_REVIEW','APPROVED','REJECTED','SUPERSEDED')))""",
    """CREATE TABLE review_history (
        history_id INTEGER PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES plan_revisions(revision_id),
        from_status TEXT, to_status TEXT NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL,
        reason TEXT NOT NULL, occurred_at TEXT NOT NULL, request_id TEXT NOT NULL REFERENCES requests(request_id) DEFERRABLE INITIALLY DEFERRED,
        acknowledges_unknown INTEGER NOT NULL CHECK(acknowledges_unknown IN (0,1)))""",
    """CREATE TABLE requests (
        request_id TEXT PRIMARY KEY, request_content BLOB NOT NULL,
        request_sha256 TEXT NOT NULL, result BLOB NOT NULL, result_sha256 TEXT NOT NULL)""",
    "CREATE INDEX employee_window ON plan_revisions(employee_id,window_start,deadline_exclusive)",
    """CREATE VIEW plan_modules AS SELECT revision_id, value AS module_json
       FROM plan_revisions,json_each(CAST(content AS TEXT),'$.schedule.schedule.modules')""",
    """CREATE VIEW weekly_allocations AS SELECT revision_id, value AS allocation_json
       FROM plan_revisions,json_each(CAST(content AS TEXT),'$.schedule.schedule.allocations')""",
    """CREATE VIEW evaluation_specs AS SELECT revision_id, 'MODULE' AS kind, value AS evaluation_json
       FROM plan_revisions,json_each(CAST(content AS TEXT),'$.evaluation.evaluation.module_evaluations')
       UNION ALL SELECT revision_id, 'INDEPENDENT', value
       FROM plan_revisions,json_each(CAST(content AS TEXT),'$.evaluation.evaluation.independent_assessments')""",
) + tuple(
    f"CREATE TRIGGER immutable_{table}_{action.lower()} BEFORE {action} ON {table} "
    "BEGIN SELECT RAISE(ABORT,'Append-only record'); END"
    for table in ('plan_revisions', 'review_history', 'requests') for action in ('UPDATE', 'DELETE')
)


class PlanRepository:
    """Trusted single-host prototype. Caller supplies a separate directory, not a release DB."""
    def __init__(self, directory):
        root = Path(directory).resolve()
        # Protect the conventional upstream data tree; callers must also keep
        # custom release roots separate. Never accept a database filename.
        require(not any(root.is_relative_to(p) for p in (Path('data').resolve(), (Path(__file__).resolve().parents[2]/'data').resolve())), 'Use a separate operational directory')
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / 'operational-plans.sqlite3'
        self._safe_path()
        with self._transaction(initialize=True) as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == 0:
                for sql in SCHEMA:
                    db.execute(sql)
                db.execute(f'PRAGMA application_id={APP_ID}')
                db.execute(f'PRAGMA user_version={VERSION}')

    def _safe_path(self):
        require(not self.path.is_symlink(), 'Database symlink forbidden')
        if self.path.exists():
            require(self.path.is_file() and self.path.stat().st_nlink == 1, 'Database must be a separate file')

    @contextmanager
    def _transaction(self, initialize=False):
        self._safe_path()
        # mode=rw for all normal operations: missing files must not silently reset state.
        mode = 'rwc' if initialize else 'rw'
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=' + mode, uri=True,
                                     isolation_level=None, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            try:
                version = db.execute('PRAGMA user_version').fetchone()[0]
                app = db.execute('PRAGMA application_id').fetchone()[0]
                empty = not db.execute('SELECT name FROM sqlite_master').fetchone()
                require((app, version) == (APP_ID, VERSION) or
                        (initialize and app == version == 0 and empty), 'Foreign or unsupported database')
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    @staticmethod
    def _request(db, request_id, payload):
        require(nonblank(request_id), 'Request ID required')
        data = canonical(payload)
        old = db.execute('SELECT * FROM requests WHERE request_id=?', (request_id,)).fetchone()
        if old:
            require(digest(old['request_content']) == old['request_sha256'] and
                    digest(old['result']) == old['result_sha256'], 'Request record corrupt')
            require(old['request_content'] == data, 'Conflicting request ID')
            return json.loads(old['result'])
        return None

    @staticmethod
    def _remember(db, request_id, payload, result):
        a, b = canonical(payload), canonical(result)
        db.execute('INSERT INTO requests VALUES (?,?,?,?,?)', (request_id,a,digest(a),b,digest(b)))

    @staticmethod
    def _actor(actor, role, reason, allowed):
        require(nonblank(actor) and nonblank(reason) and role in allowed, 'Actor, allowed role and reason required')

    @staticmethod
    def _latest(db, journey):
        return db.execute('''SELECT r.*,s.status FROM plan_revisions r JOIN plan_state s USING(revision_id)
                             WHERE journey_id=? ORDER BY version DESC LIMIT 1''', (journey,)).fetchone()

    @staticmethod
    def _history(db, revision, before, after, actor, role, reason, request, acknowledge=False):
        db.execute('''INSERT INTO review_history(revision_id,from_status,to_status,actor,role,reason,occurred_at,request_id,acknowledges_unknown)
                      VALUES(?,?,?,?,?,?,?,?,?)''', (revision,before,after,actor,role,reason,datetime.now(timezone.utc).isoformat(),request,int(acknowledge)))

    @staticmethod
    def _content(row):
        raw = row['content']; require(digest(raw) == row['content_sha256'], 'Revision content corrupt')
        value = json.loads(raw)
        require(canonical(value) == raw, 'Noncanonical revision')
        s = value['schedule']['schedule']
        require(all(s[k] == row[k] for k in ('journey_id','employee_id','window_start','deadline_exclusive')), 'Revision identity mismatch')
        require(value['contract_version']=='1.0.0', 'Revision contract mismatch')
        p,r,e,d=(value[k] for k in ('input','recommendation','evaluation','schedule'))
        require(d['input_sha256']==digest(canonical(p)) and d['recommendation_sha256']==digest(canonical(r))
                and d['evaluation_spec_sha256']==digest(canonical(e)) and d['schedule_sha256']==digest(canonical(s))
                and d['batch_scope_sha256']==digest(canonical(value['batch_scope'])), 'Revision provenance mismatch')
        if 'replanning' in value:
            from .event_repository import verify_operational_bundle
            verify_operational_bundle(value)
        return value

    def consume_event(self, draft, overlay, work, candidate, *,
                      expected_parent, actor, reason, role='PLANNER'):
        """Consume a validated operational event atomically."""
        from .event_repository import consume_schedule_event
        return consume_schedule_event(
            self, draft, overlay, work, candidate,
            expected_parent=expected_parent,
            actor=actor, reason=reason, role=role,
        )

    def save_batch(self, items, drafts, *, request_id, expected_parents, actor, reason, role='PLANNER'):
        """Validate all drafts; persist eligible ones atomically, no rows for blocked/missing."""
        self._actor(actor,role,reason,('PLANNER','MANAGER','L_AND_D'))
        items, drafts = list(items), list(drafts)
        validate_batch(items,drafts)
        require(all(a.content==canonical(a.as_dict()) for item,d in zip(items,drafts) for a in (*item,d)), 'Canonical artifact bytes required')
        values = {d.as_dict()['schedule']['journey_id']: dict(contract_version='1.0.0',input=p.as_dict(),recommendation=r.as_dict(),evaluation=e.as_dict(),schedule=d.as_dict())
                  for (p,r,e),d in zip(items,drafts)}
        eligible = {j for j,v in values.items() if v['schedule']['schedule']['status']=='OK'}
        require(isinstance(expected_parents,dict) and set(expected_parents)==eligible, 'Expected parent required for every eligible journey only')
        require(all(v is None or nonblank(v) for v in expected_parents.values()), 'Invalid expected parent')
        scope = sorted((p.as_dict()['journey_id'],p.fingerprint) for p,_,_ in items)
        for v in values.values():
            v['batch_scope'] = scope
        payload = dict(operation='SAVE',content_hashes={j:digest(canonical(v)) for j,v in values.items()},expected_parents=expected_parents,actor=actor,role=role,reason=reason)
        with self._transaction() as db:
            prior = self._request(db,request_id,payload)
            if prior is not None:
                return prior
            result = {}
            for j,v in sorted(values.items()):
                s=v['schedule']['schedule']
                if j not in eligible:
                    result[j]=dict(status=s['status'],revision_id=None)
                    continue
                latest=self._latest(db,j)
                parent=latest['revision_id'] if latest else None
                require(expected_parents[j]==parent,'Stale expected parent')
                if latest:
                    require(
                        'replanning' not in self._content(latest),
                        'Event-revised plans require event-aware replacement'
                    )
                    require(latest['employee_id']==s['employee_id'],'Journey employee changed')
                    require(latest['status'] in ('APPROVED','REJECTED'),'Resolve latest draft/review before replacement')
                consumed_event = db.execute("""
                    SELECT 1 FROM requests
                    WHERE json_extract(
                        CAST(request_content AS TEXT),
                        '$.operation'
                    )='EVENT_REPLAN'
                    AND json_extract(
                        CAST(request_content AS TEXT),
                        '$.event.employee_id'
                    )=?
                    AND json_extract(
                        CAST(request_content AS TEXT),
                        '$.event.effective_from'
                    )<?
                    AND json_extract(
                        CAST(request_content AS TEXT),
                        '$.event.effective_to'
                    )>=?
                """, (
                    s['employee_id'],
                    s['deadline_exclusive'],
                    s['window_start'],
                )).fetchone()
                require(
                    not consumed_event,
                    'Event-aware planning required for employee window'
                )
                overlap=db.execute('''SELECT 1 FROM plan_revisions r JOIN plan_state st USING(revision_id)
                    WHERE r.employee_id=? AND r.journey_id<>? AND st.status IN ('DRAFT','PENDING_REVIEW','APPROVED')
                      AND r.window_start<r.deadline_exclusive AND ?<? AND r.window_start<? AND ?<r.deadline_exclusive''',
                    (s['employee_id'],j,s['window_start'],s['deadline_exclusive'],s['deadline_exclusive'],s['window_start'])).fetchone()
                require(not overlap,'Overlapping persisted employee journeys')
                rid='PLAN_'+uuid.uuid4().hex; version=latest['version']+1 if latest else 1
                raw=canonical(v); sha=digest(raw)
                db.execute('INSERT INTO plan_revisions VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                           (rid,j,s['employee_id'],version,parent,s['window_start'],s['deadline_exclusive'],raw,sha,datetime.now(timezone.utc).isoformat(),actor))
                db.execute('INSERT INTO plan_state VALUES (?,?)',(rid,'DRAFT'))
                self._history(db,rid,None,'DRAFT',actor,role,reason,request_id)
                result[j]=dict(revision_id=rid,version=version,parent_id=parent,status='DRAFT',content_sha256=sha)
            self._remember(db,request_id,payload,result)
            return result

    def transition(self, revision_id, *, action, request_id, actor, role, reason, acknowledge_unknown=False, _review_guard=None, _command_sha256=None):
        """Human-declared review workflow; roles are trusted labels, not authentication."""
        require(action in ('SUBMIT','APPROVE','REJECT'),'Unsupported review action')
        self._actor(actor,role,reason,('PLANNER','MANAGER','L_AND_D') if action=='SUBMIT' else ('MANAGER','L_AND_D'))
        require(type(acknowledge_unknown) is bool and (action=='APPROVE' or not acknowledge_unknown),'Invalid acknowledgement')
        payload=dict(operation=action,revision_id=revision_id,actor=actor,role=role,reason=reason,acknowledge_unknown=acknowledge_unknown)
        require(
            (_review_guard is None) == (_command_sha256 is None),
            'Incomplete governed review binding'
        )
        if _review_guard is not None:
            require(callable(_review_guard), 'Invalid review guard')
            payload['command_sha256'] = _command_sha256
        with self._transaction() as db:
            if _review_guard is not None:
                bound=db.execute(
                    'SELECT r.*,s.status FROM plan_revisions r '
                    'JOIN plan_state s USING(revision_id) '
                    'WHERE revision_id=?', (revision_id,)
                ).fetchone()
                require(bound is not None, 'Unknown revision')
                self._content(bound)
                _review_guard(dict(bound), True)
                history=db.execute(
                    'SELECT * FROM review_history WHERE revision_id=? ORDER BY history_id',
                    (revision_id,)
                ).fetchall()
                previous=None
                for h in history:
                    require(h['from_status']==previous and (previous,h['to_status']) in (
                        (None,'DRAFT'),('DRAFT','PENDING_REVIEW'),('PENDING_REVIEW','APPROVED'),
                        ('PENDING_REVIEW','REJECTED'),('APPROVED','SUPERSEDED')), 'Review history mismatch')
                    previous=h['to_status']
                require(previous==bound['status'], 'Review state mismatch')
            old=self._request(db,request_id,payload)
            if old is not None:
                if _review_guard is not None:
                    target={'SUBMIT':'PENDING_REVIEW','APPROVE':'APPROVED','REJECT':'REJECTED'}[action]
                    origin='DRAFT' if action=='SUBMIT' else 'PENDING_REVIEW'
                    require(old==dict(revision_id=revision_id,status=target), 'Review receipt mismatch')
                    matched=[h for h in history if h['request_id']==request_id]
                    require(len(matched)==1 and all(matched[0][k]==v for k,v in dict(
                        from_status=origin,to_status=target,actor=actor,role=role,reason=reason,
                        acknowledges_unknown=int(acknowledge_unknown)).items()), 'Review receipt history mismatch')
                return old
            if _review_guard is not None:
                _review_guard(dict(bound), False)
            row=db.execute('SELECT r.*,s.status FROM plan_revisions r JOIN plan_state s USING(revision_id) WHERE revision_id=?',(revision_id,)).fetchone()
            require(row is not None,'Unknown revision')
            value=self._content(row)
            require(self._latest(db,row['journey_id'])['revision_id']==revision_id,'Stale review revision')
            before=row['status']; after={'SUBMIT':'PENDING_REVIEW','APPROVE':'APPROVED','REJECT':'REJECTED'}[action]
            require(before==('DRAFT' if action=='SUBMIT' else 'PENDING_REVIEW'),'Invalid review transition')
            if action!='SUBMIT':
                require(actor!=row['creator'],'Creator cannot review own plan')
            if action=='APPROVE':
                # Check currency against the same transactional
                # snapshot used for approval and supersession.
                from src.governance.plan_currency import project_in_transaction

                projection = project_in_transaction(
                    self, db, row['journey_id']
                ).as_dict()

                latest = projection['latest_revision']

                require(
                    latest['revision_id'] == revision_id
                    and latest['revision_content_sha256'] == row['content_sha256']
                    and latest['review_status'] == 'PENDING_REVIEW',
                    'Approval candidate binding mismatch'
                )

                require(
                    set(latest['event_ids']) ==
                    set(projection['consumed_event_ids']),
                    'Approval candidate is event outdated'
                )

                s=(
                    value['replanning']['replan']
                    if 'replanning' in value
                    else value['schedule']['schedule']
                )
                require(s['full_feasibility']!='INFEASIBLE','Infeasible plan cannot be approved')
                require(s['full_feasibility']!='UNKNOWN' or acknowledge_unknown,'Unknown feasibility acknowledgement required')
                approved=db.execute('SELECT r.revision_id FROM plan_revisions r JOIN plan_state s USING(revision_id) WHERE journey_id=? AND status=\'APPROVED\'',(row['journey_id'],)).fetchall()
                require(len(approved)<=1,'Multiple approved revisions')
                for previous in approved:
                    old_id=previous['revision_id']
                    db.execute("UPDATE plan_state SET status='SUPERSEDED' WHERE revision_id=?",(old_id,))
                    self._history(db,old_id,'APPROVED','SUPERSEDED',actor,role,reason,request_id,acknowledge_unknown)
            db.execute('UPDATE plan_state SET status=? WHERE revision_id=?',(after,revision_id))
            self._history(db,revision_id,before,after,actor,role,reason,request_id,acknowledge_unknown)
            result=dict(revision_id=revision_id,status=after)
            self._remember(db,request_id,payload,result)
            return result

    def get(self, revision_id):
        with self._transaction() as db:
            row=db.execute('SELECT r.*,s.status FROM plan_revisions r JOIN plan_state s USING(revision_id) WHERE revision_id=?',(revision_id,)).fetchone()
            require(row is not None,'Unknown revision')
            result=dict(row); result['content']=self._content(row)
            result['history']=[dict(h) for h in db.execute('SELECT * FROM review_history WHERE revision_id=? ORDER BY history_id',(revision_id,))]
            previous=None
            for h in result['history']:
                require(h['from_status']==previous and (previous,h['to_status']) in ((None,'DRAFT'),('DRAFT','PENDING_REVIEW'),('PENDING_REVIEW','APPROVED'),('PENDING_REVIEW','REJECTED'),('APPROVED','SUPERSEDED')), 'Review history mismatch')
                previous=h['to_status']
            require(previous==row['status'],'Review state mismatch')
            return result
