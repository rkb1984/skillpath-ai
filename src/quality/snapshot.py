
"""
SkillPath AI - Verify complete Bronze snapshots
before Silver transformation.
"""

import csv
import json

from pathlib import Path

from src.ingestion.utils import (
    canonical_json_bytes,
    sha256_bytes,
    safe_path,
)

from src.ingestion.source_registry import load_registry


class SnapshotError(ValueError):

    pass


def verify_full_snapshot(
    snapshot_dir,
    registry_path,
):

    snapshot_dir = Path(snapshot_dir)

    registry = load_registry(registry_path)

    manifest = json.loads(

        (snapshot_dir / "manifest.json").read_text(
            encoding="utf-8"
        )

    )

    descriptor_keys = [

        "registry_version",
        "dataset_version",
        "source_groups",
        "files",

    ]

    descriptor = {

        key: manifest[key]

        for key in descriptor_keys

    }

    expected_id = (

        "SNAP_"
        + sha256_bytes(
            canonical_json_bytes(descriptor)
        )

    )

    if (
        expected_id != manifest["snapshot_id"]
        or expected_id != snapshot_dir.name
    ):

        raise SnapshotError(
            "DQ018: Snapshot identity mismatch"
        )

    for key in [
        "registry_version",
        "dataset_version",
    ]:

        if manifest[key] != registry[key]:

            raise SnapshotError(
                "DQ018: Registry or dataset version mismatch"
            )

    expected = {

        relative_path: (
            group,
            definition["source_system"],
        )

        for group, definition
        in registry["source_groups"].items()

        for relative_path
        in definition["required_files"]

    }

    records = manifest["files"]

    if set(manifest["source_groups"]) != set(
        registry["source_groups"]
    ):

        raise SnapshotError(
            "DQ018: Incomplete source groups"
        )

    actual = {

        row["source_path"]

        for row in records

    }

    if (
        actual != set(expected)
        or len(records) != len(expected)
        or manifest["file_count"] != len(expected)
    ):

        raise SnapshotError(
            "DQ018: Complete batch snapshot required"
        )

    if manifest["total_bytes"] != sum(

        row["size_bytes"] for row in records

    ):

        raise SnapshotError(
            "DQ018: Manifest byte count mismatch"
        )

    expected_raw_paths = {

        row["bronze_path"] for row in records

    }

    actual_raw_paths = {

        path.relative_to(snapshot_dir).as_posix()

        for path in (
            snapshot_dir / "raw"
        ).rglob("*")

        if path.is_file()

    }

    if expected_raw_paths != actual_raw_paths:

        raise SnapshotError(
            "DQ018: Raw file inventory mismatch"
        )

    for row in records:

        source_path = row["source_path"]

        group, system = expected[source_path]

        if (
            row["source_kind"] != "FILE"
            or row["source_group"] != group
            or row["source_system"] != system
            or row["bronze_path"] != f"raw/{source_path}"
        ):

            raise SnapshotError(
                "DQ018: Source provenance mismatch"
            )

        raw_path = safe_path(

            snapshot_dir,
            row["bronze_path"],

        )

        content = raw_path.read_bytes()

        if (
            len(content) != row["size_bytes"]
            or sha256_bytes(content) != row["sha256"]
        ):

            raise SnapshotError(
                f"DQ018: Checksum mismatch: {source_path}"
            )

    return manifest


def read_records(snapshot_dir, source_path):

    """
    Read structured records from a verified Bronze snapshot.
    """

    path = safe_path(

        Path(snapshot_dir) / "raw",

        source_path,

    )

    if path.suffix == ".csv":

        with path.open(
            encoding="utf-8",
            newline="",
        ) as file:

            reader = csv.DictReader(file)

            if (
                not reader.fieldnames
                or len(reader.fieldnames)
                != len(set(reader.fieldnames))
            ):

                raise ValueError(
                    "Invalid CSV header"
                )

            return list(reader)

    if path.suffix == ".json":

        records = json.loads(

            path.read_text(encoding="utf-8")

        )

        if not isinstance(records, list):

            raise ValueError(
                "Expected a JSON array of records"
            )

        return records

    raise ValueError(
        "Unsupported structured source format"
    )