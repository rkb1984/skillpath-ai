
"""
SkillPath AI - Storage Release Monitoring.

Independent inspection of materialized storage artifacts.
"""

import argparse
import json
import re
import shutil
import sqlite3
import tempfile

from collections import Counter
from pathlib import Path

import chromadb
import duckdb
import pyarrow.parquet as pq

from src.data_generation.common import PROJECT_ROOT


TABLES = (
    "employees",
    "skills",
    "roles",
    "employee_journeys",
    "role_skills",
    "job_descriptions",
    "learning_modules",
    "module_skills",
    "module_prerequisites",
    "rubrics",
    "source_documents",
    "skill_evidence",
    "additional_requirements",
    "availability",
    "event_backlog",
)


def load_quality_report(run_id):

    if not re.fullmatch(
        r"QUALITY_[a-f0-9]{32}",
        run_id,
    ):
        raise ValueError(
            "Invalid quality run identifier"
        )

    path = (
        PROJECT_ROOT
        / "outputs"
        / "quality"
        / f"{run_id}.json"
    )

    report = json.loads(
        path.read_text(encoding="utf-8")
    )

    if report["status"] != "SUCCESS":

        raise ValueError(
            "Quality run is not successful"
        )

    if report["quality_run_id"] != run_id:

        raise ValueError(
            "Quality report identity mismatch"
        )

    return report


def inspect_parquet(release):

    counts = {}

    for path in release.rglob("*.parquet"):

        if path.stem not in TABLES:
            continue

        if path.stem in counts:

            raise ValueError(
                "Duplicate Parquet dataset"
            )

        counts[path.stem] = pq.ParquetFile(
            path
        ).metadata.num_rows

    return {
        "table_count": len(counts),
        "record_count": sum(counts.values()),
        "records_by_table": counts,
    }


def inspect_duckdb(release):

    databases = list(
        release.rglob("*.duckdb")
    )

    if len(databases) != 1:

        raise ValueError(
            "Expected one DuckDB database"
        )

    connection = duckdb.connect(
        str(databases[0]),
        read_only=True,
    )

    try:

        available = {

            row[0]

            for row in connection.execute(
                "SHOW TABLES"
            ).fetchall()

        }

        counts = {}

        for table in TABLES:

            if table not in available:
                continue

            counts[table] = connection.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]

        capacity = connection.execute(
            """
            SELECT SUM(learning_hours)
            FROM availability
            """
        ).fetchone()[0]

        approved = connection.execute(
            """
            SELECT COUNT(*)
            FROM skill_evidence
            WHERE review_status = 'APPROVED'
              AND proficiency_level IS NOT NULL
            """
        ).fetchone()[0]

        pending = connection.execute(
            """
            SELECT COUNT(*)
            FROM additional_requirements
            WHERE review_status = 'PENDING'
            """
        ).fetchone()[0]

        return {

            "table_count": len(counts),

            "record_count": sum(
                counts.values()
            ),

            "records_by_table": counts,

            "baseline_capacity_hours":
                float(capacity),

            "approved_numerical_evidence":
                approved,

            "pending_requirements": pending,

        }

    finally:

        connection.close()


def inspect_sqlite(release):

    candidates = []

    for path in release.rglob("*"):

        if (
            not path.is_file()
            or path.name == "chroma.sqlite3"
            or path.suffix not in {
                ".db", ".sqlite", ".sqlite3"
            }
        ):
            continue

        with path.open("rb") as file:

            if file.read(16) == (
                b"SQLite format 3\x00"
            ):

                candidates.append(path)

    if len(candidates) != 1:

        raise ValueError(
            "Expected one application SQLite database"
        )

    uri = candidates[0].resolve().as_uri()

    connection = sqlite3.connect(
        uri + "?mode=ro",
        uri=True,
    )

    try:

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        tables = [

            row[0]

            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            ).fetchall()

        ]

        counts = {}

        for table in tables:

            escaped = table.replace('"', '""')

            counts[table] = connection.execute(
                f'SELECT COUNT(*) FROM "{escaped}"'
            ).fetchone()[0]

        return {

            "integrity_check": (
                "PASSED"
                if integrity == [("ok",)]
                else "FAILED"
            ),

            "foreign_key_violations":
                len(foreign_keys),

            "table_count": len(tables),

            "records_by_table": counts,

        }

    finally:

        connection.close()


def inspect_vectors(release):

    databases = list(
        release.rglob("chroma.sqlite3")
    )

    if len(databases) != 1:

        raise ValueError(
            "Expected one Chroma persistence directory"
        )

    with tempfile.TemporaryDirectory() as directory:

        copied_store = (
            Path(directory) / "vector_store"
        )

        shutil.copytree(
            databases[0].parent,
            copied_store,
        )

        client = chromadb.PersistentClient(
            path=str(copied_store)
        )

        collections = client.list_collections()

        if len(collections) != 1:

            raise ValueError(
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

        result = collection.get(
            include=[
                "metadatas",
                "documents",
                "embeddings",
            ]
        )

        employees = Counter(

            row["employee_id"]

            for row in result["metadatas"]

        )

        source_ids = sorted({

            row["source_id"]

            for row in result["metadatas"]

        })

        dimensions = sorted({

            len(vector)

            for vector in result["embeddings"]

        })

        pii_matches = sum(

            "employee004@example.invalid"
            in document

            for document in result["documents"]

        )

        return {

            "collection_name": name,

            "vector_count": collection.count(),

            "unique_source_documents":
                len(source_ids),

            "source_document_ids": source_ids,

            "vectors_by_employee":
                dict(employees),

            "embedding_dimensions": dimensions,

            "future_document_present":
                "DOC012" in source_ids,

            "known_pii_matches": pii_matches,

        }


def build_summary(
    release_id,
    quality_run_id,
):

    if not re.fullmatch(
        r"[A-Za-z0-9_-]+",
        release_id,
    ):
        raise ValueError(
            "Invalid release identifier"
        )

    release = (
        PROJECT_ROOT
        / "data"
        / "storage"
        / "releases"
        / release_id
    )

    if not release.is_dir():

        raise FileNotFoundError(
            "Storage release not found"
        )

    quality = load_quality_report(
        quality_run_id
    )

    parquet = inspect_parquet(release)

    analytical = inspect_duckdb(release)

    transactional = inspect_sqlite(release)

    vector = inspect_vectors(release)

    expected_records = quality[
        "accepted_records"
    ]

    expected_documents = quality[
        "sanitized_document_count"
    ]

    expected_counts = {

        Path(path).stem: count

        for path, count in quality[
            "accepted_counts_by_output"
        ].items()

    }

    checks = {

        "parquet_table_inventory":
            set(parquet["records_by_table"])
            == set(expected_counts),

        "duckdb_table_inventory":
            set(analytical["records_by_table"])
            == set(expected_counts),

        "parquet_record_reconciliation":
            parquet["record_count"]
            == expected_records,

        "duckdb_record_reconciliation":
            analytical["record_count"]
            == expected_records,

        "dataset_level_reconciliation":
            parquet["records_by_table"]
            == analytical["records_by_table"]
            == expected_counts,

        "sqlite_integrity":
            transactional["integrity_check"]
            == "PASSED",

        "sqlite_foreign_key_check":
            transactional[
                "foreign_key_violations"
            ] == 0,

        "vector_document_reconciliation":
            vector["unique_source_documents"]
            == expected_documents,

        "vector_dimensions_consistent":
            len(vector["embedding_dimensions"])
            == 1,

        "future_document_excluded":
            not vector["future_document_present"],

        "known_pii_excluded":
            vector["known_pii_matches"] == 0,

    }

    physical_bytes = sum(

        path.stat().st_size

        for path in release.rglob("*")

        if path.is_file()

    )

    return {

        "storage_release_id": release_id,

        "comparison_quality_run_id":
            quality_run_id,

        "comparison_bronze_snapshot_id":
            quality["bronze_snapshot_id"],

        "decision_cutoff":
            quality["decision_cutoff"],

        "expected_structured_records":
            expected_records,

        "expected_source_documents":
            expected_documents,

        "parquet": parquet,

        "duckdb": analytical,

        "sqlite": transactional,

        "vector_store": vector,

        "physical_storage_bytes":
            physical_bytes,

        "reconciliation_checks": checks,

        "audit_status": (
            "PASSED"
            if all(checks.values())
            else "FAILED"
        ),

    }


def main():

    parser = argparse.ArgumentParser(
        description="SkillPath AI storage audit"
    )

    parser.add_argument(
        "--release-id",
        required=True,
    )

    parser.add_argument(
        "--quality-run-id",
        required=True,
    )

    args = parser.parse_args()

    summary = build_summary(
        args.release_id,
        args.quality_run_id,
    )

    print(
        json.dumps(summary, indent=2)
    )

    if summary["audit_status"] != "PASSED":

        raise SystemExit(1)


if __name__ == "__main__":

    main()
