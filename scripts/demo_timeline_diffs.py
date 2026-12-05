"""Generate timeline differences for accepted event replans."""

import json

from scripts.demo_event_replanning import (
    load_artifacts,
    EVIDENCE_DIR,
)

from scripts.validate_event_replans import (
    REFERENCES as REPLAN_REFERENCES,
)

from src.planning.replanner import ReplanDraft

from src.planning.work_evidence import (
    WorkReconciliation,
)

from src.planning.timeline_diff import (
    build_timeline_diff,
)


VALIDATION_REFERENCES = {
    "J001":
        "82da28cdcbca9f6bba77f0ee8c4555e8ba243b85d2af0050a52fec9071cfc280",

    "J002":
        "9ba448f81301236e2e8f6772399fc36fa0eb75d606e3452aa7b6e6a1db33e209",

    "J003":
        "2887e627837f392b7fe40e991f8fd87c438d353b44fc9d5826861d300362e24a",

    "synthetic-overload":
        "9f34638b0e55d5df95a040d13f6e54a75f6bde330bc1431d1fd36a1a6051bea1",
}


EXPECTED = {
    "J001": (-720, 0, 0, 21),

    "J002": (-720, 0, 0, 28),

    "J003": (-540, -900, 900, None),
}


def print_difference(diff):

    data = diff.as_dict()

    summary = data["summary"]

    print("=" * 75)

    print("Journey:", data["journey_id"])

    print("Events:", data["event_ids"])

    print("TimelineDiff SHA256:", diff.fingerprint)

    print(
        "Validation SHA256:",
        data["validation_sha256"],
    )

    print("\nSummary:")

    for key, value in summary.items():

        print(" ", key, "=", value)

    print("\nModule timeline movements:")

    for row in data["module_changes"]:

        change = row[
            "completion_week_change"
        ]

        print(
            row["module_id"],
            "before:", change["before"],
            "after:", change["after"],
            "movement:", change["movement"],
            "delta_days:", change["delta_days"],
            "shortage_delta:",
            row["unallocated_delta_minutes"],
        )

    print("\nAssessment anchor movements:")

    for row in data["assessment_changes"]:

        change = row["learning_anchor_change"]

        print(
            row["evaluation_id"],
            change["before"],
            "->",
            change["after"],
            change["movement"],
            "execution eligible:",
            row["eligible_for_execution"],
        )

    print("\nWeekly capacity/allocation differences:")

    for row in data["weekly_changes"]:

        if not row["reason_codes"]:
            continue

        print(
            row["week_start"],
            "capacity:",
            row["capacity_delta_minutes"],
            "allocation:",
            row["allocation_delta_minutes"],
            "excluded:",
            row["excluded_capacity_minutes"],
            "reasons:",
            row["reason_codes"],
        )

    print("\nRevised exceptions:")

    for row in data["after_exceptions"]:
        print(" ", row)


def main():

    output_dir = (
        EVIDENCE_DIR
        / "canonical-timeline-diffs"
    )

    output_dir.mkdir(exist_ok=True)

    summaries = []

    for journey in EXPECTED:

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

        assert candidate.fingerprint == (
            REPLAN_REFERENCES[journey]
        )

        diff = build_timeline_diff(
            draft,
            overlay,
            work,
            candidate,
        )

        repeat = build_timeline_diff(
            draft,
            overlay,
            work,
            candidate,
        )

        assert diff.content == repeat.content

        data = diff.as_dict()

        assert data["validation_sha256"] == (
            VALIDATION_REFERENCES[journey]
        )

        summary = data["summary"]

        observed = (
            summary["capacity_delta_minutes"],
            summary["allocation_delta_minutes"],
            summary["unallocated_delta_minutes"],
            summary[
                "journey_completion_anchor_change"
            ]["delta_days"],
        )

        assert observed == EXPECTED[journey], (
            journey,
            observed,
            EXPECTED[journey],
        )

        assert (
            data["independent_assessments_unchanged"]
            is True
        )

        assert data["approval_granted"] is False

        assert data["assessment_pass_inferred"] is False

        (
            output_dir / f"{journey}.json"
        ).write_bytes(diff.content)

        summaries.append({
            "journey_id": journey,
            "timeline_diff_sha256": diff.fingerprint,
            **summary,
        })

        print_difference(diff)

    # -----------------------------------------------
    # Separate synthetic protected-overload scenario.
    # -----------------------------------------------

    draft, overlay, _ = load_artifacts("J001")

    work = WorkReconciliation(
        (
            EVIDENCE_DIR
            / "8.7.3-synthetic-work-reconciliation.json"
        ).read_bytes()
    )

    candidate = ReplanDraft(
        (
            EVIDENCE_DIR
            / "8.7.4-synthetic-overload-replan.json"
        ).read_bytes()
    )

    assert work.fingerprint == (
        "9a7a4620c9e7e472ba4c74bda5d4cce18a02abe529eae085df39991b65370811"
    )

    assert candidate.fingerprint == (
        "98d4e09bb08d10508daa045806aa4d01a56690c5ab8298407d3e6f09174717bb"
    )

    diff = build_timeline_diff(
        draft,
        overlay,
        work,
        candidate,
    )

    data = diff.as_dict()

    assert data["validation_sha256"] == (
        VALIDATION_REFERENCES["synthetic-overload"]
    )

    summary = data["summary"]

    assert summary["completed_minutes"] == 240

    assert summary["protected_minutes"] == 240

    assert summary["allocation_delta_minutes"] == -240

    assert summary["unallocated_delta_minutes"] == 0

    assert summary["protected_overload_minutes"] == 120

    assert summary["after_full_feasibility"] == (
        "INFEASIBLE"
    )

    (
        output_dir / "synthetic-overload.json"
    ).write_bytes(diff.content)

    summaries.append({
        "journey_id": "J001",
        "scenario": "SYNTHETIC_PROTECTED_OVERLOAD",
        "timeline_diff_sha256": diff.fingerprint,
        **summary,
    })

    print("\nSYNTHETIC PROTECTED OVERLOAD")

    print_difference(diff)

    (
        EVIDENCE_DIR
        / "8.7.6-timeline-diff-summary.json"
    ).write_text(
        json.dumps(
            summaries,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    assert len(summaries) == 4

    print("=" * 75)

    print("THREE AUTHORITATIVE TIMELINE DIFFS: PASS")

    print("SYNTHETIC OVERLOAD TIMELINE DIFF: PASS")

    print("VALIDATION FINGERPRINT PRESERVATION: PASS")

    print("CHECKPOINT 8.7.6 DEMONSTRATION: PASS")


if __name__ == "__main__":

    main()
