"""Isolated operational database snapshots for academic simulation."""

import sqlite3

from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from dashboard.services.replanning_service import (
    get_database_path,
    database_fingerprint,
    ReplanningError,
)

from dashboard.utils.paths import (
    ensure_demo_runs_root,
)


@contextmanager
def isolated_operational_database(context):

    """Yield an isolated database directory.

    The active operational database is opened
    read-only. The temporary database is removed
    when the simulation completes.
    """

    source = get_database_path(context)

    before = database_fingerprint(context)

    sandbox_root = (
        ensure_demo_runs_root()
        / "simulations"
    )

    sandbox_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    try:

        with TemporaryDirectory(
            prefix="replan-",
            dir=sandbox_root,
        ) as temporary:

            directory = Path(temporary).resolve()

            target = (
                directory
                / "operational-plans.sqlite3"
            )

            if target == source:

                raise ReplanningError(
                    "Sandbox database overlaps "
                    "the authoritative database."
                )

            with closing(
                sqlite3.connect(
                    source.as_uri() + "?mode=ro",
                    uri=True,
                )
            ) as original:

                with closing(
                    sqlite3.connect(target)
                ) as copied:

                    original.backup(copied)

                    result = copied.execute(
                        "PRAGMA integrity_check"
                    ).fetchall()

                    if result != [("ok",)]:

                        raise ReplanningError(
                            "Sandbox database "
                            "integrity check failed."
                        )

                    copied.commit()

            yield directory

    finally:

        after = database_fingerprint(context)

        if before != after:

            raise ReplanningError(
                "Authoritative operational database "
                "fingerprint changed during simulation."
            )


def count_database_records(directory):

    """Return operational table counts."""

    database = (
        Path(directory)
        / "operational-plans.sqlite3"
    ).resolve()

    with closing(
        sqlite3.connect(
            database.as_uri() + "?mode=ro",
            uri=True,
        )
    ) as connection:

        connection.execute(
            "PRAGMA query_only = ON"
        )

        connection.execute("BEGIN")

        tables = (
            "plan_revisions",
            "plan_state",
            "review_history",
            "requests",
        )

        counts = {}

        for table in tables:

            counts[table] = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

        connection.rollback()

    return counts