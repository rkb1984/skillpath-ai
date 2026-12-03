
"""
SkillPath AI - Versioned storage materialization.

Coordinates:
1. Validated Silver dataset loading
2. Parquet and DuckDB analytical storage
3. SQLite transactional storage
4. ChromaDB vector storage
5. Cross-store reconciliation
6. Versioned release publication
"""

import os

from pathlib import Path
from time import perf_counter
from uuid import uuid4

import duckdb
import chromadb
import pyarrow
import sklearn

from src.ingestion.utils import (
    utc_now,
    write_json,
    canonical_json_bytes,
    sha256_bytes,
)

from .silver_loader import SilverLoader

from .olap import build_olap_store

from .oltp import build_oltp_store

from .vector_store import build_vector_store


STORAGE_VERSION = "1.0.0"


# ============================================================
# 1. ATOMIC JSON PUBLICATION
# ============================================================

def atomic_json(path, payload):

    """
    Write JSON through a temporary file and publish
    it using an atomic filesystem replacement.
    """

    path = Path(path)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary = path.with_name(
        f".{path.name}.{uuid4().hex}.tmp"
    )

    try:

        write_json(
            temporary,
            payload,
        )

        os.replace(
            temporary,
            path,
        )

    finally:

        temporary.unlink(
            missing_ok=True
        )


# ============================================================
# 2. STORAGE PIPELINE
# ============================================================

class StoragePipeline:

    def __init__(
        self,
        silver_root,
        quality_report_root,
        storage_root,
        storage_report_root,
    ):

        self.loader = SilverLoader(
            silver_root=silver_root,
            report_root=quality_report_root,
        )

        self.storage_root = Path(
            storage_root
        )

        self.report_root = Path(
            storage_report_root
        )

    # --------------------------------------------------------
    # Normalize analytical builder output
    # --------------------------------------------------------

    @staticmethod
    def analytical_summary(
        counts,
        release_dir,
    ):

        parquet_files = list(
            (release_dir / "parquet").glob(
                "*.parquet"
            )
        )

        return {

            "table_counts":
                counts,

            "structured_records":
                sum(counts.values()),

            "parquet_files":
                len(parquet_files),

            "database_path":
                "analytics.duckdb",

            "parquet_path":
                "parquet",

        }

    # --------------------------------------------------------
    # Normalize transactional builder output
    # --------------------------------------------------------

    @staticmethod
    def transactional_summary(counts):

        return {

            "table_counts":
                counts,

            "database_path":
                "application.sqlite3",

        }

    # --------------------------------------------------------
    # Cross-store reconciliation
    # --------------------------------------------------------

    def reconcile(
        self,
        bundle,
        analytical,
        transactional,
        vector,
    ):

        report = bundle["report"]

        tables = bundle["datasets"]

        expected_counts = {

            name: len(rows)

            for name, rows in tables.items()

        }

        # Verify the 15 analytical datasets.

        if analytical["table_counts"] != (
            expected_counts
        ):

            raise ValueError(
                "Analytical table counts disagree"
            )

        if analytical["structured_records"] != (
            report["accepted_records"]
        ):

            raise ValueError(
                "Analytical record reconciliation failed"
            )

        if analytical["parquet_files"] != len(
            tables
        ):

            raise ValueError(
                "Parquet file reconciliation failed"
            )

        # Reconcile against the actual SQLite schema.
        #
        # journey_state includes the blocked journey.
        # learning_modules includes active modules.
        # event_inbox contains unapplied schedule events.

        expected_transactions = {

            "employees":
                len(tables["employees"]),

            "journey_state":
                len(bundle["planning_status"]),

            "learning_modules":
                sum(
                    row["status"] == "ACTIVE"
                    for row in tables[
                        "learning_modules"
                    ]
                ),

            "learning_plans":
                0,

            "plan_modules":
                0,

            "approval_requests":
                0,

            "event_inbox":
                len(tables["event_backlog"]),

        }

        if transactional["table_counts"] != (
            expected_transactions
        ):

            raise ValueError(
                "Transactional reconciliation failed"
            )

        # Verify vector document count.

        if vector["document_count"] != len(
            bundle["documents"]
        ):

            raise ValueError(
                "Vector document reconciliation failed"
            )

        ready_journeys = sum(

            row["planning_status"]
            == "READY_FOR_REVIEW"

            for row in bundle["planning_status"]

        )

        blocked_journeys = sum(

            row["planning_status"]
            == "BLOCKED"

            for row in bundle["planning_status"]

        )

        return {

            "status":
                "PASSED",

            "analytical_records":
                analytical["structured_records"],

            "transactional_employees":
                transactional["table_counts"][
                    "employees"
                ],

            "transactional_journeys":
                transactional["table_counts"][
                    "journey_state"
                ],

            "ready_journeys":
                ready_journeys,

            "blocked_journeys":
                blocked_journeys,

            "vector_documents":
                vector["document_count"],

        }

    # --------------------------------------------------------
    # Main storage materialization workflow
    # --------------------------------------------------------

    def run(self, quality_run_id):

        started = perf_counter()

        release_id = (
            f"STORE_{uuid4().hex}"
        )

        release_dir = (

            self.storage_root

            / "releases"

            / release_id

        )

        report_path = (

            self.report_root

            / f"{release_id}.json"

        )

        result = {

            "storage_release_id":
                release_id,

            "storage_version":
                STORAGE_VERSION,

            "quality_run_id":
                quality_run_id,

            "started_at":
                utc_now(),

            "status":
                "STARTED",

        }

        try:

            # -----------------------------------------------
            # 1. Load the explicitly selected Silver run
            # -----------------------------------------------

            print("[START] SILVER LOADING")

            bundle = self.loader.load(
                quality_run_id
            )

            quality = bundle["report"]

            print("[SUCCESS] SILVER LOADING")

            release_dir.mkdir(
                parents=True,
                exist_ok=False,
            )

            # -----------------------------------------------
            # 2. Analytical storage
            # -----------------------------------------------

            print("[START] ANALYTICAL STORE")

            analytical_counts = build_olap_store(

                release_dir=release_dir,

                bundle=bundle,

            )

            analytical = self.analytical_summary(

                analytical_counts,

                release_dir,

            )

            print("[SUCCESS] ANALYTICAL STORE")

            # -----------------------------------------------
            # 3. Transactional storage
            # -----------------------------------------------

            print("[START] TRANSACTIONAL STORE")

            transactional_counts = build_oltp_store(

                release_dir=release_dir,

                bundle=bundle,

                release_id=release_id,

            )

            transactional = (
                self.transactional_summary(
                    transactional_counts
                )
            )

            print("[SUCCESS] TRANSACTIONAL STORE")

            # -----------------------------------------------
            # 4. Vector storage
            # -----------------------------------------------

            print("[START] VECTOR STORE")

            vector = build_vector_store(

                bundle=bundle,

                release_dir=release_dir,

            )

            print("[SUCCESS] VECTOR STORE")

            # -----------------------------------------------
            # 5. Cross-store reconciliation
            # -----------------------------------------------

            print("[START] RECONCILIATION")

            reconciliation = self.reconcile(

                bundle,

                analytical,

                transactional,

                vector,

            )

            print("[SUCCESS] RECONCILIATION")

            # -----------------------------------------------
            # 6. Preserve control datasets
            # -----------------------------------------------

            for name, content in bundle[
                "controls"
            ].items():

                write_json(

                    release_dir

                    / "controls"

                    / f"{name}.json",

                    content,

                )

            # -----------------------------------------------
            # 7. Prepare release metadata
            # -----------------------------------------------

            result.update({

                "status":
                    "SUCCESS",

                "bronze_snapshot_id":
                    quality["bronze_snapshot_id"],

                "dataset_version":
                    quality["dataset_version"],

                "quality_version":
                    quality["quality_version"],

                "decision_cutoff":
                    quality["decision_cutoff"],

                "silver_fingerprints":
                    bundle["fingerprints"],

                "silver_content_sha256":
                    sha256_bytes(
                        canonical_json_bytes(
                            bundle["fingerprints"]
                        )
                    ),

                "libraries": {

                    "duckdb":
                        duckdb.__version__,

                    "pyarrow":
                        pyarrow.__version__,

                    "chromadb":
                        chromadb.__version__,

                    "sklearn":
                        sklearn.__version__,

                },

                "analytical":
                    analytical,

                "transactional":
                    transactional,

                "vector":
                    vector,

                "reconciliation":
                    reconciliation,

                "finished_at":
                    utc_now(),

                "duration_seconds":
                    round(
                        perf_counter() - started,
                        6,
                    ),

            })

            # Write the operational report first.

            atomic_json(
                report_path,
                result,
            )

            # Publish the completion marker last.
            # Consumers must require this manifest.

            atomic_json(

                release_dir / "manifest.json",

                result,

            )

            print(
                "[SUCCESS] RELEASE PUBLISHED:",
                release_id,
            )

        except Exception as error:

            result.update({

                "status":
                    "FAILED",

                "error_type":
                    type(error).__name__,

                "finished_at":
                    utc_now(),

                "duration_seconds":
                    round(
                        perf_counter() - started,
                        6,
                    ),

            })

            atomic_json(
                report_path,
                result,
            )

            # Preserve incomplete artifacts for debugging.
            # No successful manifest is published.

            raise

        return result
