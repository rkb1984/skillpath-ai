
"""
SkillPath AI - Ingestion Monitoring Summary.
"""

import json

from collections import Counter
from pathlib import Path

from src.data_generation.common import PROJECT_ROOT


def main():

    bronze = (
        PROJECT_ROOT / "data" / "bronze"
    )

    runs = [
        json.loads(
            path.read_text(encoding="utf-8")
        )
        for path in (
            bronze / "runs"
        ).glob("RUN_*.json")
    ]

    manifests = [
        json.loads(
            path.read_text(encoding="utf-8")
        )
        for path in (
            bronze / "snapshots"
        ).glob("*/manifest.json")
    ]

    statuses = Counter(
        row["status"] for row in runs
    )

    modes = Counter(
        row["mode"] for row in runs
    )

    total = len(runs)

    successful = (
        statuses["SUCCESS"]
        + statuses["REUSED"]
    )

    success_rate = (
        100 * successful / total
        if total else None
    )

    average_duration = (
        sum(
            row["duration_seconds"]
            for row in runs
        ) / total
        if total else None
    )

    summary = {
        "total_ingestion_runs": total,
        "successful_new_snapshots": statuses[
            "SUCCESS"
        ],
        "reused_snapshot_runs": statuses[
            "REUSED"
        ],
        "failed_runs": statuses["FAILED"],
        "successful_run_rate_pct": (
            round(success_rate, 2)
            if success_rate is not None
            else None
        ),
        "unique_snapshots": len(manifests),
        "stored_raw_files": sum(
            row["file_count"]
            for row in manifests
        ),
        "stored_raw_bytes": sum(
            row["total_bytes"]
            for row in manifests
        ),
        "average_run_duration_seconds": (
            round(average_duration, 6)
            if average_duration is not None
            else None
        ),
        "runs_by_mode": dict(modes),
    }

    print(
        json.dumps(
            summary,
            indent=2,
        )
    )

    return summary


if __name__ == "__main__":
    main()
