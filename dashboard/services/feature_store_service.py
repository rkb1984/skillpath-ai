"""Read-only feature store exploration and governed retrieval."""

import json
import os
import subprocess
import sys

from datetime import datetime, timezone
from pathlib import Path
from math import fsum

from src.feature_store.unified import FeatureStore

from dashboard.services.runtime_context import (
    RuntimeContext,
)

from dashboard.services.pipeline_service import (
    build_pipeline_environment,
)


CONTROL_FAMILIES = {
    "pending",
    "blocked",
}


def read_json(path: Path):

    """Read a persisted feature artifact."""

    if not path.is_file():
        raise FileNotFoundError(
            f"Feature artifact missing: {path}"
        )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def feature_store_paths(
    context: RuntimeContext,
) -> dict[str, Path]:

    """Resolve store locations for the active workspace."""

    root = (
        context.workspace
        / "outputs"
        / "feature_store"
    )

    return {
        "canonical": context.feature_directory,

        "offline":
            root / "offline"
            / context.feature_release_id,

        "online":
            root / "online"
            / context.feature_release_id,

        "activation":
            root / "active"
            / f"{context.feature_release_id}.json",
    }


def load_manifest(
    context: RuntimeContext,
) -> dict:

    """Read the canonical manifest and verify its lineage."""

    manifest = read_json(
        context.feature_directory / "manifest.json"
    )

    if (
        manifest["feature_release_id"]
        != context.feature_release_id
    ):
        raise ValueError(
            "Feature release identity mismatch."
        )

    lineage = manifest["metadata"]["lineage"]

    expected = {
        "bronze_snapshot_id":
            context.bronze_snapshot_id,

        "quality_run_id":
            context.quality_run_id,

        "storage_release_id":
            context.storage_release_id,

        "decision_cutoff":
            context.decision_cutoff,
    }

    for field, value in expected.items():

        if lineage.get(field) != value:

            raise ValueError(
                f"Feature lineage mismatch: {field}"
            )

    return manifest


def load_registry(
    context: RuntimeContext,
) -> dict:

    """Load registered feature definitions."""

    registry = read_json(
        context.feature_directory / "registry.json"
    )

    manifest = load_manifest(context)

    if set(registry) != set(manifest["counts"]):

        raise ValueError(
            "Registry and manifest families differ."
        )

    required_fields = {
        "definition_document",
        "fields",
        "permitted_use",
        "primary_key",
        "source_checkpoint",
        "temporal_context",
    }

    for family, definition in registry.items():

        if not required_fields.issubset(definition):

            raise ValueError(
                f"Incomplete registry: {family}"
            )

        if not definition["primary_key"]:

            raise ValueError(
                f"Missing primary key: {family}"
            )

    return registry


def load_activation(
    context: RuntimeContext,
) -> dict:

    """Read and validate activation identity."""

    paths = feature_store_paths(context)

    marker = read_json(paths["activation"])

    if (
        marker["feature_release_id"]
        != context.feature_release_id
    ):

        raise ValueError(
            "Activation release mismatch."
        )

    if (
        marker["decision_cutoff"]
        != context.decision_cutoff
    ):

        raise ValueError(
            "Activation cutoff mismatch."
        )

    activated_at = datetime.fromisoformat(
        marker["activated_at"]
    )

    if activated_at.utcoffset() is None:

        raise ValueError(
            "Activation timestamp must include timezone."
        )

    if activated_at > datetime.now(timezone.utc):

        raise ValueError(
            "Activation timestamp is in the future."
        )

    return marker


def load_canonical_family(
    context: RuntimeContext,
    family: str,
) -> list[dict]:

    """Inspect registered canonical feature records."""

    registry = load_registry(context)

    manifest = load_manifest(context)

    if family not in registry:

        raise ValueError(
            f"Unregistered feature family: {family}"
        )

    rows = read_json(
        context.feature_directory
        / f"{family}.json"
    )

    if not isinstance(rows, list):

        raise ValueError(
            "Feature records must be a list."
        )

    if len(rows) != manifest["counts"][family]:

        raise ValueError(
            f"Feature count mismatch: {family}"
        )

    keys = registry[family]["primary_key"]

    observed = set()

    for row in rows:

        if not isinstance(row, dict):

            raise ValueError(
                "Invalid feature record."
            )

        identity = tuple(
            row[key] for key in keys
        )

        if identity in observed:

            raise ValueError(
                f"Duplicate feature key: {identity}"
            )

        observed.add(identity)

    return rows


def load_recorded_audit(
    context: RuntimeContext,
) -> dict:

    """Read the audit captured during pipeline execution."""

    audit = read_json(
        context.logs_directory
        / "08_feature_audit.stdout"
    )

    if (
        audit["feature_release_id"]
        != context.feature_release_id
    ):

        raise ValueError(
            "Recorded audit release mismatch."
        )

    if (
        audit["decision_cutoff"]
        != context.decision_cutoff
    ):

        raise ValueError(
            "Recorded audit cutoff mismatch."
        )

    return audit


def build_feature_inventory(
    context: RuntimeContext,
) -> list[dict]:

    """Reconcile canonical, materialization and audit counts."""

    manifest = load_manifest(context)

    registry = load_registry(context)

    audit = load_recorded_audit(context)

    paths = feature_store_paths(context)

    offline = read_json(
        paths["offline"] / "materialization.json"
    )

    online = read_json(
        paths["online"] / "materialization.json"
    )

    expected = manifest["counts"]

    for name, store in (
        ("offline", offline),
        ("online", online),
    ):

        if (
            store["feature_release_id"]
            != context.feature_release_id
        ):

            raise ValueError(
                f"{name} release mismatch."
            )

        if store["counts"] != expected:

            raise ValueError(
                f"{name} record count mismatch."
            )

    if set(audit["families"]) != set(registry):

        raise ValueError(
            "Audit feature families do not reconcile."
        )

    rows = []

    for family, count in expected.items():

        canonical = load_canonical_family(
            context,
            family,
        )

        fields = len(
            registry[family]["fields"]
        )

        audit_family = audit["families"][family]

        if (
            audit_family["records"] != len(canonical)
            or audit_family["fields"] != fields
        ):

            raise ValueError(
                f"Audit inventory mismatch: {family}"
            )

        rows.append(
            {
                "family": family,

                "canonical_records": len(canonical),

                "offline_records":
                    offline["counts"][family],

                "online_records":
                    online["counts"][family],

                "registered_fields": fields,

                "recorded_audit":
                    audit_family["status"],

                "permitted_use":
                    registry[family]["permitted_use"],
            }
        )

    if sum(
        row["canonical_records"]
        for row in rows
    ) != audit["total_records"]:

        raise ValueError(
            "Total feature records do not reconcile."
        )

    if sum(
        row["registered_fields"]
        for row in rows
    ) != audit["registered_fields"]:

        raise ValueError(
            "Registered fields do not reconcile."
        )

    return rows

def create_feature_store(
    context: RuntimeContext,
) -> FeatureStore:

    """Configure the existing backend against the active run."""

    paths = feature_store_paths(context)

    return FeatureStore(
        source=paths["canonical"].parent,
        offline_root=paths["offline"].parent,
        online_root=paths["online"].parent,
        active_root=paths["activation"].parent,
    )


def retrieve_feature(
    context: RuntimeContext,
    family: str,
    key_values: list[str],
    backend: str,
    as_of: str | None = None,
) -> dict:

    """Retrieve a feature through the governed backend API."""

    registry = load_registry(context)

    if family not in registry:

        raise ValueError(
            f"Unknown family: {family}"
        )

    if backend not in {"online", "offline"}:

        raise ValueError(
            "Invalid feature backend."
        )

    definition = registry[family]

    purpose = definition["permitted_use"]

    if len(key_values) != len(
        definition["primary_key"]
    ):

        raise ValueError(
            "Incomplete feature primary key."
        )

    store = create_feature_store(context)

    session = store.open(
        release_id=context.feature_release_id,
        as_of=as_of,
        backend=backend,
    )

    if family in CONTROL_FAMILIES:

        result = session.control(
            family,
            key_values,
            purpose,
        )

    else:

        result = session.point(
            family,
            key_values,
            purpose,
        )

    if (
        result["feature_release_id"]
        != context.feature_release_id
    ):

        raise ValueError(
            "Retrieved feature release mismatch."
        )

    return result


def compare_feature_record(
    context: RuntimeContext,
    family: str,
    key_values: list[str],
) -> dict:

    """Compare a canonical record with governed store retrieval."""

    registry = load_registry(context)

    keys = registry[family]["primary_key"]

    if len(key_values) != len(keys):

        raise ValueError(
            "Incomplete feature primary key."
        )

    canonical_rows = load_canonical_family(
        context,
        family,
    )

    canonical = next(
        (
            row
            for row in canonical_rows
            if [row[key] for key in keys]
            == key_values
        ),
        None,
    )

    offline = retrieve_feature(
        context,
        family,
        key_values,
        backend="offline",
    )

    online = retrieve_feature(
        context,
        family,
        key_values,
        backend="online",
    )

    offline_row = (
        offline["rows"][0]
        if offline["rows"]
        else None
    )

    online_row = (
        online["rows"][0]
        if online["rows"]
        else None
    )

    parity = (
        canonical is not None
        and canonical == offline_row
        and canonical == online_row
    )

    return {
        "family": family,
        "key": key_values,

        "canonical": canonical,
        "offline": offline_row,
        "online": online_row,

        "offline_status":
            offline["status"],

        "online_status":
            online["status"],

        "selection_mode":
            online["selection_mode"],

        "parity_passed": parity,
    }

def load_competency_records(
    context: RuntimeContext,
    employee_id: str | None = None,
) -> list[dict]:

    """Inspect employee competency features."""

    rows = load_canonical_family(
        context,
        "competency",
    )

    if employee_id is not None:

        rows = [
            row
            for row in rows
            if row["employee_id"] == employee_id
        ]

    return rows


def explain_competency(
    context: RuntimeContext,
    employee_id: str,
    skill_id: str,
) -> dict:

    """Explain the published proficiency using recorded evidence."""

    rows = load_competency_records(
        context,
        employee_id,
    )

    record = next(
        (
            row
            for row in rows
            if row["skill_id"] == skill_id
        ),
        None,
    )

    if record is None:

        raise ValueError(
            "Competency record not found."
        )

    lineage = record["evidence_lineage"]

    if len(lineage) != record["evidence_count"]:

        raise ValueError(
            "Competency evidence count mismatch."
        )

    if not lineage:

        if (
            record["proficiency"] is not None
            or record["status"] != "UNKNOWN"
        ):

            raise ValueError(
                "Unknown competency contract violated."
            )

        return {
            "record": record,
            "evidence": [],
            "total_weight": 0.0,
            "weighted_sum": 0.0,
            "reconstructed_proficiency": None,
            "calculation_matches": True,
        }

    evidence = []

    for row in lineage:

        evidence.append(
            {
                **row,

                "weighted_contribution":
                    row["weight"]
                    * row["proficiency_level"],
            }
        )

    total_weight = fsum(
        row["weight"]
        for row in evidence
    )

    if total_weight <= 0:

        raise ValueError(
            "Observed competency requires positive weight."
        )

    weighted_sum = fsum(
        row["weighted_contribution"]
        for row in evidence
    )

    reconstructed = (
        weighted_sum / total_weight
    )

    matches = (
        abs(
            reconstructed
            - record["proficiency"]
        ) < 1e-9
    )

    return {
        "record": record,
        "evidence": evidence,
        "total_weight": total_weight,
        "weighted_sum": weighted_sum,

        "reconstructed_proficiency":
            reconstructed,

        "calculation_matches": matches,
    }


def load_employee_targets(
    context: RuntimeContext,
    employee_id: str,
) -> list[dict]:

    """Inspect published employee target features."""

    rows = load_canonical_family(
        context,
        "targets",
    )

    return [
        row
        for row in rows
        if row["employee_id"] == employee_id
    ]

def execute_feature_audit(
    context: RuntimeContext,
) -> dict:

    """Execute the existing backend audit in the selected workspace."""

    command = [
        sys.executable,
        "-B",
        "-m",
        "src.feature_store.audit",
        "--feature-release-id",
        context.feature_release_id,
    ]

    environment = build_pipeline_environment()

    environment["PYTHONPATH"] = str(
        context.workspace
    )

    try:

        result = subprocess.run(
            command,

            cwd=context.workspace,

            env=environment,

            capture_output=True,

            text=True,

            check=False,

            timeout=120,
        )

    except subprocess.TimeoutExpired as exc:

        raise RuntimeError(
            "Feature audit exceeded its timeout."
        ) from exc

    if result.returncode != 0:

        raise RuntimeError(
            "Feature audit failed:\n"
            + (result.stderr or result.stdout)
        )

    audit = json.loads(result.stdout)

    if (
        audit["feature_release_id"]
        != context.feature_release_id
    ):

        raise ValueError(
            "New audit release mismatch."
        )

    if audit["status"] != "PASS":

        raise ValueError(
            "Independent audit did not pass."
        )

    return audit