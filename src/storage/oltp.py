
"""
SkillPath AI - SQLite transactional storage.
"""

import json
import sqlite3

from pathlib import Path
from contextlib import closing

from src.ingestion.utils import utc_now


SCHEMA_SQL = """

CREATE TABLE release_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE employees (
    employee_id TEXT PRIMARY KEY,
    current_role_id TEXT NOT NULL
);

CREATE TABLE journey_state (
    journey_id TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL,
    journey_type TEXT,
    target_role_id TEXT,
    jd_version TEXT,
    planning_status TEXT NOT NULL
        CHECK (
            planning_status IN (
                'READY_FOR_REVIEW',
                'BLOCKED'
            )
        ),
    reason_codes_json TEXT NOT NULL,
    approved_evidence_count INTEGER NOT NULL
        CHECK (approved_evidence_count >= 0),
    FOREIGN KEY (employee_id)
        REFERENCES employees(employee_id)
);

CREATE TABLE learning_modules (
    module_id TEXT PRIMARY KEY,
    module_name TEXT NOT NULL,
    duration_hours REAL NOT NULL
        CHECK (duration_hours > 0)
);

CREATE TABLE learning_plans (
    plan_id TEXT PRIMARY KEY,
    journey_id TEXT NOT NULL,
    plan_version INTEGER NOT NULL
        CHECK (plan_version >= 1),
    status TEXT NOT NULL
        CHECK (
            status IN (
                'DRAFT',
                'PENDING_REVIEW',
                'APPROVED',
                'SUPERSEDED',
                'REJECTED'
            )
        ),
    created_at TEXT NOT NULL,
    UNIQUE (journey_id, plan_version),
    FOREIGN KEY (journey_id)
        REFERENCES journey_state(journey_id)
);

CREATE TABLE plan_modules (
    plan_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL
        CHECK (sequence_number >= 1),
    scheduled_hours REAL NOT NULL
        CHECK (scheduled_hours >= 0),
    PRIMARY KEY (plan_id, module_id),
    UNIQUE (plan_id, sequence_number),
    FOREIGN KEY (plan_id)
        REFERENCES learning_plans(plan_id),
    FOREIGN KEY (module_id)
        REFERENCES learning_modules(module_id)
);

CREATE TABLE approval_requests (
    approval_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    reviewer_role TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (
            status IN (
                'PENDING',
                'APPROVED',
                'REJECTED'
            )
        ),
    created_at TEXT NOT NULL,
    FOREIGN KEY (plan_id)
        REFERENCES learning_plans(plan_id)
);

CREATE TABLE event_inbox (
    event_id TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL,
    event_timestamp TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    processing_status TEXT NOT NULL
        CHECK (
            processing_status IN (
                'WAITING',
                'PROCESSING',
                'PROCESSED',
                'FAILED'
            )
        ),
    FOREIGN KEY (employee_id)
        REFERENCES employees(employee_id)
);

CREATE INDEX idx_journey_employee
    ON journey_state(employee_id);

CREATE INDEX idx_plan_journey
    ON learning_plans(journey_id);

CREATE INDEX idx_event_status
    ON event_inbox(processing_status);
"""


def connect_oltp(database_path):

    connection = sqlite3.connect(
        str(database_path)
    )

    connection.execute(
        "PRAGMA foreign_keys = ON"
    )

    connection.row_factory = sqlite3.Row

    return connection


def build_oltp_store(
    release_dir,
    bundle,
    release_id,
):

    database_path = (
        Path(release_dir) / "application.sqlite3"
    )

    with closing(
        connect_oltp(database_path)
    ) as connection:

        connection.executescript(SCHEMA_SQL)

        with connection:

            metadata = {
                "storage_release_id": release_id,
                "quality_run_id": bundle["quality_run_id"],
                "bronze_snapshot_id": bundle["report"][
                    "bronze_snapshot_id"
                ],
                "decision_cutoff": bundle["report"][
                    "decision_cutoff"
                ],
                "created_at": utc_now(),
            }

            connection.executemany(
                """
                INSERT INTO release_metadata
                (key, value)
                VALUES (?, ?)
                """,
                metadata.items(),
            )

            connection.executemany(
                """
                INSERT INTO employees
                (employee_id, current_role_id)
                VALUES (?, ?)
                """,
                [
                    (
                        row["employee_id"],
                        row["current_role_id"],
                    )
                    for row in bundle["datasets"][
                        "employees"
                    ]
                ],
            )

            journeys = {
                row["journey_id"]: row
                for row in bundle["datasets"][
                    "employee_journeys"
                ]
            }

            for row in bundle["planning_status"]:

                journey = journeys.get(
                    row["journey_id"],
                    {},
                )

                connection.execute(
                    """
                    INSERT INTO journey_state
                    (
                        journey_id,
                        employee_id,
                        journey_type,
                        target_role_id,
                        jd_version,
                        planning_status,
                        reason_codes_json,
                        approved_evidence_count
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["journey_id"],
                        row["employee_id"],
                        journey.get("journey_type"),
                        journey.get("target_role_id"),
                        journey.get("jd_version"),
                        row["planning_status"],
                        json.dumps(row["reason_codes"]),
                        row["approved_evidence_count"],
                    ),
                )

            connection.executemany(
                """
                INSERT INTO learning_modules
                (
                    module_id,
                    module_name,
                    duration_hours
                )
                VALUES (?, ?, ?)
                """,
                [
                    (
                        row["module_id"],
                        row["module_name"],
                        row["duration_hours"],
                    )
                    for row in bundle["datasets"][
                        "learning_modules"
                    ]
                    if row["status"] == "ACTIVE"
                ],
            )

            connection.executemany(
                """
                INSERT INTO event_inbox
                (
                    event_id,
                    employee_id,
                    event_timestamp,
                    payload_json,
                    processing_status
                )
                VALUES (?, ?, ?, ?, 'WAITING')
                """,
                [
                    (
                        row["event_id"],
                        row["employee_id"],
                        row["event_timestamp"],
                        json.dumps(row),
                    )
                    for row in bundle["datasets"][
                        "event_backlog"
                    ]
                ],
            )

            violations = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            if violations:

                raise ValueError(
                    "SQLite foreign key violation"
                )

        counts = {}

        for table in [
            "employees",
            "journey_state",
            "learning_modules",
            "learning_plans",
            "plan_modules",
            "approval_requests",
            "event_inbox",
        ]:

            counts[table] = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

    return counts
