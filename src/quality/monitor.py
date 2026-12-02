
"""
SkillPath AI - Data Quality Monitoring Utility.

Displays the outcome of an explicitly selected
successful quality execution.
"""

import argparse
import json
import re

from src.data_generation.common import (
    PROJECT_ROOT,
)


def load_report(run_id):

    if not re.fullmatch(

        r"QUALITY_[a-f0-9]{32}",

        run_id,

    ):

        raise ValueError(
            "Invalid quality run identifier"
        )

    path = (

        PROJECT_ROOT

        / "outputs"

        / "quality"

        / f"{run_id}.json"

    )

    with path.open(
        encoding="utf-8"
    ) as file:

        report = json.load(file)

    if report.get("status") != "SUCCESS":

        raise ValueError(
            "Only successful quality runs "
            "can be used for monitoring."
        )

    return report


def print_summary(report):

    print("=" * 72)

    print("SKILLPATH AI - DATA QUALITY DASHBOARD")

    print("=" * 72)

    print(
        "Quality run:",
        report["quality_run_id"],
    )

    print(
        "Bronze snapshot:",
        report["bronze_snapshot_id"],
    )

    print(
        "Decision cutoff:",
        report["decision_cutoff"],
    )

    print(
        "Quality rules version:",
        report["quality_version"],
    )

    print("\nRECORD RECONCILIATION")

    print("-" * 72)

    for label, field in [

        (
            "Input records",
            "input_structured_records",
        ),

        (
            "Accepted records",
            "accepted_records",
        ),

        (
            "Quarantined records",
            "quarantined_records",
        ),

        (
            "Deferred records",
            "deferred_records",
        ),

        (
            "Pending review (subset)",
            "pending_review_records",
        ),

        (
            "Acceptance rate (%)",
            "accepted_rate_pct",
        ),

        (
            "Sanitized documents",
            "sanitized_document_count",
        ),

    ]:

        print(
            f"{label:<35}"
            f"{report[field]}"
        )

    total = report[
        "input_structured_records"
    ]

    dispositions = (

        report["accepted_records"]

        + report["quarantined_records"]

        + report["deferred_records"]

    )

    print(

        "\nReconciliation:",

        "PASSED"

        if total == dispositions

        else "FAILED",

    )

    print("\nQUARANTINE RULES")

    print("-" * 72)

    for rule, count in sorted(

        report["quarantine_rules"].items()

    ):

        print(
            f"{rule:<20}"
            f"{count}"
        )

    print("\nPRIVACY REDACTIONS")

    print("-" * 72)

    for category, count in sorted(

        report["privacy_redactions"].items()

    ):

        print(
            f"{category:<20}"
            f"{count}"
        )

    print("\nPLANNING ELIGIBILITY")

    print("-" * 72)

    for row in report["planning_status"]:

        reasons = (

            ", ".join(row["reason_codes"])

            or "-"

        )

        print(

            row["journey_id"],

            row["employee_id"],

            row["planning_status"],

            reasons,

            sep=" | ",

        )

    print("\nExecution duration:")

    print(
        report["duration_seconds"],
        "seconds",
    )

    print("=" * 72)


def main():

    parser = argparse.ArgumentParser(

        description="SkillPath AI quality monitoring"

    )

    parser.add_argument(

        "--run-id",

        required=True,

        help="Successful quality run identifier",

    )

    args = parser.parse_args()

    report = load_report(args.run_id)

    print_summary(report)


if __name__ == "__main__":

    main()