"""Create a validated SkillPath AI demonstration runtime."""

import argparse
import json

from pathlib import Path

from dashboard.services.pipeline_service import (
    run_pipeline,
)


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Create an isolated SkillPath AI runtime."
        )
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Destination for the bootstrap evidence JSON.",
    )

    args = parser.parse_args()

    result = run_pipeline()

    if not result.succeeded:

        print(result.stdout)

        print(result.stderr)

        raise SystemExit(
            result.error
            or "Pipeline execution failed."
        )

    context = result.context

    report = result.report

    evidence = {
        "contract_version": "1.0.0",
        "status": "SUCCESS",
        "run_directory": str(context.run_directory),
        "workspace": str(context.workspace),
        "pipeline_report": str(context.report_path),
        "source_commit": context.source_commit,
        "bronze_snapshot_id": context.bronze_snapshot_id,
        "quality_run_id": context.quality_run_id,
        "storage_release_id": context.storage_release_id,
        "feature_release_id": context.feature_release_id,
        "decision_cutoff": context.decision_cutoff,
        "successful_stages": len(report["stages"]),
        "recorded_stage_seconds": report[
            "total_stage_seconds"
        ],
        "bootstrap_elapsed_seconds": (
            result.elapsed_seconds
        ),
    }

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    args.output.write_text(
        json.dumps(
            evidence,
            indent=2,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            evidence,
            indent=2,
        )
    )

    print("\nPORTABLE RUNTIME BOOTSTRAP: PASS")


if __name__ == "__main__":

    main()