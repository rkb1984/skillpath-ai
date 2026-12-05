"""Final preservation gate for the accepted Session 8 baseline."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

from src.features.publication import canonical, digest

from src.planning.inputs import load_planning_input

from src.planning.recommender import recommend

from src.planning.evaluation import build_evaluation

from src.planning.scheduler import schedule_batch

from src.planning.schedule_validation import validate_batch


ROOT = Path(os.environ["EVIDENCE_DIR"])

PREVIOUS = (
    Path.home()
    / "skillpath-evidence/session8/8.6-persistence"
)

ARCHITECTURE = Path("docs/architecture")

RELEASE = os.environ["FEATURE_RELEASE_ID"]

JOURNEYS = (
    "J001",
    "J002",
    "J003",
    "J004",
    "J999",
)

ACTIVATION = "2026-12-04T16:05:45.768872+00:00"

EXPECTED_REVISION_CONTENT = {
    ("J001", 1):
        "e651a525707a606e15d9c85d4487014dd9756d0689c3ad6218f96b7df0fb07dc",

    ("J001", 2):
        "b2dbbe29822ea39969eef6760c8af7075a5dadfc49b20477733ea471c586f4d0",

    ("J001", 3):
        "b2dbbe29822ea39969eef6760c8af7075a5dadfc49b20477733ea471c586f4d0",

    ("J002", 1):
        "c71147014e1db30ffb645e9a9fb2bb5c3dd1c6e191d42580c88d913ac33d3139",

    ("J003", 1):
        "63e359b87f48783d60e510f8ef8712dc41eca26cbf09e8c6339e481b124c316e",
}


def index_baseline(filename):

    return {
        row["journey_id"]: row

        for row in json.loads(
            (ARCHITECTURE / filename).read_bytes()
        )
    }


def main():

    expected_inputs = index_baseline(
        "session8_input_baseline.json"
    )

    expected_rec = index_baseline(
        "session8_recommendation_baseline.json"
    )

    expected_eval = index_baseline(
        "session8_evaluation_baseline.json"
    )

    expected_schedule = index_baseline(
        "session8_schedule_baseline.json"
    )

    logical_references = []

    physical_artifact_matches = 0

    online = []
    offline = []

    def verify_reference(
        category,
        identity,
        actual,
        expected,
    ):

        assert actual == expected, (
            category,
            identity,
            actual,
            expected,
        )

        logical_references.append({
            "category": category,
            "identity": identity,
            "sha256": actual,
        })

        print(
            "PASS:",
            category,
            identity,
            actual,
        )

    def compare_artifact(
        folder,
        journey,
        artifact,
    ):

        nonlocal physical_artifact_matches

        accepted = (
            PREVIOUS
            / folder
            / f"{journey}.json"
        ).read_bytes()

        assert artifact.content == accepted, (
            folder, journey
        )

        physical_artifact_matches += 1

    for journey in JOURNEYS:

        p = load_planning_input(
            RELEASE,
            journey,
            backend="online",
        )

        q = load_planning_input(
            RELEASE,
            journey,
            backend="offline",
        )

        assert p.content == q.content

        data = p.as_dict()

        assert data["activated_at"] == ACTIVATION

        assert data["feature_release_id"] == RELEASE

        assert data["decision_cutoff"] == (
            os.environ["DECISION_CUTOFF"]
        )

        assert data["selection_mode"] == (
            "SNAPSHOT_REPLAY"
        )

        status = {
            "J004": "BLOCKED",
            "J999": "NOT_FOUND",
        }.get(journey, "OK")

        assert data["status"] == status

        verify_reference(
            "PLANNING_INPUT",
            journey,
            p.fingerprint,
            expected_inputs[journey][
                "planning_input_sha256"
            ],
        )

        compare_artifact(
            "canonical-planning-inputs",
            journey,
            p,
        )

        r = recommend(p)
        alt_r = recommend(q)

        assert r.content == alt_r.content

        rec = r.as_dict()

        verify_reference(
            "RECOMMENDATION",
            journey,
            r.fingerprint,
            expected_rec[journey][
                "recommendation_sha256"
            ],
        )

        verify_reference(
            "NESTED_COMPETENCY_DECISION",
            journey,
            digest(canonical(rec["decision"])),
            expected_rec[journey][
                "decision_sha256"
            ],
        )

        compare_artifact(
            "canonical-recommendations",
            journey,
            r,
        )

        e = build_evaluation(p, r)

        alt_e = build_evaluation(q, alt_r)

        assert e.content == alt_e.content

        evaluation = e.as_dict()

        verify_reference(
            "EVALUATION_SPECIFICATION",
            journey,
            e.fingerprint,
            expected_eval[journey][
                "evaluation_spec_sha256"
            ],
        )

        verify_reference(
            "NESTED_EVALUATION",
            journey,
            digest(
                canonical(
                    evaluation["evaluation"]
                )
            ),
            expected_eval[journey][
                "evaluation_sha256"
            ],
        )

        compare_artifact(
            "canonical-evaluations",
            journey,
            e,
        )

        online.append((p, r, e))

        offline.append((q, alt_r, alt_e))

    drafts = schedule_batch(online)

    alternate = schedule_batch(offline)

    assert [d.content for d in drafts] == [
        d.content for d in alternate
    ]

    validate_batch(online, drafts)

    validate_batch(offline, alternate)

    for journey, draft in zip(JOURNEYS, drafts):

        data = draft.as_dict()

        verify_reference(
            "SCHEDULE_DRAFT",
            journey,
            draft.fingerprint,
            expected_schedule[journey][
                "schedule_draft_sha256"
            ],
        )

        verify_reference(
            "NESTED_LEARNING_SCHEDULE",
            journey,
            digest(canonical(data["schedule"])),
            expected_schedule[journey][
                "schedule_sha256"
            ],
        )

        compare_artifact(
            "canonical-schedules",
            journey,
            draft,
        )

    # One shared approved rubric catalog fingerprint.
    rubric_hashes = {
        p.as_dict()["rubric_content_sha256"]

        for p, _, _ in online

        if p.as_dict()["status"] == "OK"
    }

    expected_rubric_hashes = {
        expected_inputs[journey][
            "rubric_content_sha256"
        ]

        for journey in ("J001", "J002", "J003")
    }

    assert len(rubric_hashes) == 1

    assert len(expected_rubric_hashes) == 1

    verify_reference(
        "SHARED_APPROVED_RUBRIC_CATALOG",
        "J001-J003",
        next(iter(rubric_hashes)),
        next(iter(expected_rubric_hashes)),
    )

    original_db = (
        PREVIOUS
        / "operational-demo"
        / "operational-plans.sqlite3"
    )

    before = digest(original_db.read_bytes())

    assert before == (
        "280b7145557e21c206e29245186e58f61"
        "eebc804d7073309b273ef3cc8b2c8f5"
    )

    with closing(
        sqlite3.connect(
            original_db.resolve().as_uri()
            + "?mode=ro",
            uri=True,
        )
    ) as db:

        rows = db.execute("""
            SELECT
                journey_id,
                version,
                content,
                content_sha256
            FROM plan_revisions
            ORDER BY journey_id, version
        """).fetchall()

        assert len(rows) == 5

        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    for journey, version, raw, stored_hash in rows:

        actual = digest(raw)

        assert actual == stored_hash

        assert canonical(json.loads(raw)) == raw

        verify_reference(
            "HISTORICAL_REVISION_CONTENT",
            f"{journey}-V{version}",
            actual,
            EXPECTED_REVISION_CONTENT[
                (journey, version)
            ],
        )

    assert digest(
        original_db.read_bytes()
    ) == before

    assert len(logical_references) == 41

    assert physical_artifact_matches == 20

    summary = {
        "feature_release_id": RELEASE,

        "selection_mode": "SNAPSHOT_REPLAY",

        "backend_parity": True,

        "original_logical_reference_count": 41,

        "canonical_artifact_byte_matches": 20,

        "original_operational_database_sha256":
            before,

        "references": logical_references,
    }

    (
        ROOT
        / "8.7.10-original-logical-references.json"
    ).write_bytes(canonical(summary))

    print("=" * 70)

    print("ONLINE/OFFLINE BACKEND PARITY: PASS")

    print("20 ORIGINAL CANONICAL ARTIFACTS: EXACT MATCH")

    print("41 ORIGINAL LOGICAL REFERENCES: PASS")

    print("ORIGINAL OPERATIONAL DATABASE: UNCHANGED")

    print("FINAL LOGICAL BASELINE VERIFICATION: PASS")


if __name__ == "__main__":

    main()
