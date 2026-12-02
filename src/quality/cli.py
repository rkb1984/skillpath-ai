
"""
SkillPath AI - Quality pipeline CLI.

Example:

python -m src.quality.cli \
    --snapshot-id SNAP_<actual_hash>
"""

import argparse
import json
import sys

from datetime import datetime

from src.data_generation.common import (
    PROJECT_ROOT,
    AS_OF_DATE,
)

from .pipeline import QualityPipeline


def main():

    parser = argparse.ArgumentParser(

        description=(
            "SkillPath AI Bronze-to-Silver "
            "quality processing"
        )

    )

    parser.add_argument(

        "--snapshot-id",

        required=True,

        help="Complete Bronze snapshot identifier",

    )

    parser.add_argument(

        "--cutoff",

        default=f"{AS_OF_DATE}T09:00:00+05:30",

        help="Timezone-aware decision cutoff",

    )

    args = parser.parse_args()

    pipeline = QualityPipeline(

        bronze_root=PROJECT_ROOT / "data/bronze",

        silver_root=PROJECT_ROOT / "data/silver",

        quarantine_root=(
            PROJECT_ROOT / "data/quarantine"
        ),

        report_root=PROJECT_ROOT / "outputs/quality",

        registry_path=(
            PROJECT_ROOT / "config/source_registry.yaml"
        ),

    )

    try:

        cutoff = datetime.fromisoformat(
            args.cutoff
        )

        report = pipeline.run(

            snapshot_id=args.snapshot_id,

            cutoff=cutoff,

        )

    except Exception as error:

        print(

            f"Quality processing failed: "
            f"{type(error).__name__}",

            file=sys.stderr,

        )

        print(

            "Inspect outputs/quality for the run report.",

            file=sys.stderr,

        )

        return 1

    print("=" * 60)

    print("SKILLPATH AI - DATA QUALITY REPORT")

    print("=" * 60)

    print(

        json.dumps(
            report,
            indent=2,
        )

    )

    return 0


if __name__ == "__main__":

    sys.exit(main())
