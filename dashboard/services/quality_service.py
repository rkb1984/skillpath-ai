"""Read-only data quality service for SkillPath AI."""

import json
import math

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from dashboard.services.runtime_context import RuntimeContext


class QualitySummary(BaseModel):
    """Validated quality execution summary."""

    model_config = ConfigDict(frozen=True)

    quality_run_id: str
    bronze_snapshot_id: str
    decision_cutoff: str
    quality_version: str
    status: str

    input_records: int
    accepted_records: int
    quarantined_records: int
    deferred_records: int
    pending_review_records: int

    sanitized_documents: int

    reported_acceptance_rate: float
    duration_seconds: float

    @property
    def reconciled_records(self) -> int:

        return (
            self.accepted_records
            + self.quarantined_records
            + self.deferred_records
        )

    @property
    def reconciliation_passed(self) -> bool:

        return (
            self.input_records
            == self.reconciled_records
        )

    @property
    def acceptance_rate(self) -> float | None:

        if self.input_records == 0:
            return None

        return (
            self.accepted_records
            / self.input_records
        ) * 100

    @property
    def quarantine_rate(self) -> float | None:

        if self.input_records == 0:
            return None

        return (
            self.quarantined_records
            / self.input_records
        ) * 100

    @property
    def deferral_rate(self) -> float | None:

        if self.input_records == 0:
            return None

        return (
            self.deferred_records
            / self.input_records
        ) * 100


def read_json(path: Path):

    """Read a persisted JSON artifact."""

    if not path.is_file():

        raise FileNotFoundError(
            f"Required quality artifact missing: {path}"
        )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def read_count(report: dict, field: str) -> int:

    """Read and validate a non-negative integer count."""

    value = report[field]

    if type(value) is not int or value < 0:

        raise ValueError(
            f"Invalid record count: {field}={value}"
        )

    return value


def load_quality_report(
    context: RuntimeContext,
) -> dict:

    """Load the quality report for the active execution."""

    path = (
        context.workspace
        / "outputs"
        / "quality"
        / f"{context.quality_run_id}.json"
    )

    report = read_json(path)

    if not isinstance(report, dict):

        raise ValueError(
            "Quality report must be a JSON object."
        )

    if report.get("status") != "SUCCESS":

        raise ValueError(
            "Only successful quality executions "
            "can be displayed."
        )

    lineage = {
        "quality_run_id": context.quality_run_id,
        "bronze_snapshot_id": context.bronze_snapshot_id,
        "decision_cutoff": context.decision_cutoff,
    }

    for field, expected in lineage.items():

        if report.get(field) != expected:

            raise ValueError(
                f"Quality lineage mismatch: {field}"
            )

    return report


def build_quality_summary(
    report: dict,
) -> QualitySummary:

    """Construct and reconcile quality metrics."""

    summary = QualitySummary(
        quality_run_id=report["quality_run_id"],
        bronze_snapshot_id=report["bronze_snapshot_id"],
        decision_cutoff=report["decision_cutoff"],
        quality_version=report["quality_version"],
        status=report["status"],

        input_records=read_count(
            report,
            "input_structured_records",
        ),

        accepted_records=read_count(
            report,
            "accepted_records",
        ),

        quarantined_records=read_count(
            report,
            "quarantined_records",
        ),

        deferred_records=read_count(
            report,
            "deferred_records",
        ),

        pending_review_records=read_count(
            report,
            "pending_review_records",
        ),

        sanitized_documents=read_count(
            report,
            "sanitized_document_count",
        ),

        reported_acceptance_rate=float(
            report["accepted_rate_pct"]
        ),

        duration_seconds=float(
            report["duration_seconds"]
        ),
    )

    if not summary.reconciliation_passed:

        raise ValueError(
            "Quality record reconciliation failed."
        )

    if (
        summary.pending_review_records
        > summary.accepted_records
    ):

        raise ValueError(
            "Pending review records cannot exceed "
            "accepted records."
        )

    rate = summary.reported_acceptance_rate

    if not math.isfinite(rate) or not 0 <= rate <= 100:

        raise ValueError(
            "Invalid reported acceptance rate."
        )

    if (
        summary.acceptance_rate is not None
        and not math.isclose(
            summary.acceptance_rate,
            rate,
            rel_tol=0,
            abs_tol=0.01,
        )
    ):

        raise ValueError(
            "Reported and calculated acceptance "
            "rates do not reconcile."
        )

    if (
        not math.isfinite(summary.duration_seconds)
        or summary.duration_seconds < 0
    ):

        raise ValueError(
            "Invalid quality execution duration."
        )

    return summary


def load_quality_summary(
    context: RuntimeContext,
) -> QualitySummary:

    report = load_quality_report(context)

    return build_quality_summary(report)


def load_planning_eligibility(
    context: RuntimeContext,
) -> list[dict]:

    """Return recorded journey eligibility decisions."""

    report = load_quality_report(context)

    rows = report["planning_status"]

    if (
        not isinstance(rows, list)
        or not all(isinstance(row, dict) for row in rows)
    ):

        raise ValueError(
            "Invalid planning eligibility structure."
        )

    return rows


def load_quarantine_rules(
    context: RuntimeContext,
) -> dict:

    """Return recorded quarantine rule frequencies."""

    report = load_quality_report(context)

    return report["quarantine_rules"]


def load_privacy_redactions(
    context: RuntimeContext,
) -> dict:

    """Return privacy redaction counts by category."""

    report = load_quality_report(context)

    return report["privacy_redactions"]


def load_pending_features(
    context: RuntimeContext,
) -> list[dict]:

    """Read review-only pending learning requirements."""

    path = context.feature_directory / "pending.json"

    rows = read_json(path)

    if not isinstance(rows, list):

        raise ValueError(
            "Invalid pending feature structure."
        )

    for row in rows:

        if (
            row.get("review_only") is not True
            or row.get("modifies_active_target") is not False
            or row.get("review_status") != "PENDING"
        ):

            raise ValueError(
                "Pending feature violates review-only policy."
            )

    return rows


def load_blocked_features(
    context: RuntimeContext,
) -> list[dict]:

    """Read blocked journeys from the feature release."""

    path = context.feature_directory / "blocked.json"

    rows = read_json(path)

    if not isinstance(rows, list):

        raise ValueError(
            "Invalid blocked feature structure."
        )

    for row in rows:

        if row.get("planning_status") != "BLOCKED":

            raise ValueError(
                "Unexpected status in blocked features."
            )

    return rows

DATASET_OUTPUT_MAPPING = {
    "employees": "master/employees.json",
    "skills": "master/skills.json",
    "roles": "master/roles.json",
    "role_skills": "master/role_skills.json",
    "job_descriptions": "master/job_descriptions.json",
    "learning_modules": "master/learning_modules.json",
    "module_skills": "master/module_skills.json",
    "module_prerequisites": "master/module_prerequisites.json",
    "rubrics": "master/rubrics.json",
    "employee_journeys": "master/employee_journeys.json",
    "source_documents": "evidence/source_documents.json",
    "skill_evidence": "evidence/skill_evidence.json",
    "additional_requirements":
        "evidence/additional_requirements.json",
    "availability": "schedules/availability.json",
    "schedule_events": "schedules/event_backlog.json",
}


def load_dataset_reconciliation(
    context: RuntimeContext,
) -> list[dict]:

    """Reconcile dataset inputs against accepted outputs."""

    report = load_quality_report(context)

    summary = build_quality_summary(report)

    inputs = report["input_counts_by_dataset"]

    outputs = report["accepted_counts_by_output"]

    if set(inputs) != set(DATASET_OUTPUT_MAPPING):

        raise ValueError(
            "Unexpected input dataset inventory."
        )

    if set(outputs) != set(DATASET_OUTPUT_MAPPING.values()):

        raise ValueError(
            "Unexpected accepted output inventory."
        )

    rows = []

    for dataset, output_path in DATASET_OUTPUT_MAPPING.items():

        input_count = read_count(inputs, dataset)

        accepted_count = read_count(
            outputs,
            output_path,
        )

        if accepted_count > input_count:

            raise ValueError(
                f"Accepted records exceed input: {dataset}"
            )

        not_accepted = input_count - accepted_count

        rows.append(
            {
                "dataset": dataset,
                "input_records": input_count,
                "accepted_records": accepted_count,
                "not_accepted_records": not_accepted,
                "acceptance_rate": (
                    accepted_count / input_count * 100
                    if input_count > 0
                    else None
                ),
            }
        )

    if sum(
        row["input_records"] for row in rows
    ) != summary.input_records:

        raise ValueError(
            "Dataset input totals do not reconcile."
        )

    if sum(
        row["accepted_records"] for row in rows
    ) != summary.accepted_records:

        raise ValueError(
            "Dataset accepted totals do not reconcile."
        )

    return rows

def load_deferred_records(
    context: RuntimeContext,
) -> list[dict]:

    """Read and validate temporally deferred records."""

    path = (
        context.quality_directory
        / "deferred_records.json"
    )

    rows = read_json(path)

    if not isinstance(rows, list):

        raise ValueError(
            "Deferred records must be a list."
        )

    summary = load_quality_summary(context)

    if len(rows) != summary.deferred_records:

        raise ValueError(
            "Deferred record count does not reconcile."
        )

    for row in rows:

        if not isinstance(row, dict):

            raise ValueError(
                "Invalid deferred record structure."
            )

        if (
            row.get("bronze_snapshot_id")
            != context.bronze_snapshot_id
        ):

            raise ValueError(
                "Deferred record snapshot mismatch."
            )

        required_fields = {
            "source_path",
            "source_record_number",
            "record_id",
            "rule_ids",
        }

        if not required_fields.issubset(row):

            raise ValueError(
                "Deferred record fields are missing."
            )

    return rows


def load_selected_versions(
    context: RuntimeContext,
) -> dict:

    """Read selected job description and rubric versions."""

    path = (
        context.quality_directory
        / "selected_versions.json"
    )

    content = read_json(path)

    if not isinstance(content, dict):

        raise ValueError(
            "Selected versions must be a JSON object."
        )

    for name in ("job_descriptions", "rubrics"):

        if not isinstance(content.get(name), list):

            raise ValueError(
                f"Invalid selected version inventory: {name}"
            )

    return content


def reconcile_blocked_journeys(
    context: RuntimeContext,
) -> bool:

    """Verify blocked journeys propagate into the feature layer."""

    eligibility = load_planning_eligibility(context)

    blocked_features = load_blocked_features(context)

    quality_blocked = {
        (row["journey_id"], row["employee_id"])
        for row in eligibility
        if row["planning_status"] == "BLOCKED"
    }

    feature_blocked = {
        (row["journey_id"], row["employee_id"])
        for row in blocked_features
    }

    if quality_blocked != feature_blocked:

        raise ValueError(
            "Blocked journey propagation mismatch."
        )

    return True

def load_bronze_manifest(
    context: RuntimeContext,
) -> dict:

    """Read and reconcile the active Bronze snapshot manifest."""

    path = (
        context.workspace
        / "data"
        / "bronze"
        / "snapshots"
        / context.bronze_snapshot_id
        / "manifest.json"
    )

    manifest = read_json(path)

    if not isinstance(manifest, dict):

        raise ValueError(
            "Bronze manifest must be a JSON object."
        )

    if (
        manifest.get("snapshot_id")
        != context.bronze_snapshot_id
    ):

        raise ValueError(
            "Bronze snapshot lineage mismatch."
        )

    files = manifest["files"]

    if (
        not isinstance(files, list)
        or not all(isinstance(row, dict) for row in files)
    ):

        raise ValueError(
            "Invalid Bronze file inventory."
        )

    if len(files) != read_count(
        manifest, "file_count"
    ):

        raise ValueError(
            "Bronze file count does not reconcile."
        )

    source_paths = [
        row["source_path"] for row in files
    ]

    if len(source_paths) != len(set(source_paths)):

        raise ValueError(
            "Duplicate source paths in Bronze manifest."
        )

    total_bytes = sum(
        read_count(row, "size_bytes")
        for row in files
    )

    if total_bytes != read_count(
        manifest, "total_bytes"
    ):

        raise ValueError(
            "Bronze file sizes do not reconcile."
        )

    observed_groups = {
        row["source_group"] for row in files
    }

    if observed_groups != set(
        manifest["source_groups"]
    ):

        raise ValueError(
            "Bronze source groups do not reconcile."
        )

    return manifest


def load_quarantined_records(
    context: RuntimeContext,
) -> list[dict]:

    """Read metadata-only quarantine records."""

    from collections import Counter
    import re

    path = (
        context.workspace
        / "data"
        / "quarantine"
        / "runs"
        / context.quality_run_id
        / "rejected_records.json"
    )

    rows = read_json(path)

    if not isinstance(rows, list):

        raise ValueError(
            "Quarantine records must be a list."
        )

    summary = load_quality_summary(context)

    if len(rows) != summary.quarantined_records:

        raise ValueError(
            "Quarantine record count does not reconcile."
        )

    safe_rows = []

    observed_rules = Counter()

    seen_references = set()

    required_fields = {
        "bronze_snapshot_id",
        "source_path",
        "source_record_number",
        "record_id",
        "rule_ids",
    }

    for row in rows:

        if (
            not isinstance(row, dict)
            or not required_fields.issubset(row)
        ):

            raise ValueError(
                "Invalid quarantine record structure."
            )

        if (
            row["bronze_snapshot_id"]
            != context.bronze_snapshot_id
        ):

            raise ValueError(
                "Quarantine snapshot mismatch."
            )

        rules = row["rule_ids"]

        if (
            not isinstance(rules, list)
            or not rules
            or not all(
                isinstance(rule, str)
                and re.fullmatch(
                    r"DQ[0-9]{3}", rule
                )
                for rule in rules
            )
            or len(rules) != len(set(rules))
        ):

            raise ValueError(
                "Invalid quarantine rule identifiers."
            )

        source_path = row["source_path"]

        record_number = read_count(
            row,
            "source_record_number",
        )

        reference = (
            source_path,
            record_number,
        )

        if reference in seen_references:

            raise ValueError(
                "Duplicate quarantined record reference."
            )

        seen_references.add(reference)

        observed_rules.update(rules)

        safe_rows.append(
            {
                "bronze_snapshot_id":
                    row["bronze_snapshot_id"],

                "source_path":
                    source_path,

                "source_record_number":
                    record_number,

                "record_id":
                    row["record_id"],

                "rule_ids":
                    rules,

                "disposition":
                    "QUARANTINED",
            }
        )

    reported_rules = load_quarantine_rules(
        context
    )

    if dict(observed_rules) != reported_rules:

        raise ValueError(
            "Quarantine rule frequencies do not reconcile."
        )

    return safe_rows