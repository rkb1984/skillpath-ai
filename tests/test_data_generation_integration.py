
"""
SkillPath AI
Session 2B - Synthetic Data Integration Tests

Run the complete generation pipeline before these tests.
"""

import csv
import json

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from src.data_generation.common import (
    SOURCE_DIR,
    MASTER_DIR,
    EVIDENCE_DIR,
    SCHEDULE_DIR,
    AS_OF_DATE,
    PLANNING_WEEKS,
)


# ============================================================
# SHARED READ UTILITIES
# ============================================================

def read_csv(path):

    with path.open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def read_json(path):

    with path.open(encoding="utf-8") as file:
        return json.load(file)


# ============================================================
# 1. MASTER DATA TESTS
# ============================================================

def test_master_record_counts():

    expected_csv = {
        "employees.csv": 4,
        "skills.csv": 20,
        "roles.csv": 5,
        "role_skills.csv": 25,
        "learning_modules.csv": 25,
        "module_skills.csv": 25,
        "module_prerequisites.csv": 16,
    }

    for filename, count in expected_csv.items():
        assert len(read_csv(MASTER_DIR / filename)) == count

    expected_json = {
        "employee_journeys.json": 4,
        "job_descriptions.json": 5,
        "rubrics.json": 25,
    }

    for filename, count in expected_json.items():
        assert len(read_json(MASTER_DIR / filename)) == count


def test_master_primary_keys():

    definitions = {
        "employees.csv": "employee_id",
        "skills.csv": "skill_id",
        "roles.csv": "role_id",
        "learning_modules.csv": "module_id",
    }

    for filename, key in definitions.items():

        records = read_csv(MASTER_DIR / filename)

        ids = [row[key] for row in records]

        assert all(ids)
        assert len(ids) == len(set(ids))


def test_role_and_employee_references():

    employees = read_csv(MASTER_DIR / "employees.csv")
    roles = read_csv(MASTER_DIR / "roles.csv")
    skills = read_csv(MASTER_DIR / "skills.csv")
    role_skills = read_csv(MASTER_DIR / "role_skills.csv")

    role_ids = {row["role_id"] for row in roles}
    skill_ids = {row["skill_id"] for row in skills}

    assert all(
        row["current_role_id"] in role_ids
        for row in employees
    )

    for row in role_skills:

        assert row["role_id"] in role_ids
        assert row["skill_id"] in skill_ids
        assert 0 <= int(row["target_level"]) <= 5
        assert int(row["importance_weight"]) > 0


def test_journey_jd_references():

    journeys = read_json(
        MASTER_DIR / "employee_journeys.json"
    )

    employees = read_csv(MASTER_DIR / "employees.csv")

    descriptions = read_json(
        MASTER_DIR / "job_descriptions.json"
    )

    employee_ids = {
        row["employee_id"]
        for row in employees
    }

    valid_jd_keys = {
        (row["role_id"], row["jd_version"])
        for row in descriptions
        if row["status"] == "APPROVED"
    }

    invalid = []

    for row in journeys:

        assert row["employee_id"] in employee_ids

        key = (
            row["target_role_id"],
            row["jd_version"],
        )

        if key not in valid_jd_keys:
            invalid.append(row["journey_id"])

    assert invalid == ["J004"]


def test_learning_module_references():

    modules = read_csv(
        MASTER_DIR / "learning_modules.csv"
    )

    skills = read_csv(MASTER_DIR / "skills.csv")

    mappings = read_csv(
        MASTER_DIR / "module_skills.csv"
    )

    rubrics = read_json(MASTER_DIR / "rubrics.json")

    module_ids = {
        row["module_id"] for row in modules
    }

    skill_ids = {
        row["skill_id"] for row in skills
    }

    rubric_lookup = {
        row["rubric_id"]: row
        for row in rubrics
    }

    for row in modules:

        assert float(row["duration_hours"]) > 0

        rubric = rubric_lookup[row["rubric_id"]]

        assert rubric["module_id"] == row["module_id"]

    for row in mappings:

        assert row["module_id"] in module_ids
        assert row["skill_id"] in skill_ids
        assert 0 <= int(row["expected_exit_level"]) <= 5

    assert {
        row["module_id"] for row in mappings
    } == module_ids


def test_rubric_integrity():

    rubrics = read_json(MASTER_DIR / "rubrics.json")

    for rubric in rubrics:

        total = sum(
            criterion["maximum_score"]
            for criterion in rubric["criteria"]
        )

        assert total == 100
        assert 0 <= rubric["pass_threshold"] <= total
        assert rubric["human_signoff_required"] is True
        assert rubric["reviewer_role"]
        assert rubric["practical_task"]


def test_prerequisite_graph_has_no_cycles():

    modules = read_csv(
        MASTER_DIR / "learning_modules.csv"
    )

    dependencies = read_csv(
        MASTER_DIR / "module_prerequisites.csv"
    )

    module_ids = {
        row["module_id"] for row in modules
    }

    graph = defaultdict(list)

    for row in dependencies:

        module = row["module_id"]
        prerequisite = row["prerequisite_module_id"]

        assert module in module_ids
        assert prerequisite in module_ids
        assert module != prerequisite

        graph[module].append(prerequisite)

    visiting = set()
    visited = set()

    def visit(module):

        if module in visiting:
            raise AssertionError(
                f"Prerequisite cycle at {module}"
            )

        if module in visited:
            return

        visiting.add(module)

        for prerequisite in graph[module]:
            visit(prerequisite)

        visiting.remove(module)
        visited.add(module)

    for module in module_ids:
        visit(module)


# ============================================================
# 2. EVIDENCE INTEGRATION TESTS
# ============================================================

def test_evidence_record_counts_and_keys():

    evidence = read_json(
        EVIDENCE_DIR / "skill_evidence.json"
    )

    documents = read_json(
        EVIDENCE_DIR / "source_documents.json"
    )

    requirements = read_json(
        EVIDENCE_DIR / "additional_requirements.json"
    )

    assert len(evidence) == 22
    assert len(documents) == 12
    assert len(requirements) == 2

    assert len({
        row["evidence_id"] for row in evidence
    }) == 22

    assert len({
        row["source_id"] for row in documents
    }) == 12


def test_evidence_semantic_integrity():

    evidence = read_json(
        EVIDENCE_DIR / "skill_evidence.json"
    )

    skills = read_csv(MASTER_DIR / "skills.csv")

    skill_lookup = {
        row["skill_id"]: row["skill_name"]
        for row in skills
    }

    mismatches = []

    for row in evidence:

        expected_name = skill_lookup.get(
            row["skill_id"]
        )

        if expected_name != row["skill_name"]:

            mismatches.append(row["evidence_id"])

    assert mismatches == ["EV021"]


def test_document_provenance():

    evidence = read_json(
        EVIDENCE_DIR / "skill_evidence.json"
    )

    documents = read_json(
        EVIDENCE_DIR / "source_documents.json"
    )

    employees = read_csv(MASTER_DIR / "employees.csv")

    employee_ids = {
        row["employee_id"] for row in employees
    }

    lookup = {
        row["source_id"]: row
        for row in documents
    }

    for document in documents:

        assert document["employee_id"] in employee_ids

        path = (
            SOURCE_DIR / document["file_path"]
        ).resolve()

        assert path.is_relative_to(SOURCE_DIR.resolve())
        assert path.is_file()
        assert path.read_text(encoding="utf-8").strip()

    for row in evidence:

        source = lookup[row["source_id"]]

        assert row["employee_id"] == source["employee_id"]
        assert row["source_type"] == source["source_type"]

        assert row["effective_at"] == source["effective_at"]
        assert row["available_at"] == source["available_at"]


def test_intentionally_invalid_evidence():

    evidence = read_json(
        EVIDENCE_DIR / "skill_evidence.json"
    )

    bad_levels = []
    bad_confidence = []

    for row in evidence:

        level = row["proficiency_level"]

        if level is not None and not 0 <= level <= 5:

            bad_levels.append(row["evidence_id"])

        if not 0 <= row["confidence"] <= 1:

            bad_confidence.append(row["evidence_id"])

    assert bad_levels == ["EV019"]
    assert bad_confidence == ["EV020"]


def test_missing_proficiency_preserved():

    evidence = read_json(
        EVIDENCE_DIR / "skill_evidence.json"
    )

    unknown = {
        row["evidence_id"]
        for row in evidence
        if row["proficiency_level"] is None
    }

    assert unknown == {"EV006", "EV018"}


def test_future_evidence_fixture():

    evidence = read_json(
        EVIDENCE_DIR / "skill_evidence.json"
    )

    cutoff = datetime.fromisoformat(
        f"{AS_OF_DATE}T09:00:00+05:30"
    )

    future = []

    for row in evidence:

        effective = datetime.fromisoformat(
            row["effective_at"]
        )

        available = datetime.fromisoformat(
            row["available_at"]
        )

        assert available >= effective

        if effective > cutoff or available > cutoff:

            future.append(row["evidence_id"])

    assert future == ["EV022"]


def test_additional_requirements():

    requirements = read_json(
        EVIDENCE_DIR / "additional_requirements.json"
    )

    skills = read_csv(MASTER_DIR / "skills.csv")

    journeys = read_json(
        MASTER_DIR / "employee_journeys.json"
    )

    documents = read_json(
        EVIDENCE_DIR / "source_documents.json"
    )

    skill_lookup = {
        row["skill_id"]: row["skill_name"]
        for row in skills
    }

    journey_lookup = {
        row["journey_id"]: row
        for row in journeys
    }

    document_lookup = {
        row["source_id"]: row
        for row in documents
    }

    for row in requirements:

        assert row["review_status"] == "PENDING"

        assert (
            skill_lookup[row["skill_id"]]
            == row["skill_name"]
        )

        assert (
            journey_lookup[row["journey_id"]]["employee_id"]
            == row["employee_id"]
        )

        assert (
            document_lookup[row["source_id"]]["employee_id"]
            == row["employee_id"]
        )

        assert 0 <= row["required_level"] <= 5


def test_poc_deadline_consistency():

    journeys = read_json(
        MASTER_DIR / "employee_journeys.json"
    )

    journey = next(
        row for row in journeys
        if row["journey_id"] == "J003"
    )

    document = (
        SOURCE_DIR / "documents" / "DOC008.txt"
    ).read_text(encoding="utf-8")

    assert journey["target_date"] in document


# ============================================================
# 3. SCHEDULE INTEGRATION TESTS
# ============================================================

def test_availability_complete_and_unique():

    availability = read_csv(
        SCHEDULE_DIR / "availability.csv"
    )

    employees = read_csv(
        MASTER_DIR / "employees.csv"
    )

    keys = [
        (row["employee_id"], row["week_start"])
        for row in availability
    ]

    expected = {
        (
            employee["employee_id"],
            (
                date.fromisoformat(AS_OF_DATE)
                + timedelta(weeks=week)
            ).isoformat()
        )
        for employee in employees
        for week in range(PLANNING_WEEKS)
    }

    assert len(keys) == len(set(keys))
    assert set(keys) == expected
    assert len(keys) == 48


def test_availability_shift_and_capacity():

    availability = read_csv(
        SCHEDULE_DIR / "availability.csv"
    )

    employees = read_csv(
        MASTER_DIR / "employees.csv"
    )

    shifts = {
        row["employee_id"]: row["shift_type"]
        for row in employees
    }

    for row in availability:

        assert (
            row["shift_type"]
            == shifts[row["employee_id"]]
        )

        assert float(row["learning_hours"]) >= 0

        start = date.fromisoformat(row["week_start"])
        end = date.fromisoformat(row["week_end"])

        assert end - start == timedelta(days=6)

    assert sum(
        float(row["learning_hours"])
        for row in availability
    ) == 312.0


def test_schedule_event_integrity():

    events = read_json(
        SCHEDULE_DIR / "schedule_events.json"
    )

    availability = read_csv(
        SCHEDULE_DIR / "availability.csv"
    )

    assert len(events) == 3

    assert len({
        row["event_id"] for row in events
    }) == 3

    cutoff = datetime.fromisoformat(
        f"{AS_OF_DATE}T09:00:00+05:30"
    )

    for event in events:

        start = date.fromisoformat(
            event["effective_from"]
        )

        end = date.fromisoformat(
            event["effective_to"]
        )

        announcement = datetime.fromisoformat(
            event["event_timestamp"]
        )

        assert cutoff < announcement
        assert announcement.date() <= start
        assert start <= end

        assert (
            0 <= event["new_learning_hours"]
            <= event["original_learning_hours"]
        )

        affected = [
            row for row in availability
            if row["employee_id"] == event["employee_id"]
            and row["week_start"] >= event["effective_from"]
            and row["week_end"] <= event["effective_to"]
        ]

        assert len(affected) == 2

        assert affected[0]["week_start"] == event["effective_from"]
        assert affected[-1]["week_end"] == event["effective_to"]

        assert all(
            float(row["learning_hours"])
            == event["original_learning_hours"]
            for row in affected
        )


def test_total_capacity_after_events():

    availability = read_csv(
        SCHEDULE_DIR / "availability.csv"
    )

    events = read_json(
        SCHEDULE_DIR / "schedule_events.json"
    )

    baseline = 0.0
    revised = 0.0

    for row in availability:

        capacity = float(row["learning_hours"])

        baseline += capacity

        matching_events = [
            event for event in events
            if event["employee_id"] == row["employee_id"]
            and row["week_start"] >= event["effective_from"]
            and row["week_end"] <= event["effective_to"]
        ]

        # This synthetic dataset contains no overlapping events.
        assert len(matching_events) <= 1

        if matching_events:

            capacity = matching_events[0][
                "new_learning_hours"
            ]

        revised += capacity

    assert baseline == 312.0
    assert revised == 279.0
    assert baseline - revised == 33.0