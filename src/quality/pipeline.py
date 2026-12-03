
"""
SkillPath AI - Bronze-to-Silver Quality Pipeline.

Validates source records, preserves lineage, scrubs
supported PII, quarantines invalid observations and
defers information unavailable at the decision cutoff.
"""

import re
import shutil

from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from pydantic import ValidationError

from src.ingestion.utils import (
    utc_now,
    write_json,
    safe_path,
)

from src.data_generation.common import (
    AS_OF_DATE,
    PLANNING_WEEKS,
)

from .schemas import SCHEMAS

from .snapshot import (
    verify_full_snapshot,
    read_records,
)

from .privacy import (
    scrub_record,
    scrub_text,
)

from .rules import (
    MasterDataError,
    validate_master,
    journey_issues,
    competency_issues,
    provenance_issues,
    temporal_issues,
    is_future,
    timestamp,
    conflicting_evidence_indices,
    availability_issues,
    event_issues,
)


QUALITY_VERSION = "1.0.1"


# ============================================================
# 1. PRIMARY KEY DEFINITIONS
# ============================================================

PRIMARY_KEYS = {

    "employees": ("employee_id",),

    "skills": ("skill_id",),

    "roles": ("role_id",),

    "employee_journeys": ("journey_id",),

    "job_descriptions": (
        "role_id",
        "jd_version",
    ),

    "role_skills": (
        "role_id",
        "jd_version",
        "skill_id",
    ),

    "learning_modules": ("module_id",),

    "module_skills": (
        "module_id",
        "skill_id",
    ),

    "module_prerequisites": (
        "module_id",
        "prerequisite_module_id",
    ),

    "rubrics": (
        "rubric_id",
        "rubric_version",
    ),

    "source_documents": ("source_id",),

    "skill_evidence": ("evidence_id",),

    "additional_requirements": ("requirement_id",),

    "availability": (
        "employee_id",
        "week_start",
    ),

    "schedule_events": ("event_id",),

}


CRITICAL_MASTER = {

    "employees",
    "skills",
    "roles",
    "job_descriptions",
    "role_skills",
    "learning_modules",
    "module_skills",
    "module_prerequisites",
    "rubrics",

}


# ============================================================
# 2. QUALITY PIPELINE
# ============================================================

class QualityPipeline:

    def __init__(
        self,
        bronze_root,
        silver_root,
        quarantine_root,
        report_root,
        registry_path,
    ):

        self.bronze_root = Path(bronze_root)

        self.silver_root = Path(silver_root)

        self.quarantine_root = Path(
            quarantine_root
        )

        self.report_root = Path(report_root)

        self.registry_path = Path(registry_path)

    # --------------------------------------------------------
    # Safe identifiers and lineage
    # --------------------------------------------------------

    @staticmethod
    def record_id(row, dataset):

        if not isinstance(row, dict):

            return None

        first_key = PRIMARY_KEYS[dataset][0]

        value = row.get(first_key)

        # Only expose recognized synthetic IDs.
        # Do not put arbitrary invalid values into reports.

        if isinstance(value, str) and re.fullmatch(

            r"(?:EMP|EVT|EV|DOC|REQ|J|M|SK)\d+"
            r"|ROLE_[A-Z_]+"
            r"|R_M\d+",

            value,

        ):

            return value

        return None

    def reference(
        self,
        source,
        index,
        row,
    ):

        return {

            "bronze_snapshot_id": self.snapshot_id,

            "source_path": source,

            "source_record_number": index,

            "record_id": self.record_id(
                row,
                Path(source).stem,
            ),

        }

    def reject(
        self,
        source,
        index,
        row,
        issues,
    ):

        entry = self.reference(
            source,
            index,
            row,
        )

        entry["rule_ids"] = sorted(set(issues))

        self.quarantine.append(entry)

    def defer(
        self,
        source,
        index,
        row,
    ):

        entry = self.reference(
            source,
            index,
            row,
        )

        entry["rule_ids"] = ["DQ014"]

        self.deferred.append(entry)

    # --------------------------------------------------------
    # Schema error classification
    # --------------------------------------------------------

    @staticmethod
    def schema_rule_ids(source, error):

        rules = set()

        for detail in error.errors():

            location = detail["loc"]

            field = location[0] if location else ""

            if (

                source == "master/employee_journeys.json"

                and field == "jd_version"

            ):

                rules.add("DQ002")

            elif field in {
                "proficiency_level",
                "required_level",
                "target_level",
                "expected_exit_level",
            }:

                rules.add("DQ003")

            elif field == "confidence":

                rules.add("DQ012")

            elif field == "duration_hours":

                rules.add("DQ004")

            elif field == "learning_hours":

                rules.add("DQ009")

            else:

                rules.add("DQ001")

        return sorted(rules)

    # --------------------------------------------------------
    # Generic structured record validation
    # --------------------------------------------------------

    def validate_dataset(
        self,
        source,
        extra_rules=None,
        apply_temporal_cutoff=False,
        detect_conflicts=False,
    ):

        dataset = Path(source).stem

        raw = read_records(
            self.snapshot_dir,
            source,
        )

        self.input_counts[dataset] = len(raw)

        schema = SCHEMAS[source]

        key_fields = PRIMARY_KEYS[dataset]

        def get_key(row):

            if not isinstance(row, dict):

                return None

            return tuple(

                str(row.get(field))

                for field in key_fields

            )

        counts = Counter(

            get_key(row)

            for row in raw

            if isinstance(row, dict)

        )

        conflicts = (

            conflicting_evidence_indices(raw, self.cutoff)

            if detect_conflicts

            else set()

        )

        accepted = []

        for index, record in enumerate(
            raw,
            start=1,
        ):

            issues = []

            if (
                isinstance(record, dict)
                and counts[get_key(record)] > 1
            ):

                issues.append("DQ010")

            if index in conflicts:

                issues.append("DQ008")

            try:

                model = schema.model_validate(record)

                row = model.model_dump(mode="json")

            except ValidationError as error:

                issues.extend(

                    self.schema_rule_ids(
                        source,
                        error,
                    )

                )

                self.reject(
                    source,
                    index,
                    record,
                    issues,
                )

                continue

            if (

                "record_version" in row

                and row["record_version"]
                != self.dataset_version

            ):

                issues.append("DQ001")

            if extra_rules is not None:

                issues.extend(extra_rules(row))

            if issues:

                self.reject(
                    source,
                    index,
                    row,
                    issues,
                )

                continue

            if (

                apply_temporal_cutoff

                and is_future(row, self.cutoff)

            ):

                self.defer(
                    source,
                    index,
                    row,
                )

                continue

            row["_lineage"] = {

                "bronze_snapshot_id": self.snapshot_id,

                "source_path": source,

                "source_record_number": index,

            }

            accepted.append(row)

        if (

            dataset in CRITICAL_MASTER

            and len(accepted) != len(raw)

        ):

            raise MasterDataError(

                f"Critical master validation failed: "
                f"{dataset}"

            )

        return accepted

    # --------------------------------------------------------
    # Master data processing
    # --------------------------------------------------------

    def process_master(self):

        master = {}

        for source in SCHEMAS:

            dataset = Path(source).stem

            if dataset not in CRITICAL_MASTER:

                continue

            master[dataset] = self.validate_dataset(
                source
            )

        self.context = validate_master(
            master,
            self.cutoff,
        )

        master["employee_journeys"] = (

            self.validate_dataset(

                "master/employee_journeys.json",

                extra_rules=lambda row:
                    journey_issues(row, self.context),

            )

        )

        self.journeys = {

            row["journey_id"]: row

            for row in master["employee_journeys"]

        }

        # Preserve the selected current JD and rubric versions
        # as explicit derived master-data references.

        self.selected_versions = {

            "job_descriptions": [

                {
                    "role_id": role_id,
                    "jd_version": row["jd_version"],
                }

                for role_id, row
                in self.context["current_jds"].items()

            ],

            "rubrics": [

                {
                    "module_id": module_id,
                    "rubric_id": row["rubric_id"],
                    "rubric_version": row["rubric_version"],
                }

                for module_id, row
                in self.context["active_rubrics"].items()

            ],

        }

        for dataset, rows in master.items():

            self.silver_data[
                f"master/{dataset}.json"
            ] = rows

    # --------------------------------------------------------
    # Document processing
    # --------------------------------------------------------

    def process_documents(self):

        source = "evidence/source_documents.json"

        def document_rules(row):

            issues = temporal_issues(row)

            if (
                row["employee_id"]
                not in self.context["employees"]
            ):

                issues.append("DQ005")

            return issues

        documents = self.validate_dataset(

            source,

            extra_rules=document_rules,

        )

        self.document_lookup = {}

        accepted = []

        registered_paths = {

            row["source_path"]

            for row in self.manifest["files"]

        }

        seen_paths = set()

        for document in documents:

            index = document["_lineage"][
                "source_record_number"
            ]

            relative_path = document["file_path"]

            expected_path = (

                f"documents/{document['source_id']}.txt"

            )

            if (

                relative_path != expected_path

                or relative_path not in registered_paths

                or relative_path in seen_paths

            ):

                self.reject(

                    source,
                    index,
                    document,
                    ["DQ017"],

                )

                continue

            seen_paths.add(relative_path)

            path = safe_path(

                self.snapshot_dir / "raw",

                relative_path,

            )

            try:

                text = path.read_text(
                    encoding="utf-8"
                )

            except (UnicodeError, OSError):

                self.reject(

                    source,
                    index,
                    document,
                    ["DQ017"],

                )

                continue

            if not text.strip():

                self.reject(

                    source,
                    index,
                    document,
                    ["DQ001"],

                )

                continue

            # Retain validated metadata for provenance
            # checking, including deferred documents.

            self.document_lookup[
                document["source_id"]
            ] = document

            if is_future(document, self.cutoff):

                self.defer(
                    source,
                    index,
                    document,
                )

                continue

            clean_text, findings = scrub_text(text)

            self.privacy_counts.update(findings)

            self.clean_documents[
                relative_path
            ] = clean_text

            accepted.append(document)

        self.silver_data[source] = accepted

    # --------------------------------------------------------
    # Competency evidence processing
    # --------------------------------------------------------

    def process_evidence(self):

        def evidence_rules(row):

            return (

                competency_issues(
                    row,
                    self.context,
                )

                + provenance_issues(
                    row,
                    self.document_lookup,
                )

                + temporal_issues(row)

            )

        evidence = self.validate_dataset(

            "evidence/skill_evidence.json",

            extra_rules=evidence_rules,

            apply_temporal_cutoff=True,

            detect_conflicts=True,

        )

        self.silver_data[
            "evidence/skill_evidence.json"
        ] = evidence

        def requirement_rules(row):

            issues = evidence_rules(row)

            journey = self.journeys.get(
                row["journey_id"]
            )

            if (

                journey is None

                or journey["employee_id"]
                != row["employee_id"]

            ):

                issues.append("DQ005")

            return issues

        requirements = self.validate_dataset(

            "evidence/additional_requirements.json",

            extra_rules=requirement_rules,

            apply_temporal_cutoff=True,

        )

        self.silver_data[
            "evidence/additional_requirements.json"
        ] = requirements

    # --------------------------------------------------------
    # Scheduling data processing
    # --------------------------------------------------------

    def process_schedules(self):

        planning_start = date.fromisoformat(
            AS_OF_DATE
        )

        availability = self.validate_dataset(

            "schedules/availability.csv",

            extra_rules=lambda row:
                availability_issues(

                    row,
                    self.context,
                    planning_start,
                    PLANNING_WEEKS,
                    self.cutoff,

                ),

        )

        self.silver_data[
            "schedules/availability.json"
        ] = availability

        events = self.validate_dataset(

            "schedules/schedule_events.json",

            extra_rules=lambda row:
                event_issues(
                    row,
                    self.context,
                    availability,
                ),

        )

        # Events are validated but not applied here.
        # The event backlog is not a baseline feature input.

        self.silver_data[
            "schedules/event_backlog.json"
        ] = events

    # --------------------------------------------------------
    # Planning eligibility
    # --------------------------------------------------------

    def build_planning_status(self):

        availability = self.silver_data[
            "schedules/availability.json"
        ]

        evidence = self.silver_data[
            "evidence/skill_evidence.json"
        ]

        raw_journeys = read_records(

            self.snapshot_dir,

            "master/employee_journeys.json",

        )

        expected_weeks = set(

            range(1, PLANNING_WEEKS + 1)

        )

        results = []

        for raw in raw_journeys:

            if not isinstance(raw, dict):

                continue

            journey_id = self.record_id(
                raw,
                "employee_journeys",
            )

            employee_id = raw.get("employee_id")

            if employee_id not in self.context["employees"]:

                continue

            weeks = {

                row["week_number"]

                for row in availability

                if row["employee_id"] == employee_id

            }

            missing = sorted(
                expected_weeks - weeks
            )

            reasons = []

            if journey_id not in self.journeys:

                reasons.append("INVALID_JOURNEY")

            if missing:

                reasons.append("MISSING_AVAILABILITY")

            approved = [

                row

                for row in evidence

                if row["employee_id"] == employee_id

                and row["review_status"] == "APPROVED"

                and row["proficiency_level"] is not None

            ]

            if not approved:

                reasons.append("NO_APPROVED_EVIDENCE")

            results.append({

                "journey_id": journey_id,

                "employee_id": employee_id,

                "planning_status": (

                    "BLOCKED"

                    if reasons

                    else "READY_FOR_REVIEW"

                ),

                "reason_codes": reasons,

                "missing_weeks": missing,

                "approved_evidence_count": len(
                    approved
                ),

            })

        return results

    # --------------------------------------------------------
    # Privacy transformation and metrics
    # --------------------------------------------------------

    def sanitize_structured_data(self):

        for path, rows in self.silver_data.items():

            clean_rows = []

            for row in rows:

                clean, findings = scrub_record(row)

                self.privacy_counts.update(findings)

                clean_rows.append(clean)

            self.silver_data[path] = clean_rows

    def build_report(self):

        accepted = sum(

            len(rows)

            for rows in self.silver_data.values()

        )

        total = sum(self.input_counts.values())

        rejected = len(self.quarantine)

        deferred = len(self.deferred)

        # Each structured source record must have exactly
        # one primary disposition.

        if total != accepted + rejected + deferred:

            raise RuntimeError(
                "Data disposition reconciliation failed"
            )

        pending = sum(

            row.get("review_status") == "PENDING"

            for rows in self.silver_data.values()

            for row in rows

        )

        rule_counts = Counter(

            rule_id

            for row in self.quarantine

            for rule_id in row["rule_ids"]

        )

        return {

            "quality_run_id": self.run_id,

            "quality_version": QUALITY_VERSION,

            "bronze_snapshot_id": self.snapshot_id,

            "dataset_version": self.dataset_version,

            "decision_cutoff": self.cutoff.isoformat(),

            "input_structured_records": total,

            "accepted_records": accepted,

            "quarantined_records": rejected,

            "deferred_records": deferred,

            "pending_review_records": pending,

            "accepted_rate_pct": (

                round(100 * accepted / total, 2)

                if total else None

            ),

            "privacy_redactions": dict(
                self.privacy_counts
            ),

            "quarantine_rules": dict(rule_counts),

            "input_counts_by_dataset":
                self.input_counts,

            "accepted_counts_by_output": {

                path: len(rows)

                for path, rows
                in self.silver_data.items()

            },

            "sanitized_document_count": len(
                self.clean_documents
            ),

            "planning_status": self.planning_status,

        }

    # --------------------------------------------------------
    # Main workflow
    # --------------------------------------------------------

    def run(
        self,
        snapshot_id,
        cutoff=None,
    ):

        started = perf_counter()

        self.run_id = (
            f"QUALITY_{uuid4().hex}"
        )

        self.snapshot_id = snapshot_id

        self.cutoff = cutoff or datetime.fromisoformat(

            f"{AS_OF_DATE}T09:00:00+05:30"

        )

        if (

            self.cutoff.tzinfo is None

            or self.cutoff.utcoffset() is None

        ):

            raise ValueError(
                "Decision cutoff must include a timezone"
            )

        self.input_counts = {}

        self.quarantine = []

        self.deferred = []

        self.privacy_counts = Counter()

        self.silver_data = {}

        self.clean_documents = {}

        silver_dir = (

            self.silver_root
            / "runs"
            / self.run_id

        )

        quarantine_dir = (

            self.quarantine_root
            / "runs"
            / self.run_id

        )

        report_path = (

            self.report_root

            / f"{self.run_id}.json"

        )

        try:

            if not re.fullmatch(

                r"SNAP_[a-f0-9]{64}",

                snapshot_id,

            ):

                raise ValueError(
                    "Invalid Bronze snapshot identifier"
                )

            self.snapshot_dir = safe_path(

                self.bronze_root / "snapshots",

                snapshot_id,

            )

            self.manifest = verify_full_snapshot(

                self.snapshot_dir,

                self.registry_path,

            )

            self.dataset_version = self.manifest[
                "dataset_version"
            ]

            self.process_master()

            self.process_documents()

            self.process_evidence()

            self.process_schedules()

            self.planning_status = (
                self.build_planning_status()
            )

            self.sanitize_structured_data()

            report = self.build_report()

            # Publish only after validation completes.

            for path, rows in self.silver_data.items():

                write_json(
                    safe_path(silver_dir, path),
                    rows,
                )

            for path, text in self.clean_documents.items():

                destination = safe_path(
                    silver_dir,
                    path,
                )

                destination.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                destination.write_text(
                    text,
                    encoding="utf-8",
                )

            write_json(

                silver_dir / "planning_status.json",

                self.planning_status,

            )

            write_json(

                silver_dir / "selected_versions.json",

                self.selected_versions,

            )

            write_json(

                silver_dir / "deferred_records.json",

                self.deferred,

            )

            write_json(

                quarantine_dir / "rejected_records.json",

                self.quarantine,

            )

            report["status"] = "SUCCESS"

            report["finished_at"] = utc_now()

            report["duration_seconds"] = round(

                perf_counter() - started,

                6,

            )

            # The report is the completion marker.
            # Consumers must require status SUCCESS.

            write_json(report_path, report)

            return report

        except Exception as error:

            # Do not leave partially written data as
            # an apparently successful Silver run.

            shutil.rmtree(
                silver_dir,
                ignore_errors=True,
            )

            shutil.rmtree(
                quarantine_dir,
                ignore_errors=True,
            )

            failure = {

                "quality_run_id": self.run_id,

                "bronze_snapshot_id": self.snapshot_id,

                "quality_version": QUALITY_VERSION,

                "status": "FAILED",

                "error_type": type(error).__name__,

                "quarantined_before_failure":
                    self.quarantine,

                "finished_at": utc_now(),

            }

            if isinstance(error, MasterDataError):

                failure["reason"] = str(error)

            write_json(report_path, failure)

            raise