"""Separate transactional workflow lifecycle ledger."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sqlite3

from .state import (
    RunIdentity, RunSnapshot, RunState,
    bind_request, require_transition,
)
from .contracts import (parse_workflow_request, WorkflowOutcome, verify_workflow_outcome)


APP_ID = 0x534B5739
VERSION = 3


class WorkflowRepositoryError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise WorkflowRepositoryError(message)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


SCHEMA = (
    """CREATE TABLE draft_commands (
        run_key TEXT PRIMARY KEY REFERENCES workflow_runs(run_key),
        content BLOB NOT NULL, content_sha256 TEXT NOT NULL)""",
    """CREATE TABLE draft_intents (
        run_key TEXT PRIMARY KEY REFERENCES workflow_runs(run_key),
        content BLOB NOT NULL, content_sha256 TEXT NOT NULL)""",
    """CREATE TABLE draft_results (
        run_key TEXT PRIMARY KEY REFERENCES workflow_runs(run_key),
        content BLOB NOT NULL, content_sha256 TEXT NOT NULL)""",

    """CREATE TABLE workflow_outcomes (
        run_key TEXT PRIMARY KEY REFERENCES workflow_runs(run_key),
        content BLOB NOT NULL, content_sha256 TEXT NOT NULL
    )""",
    """CREATE TRIGGER outcomes_no_update BEFORE UPDATE ON workflow_outcomes
        BEGIN SELECT RAISE(ABORT, 'Immutable outcome'); END""",
    """CREATE TRIGGER outcomes_no_delete BEFORE DELETE ON workflow_outcomes
        BEGIN SELECT RAISE(ABORT, 'Immutable outcome'); END""",
    """CREATE TABLE workflow_runs (
        run_key TEXT PRIMARY KEY,
        request_content BLOB NOT NULL,
        request_sha256 TEXT NOT NULL,
        snapshot BLOB NOT NULL,
        snapshot_sha256 TEXT NOT NULL,
        version INTEGER NOT NULL CHECK(version >= 0)
    )""",
    """CREATE TABLE workflow_history (
        run_key TEXT NOT NULL
            REFERENCES workflow_runs(run_key),
        version INTEGER NOT NULL,
        snapshot BLOB NOT NULL,
        snapshot_sha256 TEXT NOT NULL,
        occurred_at TEXT NOT NULL,
        PRIMARY KEY(run_key, version)
    )""",
    """CREATE TRIGGER history_no_update
        BEFORE UPDATE ON workflow_history
        BEGIN
            SELECT RAISE(ABORT, 'Immutable history');
        END""",
    """CREATE TRIGGER history_no_delete
        BEFORE DELETE ON workflow_history
        BEGIN
            SELECT RAISE(ABORT, 'Immutable history');
        END""",
    """CREATE TRIGGER runs_no_delete
        BEFORE DELETE ON workflow_runs
        BEGIN
            SELECT RAISE(ABORT, 'Immutable run identity');
        END""",
    """CREATE TRIGGER runs_identity_immutable
        BEFORE UPDATE ON workflow_runs
        WHEN OLD.run_key != NEW.run_key
          OR OLD.request_content != NEW.request_content
          OR OLD.request_sha256 != NEW.request_sha256
        BEGIN
            SELECT RAISE(ABORT, 'Immutable run identity');
        END""",
)

SCHEMA += tuple(
    f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
    "BEGIN SELECT RAISE(ABORT, 'Immutable draft record'); END"
    for table in ('draft_commands', 'draft_intents', 'draft_results')
    for action in ('UPDATE', 'DELETE')
)


@dataclass(frozen=True, slots=True)
class RegistrationResult:
    snapshot: RunSnapshot
    created: bool


class WorkflowRepository:

    def __init__(self, directory):
        root = Path(directory).resolve()

        protected = (
            Path("data").resolve(),
            (Path(__file__).resolve().parents[2] / "data").resolve(),
        )

        require(
            not any(root.is_relative_to(p) for p in protected),
            "Separate workflow directory required",
        )

        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "workflow-runs.sqlite3"

        with self._transaction(initialize=True) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                for sql in SCHEMA:
                    db.execute(sql)

                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute(f"PRAGMA user_version={VERSION}")

    def _safe_path(self):
        require(
            not self.path.is_symlink(),
            "Database symlink forbidden",
        )

        if self.path.exists():
            require(
                self.path.is_file()
                and self.path.stat().st_nlink == 1,
                "Separate database file required",
            )

    @contextmanager
    def _transaction(self, initialize=False):
        self._safe_path()

        mode = "rwc" if initialize else "rw"

        with closing(sqlite3.connect(
            self.path.as_uri() + "?mode=" + mode,
            uri=True,
            isolation_level=None,
            timeout=10,
        )) as db:

            db.row_factory = sqlite3.Row

            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")

            try:
                app = db.execute(
                    "PRAGMA application_id"
                ).fetchone()[0]

                version = db.execute(
                    "PRAGMA user_version"
                ).fetchone()[0]

                empty = db.execute(
                    "SELECT name FROM sqlite_master"
                ).fetchone() is None

                require(
                    (app, version) == (APP_ID, VERSION)
                    or (
                        initialize and empty
                        and app == version == 0
                    ),
                    "Foreign or unsupported workflow database",
                )

                yield db
                db.commit()

            except BaseException:
                db.rollback()
                raise

    @staticmethod
    def _encode(snapshot):
        checked = RunSnapshot.model_validate(
            snapshot, strict=True
        )
        return checked.model_dump_json().encode("utf-8")

    @staticmethod
    def _decode(raw, expected_hash):
        require(
            sha256(raw) == expected_hash,
            "Workflow snapshot corrupt",
        )

        snapshot = RunSnapshot.model_validate_json(raw)

        require(
            snapshot.model_dump_json().encode("utf-8") == raw,
            "Noncanonical workflow snapshot",
        )

        return snapshot

    def _append(self, db, snapshot):
        raw = self._encode(snapshot)

        db.execute(
            "INSERT INTO workflow_history VALUES (?,?,?,?,?)",
            (
                snapshot.identity.key,
                snapshot.version,
                raw,
                sha256(raw),
                utc_now(),
            ),
        )

    def _read(self, db, key):
        row = db.execute(
            "SELECT * FROM workflow_runs WHERE run_key=?",
            (key,),
        ).fetchone()

        require(row is not None, "Unknown workflow run")

        require(
            sha256(row["request_content"]) == row["request_sha256"],
            "Workflow request corrupt",
        )

        request = parse_workflow_request(row["request_content"])

        snapshot = self._decode(
            row["snapshot"], row["snapshot_sha256"]
        )

        require(
            snapshot.identity.key == key
            and snapshot.version == row["version"]
            and snapshot.request_binding_sha256
                == bind_request(snapshot.identity, request),
            "Workflow identity mismatch",
        )

        history = db.execute(
            """SELECT * FROM workflow_history
               WHERE run_key=? ORDER BY version""",
            (key,),
        ).fetchall()

        require(
            len(history) == snapshot.version + 1,
            "Workflow history incomplete",
        )

        previous = None
        for index, record in enumerate(history):
            current = self._decode(
                record["snapshot"],
                record["snapshot_sha256"],
            )

            require(
                record["version"] == current.version == index
                and current.identity == snapshot.identity
                and current.request_binding_sha256
                    == snapshot.request_binding_sha256,
                "Workflow history mismatch",
            )

            if previous is None:
                require(
                    current.state is RunState.REGISTERED,
                    "Invalid initial state",
                )
            else:
                require_transition(previous.state, current.state)
                if previous.validation_binding_sha256 is not None:
                    require(
                        current.validation_binding_sha256
                        == previous.validation_binding_sha256,
                        "Validation binding changed",
                    )

            previous = current

        require(
            previous == snapshot,
            "Workflow current state mismatch",
        )

        return snapshot

    def register(self, identity, request):
        """Strict insertion; retained for existing internal callers."""
        return self._register(identity, request, replay=False).snapshot

    def register_or_replay(self, identity, request):
        """Atomically return current run or insert; trusted callers only.

        A replay is not permission to execute or disclose a result.
        The service must authorize each call and acquire a versioned claim.
        """
        return self._register(identity, request, replay=True)

    def _register(self, identity, request, *, replay):
        require(
            type(identity) is RunIdentity,
            "Expected typed identity",
        )

        binding = bind_request(identity, request)
        raw_request = parse_workflow_request(
            request.model_dump_json()
        ).model_dump_json().encode("utf-8")

        snapshot = RunSnapshot(
            identity=identity,
            request_binding_sha256=binding,
            state=RunState.REGISTERED,
            version=0,
        )

        raw_snapshot = self._encode(snapshot)

        with self._transaction() as db:
            if replay:
                row = db.execute(
                    "SELECT request_content FROM workflow_runs WHERE run_key=?",
                    (identity.key,),
                ).fetchone()
                if row is not None:
                    current = self._read(db, identity.key)
                    require(
                        current.request_binding_sha256 == binding
                        and row["request_content"] == raw_request,
                        "Conflicting workflow request",
                    )
                    return RegistrationResult(current, False)
            db.execute(
                "INSERT INTO workflow_runs VALUES (?,?,?,?,?,?)",
                (
                    identity.key,
                    raw_request,
                    sha256(raw_request),
                    raw_snapshot,
                    sha256(raw_snapshot),
                    0,
                ),
            )

            self._append(db, snapshot)

        return RegistrationResult(snapshot, True)

    def get(self, key):
        with self._transaction() as db:
            return self._read(db, key)

    def transition(
        self,
        key,
        *,
        expected_version,
        target,
        validation_binding_sha256=None,
    ):
        require(
            type(expected_version) is int
            and expected_version >= 0,
            "Invalid expected version",
        )

        # Commit and reconciliation require dedicated commands.
        require(
            type(target) is RunState
            and target not in {
                RunState.COMMIT_PENDING,
                RunState.COMMIT_UNKNOWN,
                RunState.CONFLICT,
            },
            "Unsupported repository transition",
        )

        with self._transaction() as db:
            before = self._read(db, key)

            require(
                before.version == expected_version,
                "Stale workflow version",
            )

            require_transition(before.state, target)

            require(
                before.state not in {
                    RunState.COMMIT_PENDING,
                    RunState.COMMIT_UNKNOWN,
                },
                "Commit reconciliation required",
            )

            if target is RunState.COMPLETED:
                require(
                    before.identity.intent == "COMPUTE_ONLY",
                    "Business commit required",
                )

            existing = before.validation_binding_sha256

            if existing is not None:
                require(
                    validation_binding_sha256 in (None, existing),
                    "Validation binding changed",
                )

            after = RunSnapshot(
                identity=before.identity,
                request_binding_sha256=before.request_binding_sha256,
                state=target,
                version=before.version + 1,
                validation_binding_sha256=(
                    existing
                    if existing is not None
                    else validation_binding_sha256
                ),
            )

            raw = self._encode(after)

            cursor = db.execute(
                """UPDATE workflow_runs
                   SET snapshot=?, snapshot_sha256=?, version=?
                   WHERE run_key=? AND version=?""",
                (
                    raw,
                    sha256(raw),
                    after.version,
                    key,
                    expected_version,
                ),
            )

            require(
                cursor.rowcount == 1,
                "Concurrent workflow modification",
            )

            self._append(db, after)

            return after


    def _outcome(self, db, snapshot):
        row = db.execute("SELECT * FROM workflow_outcomes WHERE run_key=?",
                         (snapshot.identity.key,)).fetchone()
        require(row is not None, "Missing durable outcome")
        require(sha256(row["content"]) == row["content_sha256"], "Outcome corrupt")
        outcome = WorkflowOutcome.model_validate_json(row["content"])
        require(outcome.model_dump_json().encode() == row["content"], "Noncanonical outcome")
        request = parse_workflow_request(db.execute(
            "SELECT request_content FROM workflow_runs WHERE run_key=?",
            (snapshot.identity.key,)).fetchone()[0])
        verify_workflow_outcome(request, outcome)
        require(snapshot.state == {"CALCULATED": RunState.COMPLETED,
                 "ERROR": RunState.FAILED, "DENIED": RunState.DENIED}[outcome.status]
                and snapshot.validation_binding_sha256 == outcome.validation_binding_sha256,
                "Outcome state mismatch")
        return outcome

    def get_outcome(self, key):
        """Trusted internal read; service must authorize before calling."""
        with self._transaction() as db:
            return self._outcome(db, self._read(db, key))

    def finish_compute(self, key, *, expected_version, outcome):
        """Atomically persist verified compute metadata and terminal lifecycle."""
        require(type(expected_version) is int and expected_version >= 0,
                "Invalid expected version")
        with self._transaction() as db:
            before = self._read(db, key)
            require(before.version == expected_version, "Stale workflow version")
            require(before.state is RunState.RUNNING and before.identity.intent == "COMPUTE_ONLY",
                    "Compute claim required")
            request = parse_workflow_request(db.execute(
                "SELECT request_content FROM workflow_runs WHERE run_key=?", (key,)).fetchone()[0])
            verify_workflow_outcome(request, outcome)
            raw = outcome.model_dump_json().encode()
            db.execute("INSERT INTO workflow_outcomes VALUES (?,?,?)", (key, raw, sha256(raw)))
            targets = {"CALCULATED": (RunState.CALCULATED, RunState.COMPLETED),
                       "DENIED": (RunState.DENIED,), "ERROR": (RunState.FAILED,)}[outcome.status]
            for target in targets:
                require_transition(before.state, target)
                after = RunSnapshot(identity=before.identity,
                    request_binding_sha256=before.request_binding_sha256,
                    state=target, version=before.version + 1,
                    validation_binding_sha256=outcome.validation_binding_sha256)
                data = self._encode(after)
                cursor = db.execute("UPDATE workflow_runs SET snapshot=?, snapshot_sha256=?, version=? WHERE run_key=? AND version=?",
                    (data, sha256(data), after.version, key, before.version))
                require(cursor.rowcount == 1, "Concurrent workflow modification")
                self._append(db, after)
                before = after
            return self._outcome(db, before)
