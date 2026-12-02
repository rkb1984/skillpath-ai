
"""
SkillPath AI - Ingestion Command-Line Interface

Examples:

python -m src.ingestion.cli batch

python -m src.ingestion.cli on-demand --groups master

python -m src.ingestion.cli event --event-id EVT003
"""

import argparse
import json
import sys

from pathlib import Path

from .pipeline import BronzeIngestionPipeline

from src.data_generation.common import PROJECT_ROOT


def main():

    parser = argparse.ArgumentParser(
        description="SkillPath AI Bronze ingestion"
    )

    subparsers = parser.add_subparsers(
        dest="mode",
        required=True,
    )

    subparsers.add_parser(
        "batch",
        help="Ingest all registered source files",
    )

    on_demand = subparsers.add_parser(
        "on-demand",
        help="Ingest selected source groups",
    )

    on_demand.add_argument(
        "--groups",
        nargs="+",
        required=True,
    )

    event = subparsers.add_parser(
        "event",
        help="Ingest a simulated individual event",
    )

    event.add_argument(
        "--event-id",
        required=True,
    )

    args = parser.parse_args()

    pipeline = BronzeIngestionPipeline(
        source_root=PROJECT_ROOT / "data" / "source",
        bronze_root=PROJECT_ROOT / "data" / "bronze",
        registry_path=(
            PROJECT_ROOT
            / "config"
            / "source_registry.yaml"
        ),
        log_path=(
            PROJECT_ROOT
            / "outputs"
            / "logs"
            / "ingestion.jsonl"
        ),
    )

    try:

        result = pipeline.run(
            mode=args.mode,
            groups=getattr(
                args,
                "groups",
                None,
            ),
            event_id=getattr(
                args,
                "event_id",
                None,
            ),
        )

    except Exception as error:

        print(
            f"Ingestion failed: {error}",
            file=sys.stderr,
        )

        return 1

    print("\n" + "=" * 60)

    print("INGESTION EXECUTION SUMMARY")

    print("=" * 60)

    print(
        json.dumps(
            result,
            indent=2,
        )
    )

    return 0


if __name__ == "__main__":

    sys.exit(main())