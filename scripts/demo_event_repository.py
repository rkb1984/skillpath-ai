"""Demonstrate durable consumption of accepted event replans."""

import json
import sqlite3

from scripts.demo_event_replanning import (
    load_artifacts,
    EVIDENCE_DIR,
)

from scripts.demo_timeline_diffs import (
    VALIDATION_REFERENCES,
)

from src.planning.repository import (
    PlanRepository,
    RepositoryError,
)

from src.planning.replanner import ReplanDraft


PARENTS = {
    "J001":
        "PLAN_fe77d82813e448ceb4c99ec83791ac41",

    "J002":
        "PLAN_a378084c045140fe9cd8337bb71fdf77",

    "J003":
        "PLAN_e2f28e952d694a269e19bd7e0cb87a40",
}


TIMELINE_REFERENCES = {
    "J001":
        "d3c539dda57148d568491f5ba66a33a4f74c23df864dd9bfa8604a6b452f5d17",

    "J002":
        "191a1ef4e9c6b6075a7c09b69ed55c20b2ecf684ec679597bac29d11d67ed1d5",

    "J003":
        "9c933540b61ebd4b16ce6f475dc0a7c24211765d3de49e56203aef04b53f9d4a",
}


REPLAN_REFERENCES = {
    "J001":
        "08fca1d021491a2ae3ca532406bfbe44bb84b6ab8111549beb5ff508f1074647",

    "J002":
        "60790191b714c3e1b4a8821ac5635a859364cc5c0cd45d3b0d3a525465fe8123",

    "J003":
        "0a0f2c6490d88013583886ff63995d2f0b33aa6ab2acbf118529042a35c8aecc",
}


def inventory(repo):

    with sqlite3.connect(repo.path) as db:

        return {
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


def artifacts(journey):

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

    return draft, overlay, work, candidate


def consume(repo, journey):

    return repo.consume_event(
        *artifacts(journey),

        expected_parent=PARENTS[journey],

        actor="event-planner",

        role="PLANNER",

        reason="Validated operational schedule event",
    )


def main():

    repo = PlanRepository(
        EVIDENCE_DIR / "operational-demo"
    )

    before = inventory(repo)

    print("Initial database inventory:", before)

    summary = []

    for journey in ("J001", "J002"):

        result = consume(repo, journey)

        after_first = inventory(repo)

        # Demonstrate durable replay without extra writes.

        repeated = consume(repo, journey)

        assert repeated == result

        assert inventory(repo) == after_first

        assert result["status"] == "DRAFT"

        assert result["full_feasibility"] == "UNKNOWN"

        assert result["validation_sha256"] == (
            VALIDATION_REFERENCES[journey]
        )

        assert result["timeline_diff_sha256"] == (
            TIMELINE_REFERENCES[journey]
        )

        assert repo.get(
            PARENTS[journey]
        )["status"] == "APPROVED"

        persisted = repo.get(
            result["revision_id"]
        )

        assert persisted["status"] == "DRAFT"

        assert persisted["content"]["replanning"][
            "replan_sha256"
        ] == REPLAN_REFERENCES[journey]

        print("=" * 70)

        print("Journey:", journey)

        print(
            json.dumps(
                result,
                indent=2,
                sort_keys=True,
            )
        )

        print("Prior approval preserved: PASS")

        print("Durable event replay: PASS")

        print("Persisted artifact verification: PASS")

        summary.append(result)

    # ------------------------------------------------
    # J003: reject unresolved draft without mutations.
    # ------------------------------------------------

    before_j003 = inventory(repo)

    try:

        consume(repo, "J003")

    except RepositoryError as exc:

        assert "Resolve latest draft" in str(exc)

        print("=" * 70)

        print("J003 unresolved draft:", str(exc))

    else:

        raise AssertionError(
            "J003 must not bypass draft governance"
        )

    assert inventory(repo) == before_j003

    assert repo.get(
        PARENTS["J003"]
    )["status"] == "DRAFT"

    print("J003 unresolved draft protection: PASS")

    print("J003 transaction noninterference: PASS")

    # ------------------------------------------------
    # Final inventory and database integrity.
    # ------------------------------------------------

    after = inventory(repo)

    expected = {
        "plan_revisions": 7,
        "plan_state": 7,
        "review_history": 16,
        "requests": 13,
    }

    assert after == expected, (
        after,
        expected,
    )

    with sqlite3.connect(repo.path) as db:

        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        consumed = db.execute("""
            SELECT request_id
            FROM requests
            WHERE request_id LIKE 'EVENT_REPLAN:%'
            ORDER BY request_id
        """).fetchall()

    assert consumed == [
        ("EVENT_REPLAN:EVT001",),
        ("EVENT_REPLAN:EVT002",),
    ]

    (
        EVIDENCE_DIR
        / "8.7.7-event-repository-summary.json"
    ).write_text(
        json.dumps(
            {
                "events": summary,

                "database_inventory": after,

                "J003": "BLOCKED_UNRESOLVED_DRAFT",

                "original_approvals_preserved": True,
            },
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    print("=" * 70)

    print("Final database inventory:", after)

    print("EVT001 PERSISTENCE: PASS")

    print("EVT002 PERSISTENCE: PASS")

    print("EVT003 GOVERNANCE PROTECTION: PASS")

    print("DATABASE INTEGRITY: PASS")

    print("CHECKPOINT 8.7.7 DEMONSTRATION: PASS")


if __name__ == "__main__":

    main()
