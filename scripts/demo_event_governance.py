"""Explicit simulated human governance of event-revised plans."""

import json
import sqlite3

from src.features.publication import canonical

from src.planning.repository import (
    PlanRepository,
    RepositoryError,
)

from src.planning.operational_projection import (
    project_revision,
)

from scripts.demo_event_repository import (
    EVIDENCE_DIR,
    PARENTS,
    REPLAN_REFERENCES,
    TIMELINE_REFERENCES,
    VALIDATION_REFERENCES,
    artifacts,
    inventory,
)


REVIEWER = "simulation-learning-manager"

PLANNER = "simulation-learning-planner"


def action(
    repo,
    revision,
    operation,
    request,
    reason,
    *,
    actor=REVIEWER,
    role="MANAGER",
    acknowledge_unknown=False,
):

    result = repo.transition(
        revision,

        action=operation,

        request_id="8.7.8:" + request,

        actor=actor,

        role=role,

        reason=reason,

        acknowledge_unknown=acknowledge_unknown,
    )

    print("Review action:", result)

    return result


def submit(repo, revision, request, reason):

    return action(
        repo,
        revision,
        "SUBMIT",
        request,
        reason,
        actor=PLANNER,
        role="PLANNER",
    )


def expect_approval_denial(
    repo,
    revision,
    request,
    expected_message,
    *,
    acknowledge_unknown,
):

    before = inventory(repo)

    try:

        action(
            repo,
            revision,
            "APPROVE",
            request,
            "Synthetic negative governance test",
            acknowledge_unknown=acknowledge_unknown,
        )

    except RepositoryError as exc:

        assert expected_message in str(exc), str(exc)

        print("Expected approval denial:", str(exc))

    else:

        raise AssertionError(
            "Invalid approval unexpectedly succeeded"
        )

    assert inventory(repo) == before

    assert repo.get(revision)["status"] == (
        "PENDING_REVIEW"
    )

    print("Failed approval transaction noninterference: PASS")


def historical_content(repo):

    with sqlite3.connect(repo.path) as db:

        rows = db.execute("""
            SELECT revision_id, content_sha256, content
            FROM plan_revisions
            ORDER BY journey_id, version
        """).fetchall()

    return {
        rid: (sha, raw)
        for rid, sha, raw in rows
    }


def print_projection(projection):

    data = projection.as_dict()

    print("=" * 70)

    for field in (
        "journey_id",
        "revision_id",
        "version",
        "review_status",
        "schedule_source",
        "capacity_minutes",
        "allocated_minutes",
        "unallocated_minutes",
        "full_feasibility",
        "unknown_assessment_effort_count",
        "assessment_execution_authorized",
        "timeline_diff_sha256",
    ):

        print(field, "=", data[field])

    print(
        "Projection SHA256:",
        projection.fingerprint,
    )


def main():

    repo = PlanRepository(
        EVIDENCE_DIR / "operational-governance"
    )

    accepted = json.loads(
        (
            EVIDENCE_DIR
            / "8.7.7-event-repository-summary.json"
        ).read_bytes()
    )

    events = {
        row["journey_id"]: row
        for row in accepted["events"]
    }

    j1_new = events["J001"]["revision_id"]
    j2_new = events["J002"]["revision_id"]

    j1_old = PARENTS["J001"]
    j2_old = PARENTS["J002"]
    j3_old = PARENTS["J003"]

    historical = historical_content(repo)

    assert len(historical) == 7

    assert inventory(repo) == {
        "plan_revisions": 7,
        "plan_state": 7,
        "review_history": 16,
        "requests": 13,
    }

    assert repo.get(j1_old)["status"] == "APPROVED"

    assert repo.get(j2_old)["status"] == "APPROVED"

    assert repo.get(j3_old)["status"] == "DRAFT"

    assert repo.get(j1_new)["status"] == "DRAFT"

    assert repo.get(j2_new)["status"] == "DRAFT"

    # ------------------------------------------------
    # J001: explicit replacement approval
    # ------------------------------------------------

    print("\nJ001 — REPLACEMENT APPROVAL")

    submit(
        repo,
        j1_new,
        "J001-submit",
        "Submit validated EVT001 replacement for review",
    )

    assert repo.get(j1_old)["status"] == "APPROVED"

    expect_approval_denial(
        repo,
        j1_new,
        "J001-denied-unknown",
        "acknowledgement",
        acknowledge_unknown=False,
    )

    approval = action(
        repo,
        j1_new,
        "APPROVE",
        "J001-approve",
        (
            "SIMULATED REVIEW: accept conditional learning "
            "timeline with explicit acknowledgement of "
            "unknown assessment effort"
        ),
        acknowledge_unknown=True,
    )

    assert approval["status"] == "APPROVED"

    assert repo.get(j1_old)["status"] == "SUPERSEDED"

    assert repo.get(j1_new)["status"] == "APPROVED"

    approved_history = repo.get(j1_new)["history"][-1]

    superseded_history = repo.get(j1_old)["history"][-1]

    assert approved_history["request_id"] == (
        superseded_history["request_id"]
    )

    print("J001 atomic replacement approval: PASS")

    # ------------------------------------------------
    # J002: explicit replacement rejection
    # ------------------------------------------------

    print("\nJ002 — REPLACEMENT REJECTION")

    submit(
        repo,
        j2_new,
        "J002-submit",
        "Submit validated EVT002 replacement for review",
    )

    action(
        repo,
        j2_new,
        "REJECT",
        "J002-reject",
        (
            "SIMULATED REVIEW: retain prior approved "
            "revision pending business acceptance of "
            "the delayed learning timeline"
        ),
    )

    assert repo.get(j2_new)["status"] == "REJECTED"

    assert repo.get(j2_old)["status"] == "APPROVED"

    print("J002 prior approval preservation: PASS")

    # ------------------------------------------------
    # J003: explicitly resolve original draft
    # ------------------------------------------------

    print("\nJ003 — ORIGINAL DRAFT RESOLUTION")

    submit(
        repo,
        j3_old,
        "J003-original-submit",
        "Submit unresolved original learning plan",
    )

    action(
        repo,
        j3_old,
        "REJECT",
        "J003-original-reject",
        (
            "SIMULATED REVIEW: original plan has known "
            "learning capacity shortage and requires "
            "replanning following EVT003"
        ),
    )

    assert repo.get(j3_old)["status"] == "REJECTED"

    print("J003 original draft explicitly resolved: PASS")

    # ------------------------------------------------
    # Consume EVT003 transactionally
    # ------------------------------------------------

    j3_event = repo.consume_event(
        *artifacts("J003"),

        expected_parent=j3_old,

        actor="event-planner",

        role="PLANNER",

        reason="Validated operational schedule event",
    )

    j3_new = j3_event["revision_id"]

    assert j3_event["version"] == 2

    assert j3_event["parent_id"] == j3_old

    assert j3_event["status"] == "DRAFT"

    assert j3_event["full_feasibility"] == "INFEASIBLE"

    assert j3_event["unallocated_minutes"] == 1500

    assert j3_event["replan_sha256"] == (
        REPLAN_REFERENCES["J003"]
    )

    assert j3_event["validation_sha256"] == (
        VALIDATION_REFERENCES["J003"]
    )

    assert j3_event["timeline_diff_sha256"] == (
        TIMELINE_REFERENCES["J003"]
    )

    before_retry = inventory(repo)

    retry = repo.consume_event(
        *artifacts("J003"),

        expected_parent=j3_old,

        actor="event-planner",

        role="PLANNER",

        reason="Validated operational schedule event",
    )

    assert retry == j3_event

    assert inventory(repo) == before_retry

    print("EVT003 valid infeasible draft persisted: PASS")

    print("EVT003 durable replay: PASS")

    # ------------------------------------------------
    # Infeasible approval must be prohibited
    # ------------------------------------------------

    submit(
        repo,
        j3_new,
        "J003-replan-submit",
        "Submit validated infeasible EVT003 candidate",
    )

    expect_approval_denial(
        repo,
        j3_new,
        "J003-denied-infeasible",
        "Infeasible plan cannot be approved",
        acknowledge_unknown=True,
    )

    assert repo.get(j3_new)["status"] == (
        "PENDING_REVIEW"
    )

    print("J003 infeasible approval protection: PASS")

    # ------------------------------------------------
    # Read projections
    # ------------------------------------------------

    projection_dir = (
        EVIDENCE_DIR
        / "canonical-governance-projections"
    )

    projection_dir.mkdir(exist_ok=True)

    expected = {
        "J001": (j1_new, "APPROVED", 1440, 0),
        "J002": (j2_new, "REJECTED", 1200, 0),
        "J003": (j3_new, "PENDING_REVIEW", 1260, 1500),
    }

    projections = []

    for journey, fields in expected.items():

        revision, status, allocated, unallocated = fields

        projection = project_revision(
            repo, revision
        )

        data = projection.as_dict()

        assert data["review_status"] == status

        assert data["allocated_minutes"] == allocated

        assert data["unallocated_minutes"] == unallocated

        assert data["schedule_source"] == (
            "OPERATIONAL_REPLAN"
        )

        assert data["schedule_sha256"] == (
            REPLAN_REFERENCES[journey]
        )

        assert data["timeline_diff_sha256"] == (
            TIMELINE_REFERENCES[journey]
        )

        assert data[
            "assessment_execution_authorized"
        ] is False

        assert projection.content == project_revision(
            repo, revision
        ).content

        (
            projection_dir / f"{journey}.json"
        ).write_bytes(projection.content)

        print_projection(projection)

        projections.append({
            "journey_id": journey,

            "revision_id": revision,

            "review_status": status,

            "allocated_minutes": allocated,

            "unallocated_minutes": unallocated,

            "projection_sha256":
                projection.fingerprint,
        })

    # ------------------------------------------------
    # Verify all previously persisted content
    # ------------------------------------------------

    final_content = historical_content(repo)

    for rid, original in historical.items():

        assert final_content[rid] == original, rid

    print("Seven historical revision contents unchanged: PASS")

    # ------------------------------------------------
    # Final database and ledger reconciliation
    # ------------------------------------------------

    final_inventory = inventory(repo)

    expected_inventory = {
        "plan_revisions": 8,

        "plan_state": 8,

        "review_history": 25,

        "requests": 21,
    }

    assert final_inventory == expected_inventory, (
        final_inventory,
        expected_inventory,
    )

    with sqlite3.connect(repo.path) as db:

        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        approved = db.execute("""
            SELECT r.journey_id, r.revision_id
            FROM plan_revisions r
            JOIN plan_state s USING(revision_id)
            WHERE s.status='APPROVED'
            ORDER BY r.journey_id
        """).fetchall()

        assert approved == [
            ("J001", j1_new),
            ("J002", j2_old),
        ]

        consumed = db.execute("""
            SELECT request_id
            FROM requests
            WHERE request_id LIKE 'EVENT_REPLAN:%'
            ORDER BY request_id
        """).fetchall()

        assert consumed == [
            ("EVENT_REPLAN:EVT001",),
            ("EVENT_REPLAN:EVT002",),
            ("EVENT_REPLAN:EVT003",),
        ]

        state_counts = dict(
            db.execute("""
                SELECT status, COUNT(*)
                FROM plan_state
                GROUP BY status
            """).fetchall()
        )

        assert state_counts == {
            "APPROVED": 2,
            "SUPERSEDED": 2,
            "REJECTED": 3,
            "PENDING_REVIEW": 1,
        }

    summary = {
        "selection_mode": "SNAPSHOT_REPLAY",

        "review_decisions": "SIMULATED_HUMAN_DECLARATIONS",

        "EVT003": j3_event,

        "projections": projections,

        "approved_revisions": approved,

        "consumed_event_requests": consumed,

        "state_counts": state_counts,

        "database_inventory": final_inventory,

        "historical_revision_contents_preserved": 7,

        "assessment_execution_authorized": False,
    }

    (
        EVIDENCE_DIR
        / "8.7.8-governance-summary.json"
    ).write_text(
        json.dumps(
            summary,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    print("=" * 70)

    print("Final inventory:", final_inventory)

    print("Final revision states:", state_counts)

    print("J001 REPLACEMENT APPROVAL: PASS")

    print("J002 REPLACEMENT REJECTION: PASS")

    print("J003 EXPLICIT DRAFT RESOLUTION: PASS")

    print("EVT003 ATOMIC EVENT PERSISTENCE: PASS")

    print("J003 INFEASIBLE APPROVAL DENIAL: PASS")

    print("ALL THREE OPERATIONAL PROJECTIONS: PASS")

    print("DATABASE INTEGRITY: PASS")

    print("CHECKPOINT 8.7.8 DEMONSTRATION: PASS")


if __name__ == "__main__":
    main()
