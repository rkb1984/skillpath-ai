
"""
SkillPath AI - Controlled Silver dataset loading.
"""

import json
import re

from datetime import datetime
from pathlib import Path

from src.ingestion.utils import (
    safe_path,
    sha256_bytes,
)


DATASET_PATHS = {
    "employees": "master/employees.json",
    "skills": "master/skills.json",
    "roles": "master/roles.json",
    "employee_journeys": "master/employee_journeys.json",
    "role_skills": "master/role_skills.json",
    "job_descriptions": "master/job_descriptions.json",
    "learning_modules": "master/learning_modules.json",
    "module_skills": "master/module_skills.json",
    "module_prerequisites": "master/module_prerequisites.json",
    "rubrics": "master/rubrics.json",
    "source_documents": "evidence/source_documents.json",
    "skill_evidence": "evidence/skill_evidence.json",
    "additional_requirements": "evidence/additional_requirements.json",
    "availability": "schedules/availability.json",
    "event_backlog": "schedules/event_backlog.json",
}


def read_json(path):

    return json.loads(
        Path(path).read_text(encoding="utf-8")
    )


def load_silver_run(
    silver_root,
    report_root,
    quality_run_id,
):

    if not re.fullmatch(
        r"QUALITY_[a-f0-9]{32}",
        quality_run_id,
    ):

        raise ValueError(
            "Invalid quality run identifier"
        )

    silver_dir = safe_path(
        Path(silver_root) / "runs",
        quality_run_id,
    )

    report_path = safe_path(
        report_root,
        f"{quality_run_id}.json",
    )

    report = read_json(report_path)

    if report.get("status") != "SUCCESS":

        raise ValueError(
            "Storage requires a successful quality run"
        )

    if report["quality_run_id"] != quality_run_id:

        raise ValueError(
            "Quality run identity mismatch"
        )

    if report["quality_version"] not in {"1.0.0", "1.0.1"}:

        raise ValueError(
            "Unsupported quality contract version"
        )

    expected_total = (
        report["accepted_records"]
        + report["quarantined_records"]
        + report["deferred_records"]
    )

    if expected_total != report[
        "input_structured_records"
    ]:

        raise ValueError(
            "Quality report does not reconcile"
        )

    if set(report["accepted_counts_by_output"]) != set(
        DATASET_PATHS.values()
    ):

        raise ValueError(
            "Unexpected Silver dataset inventory"
        )

    cutoff = datetime.fromisoformat(
        report["decision_cutoff"]
    )

    if cutoff.utcoffset() is None:

        raise ValueError(
            "Timezone-aware cutoff required"
        )

    datasets = {}

    checksums = {}

    def load_file(relative_path):

        path = safe_path(
            silver_dir,
            relative_path,
        )

        content = path.read_bytes()

        checksums[relative_path] = sha256_bytes(
            content
        )

        return content

    # Load all 15 validated structured datasets.

    for name, relative_path in DATASET_PATHS.items():

        rows = json.loads(
            load_file(relative_path)
        )

        if not isinstance(rows, list):

            raise ValueError(
                f"Invalid Silver dataset: {name}"
            )

        expected_count = report[
            "accepted_counts_by_output"
        ][relative_path]

        if len(rows) != expected_count:

            raise ValueError(
                f"Silver count mismatch: {name}"
            )

        for row in rows:

            lineage = row.get("_lineage", {})

            if lineage.get(
                "bronze_snapshot_id"
            ) != report["bronze_snapshot_id"]:

                raise ValueError(
                    f"Invalid lineage: {name}"
                )

        datasets[name] = rows

    if sum(
        len(rows)
        for rows in datasets.values()
    ) != report["accepted_records"]:

        raise ValueError(
            "Silver total count mismatch"
        )

    # Independently verify temporal evidence eligibility.

    for name in [
        "skill_evidence",
        "source_documents",
        "additional_requirements",
    ]:

        for row in datasets[name]:

            for field in [
                "effective_at",
                "available_at",
            ]:

                value = datetime.fromisoformat(
                    row[field]
                )

                if value.utcoffset() is None:

                    raise ValueError(
                        f"Invalid timestamp: {name}"
                    )

                if value > cutoff:

                    raise ValueError(
                        f"Future record in Silver: {name}"
                    )

    planning_status = json.loads(
        load_file("planning_status.json")
    )

    selected_versions = json.loads(
        load_file("selected_versions.json")
    )

    deferred = json.loads(
        load_file("deferred_records.json")
    )

    if planning_status != report["planning_status"]:

        raise ValueError(
            "Planning status does not match quality report"
        )

    if len(deferred) != report["deferred_records"]:

        raise ValueError(
            "Deferred record count mismatch"
        )

    # Load sanitized documents only.

    documents = []

    seen_ids = set()

    for metadata in datasets["source_documents"]:

        source_id = metadata["source_id"]

        if source_id in seen_ids:

            raise ValueError(
                "Duplicate document identifier"
            )

        relative_path = metadata["file_path"]

        if relative_path != f"documents/{source_id}.txt":

            raise ValueError(
                "Document path mismatch"
            )

        content = load_file(relative_path)

        documents.append({
            "metadata": metadata,
            "text": content.decode("utf-8"),
        })

        seen_ids.add(source_id)

    if len(documents) != report[
        "sanitized_document_count"
    ]:

        raise ValueError(
            "Sanitized document count mismatch"
        )

    return {
        "quality_run_id": quality_run_id,
        "report": report,
        "report_sha256": sha256_bytes(
            report_path.read_bytes()
        ),
        "datasets": datasets,
        "documents": documents,
        "planning_status": planning_status,
        "selected_versions": selected_versions,
        "silver_checksums": checksums,
    }
# ============================================================
# SILVER LOADER ADAPTER
# ============================================================

class SilverLoader:

    """
    Compatibility adapter for StoragePipeline.

    Reuses the existing Silver loading and validation
    function while exposing the object-oriented
    interface expected by the storage pipeline.
    """

    def __init__(
        self,
        silver_root,
        report_root,
    ):

        self.silver_root = Path(silver_root)

        self.report_root = Path(report_root)

    def load(self, quality_run_id):

        bundle = load_silver_run(
            silver_root=self.silver_root,
            report_root=self.report_root,
            quality_run_id=quality_run_id,
        )

        # Preserve the original dataset dictionary
        # and expose the expected alias.

        bundle["tables"] = bundle["datasets"]

        # Group the control datasets under the
        # interface expected by StoragePipeline.

        deferred_path = safe_path(
            self.silver_root / "runs",
            f"{quality_run_id}/deferred_records.json",
        )

        deferred_content = deferred_path.read_bytes()

        if sha256_bytes(deferred_content) != (
            bundle["silver_checksums"][
                "deferred_records.json"
            ]
        ):
            raise ValueError(
                "Deferred records changed during loading"
            )

        bundle["controls"] = {

            "planning_status":
                bundle["planning_status"],

            "selected_versions":
                bundle["selected_versions"],

            "deferred_records":
                json.loads(deferred_content),

        }

        # Preserve source file fingerprints and
        # include the successful quality report.

        bundle["fingerprints"] = {

            **bundle["silver_checksums"],

            "quality_report":
                bundle["report_sha256"],

        }

        return bundle