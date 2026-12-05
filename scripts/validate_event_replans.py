"""Independently validate the accepted operational replans."""

import json

from scripts.demo_event_replanning import (
    load_artifacts,
    EVIDENCE_DIR,
)

from src.planning.replanner import ReplanDraft

from src.planning.work_evidence import WorkReconciliation

from src.planning.replan_validation import validate_replan


REFERENCES = {
    "J001":
        "08fca1d021491a2ae3ca532406bfbe44bb84b6ab8111549beb5ff508f1074647",

    "J002":
        "60790191b714c3e1b4a8821ac5635a859364cc5c0cd45d3b0d3a525465fe8123",

    "J003":
        "0a0f2c6490d88013583886ff63995d2f0b33aa6ab2acbf118529042a35c8aecc",
}


EXPECTED = {
    "J001": ("UNKNOWN", 0, 0),

    "J002": ("UNKNOWN", 0, 0),

    "J003": ("INFEASIBLE", 1500, 0),
}


def verify_report(
    report,
    expected,
):

    result = report.as_dict()

    assert result["validation_status"] == "VALID"

    assert result["check_count"] == 9

    assert result["approval_granted"] is False

    assert result[
        "allocation_algorithm_reexecuted"
    ] is False

    assert result[
        "optimality_certified"
    ] is False

    actual = (
        result["full_feasibility"],
        result["unallocated_minutes"],
        result["protected_overload_minutes"],
    )

    assert actual == expected


def print_report(report):

    result = report.as_dict()

    print("=" * 70)

    print("Journey:", result["journey_id"])

    print(
        "Validation status:",
        result["validation_status"],
    )

    print(
        "Business feasibility:",
        result["full_feasibility"],
    )

    print(
        "Unallocated learning minutes:",
        result["unallocated_minutes"],
    )

    print(
        "Protected overload minutes:",
        result["protected_overload_minutes"],
    )

    print(
        "Validated replan SHA256:",
        result["replan_sha256"],
    )

    print(
        "Validation report SHA256:",
        report.fingerprint,
    )

    print(
        "Allocation algorithm reexecuted:",
        result["allocation_algorithm_reexecuted"],
    )

    print("\nVerified constraint categories:")

    for check in result["checks"]:

        print("  PASS:", check)


def main():

    output_dir = (
        EVIDENCE_DIR
        / "canonical-replan-validations"
    )

    output_dir.mkdir(exist_ok=True)

    summary = []

    for journey, expected_hash in REFERENCES.items():

        draft, overlay, work = load_artifacts(
            journey
        )

        candidate = ReplanDraft(
            (
                EVIDENCE_DIR
                / "canonical-replans"
                / f"{journey}.json"
            ).read_bytes()
        )

        assert candidate.fingerprint == expected_hash

        before = candidate.content

        report = validate_replan(
            draft,
            overlay,
            work,
            candidate,
        )

        verify_report(
            report,
            EXPECTED[journey],
        )

        repeat = validate_replan(
            draft,
            overlay,
            work,
            candidate,
        )

        assert report.content == repeat.content

        assert candidate.content == before

        (
            output_dir / f"{journey}.json"
        ).write_bytes(report.content)

        print_report(report)

        summary.append({
            **report.as_dict(),

            "validation_sha256":
                report.fingerprint,
        })

    # Validate the separate synthetic overload scenario.

    draft, overlay, _ = load_artifacts("J001")

    work = WorkReconciliation(
        (
            EVIDENCE_DIR
            / "8.7.3-synthetic-work-reconciliation.json"
        ).read_bytes()
    )

    assert work.fingerprint == (
        "9a7a4620c9e7e472ba4c74bda5d4cce18a02abe529eae085df39991b65370811"
    )

    candidate = ReplanDraft(
        (
            EVIDENCE_DIR
            / "8.7.4-synthetic-overload-replan.json"
        ).read_bytes()
    )

    assert candidate.fingerprint == (
        "98d4e09bb08d10508daa045806aa4d01a56690c5ab8298407d3e6f09174717bb"
    )

    report = validate_replan(
        draft,
        overlay,
        work,
        candidate,
    )

    verify_report(
        report,
        ("INFEASIBLE", 0, 120),
    )

    (
        output_dir / "synthetic-overload.json"
    ).write_bytes(report.content)

    print("\nSYNTHETIC PROTECTED OVERLOAD")

    print_report(report)

    summary.append({
        **report.as_dict(),

        "scenario": "SYNTHETIC_PROTECTED_OVERLOAD",

        "validation_sha256":
            report.fingerprint,
    })

    (
        EVIDENCE_DIR
        / "8.7.5-validation-summary.json"
    ).write_text(
        json.dumps(
            summary,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    assert len(summary) == 4

    print("=" * 70)

    print("THREE AUTHORITATIVE REPLANS: VALID")

    print("SYNTHETIC OVERLOAD REPLAN: VALID")

    print("TOTAL VALIDATION CATEGORIES: 36 PASS")

    print("CHECKPOINT 8.7.5 DEMONSTRATION: PASS")


if __name__ == "__main__":

    main()
