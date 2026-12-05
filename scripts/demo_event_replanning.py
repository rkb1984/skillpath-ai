"""Replay accepted operational overlays and work evidence."""

import json
import os
from pathlib import Path

from src.planning.scheduler import ScheduleDraft

from src.planning.capacity_overlay import CapacityOverlay

from src.planning.work_evidence import WorkReconciliation

from src.planning.replanner import build_replan


BASELINE_DIR = (
    Path.home()
    / "skillpath-evidence/session8/8.6-persistence"
    / "canonical-schedules"
)

EVIDENCE_DIR = Path(os.environ["EVIDENCE_DIR"])


REFERENCES = {
    "J001": (
        "4572ec51e3c56e0b2a3ad649da9bb0994b23ad3f47648981ce9b3f8c237c4c07",
        "00916bc8f9820b3d488efec75cdbdfde429c032fc34114689e026214ef022011",
        "739658cd60ade5fc7d6eead0528f142c73a89fccef4e600c3bb2f13e73b3fe47",
    ),
    "J002": (
        "74f37cea0813ac168feba3d48a47ddd62670bc8961478ca3812fb2b00dacb975",
        "d07699acc16ceb11535942488751230e79457723cb1d95b6efe2011810b72a70",
        "20cb344772ffcda117f174c150c84c731a47bec8d51dd83d0b42ea6bdc4b5401",
    ),
    "J003": (
        "aa08629aeb73b33bb3960279c5032cfb33b62c9425f169b093f22769b655efc7",
        "96c1980b7a9e65860518ca4334853067d68999e1e42ae1fdccf1a3b9acdbe3ac",
        "5d1d3cda485663eaa5178650a38ed487c5276cef1f5d269ba573458603247ce1",
    ),
}


EXPECTED = {
    "J001": (4560, 1440, 0, "UNKNOWN"),
    "J002": (2880, 1200, 0, "UNKNOWN"),
    "J003": (1260, 1260, 1500, "INFEASIBLE"),
}


def load_artifacts(journey):

    draft = ScheduleDraft(
        (
            BASELINE_DIR
            / f"{journey}.json"
        ).read_bytes()
    )

    overlay = CapacityOverlay(
        (
            EVIDENCE_DIR
            / "canonical-capacity-overlays"
            / f"{journey}.json"
        ).read_bytes()
    )

    work = WorkReconciliation(
        (
            EVIDENCE_DIR
            / "canonical-work-reconciliations"
            / f"{journey}.json"
        ).read_bytes()
    )

    assert (
        draft.fingerprint,
        overlay.fingerprint,
        work.fingerprint,
    ) == REFERENCES[journey]

    return draft, overlay, work


def print_result(result):

    data = result.as_dict()

    print("=" * 70)
    print("Journey:", data["journey_id"])
    print("As of:", data["as_of"])

    for field in (
        "required_minutes",
        "completed_minutes",
        "protected_minutes",
        "outstanding_minutes",
        "revised_capacity_minutes",
        "excluded_capacity_minutes",
        "eligible_capacity_minutes",
        "flexible_allocated_minutes",
        "allocated_minutes",
        "unallocated_minutes",
        "protected_overload_minutes",
    ):
        print(
            field,
            "=",
            data[field],
            "minutes;",
            data[field] / 60,
            "hours",
        )

    print(
        "Learning allocation status:",
        data["learning_allocation_status"],
    )

    print(
        "Full feasibility:",
        data["full_feasibility"],
    )

    print("Replan SHA256:", result.fingerprint)

    print("\nRevised allocations:")

    for row in data["allocations"]:

        print(
            row["week_start"],
            row["within_week_sequence"],
            row["module_id"],
            row["minutes"],
            row["allocation_kind"],
        )

    print("\nModule completion anchors:")

    for row in data["modules"]:

        print(
            row["module_id"],
            "completion:",
            row["completion_week"],
            "unallocated:",
            row["unallocated_minutes"],
        )

    print("\nExceptions:")

    for row in data["exceptions"]:
        print(row)


def main():

    output_dir = (
        EVIDENCE_DIR
        / "canonical-replans"
    )

    output_dir.mkdir(exist_ok=True)

    summary = []

    for journey in REFERENCES:

        draft, overlay, work = load_artifacts(
            journey
        )

        replan = build_replan(
            draft, overlay, work
        )

        repeat = build_replan(
            draft, overlay, work
        )

        assert replan.content == repeat.content

        result = replan.as_dict()

        observed = (
            result["eligible_capacity_minutes"],
            result["allocated_minutes"],
            result["unallocated_minutes"],
            result["full_feasibility"],
        )

        assert observed == EXPECTED[journey], (
            journey, observed, EXPECTED[journey]
        )

        original = draft.as_dict()["schedule"]

        assert [
            m["module_id"]
            for m in original["modules"]
        ] == [
            m["module_id"]
            for m in result["modules"]
        ]

        original_milestones = {
            x["module_id"]: x
            for x in original[
                "module_evaluation_milestones"
            ]
        }

        for milestone in result[
            "module_evaluation_milestones"
        ]:

            previous = original_milestones[
                milestone["module_id"]
            ]

            for key in (
                "evaluation_id",
                "rubric_sha256",
                "assessment_duration_hours",
                "prerequisite_pass_evaluation_ids",
                "review_status",
            ):

                assert (
                    milestone[key] == previous[key]
                ), (journey, key)

            assert (
                milestone["eligible_for_execution"]
                is False
            )

            assert milestone["scheduled_week"] is None

        assert result["independent_assessments"] == (
            original["independent_assessments"]
        )

        (
            output_dir / f"{journey}.json"
        ).write_bytes(replan.content)

        print_result(replan)

        summary.append({
            "journey_id": journey,
            "replan_sha256": replan.fingerprint,
            "eligible_capacity_minutes":
                result["eligible_capacity_minutes"],
            "allocated_minutes":
                result["allocated_minutes"],
            "unallocated_minutes":
                result["unallocated_minutes"],
            "full_feasibility":
                result["full_feasibility"],
        })

    assert sum(
        x["allocated_minutes"]
        for x in summary
    ) == 3900

    assert sum(
        x["unallocated_minutes"]
        for x in summary
    ) == 1500

    (
        EVIDENCE_DIR
        / "8.7.4-replan-summary.json"
    ).write_text(
        json.dumps(
            summary, indent=2, sort_keys=True
        ) + "\n",
        encoding="utf-8",
    )

    print("=" * 70)
    print("THREE AUTHORITATIVE REPLANS: PASS")

    # Separate explicitly synthetic overload scenario.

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

    replan = build_replan(
        draft, overlay, work
    )

    result = replan.as_dict()

    assert result["completed_minutes"] == 240
    assert result["protected_minutes"] == 240

    assert result[
        "protected_overload_minutes"
    ] == 120

    assert result["full_feasibility"] == "INFEASIBLE"

    assert result["learning_allocation_status"] == (
        "CONFLICT"
    )

    assert any(
        row["code"] == "PROTECTED_CAPACITY_OVERLOAD"
        for row in result["exceptions"]
    )

    assert result["required_minutes"] == (
        result["completed_minutes"]
        + result["allocated_minutes"]
        + result["unallocated_minutes"]
    )

    (
        EVIDENCE_DIR
        / "8.7.4-synthetic-overload-replan.json"
    ).write_bytes(replan.content)

    print("\nSYNTHETIC PROTECTED OVERLOAD SCENARIO")

    print_result(replan)

    print("=" * 70)
    print("SYNTHETIC PROTECTED OVERLOAD: PASS")
    print("CHECKPOINT 8.7.4 DEMONSTRATION: PASS")


if __name__ == "__main__":
    main()
