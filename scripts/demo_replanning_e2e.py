"""Integrated read-side audit of the operational replay.

Both database generations must be quiescent while
this audit runs. No review or event writes are performed.
"""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3

from src.features.publication import canonical, digest

from src.planning.events import load_schedule_events

from src.planning.repository import PlanRepository

from src.planning.journey_projection import (
    project_journey_snapshot,
)


ROOT = Path(os.environ["EVIDENCE_DIR"])

REPLAY = ROOT / "e2e-replay"

JOURNEYS = ("J001", "J002", "J003")

EXPECTED = {
    "J001": (
        4, "APPROVED", 4,
        "APPROVED_EVENT_ALIGNED", 0,
    ),

    "J002": (
        2, "REJECTED", 1,
        "APPROVED_EVENT_OUTDATED", 0,
    ),

    "J003": (
        2, "PENDING_REVIEW", None,
        "NO_APPROVED_PLAN", 1500,
    ),
}


def file_hash(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def snapshot_inventory(path):

    uri = path.resolve().as_uri() + "?mode=ro"

    with closing(
        sqlite3.connect(uri, uri=True)
    ) as db:

        db.row_factory = sqlite3.Row

        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        revisions = [
            dict(row)
            for row in db.execute("""
                SELECT
                    r.revision_id,
                    r.journey_id,
                    r.version,
                    r.content_sha256,
                    s.status
                FROM plan_revisions r
                JOIN plan_state s USING(revision_id)
                ORDER BY r.journey_id, r.version
            """)
        ]

        requests = []

        for row in db.execute("""
            SELECT
                request_id,
                request_content,
                request_sha256,
                result,
                result_sha256
            FROM requests
            ORDER BY request_id
        """):

            assert digest(
                row["request_content"]
            ) == row["request_sha256"]

            assert digest(
                row["result"]
            ) == row["result_sha256"]

            requests.append({
                "request_id": row["request_id"],

                "request":
                    json.loads(row["request_content"]),

                "result":
                    json.loads(row["result"]),
            })

        inventory = {
            table: db.execute(
                "SELECT COUNT(*) FROM " + table
            ).fetchone()[0]

            for table in (
                "plan_revisions",
                "plan_state",
                "review_history",
                "requests",
            )
        }

    return revisions, requests, inventory


def audit_database(directory):

    repo = PlanRepository(directory)

    before_hash = file_hash(repo.path)

    rows, requests, inventory = snapshot_inventory(
        repo.path
    )

    assert inventory == {
        "plan_revisions": 8,
        "plan_state": 8,
        "review_history": 25,
        "requests": 21,
    }

    source_events = {
        e.event_id: e
        for e in load_schedule_events(
            "data/source/schedules/schedule_events.json"
        )
    }

    event_requests = [
        row for row in requests
        if row["request"]["operation"] == "EVENT_REPLAN"
    ]

    assert len(event_requests) == 3

    seen = set()

    events_by_journey = {}

    for entry in event_requests:

        request = entry["request"]

        result = entry["result"]

        event = request["event"]

        event_id = event["event_id"]

        assert event_id not in seen

        seen.add(event_id)

        assert entry["request_id"] == (
            "EVENT_REPLAN:" + event_id
        )

        assert canonical(event) == (
            source_events[event_id].content
        )

        assert request["event_sha256"] == (
            source_events[event_id].fingerprint
        )

        persisted = repo.get(
            result["revision_id"]
        )

        bundle = persisted["content"]["replanning"]

        assert result["content_sha256"] == (
            persisted["content_sha256"]
        )

        assert request["expected_parent"] == (
            persisted["parent_id"]
        )

        assert result["event_id"] == event_id

        assert request["journey_id"] == (
            persisted["journey_id"]
        )

        assert event["employee_id"] == (
            persisted["employee_id"]
        )

        assert result["replan_sha256"] == (
            bundle["replan_sha256"]
        )

        assert result["validation_sha256"] == (
            bundle["validation_sha256"]
        )

        assert result["timeline_diff_sha256"] == (
            bundle["timeline_diff_sha256"]
        )

        assert canonical(bundle["replan"]) == (
            ROOT
            / "canonical-replans"
            / f'{persisted["journey_id"]}.json'
        ).read_bytes()

        assert canonical(bundle["validation"]) == (
            ROOT
            / "canonical-replan-validations"
            / f'{persisted["journey_id"]}.json'
        ).read_bytes()

        assert canonical(bundle["timeline_diff"]) == (
            ROOT
            / "canonical-timeline-diffs"
            / f'{persisted["journey_id"]}.json'
        ).read_bytes()

        events_by_journey.setdefault(
            persisted["journey_id"], []
        ).append(event_id)

    assert seen == set(source_events)

    projections = {}

    for journey in JOURNEYS:

        ids = [
            row["revision_id"]
            for row in rows
            if row["journey_id"] == journey
        ]

        projection = project_journey_snapshot(
            repo,
            journey,
            ids,
            events_by_journey[journey],
        )

        data = projection.as_dict()

        latest = data["latest_revision"]

        approved = data[
            "effective_approved_revision"
        ]

        observed = (
            latest["version"],

            latest["review_status"],

            approved["version"]
            if approved is not None else None,

            data["classification"],

            latest["unallocated_minutes"],
        )

        assert observed == EXPECTED[journey], (
            journey,
            observed,
            EXPECTED[journey],
        )

        projections[journey] = projection

    # The audit must not change persisted content or state.

    assert file_hash(repo.path) == before_hash

    return projections, inventory, rows


def semantic_projection(projection):

    """Exclude execution-specific revision identifiers."""

    data = projection.as_dict()

    def summarize(row):

        if row is None:
            return None

        return {
            "version": row["version"],

            "review_status": row["review_status"],

            "schedule_sha256":
                row["schedule_sha256"],

            "revision_content_sha256":
                row["revision_content_sha256"],

            "allocated_minutes":
                row["allocated_minutes"],

            "unallocated_minutes":
                row["unallocated_minutes"],

            "full_feasibility":
                row["full_feasibility"],

            "event_ids":
                row["event_ids"],
        }

    return {
        "journey_id": data["journey_id"],

        "classification": data["classification"],

        "latest_revision":
            summarize(data["latest_revision"]),

        "effective_approved_revision":
            summarize(
                data["effective_approved_revision"]
            ),

        "consumed_event_ids":
            data["consumed_event_ids"],

        "events_missing_from_approval":
            data["events_missing_from_approval"],

        "alerts": data["alerts"],

        "management_intervention_required":
            data["management_intervention_required"],
    }


def main():

    # Verify the deterministic business artifacts produced
    # by the independent replay.

    compared = 0

    for folder in (
        "canonical-capacity-overlays",
        "canonical-work-reconciliations",
        "canonical-replans",
        "canonical-replan-validations",
        "canonical-timeline-diffs",
    ):

        originals = sorted(
            (ROOT / folder).glob("*.json")
        )

        replays = sorted(
            (REPLAY / folder).glob("*.json")
        )

        assert originals

        assert [p.name for p in originals] == [
            p.name for p in replays
        ]

        for original, replay in zip(
            originals, replays
        ):

            assert (
                original.read_bytes()
                == replay.read_bytes()
            ), original.name

            compared += 1

    for filename in (
        "8.7.3-synthetic-work-reconciliation.json",
        "8.7.4-synthetic-overload-replan.json",
    ):

        assert (
            (ROOT / filename).read_bytes()
            == (REPLAY / filename).read_bytes()
        )

        compared += 1

    assert compared == 19

    print("19 OPERATIONAL ARTIFACTS: EXACT BYTE MATCH")

    accepted, accepted_inventory, accepted_rows = (
        audit_database(
            ROOT / "operational-governance"
        )
    )

    replayed, replayed_inventory, replayed_rows = (
        audit_database(
            REPLAY / "operational-governance"
        )
    )

    assert accepted_inventory == replayed_inventory

    def revision_signature(rows):

        return [
            (
                row["journey_id"],
                row["version"],
                row["status"],
                row["content_sha256"],
            )

            for row in rows
        ]

    assert revision_signature(
        accepted_rows
    ) == revision_signature(
        replayed_rows
    )

    print("EIGHT REVISION CONTENTS AND STATES: MATCH")

    output = ROOT / "canonical-journey-projections"

    output.mkdir(exist_ok=True)

    summary = []

    for journey in JOURNEYS:

        first = semantic_projection(
            accepted[journey]
        )

        second = semantic_projection(
            replayed[journey]
        )

        assert first == second

        projection = accepted[journey]

        (
            output / f"{journey}.json"
        ).write_bytes(projection.content)

        print("=" * 70)

        print(
            json.dumps(
                first,
                indent=2,
                sort_keys=True,
            )
        )

        print(
            "Journey projection SHA256:",
            projection.fingerprint,
        )

        summary.append(first)

    (
        ROOT
        / "8.7.9-end-to-end-summary.json"
    ).write_bytes(canonical({
        "contract_version": "1.0.0",

        "selection_mode": "SNAPSHOT_REPLAY",

        "review_decisions":
            "SIMULATED_HUMAN_DECLARATIONS",

        "database_inventory":
            accepted_inventory,

        "exact_operational_artifact_matches":
            compared,

        "revision_content_and_state_matches": 8,

        "journeys": summary,

        "assessment_execution_authorized": False,
    }))

    print("=" * 70)

    print("THREE EVENT LEDGER RECORDS: VERIFIED")

    print("EFFECTIVE APPROVED PLAN SELECTION: PASS")

    print("OUTDATED APPROVAL DETECTION: PASS")

    print("INFEASIBLE JOURNEY ESCALATION: PASS")

    print("DETERMINISTIC BUSINESS REPLAY: PASS")

    print("DATABASE NONINTERFERENCE: PASS")

    print("CHECKPOINT 8.7.9 DEMONSTRATION: PASS")


if __name__ == "__main__":

    main()
