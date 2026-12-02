
"""
SkillPath AI - Bronze Ingestion Pipeline

Supports:
- Batch ingestion
- On-demand source group ingestion
- Simulated individual event ingestion
- Content-addressed snapshots
- Structured logs
- Failed run reports
- Snapshot integrity verification
"""

import json
import shutil
import tempfile

from pathlib import Path
from time import perf_counter
from uuid import uuid4

from .source_registry import (
    load_registry,
    discover_sources,
)

from .logging_config import configure_logger

from .utils import (
    utc_now,
    sha256_bytes,
    canonical_json_bytes,
    safe_path,
    read_source_bytes,
    write_json,
)


class BronzeIngestionPipeline:

    # ========================================================
    # 1. INITIALIZATION
    # ========================================================

    def __init__(
        self,
        source_root,
        bronze_root,
        registry_path,
        log_path,
    ):

        self.source_root = Path(source_root)
        self.bronze_root = Path(bronze_root)

        self.registry_path = Path(registry_path)

        self.snapshots_dir = (
            self.bronze_root / "snapshots"
        )

        self.runs_dir = (
            self.bronze_root / "runs"
        )

        self.staging_dir = (
            self.bronze_root / ".staging"
        )

        for directory in [
            self.snapshots_dir,
            self.runs_dir,
            self.staging_dir,
        ]:

            directory.mkdir(
                parents=True,
                exist_ok=True,
            )

        self.logger = configure_logger(log_path)

    # ========================================================
    # 2. LOGGING
    # ========================================================

    def log(self, event, level="info", **context):

        method = getattr(self.logger, level)

        method(
            event,
            extra={"context": context},
        )

    # ========================================================
    # 3. READ AND FINGERPRINT FILES
    # ========================================================

    def prepare_files(
        self,
        sources,
        registry,
        run_id,
    ):

        settings = registry["ingestion"]

        prepared = []

        for source in sources:

            content = read_source_bytes(
                source["absolute_path"],
                maximum_size=settings[
                    "maximum_file_size_bytes"
                ],
                attempts=settings[
                    "maximum_read_attempts"
                ],
                delay=settings[
                    "retry_delay_seconds"
                ],
            )

            relative_path = source["source_path"]

            metadata = {
                "source_path": relative_path,
                "source_group": source["source_group"],
                "source_system": source["source_system"],
                "bronze_path": f"raw/{relative_path}",
                "file_format": source["file_format"],
                "source_kind": source["source_kind"],
                "size_bytes": len(content),
                "sha256": sha256_bytes(content),
            }

            prepared.append({
                "metadata": metadata,
                "content": content,
            })

            self.log(
                "SOURCE_READ",
                run_id=run_id,
                source_path=relative_path,
                size_bytes=len(content),
                sha256=metadata["sha256"],
            )

        return prepared

    # ========================================================
    # 4. SIMULATED INDIVIDUAL EVENT INGESTION
    # ========================================================

    def prepare_event(
        self,
        event_id,
        registry,
    ):

        """
        Extract one synthetic event from the fixture file.

        This simulates an incoming JSON event message.
        It does not wait for a real external message broker.
        """

        source_path = (
            "schedules/schedule_events.json"
        )

        path = safe_path(
            self.source_root,
            source_path,
        )

        settings = registry["ingestion"]

        raw_content = read_source_bytes(
            path,
            settings["maximum_file_size_bytes"],
            settings["maximum_read_attempts"],
            settings["retry_delay_seconds"],
        )

        events = json.loads(
            raw_content.decode("utf-8")
        )

        matches = [
            event for event in events
            if event["event_id"] == event_id
        ]

        if len(matches) != 1:

            raise ValueError(
                f"Expected exactly one event: {event_id}"
            )

        event = matches[0]

        # Validate identifier before using it as a filename.
        if not event_id.isalnum():

            raise ValueError("Invalid event identifier")

        content = canonical_json_bytes(event)

        metadata = {
            "source_path": source_path,
            "source_group": "schedules",
            "source_system": registry[
                "source_groups"
            ]["schedules"]["source_system"],
            "bronze_path": (
                f"raw/events/{event_id}.json"
            ),
            "file_format": "json",
            "source_kind": "SIMULATED_EVENT",
            "event_id": event_id,
            "source_container_sha256": sha256_bytes(
                raw_content
            ),
            "size_bytes": len(content),
            "sha256": sha256_bytes(content),
        }

        return [{
            "metadata": metadata,
            "content": content,
        }]

    # ========================================================
    # 5. SNAPSHOT IDENTITY
    # ========================================================

    def build_descriptor(
        self,
        prepared,
        registry,
    ):

        files = sorted(
            [
                item["metadata"]
                for item in prepared
            ],
            key=lambda row: row["bronze_path"],
        )

        return {
            "registry_version": registry[
                "registry_version"
            ],
            "dataset_version": registry[
                "dataset_version"
            ],
            "source_groups": sorted({
                row["source_group"]
                for row in files
            }),
            "files": files,
        }

    def calculate_snapshot_id(
        self,
        descriptor,
    ):

        fingerprint = sha256_bytes(
            canonical_json_bytes(descriptor)
        )

        return f"SNAP_{fingerprint}"

    # ========================================================
    # 6. EXISTING SNAPSHOT INTEGRITY
    # ========================================================

    def verify_snapshot(
        self,
        snapshot_path,
        descriptor,
    ):

        """
        Verify manifest identity and stored raw file hashes.
        Never silently reuse a corrupted snapshot.
        """

        manifest_path = (
            snapshot_path / "manifest.json"
        )

        with manifest_path.open(
            encoding="utf-8"
        ) as file:

            manifest = json.load(file)

        existing_descriptor = {
            key: manifest[key]
            for key in descriptor
        }

        if existing_descriptor != descriptor:

            raise ValueError(
                "Snapshot manifest descriptor mismatch"
            )

        expected_id = self.calculate_snapshot_id(
            descriptor
        )

        if (
            manifest["snapshot_id"] != expected_id
            or snapshot_path.name != expected_id
        ):

            raise ValueError(
                "Snapshot identity mismatch"
            )

        expected_paths = {
            record["bronze_path"]
            for record in descriptor["files"]
        }

        actual_paths = {
            path.relative_to(snapshot_path).as_posix()
            for path in (snapshot_path / "raw").rglob("*")
            if path.is_file()
        }

        if actual_paths != expected_paths:

            raise ValueError(
                "Snapshot file inventory mismatch"
            )

        for record in descriptor["files"]:

            path = safe_path(
                snapshot_path,
                record["bronze_path"],
            )

            content = path.read_bytes()

            if len(content) != record["size_bytes"]:

                raise ValueError(
                    f"Snapshot file size mismatch: "
                    f"{record['bronze_path']}"
                )

            if sha256_bytes(content) != record["sha256"]:

                raise ValueError(
                    f"Snapshot checksum mismatch: "
                    f"{record['bronze_path']}"
                )

        if manifest["file_count"] != len(
            descriptor["files"]
        ):

            raise ValueError(
                "Manifest file count mismatch"
            )

        expected_bytes = sum(
            record["size_bytes"]
            for record in descriptor["files"]
        )

        if manifest["total_bytes"] != expected_bytes:

            raise ValueError(
                "Manifest byte count mismatch"
            )

        return manifest

    # ========================================================
    # 7. PUBLISH NEW SNAPSHOT
    # ========================================================

    def publish_snapshot(
        self,
        snapshot_id,
        descriptor,
        prepared,
    ):

        target = (
            self.snapshots_dir / snapshot_id
        )

        manifest = {
            "snapshot_id": snapshot_id,
            "created_at": utc_now(),
            "file_count": len(prepared),
            "total_bytes": sum(
                len(item["content"])
                for item in prepared
            ),
            **descriptor,
        }

        stage = Path(
            tempfile.mkdtemp(
                prefix="stage_",
                dir=self.staging_dir,
            )
        )

        try:

            for item in prepared:

                path = safe_path(
                    stage,
                    item["metadata"]["bronze_path"],
                )

                path.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                path.write_bytes(item["content"])

                # Verify the staged file before publication.
                if sha256_bytes(
                    path.read_bytes()
                ) != item["metadata"]["sha256"]:

                    raise ValueError(
                        "Staged file checksum mismatch"
                    )

            write_json(
                stage / "manifest.json",
                manifest,
            )

            # Local, single-writer prototype publication.
            stage.rename(target)

        except Exception:

            if stage.exists():

                shutil.rmtree(stage)

            raise

        return manifest

    # ========================================================
    # 8. MAIN INGESTION WORKFLOW
    # ========================================================

    def run(
        self,
        mode="batch",
        groups=None,
        event_id=None,
    ):

        started = perf_counter()

        run_id = f"RUN_{uuid4().hex}"

        result = {
            "run_id": run_id,
            "mode": mode,
            "requested_groups": groups,
            "event_id": event_id,
            "started_at": utc_now(),
            "snapshot_id": None,
            "status": "STARTED",
        }

        self.log(
            "INGESTION_STARTED",
            run_id=run_id,
            mode=mode,
        )

        try:

            registry = load_registry(
                self.registry_path
            )

            if mode == "event":

                if not event_id or groups is not None:

                    raise ValueError(
                        "Event mode requires an event ID "
                        "and no source groups"
                    )

                prepared = self.prepare_event(
                    event_id,
                    registry,
                )

            elif mode in {"batch", "on-demand"}:

                if event_id is not None:

                    raise ValueError(
                        "Event ID only allowed in event mode"
                    )

                if mode == "batch" and groups is not None:

                    raise ValueError(
                        "Batch mode requires all source groups"
                    )

                if mode == "on-demand" and not groups:

                    raise ValueError(
                        "Select at least one source group"
                    )

                sources = discover_sources(
                    self.source_root,
                    registry,
                    groups=groups,
                )

                prepared = self.prepare_files(
                    sources,
                    registry,
                    run_id,
                )

            else:

                raise ValueError(
                    f"Unsupported ingestion mode: {mode}"
                )

            descriptor = self.build_descriptor(
                prepared,
                registry,
            )

            snapshot_id = self.calculate_snapshot_id(
                descriptor
            )

            result["snapshot_id"] = snapshot_id

            snapshot_path = (
                self.snapshots_dir / snapshot_id
            )

            if snapshot_path.exists():

                manifest = self.verify_snapshot(
                    snapshot_path,
                    descriptor,
                )

                result["status"] = "REUSED"

                self.log(
                    "SNAPSHOT_REUSED",
                    run_id=run_id,
                    snapshot_id=snapshot_id,
                )

            else:

                manifest = self.publish_snapshot(
                    snapshot_id,
                    descriptor,
                    prepared,
                )

                result["status"] = "SUCCESS"

                self.log(
                    "SNAPSHOT_CREATED",
                    run_id=run_id,
                    snapshot_id=snapshot_id,
                    file_count=manifest["file_count"],
                )

            result["file_count"] = manifest[
                "file_count"
            ]

            result["total_bytes"] = manifest[
                "total_bytes"
            ]

        except Exception as error:

            result["status"] = "FAILED"

            result["error_type"] = type(error).__name__

            # Avoid recording raw source values in error logs.
            result["error_message"] = str(error)

            self.log(
                "INGESTION_FAILED",
                level="error",
                run_id=run_id,
                error_type=type(error).__name__,
            )

            raise

        finally:

            result["finished_at"] = utc_now()

            result["duration_seconds"] = round(
                perf_counter() - started,
                6,
            )

            write_json(
                self.runs_dir / f"{run_id}.json",
                result,
            )

            self.log(
                "INGESTION_FINISHED",
                run_id=run_id,
                status=result["status"],
                duration_seconds=result[
                    "duration_seconds"
                ],
            )

        return result
