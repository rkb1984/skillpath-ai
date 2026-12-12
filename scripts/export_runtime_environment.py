"""Export shell configuration for a validated runtime."""

import argparse
import shlex

from pathlib import Path

from dashboard.services.runtime_context import (
    load_runtime_context,
)


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Export validated runtime environment variables."
        )
    )

    parser.add_argument(
        "runtime",
        type=Path,
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    context = load_runtime_context(
        args.runtime
    )

    variables = {
        "DEMO_RUN": str(context.run_directory),
        "BRONZE_SNAPSHOT_ID": context.bronze_snapshot_id,
        "QUALITY_RUN_ID": context.quality_run_id,
        "STORAGE_RELEASE_ID": context.storage_release_id,
        "FEATURE_RELEASE_ID": context.feature_release_id,
        "DECISION_CUTOFF": context.decision_cutoff,
    }

    lines = [
        "# SkillPath AI validated runtime configuration",
    ]

    for name, value in variables.items():

        lines.append(
            f"export {name}={shlex.quote(str(value))}"
        )

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    args.output.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    print("Runtime:", context.run_directory)

    print("Variables exported:", len(variables))

    print("Output:", args.output)

    print("PORTABLE RUNTIME CONFIGURATION: PASS")


if __name__ == "__main__":

    main()