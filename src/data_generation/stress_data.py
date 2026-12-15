"""Generate a scalable, intentionally imperfect synthetic L&D dataset."""

import argparse
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

from .common import AS_OF_DATE, MASTER_DIR, PLANNING_WEEKS, PROJECT_ROOT


JOURNEY_TYPES = ("ONBOARDING", "PROMOTION", "POC")
SHIFT_TYPES = ("DAY", "ROTATIONAL")
SOURCE_TYPES = {
    "ONBOARDING": ("RESUME", "INTERVIEW_FEEDBACK", "WEEK1_NOTES"),
    "PROMOTION": ("APPRAISAL", "FEEDBACK_360", "PROJECT_HISTORY"),
    "POC": ("PROJECT_HISTORY", "POC_BRIEF", "KT_DOCUMENT"),
}
FEEDBACK_TYPES = ("OBSERVATION", "STRENGTH", "IMPROVEMENT", "ASSESSMENT")


def _read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _write_csv(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not records:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def _write_json(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(records, file, indent=2, ensure_ascii=False, allow_nan=False)
        file.write("\n")


def generate_stress_dataset(
    employee_count=250,
    seed=42,
    output_dir=None,
):
    """Generate linked CSV/JSON inputs without touching data/source."""
    if employee_count < 3:
        raise ValueError("employee_count must be at least 3")

    output_dir = Path(output_dir or PROJECT_ROOT / "data" / "synthetic_scale")
    rng = random.Random(seed)
    skills = _read_csv(MASTER_DIR / "skills.csv")
    roles = _read_csv(MASTER_DIR / "roles.csv")
    if not skills or not roles:
        raise ValueError("Generate the master catalogue before stress data")

    skill_lookup = {row["skill_id"]: row["skill_name"] for row in skills}
    role_ids = [row["role_id"] for row in roles]
    start_date = date.fromisoformat(AS_OF_DATE)
    employees = []
    journeys = []
    documents = []
    document_source_types = {}
    evidence = []
    availability = []
    events = []
    quality_cases = []

    def flag(record_type, record_id, issue_code, action):
        quality_cases.append({
            "record_type": record_type,
            "record_id": record_id,
            "issue_code": issue_code,
            "expected_action": action,
        })

    for number in range(1, employee_count + 1):
        employee_id = f"SYN{number:05d}"
        journey_id = f"SJ{number:05d}"
        journey_type = JOURNEY_TYPES[(number - 1) % len(JOURNEY_TYPES)]
        current_role = rng.choice(role_ids)
        target_role = current_role
        if journey_type != "ONBOARDING" and len(role_ids) > 1:
            target_role = rng.choice([role for role in role_ids if role != current_role])

        employee = {
            "employee_id": employee_id,
            "current_role_id": current_role,
            "employment_start_date": (start_date - timedelta(days=rng.randint(10, 3650))).isoformat(),
            "shift_type": rng.choice(SHIFT_TYPES),
        }
        if number % 43 == 0:
            employee["shift_type"] = "NIGHT"
        if number % 97 == 0:
            employee["current_role_id"] = ""
            flag("employee", employee_id, "MISSING_ROLE", "QUARANTINE")
        if employee["shift_type"] == "NIGHT":
            flag("employee", employee_id, "SHIFT_TAXONOMY_VARIANT", "NORMALIZE_OR_REVIEW")
        if number % 131 == 0:
            employee["employee_id"] = f"SYN{number - 1:05d}"
            flag("employee", employee["employee_id"], "DUPLICATE_EMPLOYEE_ID", "QUARANTINE")
        employees.append(employee)

        journey_start = start_date + timedelta(days=rng.randint(-14, 14))
        journey = {
            "journey_id": journey_id,
            "employee_id": employee_id,
            "journey_type": journey_type,
            "target_role_id": target_role,
            "jd_version": "1.0",
            "start_date": journey_start.isoformat(),
            "target_date": (journey_start + timedelta(days=rng.randint(35, 120))).isoformat(),
        }
        if number % 47 == 0:
            journey["jd_version"] = rng.choice(("1.1", "2.0"))
        if number % 89 == 0:
            journey["jd_version"] = None
            flag("journey", journey_id, "MISSING_JD_VERSION", "QUARANTINE")
        elif journey["jd_version"] != "1.0":
            flag("journey", journey_id, "JD_VERSION_NOT_IN_CATALOG", "REVIEW_VERSION")
        journeys.append(journey)

        document_ids = []
        source_types = SOURCE_TYPES[journey_type]
        for doc_number, source_type in enumerate(source_types, start=1):
            source_id = f"SD{number:05d}{doc_number}"
            effective = journey_start - timedelta(days=rng.randint(0, 60))
            available = effective + timedelta(hours=rng.randint(1, 120))
            text = (
                f"Synthetic {source_type.lower().replace('_', ' ')} for {employee_id}. "
                f"Context: {journey_type.lower()} track; role {target_role}. "
                f"Notes include handoff differences, changing priorities, "
                f"and evidence requiring manager review ({rng.choice(('strong', 'mixed', 'developing'))})."
            )
            if number % 113 == 0 and doc_number == 1:
                text += " Contact: synthetic.user@example.invalid; rating was both 2/5 and 4/5."
                flag("document", source_id, "SYNTHETIC_PII_AND_CONFLICT", "REDACT_AND_REVIEW")
            record = {
                "source_id": source_id,
                "employee_id": employee_id,
                "source_type": source_type,
                "title": f"{source_type.replace('_', ' ').title()} {number}-{doc_number}",
                "effective_at": f"{effective.isoformat()}T09:00:00+05:30",
                "available_at": f"{available.isoformat()}T{rng.randrange(8, 19):02d}:00:00+05:30",
                "text": text,
                "record_version": "stress-1.0",
            }
            if number % 149 == 0 and doc_number == 1:
                record["available_at"] = None
                flag("document", source_id, "MISSING_AVAILABLE_AT", "QUARANTINE")
            document_ids.append(source_id)
            document_source_types[source_id] = source_type
            documents.append(record)

        for item in range(rng.randint(4, 9)):
            evidence_id = f"SE{len(evidence) + 1:07d}"
            skill_id = rng.choice(skills)["skill_id"]
            level = max(0, min(5, round(rng.gauss(2.7, 1.15))))
            confidence = round(rng.uniform(0.42, 0.99), 2)
            record = {
                "evidence_id": evidence_id,
                "employee_id": employee_id,
                "skill_id": skill_id,
                "skill_name": skill_lookup[skill_id],
                "proficiency_level": level,
                "confidence": confidence,
                "source_id": (source_id := rng.choice(document_ids)),
                "source_type": document_source_types[source_id],
                "feedback_type": rng.choice(FEEDBACK_TYPES),
                "evidence_text": rng.choice((
                    "Can complete with occasional guidance.",
                    "Demonstrated in delivery; reviewer context varies.",
                    "Needs a current practical assessment.",
                    "Evidence partly based on self-report.",
                )),
                "effective_at": f"{journey_start.isoformat()}T10:00:00+05:30",
                "available_at": f"{(journey_start + timedelta(days=rng.randint(0, 9))).isoformat()}T12:00:00+05:30",
                "review_status": rng.choices(("APPROVED", "PENDING", "REJECTED"), (0.72, 0.23, 0.05))[0],
                "record_version": "stress-1.0",
            }
            anomaly = (number + item) % 173
            if anomaly == 0:
                record["proficiency_level"] = 8
                flag("evidence", evidence_id, "LEVEL_OUT_OF_RANGE", "QUARANTINE")
            elif anomaly == 1:
                record["confidence"] = 1.4
                flag("evidence", evidence_id, "CONFIDENCE_OUT_OF_RANGE", "QUARANTINE")
            elif anomaly == 2:
                record["skill_id"] = "UNKNOWN_SKILL"
                flag("evidence", evidence_id, "UNKNOWN_SKILL", "QUARANTINE")
            elif anomaly == 3:
                record["skill_name"] = record["skill_name"].upper()
                flag("evidence", evidence_id, "SKILL_LABEL_MISMATCH", "NORMALIZE_OR_REVIEW")
            elif anomaly == 4:
                record["proficiency_level"] = None
                flag("evidence", evidence_id, "MISSING_PROFICIENCY", "REVIEW")
            elif anomaly == 5:
                record["effective_at"] = "2027-06-15T10:00:00+05:30"
                record["available_at"] = "2027-06-16T12:00:00+05:30"
                flag("evidence", evidence_id, "LATE_ARRIVING_FUTURE_EVIDENCE", "EXCLUDE_FROM_AS_OF_FEATURES")
            evidence.append(record)

        if number % 83 == 0 and evidence:
            duplicate = dict(evidence[-1])
            evidence.append(duplicate)
            flag("evidence", duplicate["evidence_id"], "DUPLICATE_EVIDENCE_ID", "DEDUPLICATE_OR_QUARANTINE")

        baseline_hours = round(rng.uniform(1.5, 10.0), 1)
        for week in range(PLANNING_WEEKS):
            week_start = start_date + timedelta(weeks=week)
            row = {
                "employee_id": employee_id,
                "week_number": week + 1,
                "week_start": week_start.isoformat(),
                "week_end": (week_start + timedelta(days=6)).isoformat(),
                "learning_hours": baseline_hours,
                "shift_type": employee["shift_type"],
                "available_at": f"{AS_OF_DATE}T08:00:00+05:30",
                "record_version": "stress-1.0",
            }
            if number % 127 == 0 and week == 2:
                row["learning_hours"] = -2.0
                flag("availability", f"{employee_id}:{week + 1}", "NEGATIVE_CAPACITY", "QUARANTINE")
            elif number % 139 == 0 and week == 4:
                row["learning_hours"] = None
                flag("availability", f"{employee_id}:{week + 1}", "MISSING_CAPACITY", "FALLBACK_OR_QUARANTINE")
            availability.append(row)

        if number % 5 == 0:
            first_week = rng.randint(2, 8)
            event_date = start_date + timedelta(weeks=first_week - 1)
            event = {
                "event_id": f"SCHEDULE{number:05d}",
                "employee_id": employee_id,
                "event_type": rng.choice(("WORKLOAD_CHANGE", "AVAILABILITY_CHANGE", "DEADLINE_CHANGE")),
                "reason_category": rng.choice(("RELEASE_CRUNCH", "QUARTER_CLOSE", "CLIENT_TRAVEL", "APPROVED_LEAVE", "POC_DEADLINE")),
                "effective_from": event_date.isoformat(),
                "effective_to": (event_date + timedelta(days=rng.randint(6, 20))).isoformat(),
                "original_learning_hours": baseline_hours,
                "new_learning_hours": rng.choice((0.0, 1.5, 2.0, 4.0)),
                "event_timestamp": f"{(event_date - timedelta(days=rng.randint(1, 7))).isoformat()}T15:00:00+05:30",
                "record_version": "stress-1.0",
            }
            if number % 50 == 0:
                event["effective_to"] = (event_date - timedelta(days=1)).isoformat()
                flag("schedule_event", event["event_id"], "INVERTED_EVENT_WINDOW", "QUARANTINE")
            events.append(event)

    _write_csv(output_dir / "employees.csv", employees)
    _write_json(output_dir / "employee_journeys.json", journeys)
    _write_json(output_dir / "source_documents.json", documents)
    _write_json(output_dir / "skill_evidence.json", evidence)
    _write_csv(output_dir / "availability.csv", availability)
    _write_json(output_dir / "schedule_events.json", events)
    _write_json(output_dir / "quality_cases.json", quality_cases)

    manifest = {
        "dataset_name": "SkillPath AI scalable synthetic stress dataset",
        "dataset_version": "stress-1.0",
        "synthetic_only": True,
        "seed": seed,
        "employee_count_requested": employee_count,
        "journey_type_counts": {
            kind: sum(row["journey_type"] == kind for row in journeys)
            for kind in JOURNEY_TYPES
        },
        "record_counts": {
            "employees": len(employees),
            "journeys": len(journeys),
            "source_documents": len(documents),
            "skill_evidence": len(evidence),
            "availability": len(availability),
            "schedule_events": len(events),
            "quality_cases": len(quality_cases),
        },
        "quality_issue_counts": {
            issue: sum(case["issue_code"] == issue for case in quality_cases)
            for issue in sorted({case["issue_code"] for case in quality_cases})
        },
        "generated_at": f"{AS_OF_DATE}T09:00:00+05:30",
        "notes": "Quality defects are synthetic and listed in quality_cases.json; do not treat as employee facts.",
    }
    _write_json(output_dir / "manifest.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employees", type=int, default=250)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "synthetic_scale",
    )
    args = parser.parse_args()
    manifest = generate_stress_dataset(args.employees, args.seed, args.output_dir)
    print(f"Generated synthetic stress data at {args.output_dir}")
    for name, count in manifest["record_counts"].items():
        print(f"{name}: {count}")
    print(f"Quality cases: {manifest['record_counts']['quality_cases']}")


if __name__ == "__main__":
    main()