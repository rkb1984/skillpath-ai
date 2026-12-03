
"""
SkillPath AI - Storage CLI.

Commands:
    build
    inspect
    search
"""

import argparse
import json
import re
import sys

from src.data_generation.common import PROJECT_ROOT

from .pipeline import StoragePipeline

from .vector_store import DocumentRetriever


STORAGE_ROOT = (
    PROJECT_ROOT / "data" / "storage"
)

REPORT_ROOT = (
    PROJECT_ROOT / "outputs" / "storage"
)


def get_release(release_id):

    if not re.fullmatch(
        r"STORE_[a-f0-9]{32}",
        release_id,
    ):

        raise ValueError(
            "Invalid storage release identifier"
        )

    directory = (
        STORAGE_ROOT
        / "releases"
        / release_id
    )

    manifest = json.loads(
        (
            directory / "manifest.json"
        ).read_text(encoding="utf-8")
    )

    if manifest.get("status") != "SUCCESS":

        raise ValueError(
            "Storage release is incomplete"
        )

    if manifest.get(
        "storage_release_id"
    ) != release_id:

        raise ValueError(
            "Storage release identity mismatch"
        )

    return directory, manifest


def main():

    parser = argparse.ArgumentParser(
        description="SkillPath AI Storage CLI"
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    build = commands.add_parser(
        "build"
    )

    build.add_argument(
        "--quality-run-id",
        required=True,
    )

    inspect = commands.add_parser(
        "inspect"
    )

    inspect.add_argument(
        "--release-id",
        required=True,
    )

    search = commands.add_parser(
        "search"
    )

    search.add_argument(
        "--release-id",
        required=True,
    )

    search.add_argument(
        "--employee-id",
        required=True,
    )

    search.add_argument(
        "--query",
        required=True,
    )

    search.add_argument(
        "--top-k",
        type=int,
        default=3,
    )

    args = parser.parse_args()

    try:

        if args.command == "build":

            pipeline = StoragePipeline(
                silver_root=(
                    PROJECT_ROOT / "data" / "silver"
                ),

                quality_report_root=(
                    PROJECT_ROOT
                    / "outputs"
                    / "quality"
                ),

                storage_root=STORAGE_ROOT,

                storage_report_root=REPORT_ROOT,
            )

            result = pipeline.run(
                args.quality_run_id
            )

        elif args.command == "inspect":

            _, result = get_release(
                args.release_id
            )

        elif args.command == "search":

            directory, _ = get_release(
                args.release_id
            )

            retriever = DocumentRetriever(
                directory
            )

            result = retriever.search(
                employee_id=args.employee_id,
                query=args.query,
                top_k=args.top_k,
            )

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
            )
        )

        return 0

    except Exception as error:

        print(
            f"Storage operation failed: {error}",
            file=sys.stderr,
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())
