
"""
SkillPath AI - Session 5 Storage Integration Tests.

Black-box verification of an explicitly selected
storage release against its validated Silver input.

Tests inspect existing artifacts without modifying them.
"""

import json
import os
import sqlite3

from collections import Counter
from datetime import datetime
from pathlib import Path

import chromadb
import duckdb
import pyarrow.parquet as pq
import pytest

from src.data_generation.common import PROJECT_ROOT


# ============================================================
# 1. EXPECTED DATASET CONTRACT
# ============================================================

EXPECTED_TABLES = {
    "employees": 4,
    "skills": 20,
    "roles": 5,
    "employee_journeys": 3,
    "role_skills": 25,
    "job_descriptions": 5,
    "learning_modules": 25,
    "module_skills": 25,
    "module_prerequisites": 16,
    "rubrics": 25,
    "source_documents": 11,
    "skill_evidence": 18,
    "additional_requirements": 2,
    "availability": 48,
    "event_backlog": 3,
}

SYNTHETIC_EMAIL = (
    "employee004@example.invalid"
)


# ============================================================
# 2. SHARED FIXTURES
# ============================================================

@pytest.fixture(scope="module")
def silver_run():

    run_id = os.environ.get("QUALITY_RUN_ID")

    if not run_id:
        pytest.fail("QUALITY_RUN_ID is not configured")

    root = (
        PROJECT_ROOT
        / "data"
        / "silver"
        / "runs"
        / run_id
    )

    report_path = (
        PROJECT_ROOT
        / "outputs"
        / "quality"
        / f"{run_id}.json"
    )

    assert root.is_dir()
    assert report_path.is_file()

    report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    assert report["status"] == "SUCCESS"
    assert report["quality_run_id"] == run_id

    return {
        "root": root,
        "report": report,
    }


@pytest.fixture(scope="module")
def release():

    release_id = os.environ.get(
        "STORAGE_RELEASE_ID"
    )

    if not release_id:
        pytest.fail(
            "STORAGE_RELEASE_ID is not configured"
        )

    root = (
        PROJECT_ROOT
        / "data"
        / "storage"
        / "releases"
        / release_id
    )

    assert root.is_dir(), (
        f"Storage release not found: {root}"
    )

    return root


@pytest.fixture(scope="module")
def silver_tables(silver_run):

    tables = {}

    for path in silver_run["root"].rglob("*.json"):

        if path.stem not in EXPECTED_TABLES:
            continue

        rows = json.loads(
            path.read_text(encoding="utf-8")
        )

        assert isinstance(rows, list)

        tables[path.stem] = rows

    return tables


@pytest.fixture(scope="module")
def parquet_files(release):

    files = {}

    for path in release.rglob("*.parquet"):

        if path.stem in EXPECTED_TABLES:

            assert path.stem not in files, (
                f"Duplicate Parquet table: {path.stem}"
            )

            files[path.stem] = path

    return files


@pytest.fixture(scope="module")
def analytics(release):

    databases = list(release.rglob("*.duckdb"))

    assert len(databases) == 1, (
        "Expected exactly one DuckDB database. "
        "Inspect the release inventory if necessary."
    )

    connection = duckdb.connect(
        str(databases[0]),
        read_only=True,
    )

    yield connection

    connection.close()


@pytest.fixture(scope="module")
def transactional(release):

    candidates = []

    for path in release.rglob("*"):

        if not path.is_file():
            continue

        if path.suffix not in {
            ".db",
            ".sqlite",
            ".sqlite3",
        }:
            continue

        # Do not mistake Chroma's internal SQLite
        # database for our application database.
        if path.name == "chroma.sqlite3":
            continue

        with path.open("rb") as file:

            header = file.read(16)

        if header == b"SQLite format 3\x00":

            candidates.append(path)

    assert len(candidates) == 1, (
        "Expected exactly one application "
        "SQLite database"
    )

    uri = candidates[0].resolve().as_uri()

    connection = sqlite3.connect(
        uri + "?mode=ro",
        uri=True,
    )

    connection.row_factory = sqlite3.Row

    yield connection

    connection.close()


@pytest.fixture(scope="module")
def vector_collection(release, tmp_path_factory):

    import shutil

    databases = list(
        release.rglob("chroma.sqlite3")
    )

    assert len(databases) == 1, (
        "Expected exactly one Chroma persistence "
        "directory"
    )

    # Chroma does not offer a general read-only
    # PersistentClient interface. Work on a copy
    # so tests cannot modify the real release.

    temporary = tmp_path_factory.mktemp(
        "chroma_test"
    )

    copied_store = temporary / "vector_store"

    shutil.copytree(
        databases[0].parent,
        copied_store,
    )

    client = chromadb.PersistentClient(
        path=str(copied_store)
    )

    collections = client.list_collections()

    assert len(collections) == 1, (
        "Expected one evidence collection"
    )

    item = collections[0]

    name = (
        item if isinstance(item, str)
        else item.name
    )

    collection = client.get_collection(
        name=name,
        embedding_function=None,
    )

    return collection


@pytest.fixture(scope="module")
def vector_records(vector_collection):

    return vector_collection.get(
        include=[
            "documents",
            "metadatas",
            "embeddings",
        ]
    )


# ============================================================
# 3. SILVER BASELINE AND INPUT CONTRACT
# ============================================================

def test_selected_quality_run_success(silver_run):

    report = silver_run["report"]

    assert report["accepted_records"] == 235

    assert report[
        "sanitized_document_count"
    ] == 11


def test_silver_table_inventory(silver_tables):

    assert set(silver_tables) == set(
        EXPECTED_TABLES
    )

    assert sum(
        len(rows)
        for rows in silver_tables.values()
    ) == 235


# ============================================================
# 4. PARQUET STORAGE VALIDATION
# ============================================================

def test_parquet_inventory(parquet_files):

    assert set(parquet_files) == set(
        EXPECTED_TABLES
    )


def test_parquet_record_reconciliation(
    parquet_files,
    silver_tables,
):

    for table, path in parquet_files.items():

        count = pq.ParquetFile(
            path
        ).metadata.num_rows

        assert count == len(
            silver_tables[table]
        ), table


def test_parquet_total_records(parquet_files):

    total = sum(

        pq.ParquetFile(
            path
        ).metadata.num_rows

        for path in parquet_files.values()

    )

    assert total == 235


def test_parquet_preserves_unknown_proficiency(
    parquet_files,
):

    table = pq.read_table(
        parquet_files["skill_evidence"]
    )

    rows = table.to_pylist()

    lookup = {
        row["evidence_id"]: row
        for row in rows
    }

    assert lookup["EV006"][
        "proficiency_level"
    ] is None

    assert lookup["EV018"][
        "proficiency_level"
    ] is None

    assert lookup["EV016"][
        "proficiency_level"
    ] == 0


def test_parquet_excludes_invalid_evidence(
    parquet_files,
):

    rows = pq.read_table(
        parquet_files["skill_evidence"]
    ).to_pylist()

    ids = {
        row["evidence_id"]
        for row in rows
    }

    assert not ids.intersection({
        "EV019",
        "EV020",
        "EV021",
        "EV022",
    })


# ============================================================
# 5. DUCKDB ANALYTICAL VALIDATION
# ============================================================

def test_duckdb_table_inventory(analytics):

    rows = analytics.execute(
        "SHOW TABLES"
    ).fetchall()

    names = {
        row[0]
        for row in rows
    }

    assert set(EXPECTED_TABLES) <= names


def test_duckdb_record_reconciliation(
    analytics,
    silver_tables,
):

    for name in EXPECTED_TABLES:

        count = analytics.execute(
            f'SELECT COUNT(*) FROM "{name}"'
        ).fetchone()[0]

        assert count == len(
            silver_tables[name]
        ), name


def test_duckdb_employee_count(analytics):

    result = analytics.execute(
        """
        SELECT COUNT(DISTINCT employee_id)
        FROM employees
        """
    ).fetchone()[0]

    assert result == 4


def test_duckdb_approved_evidence(analytics):

    rows = analytics.execute(
        """
        SELECT
            employee_id,
            COUNT(*) AS evidence_count
        FROM skill_evidence
        WHERE review_status = 'APPROVED'
          AND proficiency_level IS NOT NULL
        GROUP BY employee_id
        """
    ).fetchall()

    assert dict(rows) == {
        "EMP001": 4,
        "EMP002": 5,
        "EMP003": 6,
    }


def test_duckdb_pending_requirements(analytics):

    count = analytics.execute(
        """
        SELECT COUNT(*)
        FROM additional_requirements
        WHERE review_status = 'PENDING'
        """
    ).fetchone()[0]

    assert count == 2


def test_duckdb_baseline_capacity(analytics):

    total = analytics.execute(
        """
        SELECT SUM(learning_hours)
        FROM availability
        """
    ).fetchone()[0]

    assert total == pytest.approx(312.0)


def test_duckdb_poc_capacity(analytics):

    total = analytics.execute(
        """
        SELECT SUM(learning_hours)
        FROM availability
        WHERE employee_id = 'EMP003'
          AND week_number <= 6
        """
    ).fetchone()[0]

    assert total == pytest.approx(36.0)


def test_duckdb_event_backlog(analytics):

    count = analytics.execute(
        """
        SELECT COUNT(*)
        FROM event_backlog
        """
    ).fetchone()[0]

    assert count == 3


def test_duckdb_no_orphan_skill_evidence(
    analytics,
):

    count = analytics.execute(
        """
        SELECT COUNT(*)
        FROM skill_evidence AS e
        LEFT JOIN skills AS s
          ON e.skill_id = s.skill_id
        WHERE s.skill_id IS NULL
        """
    ).fetchone()[0]

    assert count == 0


def test_duckdb_temporal_cutoff(
    analytics,
    silver_run,
):

    cutoff = datetime.fromisoformat(
        silver_run["report"][
            "decision_cutoff"
        ]
    )

    count = analytics.execute(
        """
        SELECT COUNT(*)
        FROM skill_evidence
        WHERE CAST(
            available_at AS TIMESTAMPTZ
        ) > ?
           OR CAST(
            effective_at AS TIMESTAMPTZ
        ) > ?
        """,
        [cutoff, cutoff],
    ).fetchone()[0]

    assert count == 0


# ============================================================
# 6. SQLITE TRANSACTIONAL VALIDATION
# ============================================================

def test_sqlite_integrity(transactional):

    result = transactional.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    assert result == "ok"


def test_sqlite_foreign_key_integrity(
    transactional,
):

    violations = transactional.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    assert violations == []


def test_sqlite_has_application_tables(
    transactional,
):

    rows = transactional.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        """
    ).fetchall()

    assert len(rows) > 0


def test_sqlite_schema_has_primary_keys(
    transactional,
):

    rows = transactional.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        """
    ).fetchall()

    tables_with_pk = []

    for row in rows:

        name = row["name"].replace(
            '"', '""'
        )

        fields = transactional.execute(
            f'PRAGMA table_info("{name}")'
        ).fetchall()

        if any(
            field["pk"] > 0
            for field in fields
        ):

            tables_with_pk.append(name)

    assert tables_with_pk


# ============================================================
# 7. VECTOR INDEX VALIDATION
# ============================================================

def test_vector_collection_not_empty(
    vector_collection,
):

    assert vector_collection.count() > 0


def test_vector_document_coverage(
    vector_records,
    silver_tables,
):

    expected = {

        row["source_id"]

        for row in silver_tables[
            "source_documents"
        ]

    }

    indexed = {

        metadata["source_id"]

        for metadata in vector_records[
            "metadatas"
        ]

    }

    assert indexed == expected


def test_vector_employee_provenance(
    vector_records,
    silver_tables,
):

    owners = {

        row["source_id"]: row["employee_id"]

        for row in silver_tables[
            "source_documents"
        ]

    }

    for metadata in vector_records[
        "metadatas"
    ]:

        assert metadata["employee_id"] == (
            owners[metadata["source_id"]]
        )


def test_vector_future_document_excluded(
    vector_records,
):

    assert all(

        metadata["source_id"] != "DOC012"

        for metadata in vector_records[
            "metadatas"
        ]

    )


def test_vector_privacy(vector_records):

    for document in vector_records[
        "documents"
    ]:

        assert SYNTHETIC_EMAIL not in document


def test_vector_dimensions_consistent(
    vector_records,
):

    embeddings = vector_records[
        "embeddings"
    ]

    assert embeddings is not None

    dimensions = {
        len(vector)
        for vector in embeddings
    }

    assert len(dimensions) == 1

    assert next(iter(dimensions)) > 0


def test_vector_employee_filtered_retrieval(
    vector_collection,
    vector_records,
):

    metadata = vector_records["metadatas"]

    # Use a stored EMP003 vector as the query.
    # This tests database filtering independently
    # of the query vectorizer implementation.

    index = next(

        i

        for i, row in enumerate(metadata)

        if row["employee_id"] == "EMP003"

    )

    query_vector = list(

        vector_records["embeddings"][index]

    )

    result = vector_collection.query(

        query_embeddings=[query_vector],

        n_results=1,

        where={
            "employee_id": "EMP003"
        },

        include=[
            "documents",
            "metadatas",
            "distances",
        ],

    )

    assert len(result["ids"][0]) == 1

    assert all(

        row["employee_id"] == "EMP003"

        for row in result["metadatas"][0]

    )


def test_vector_unknown_employee_returns_no_results(
    vector_collection,
    vector_records,
):

    query_vector = list(

        vector_records["embeddings"][0]

    )

    result = vector_collection.query(

        query_embeddings=[query_vector],

        n_results=1,

        where={
            "employee_id": "EMP999"
        },

        include=["metadatas"],

    )

    assert result["ids"] == [[]]


# ============================================================
# 8. CROSS-STORE RECONCILIATION
# ============================================================

def test_cross_store_employee_counts(
    analytics,
    parquet_files,
):

    duckdb_count = analytics.execute(
        "SELECT COUNT(*) FROM employees"
    ).fetchone()[0]

    parquet_count = pq.ParquetFile(
        parquet_files["employees"]
    ).metadata.num_rows

    assert duckdb_count == parquet_count == 4


def test_cross_store_evidence_identifiers(
    analytics,
    parquet_files,
    silver_tables,
):

    duckdb_ids = {

        row[0]

        for row in analytics.execute(
            "SELECT evidence_id FROM skill_evidence"
        ).fetchall()

    }

    parquet_ids = {

        row["evidence_id"]

        for row in pq.read_table(
            parquet_files["skill_evidence"]
        ).to_pylist()

    }

    silver_ids = {

        row["evidence_id"]

        for row in silver_tables[
            "skill_evidence"
        ]

    }

    assert (
        duckdb_ids
        == parquet_ids
        == silver_ids
    )


def test_silver_disposition_reconciliation(
    silver_run,
):

    report = silver_run["report"]

    assert (

        report["input_structured_records"]

        == report["accepted_records"]

        + report["quarantined_records"]

        + report["deferred_records"]

    )
