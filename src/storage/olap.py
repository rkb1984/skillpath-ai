
"""
SkillPath AI - Analytical storage.

Apache Parquet files and DuckDB analytical tables.

Compatible with strict DuckDB query-result
lifecycle management.
"""

import json

from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from src.storage.silver_loader import DATASET_PATHS


# ============================================================
# 1. DUCKDB EXECUTION HELPERS
# ============================================================

def execute_sql(connection, sql, parameters=None):

    """
    Execute SQL and fully consume its result.

    Prevents unfinished query results from blocking
    subsequent operations on the same connection.
    """

    if parameters is None:

        result = connection.execute(sql)

    else:

        result = connection.execute(
            sql,
            parameters,
        )

    return result.fetchall()


def execute_scalar(connection, sql, parameters=None):

    """
    Execute a query expected to return one scalar.

    Consume the entire result before returning
    the scalar value.
    """

    rows = execute_sql(
        connection,
        sql,
        parameters,
    )

    if len(rows) != 1 or len(rows[0]) != 1:

        raise ValueError(
            "Expected exactly one scalar result"
        )

    return rows[0][0]


# ============================================================
# 2. RECORD NORMALIZATION
# ============================================================

def normalize_record(record):

    """
    Preserve nested structures as JSON strings.

    This keeps analytical table interfaces simple
    while retaining nested source information.
    """

    normalized = {}

    for key, value in record.items():

        if isinstance(value, (dict, list)):

            normalized[key] = json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
            )

        else:

            normalized[key] = value

    return normalized


# ============================================================
# 3. BUILD ANALYTICAL STORAGE
# ============================================================

def build_olap_store(release_dir, bundle):

    release_dir = Path(release_dir)

    parquet_dir = release_dir / "parquet"

    parquet_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    database_path = (
        release_dir / "analytics.duckdb"
    )

    counts = {}

    with duckdb.connect(
        str(database_path)
    ) as connection:

        # ----------------------------------------------------
        # A. Materialize structured Silver datasets
        # ----------------------------------------------------

        for name in DATASET_PATHS:

            print(f"[OLAP] Processing {name}")

            rows = bundle["datasets"][name]

            if not rows:

                raise ValueError(
                    f"Empty dataset not supported "
                    f"by baseline storage contract: {name}"
                )

            normalized = [

                normalize_record(row)

                for row in rows

            ]

            table = pa.Table.from_pylist(
                normalized
            )

            parquet_path = (
                parquet_dir / f"{name}.parquet"
            )

            pq.write_table(

                table,

                parquet_path,

                compression="snappy",

            )

            # Fully consume CREATE TABLE result.

            execute_sql(

                connection,

                f'CREATE TABLE "{name}" AS '
                'SELECT * FROM read_parquet(?)',

                [str(parquet_path)],

            )

            # Fully consume COUNT(*) result.

            count = execute_scalar(

                connection,

                f'SELECT COUNT(*) FROM "{name}"',

            )

            if count != len(rows):

                raise ValueError(
                    f"OLAP reconciliation failed: {name}"
                )

            counts[name] = count

            print(
                f"[OLAP] {name}: "
                f"{count} records verified"
            )

        # ----------------------------------------------------
        # B. Derived planning-status table
        # ----------------------------------------------------

        print("[OLAP] Creating planning_status")

        planning_table = pa.Table.from_pylist([

            normalize_record(row)

            for row in bundle["planning_status"]

        ])

        connection.register(
            "planning_arrow",
            planning_table,
        )

        try:

            execute_sql(

                connection,

                """
                CREATE TABLE planning_status AS
                SELECT * FROM planning_arrow
                """,

            )

        finally:

            connection.unregister(
                "planning_arrow"
            )

        # ----------------------------------------------------
        # C. Selected JD and rubric versions
        # ----------------------------------------------------

        for key, table_name in [

            (
                "job_descriptions",
                "selected_jds",
            ),

            (
                "rubrics",
                "selected_rubrics",
            ),

        ]:

            print(
                f"[OLAP] Creating {table_name}"
            )

            rows = bundle[
                "selected_versions"
            ][key]

            arrow_table = pa.Table.from_pylist(
                rows
            )

            connection.register(

                "selected_arrow",

                arrow_table,

            )

            try:

                execute_sql(

                    connection,

                    f'CREATE TABLE "{table_name}" AS '
                    'SELECT * FROM selected_arrow',

                )

            finally:

                connection.unregister(
                    "selected_arrow"
                )

        # ----------------------------------------------------
        # D. Approved numerical evidence view
        # ----------------------------------------------------

        print("[OLAP] Creating analytical views")

        execute_sql(

            connection,

            """
            CREATE VIEW approved_evidence AS

            SELECT

                e.*,

                s.skill_name AS master_skill_name,

                s.category

            FROM skill_evidence e

            JOIN skills s

                ON e.skill_id = s.skill_id

            WHERE e.review_status = 'APPROVED'

              AND e.proficiency_level IS NOT NULL
            """,

        )

        # ----------------------------------------------------
        # E. Current target competency requirements
        # ----------------------------------------------------

        execute_sql(

            connection,

            """
            CREATE VIEW journey_target_skills AS

            SELECT

                j.journey_id,

                j.employee_id,

                j.journey_type,

                j.target_role_id,

                r.skill_id,

                s.skill_name,

                r.target_level,

                r.importance_weight,

                r.jd_version

            FROM employee_journeys j

            JOIN selected_jds v

                ON j.target_role_id = v.role_id

               AND j.jd_version = v.jd_version

            JOIN role_skills r

                ON r.role_id = v.role_id

               AND r.jd_version = v.jd_version

            JOIN skills s

                ON r.skill_id = s.skill_id
            """,

        )

        # ----------------------------------------------------
        # F. Approved additional requirements
        # ----------------------------------------------------

        execute_sql(

            connection,

            """
            CREATE VIEW
                approved_additional_requirements AS

            SELECT *

            FROM additional_requirements

            WHERE review_status = 'APPROVED'
            """,

        )

        # ----------------------------------------------------
        # G. Learning capacity summary
        # ----------------------------------------------------

        execute_sql(

            connection,

            """
            CREATE VIEW employee_capacity_summary AS

            SELECT

                employee_id,

                COUNT(*) AS available_weeks,

                SUM(learning_hours)
                    AS total_learning_hours

            FROM availability

            GROUP BY employee_id
            """,

        )

        # ----------------------------------------------------
        # H. Active learning modules and selected rubrics
        # ----------------------------------------------------

        execute_sql(

            connection,

            """
            CREATE VIEW active_module_rubrics AS

            SELECT

                m.module_id,

                m.module_name,

                m.duration_hours,

                r.rubric_id,

                r.rubric_version,

                r.pass_threshold,

                r.reviewer_role,

                r.practical_task

            FROM learning_modules m

            JOIN selected_rubrics v

                ON m.module_id = v.module_id

            JOIN rubrics r

                ON v.rubric_id = r.rubric_id

               AND v.rubric_version = r.rubric_version

            WHERE m.status = 'ACTIVE'
            """,

        )

        # ----------------------------------------------------
        # I. Final analytical verification
        # ----------------------------------------------------

        total = sum(counts.values())

        expected_total = bundle["report"][
            "accepted_records"
        ]

        if total != expected_total:

            raise ValueError(
                "Analytical total reconciliation failed"
            )

        print(
            f"[OLAP] Structured datasets: "
            f"{len(counts)}"
        )

        print(
            f"[OLAP] Structured records: {total}"
        )

        print(
            "[OLAP] Analytical reconciliation: PASSED"
        )

    # Preserve the interface expected by StoragePipeline.

    return counts
