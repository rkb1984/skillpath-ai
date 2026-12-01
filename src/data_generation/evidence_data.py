
"""
SkillPath AI
Session 2B - Synthetic Competency Evidence

Master-data-driven evidence generation.
All employees, documents and observations are fictional.
"""

import csv
import json

from .common import (
    MASTER_DIR,
    DATASET_VERSION,
    AS_OF_DATE,
    write_json,
    write_text,
)


SNAPSHOT_AT = f"{AS_OF_DATE}T09:00:00+05:30"


# ============================================================
# 1. LOAD AUTHORITATIVE MASTER DATA
# ============================================================

def load_skill_lookup():

    with (MASTER_DIR / "skills.csv").open(
        encoding="utf-8"
    ) as file:

        skills = list(csv.DictReader(file))

    lookup = {
        row["skill_name"]: row["skill_id"]
        for row in skills
    }

    if len(lookup) != len(skills):
        raise ValueError("Duplicate competency names")

    if len(set(lookup.values())) != len(skills):
        raise ValueError("Duplicate competency IDs")

    return lookup


def load_employee_journeys():

    with (MASTER_DIR / "employee_journeys.json").open(
        encoding="utf-8"
    ) as file:

        journeys = json.load(file)

    return {
        row["journey_id"]: row
        for row in journeys
    }


# ============================================================
# 2. SOURCE DOCUMENTS
# ============================================================

def build_source_documents():

    journeys = load_employee_journeys()

    poc_deadline = journeys["J003"]["target_date"]

    def document(
        source_id,
        employee_id,
        source_type,
        title,
        effective_at,
        available_at,
        text,
    ):

        return {
            "source_id": source_id,
            "employee_id": employee_id,
            "source_type": source_type,
            "title": title,
            "effective_at": effective_at,
            "available_at": available_at,
            "text": text,
            "record_version": DATASET_VERSION,
        }

    return [

        # EMP001 - Onboarding

        document(
            "DOC001", "EMP001", "RESUME",
            "New Hire Resume",
            "2026-11-15T09:00:00+05:30",
            "2026-11-15T10:00:00+05:30",
            "Candidate has three years of supply planning "
            "experience, intermediate SQL knowledge and "
            "basic exposure to Python scripting."
        ),

        document(
            "DOC002", "EMP001", "INTERVIEW_FEEDBACK",
            "Technical Interview Feedback",
            "2026-11-20T14:00:00+05:30",
            "2026-11-20T16:00:00+05:30",
            "Strong supply planning knowledge. "
            "Intermediate SQL skills. Basic Python skills. "
            "Limited ERP interface troubleshooting ability."
        ),

        document(
            "DOC003", "EMP001", "WEEK1_NOTES",
            "First Week Manager Discussion",
            "2026-12-04T10:00:00+05:30",
            "2026-12-04T12:00:00+05:30",
            "The analyst is expected to monitor overnight "
            "planning batches and troubleshoot ERP interfaces. "
            "The operational responsibilities require "
            "manager confirmation."
        ),

        # EMP002 - Promotion

        document(
            "DOC004", "EMP002", "APPRAISAL",
            "Annual Performance Appraisal",
            "2026-10-15T10:00:00+05:30",
            "2026-10-20T09:00:00+05:30",
            "Strong supply planning delivery. Improvement "
            "required in product strategy and AI architecture."
        ),

        document(
            "DOC005", "EMP002", "FEEDBACK_360",
            "Peer and Mentor Feedback",
            "2026-11-10T10:00:00+05:30",
            "2026-11-15T09:00:00+05:30",
            "Employee needs further development in stakeholder "
            "alignment, roadmap communication and AI governance."
        ),

        document(
            "DOC006", "EMP002", "PROJECT_HISTORY",
            "Implementation Project History",
            "2026-09-30T10:00:00+05:30",
            "2026-10-01T09:00:00+05:30",
            "Successfully delivered a supply planning "
            "implementation. Participated in AI architecture "
            "discussions under technical supervision."
        ),

        # EMP003 - PoC transition

        document(
            "DOC007", "EMP003", "PROJECT_HISTORY",
            "Software Development Experience",
            "2026-11-15T10:00:00+05:30",
            "2026-11-16T09:00:00+05:30",
            "Experienced Python and REST API developer. "
            "Introductory experience with RAG engineering."
        ),

        document(
            "DOC008", "EMP003", "POC_BRIEF",
            "Agentic AI Proof of Concept",
            "2026-12-01T09:00:00+05:30",
            "2026-12-01T10:00:00+05:30",
            "Develop an agentic AI prototype using "
            "LangGraph, RAG and MCP. Include evaluation "
            "and structured execution tracing. "
            f"The delivery deadline is {poc_deadline}."
        ),

        document(
            "DOC009", "EMP003", "BASELINE_ASSESSMENT",
            "Agentic AI Technical Baseline",
            "2026-12-02T10:00:00+05:30",
            "2026-12-02T12:00:00+05:30",
            "Introductory LangGraph knowledge. "
            "Unable to implement an MCP server or "
            "agent evaluation workflow. "
            "Basic application logging experience."
        ),

        document(
            "DOC010", "EMP003", "KT_DOCUMENT",
            "Agentic AI Knowledge Transfer",
            "2026-12-03T10:00:00+05:30",
            "2026-12-03T12:00:00+05:30",
            "The project uses Python, REST APIs, LangGraph "
            "and MCP. Developers must validate tool inputs, "
            "record execution traces and evaluate responses."
        ),

        # EMP004 - Deliberately invalid case

        document(
            "DOC011", "EMP004", "INTERVIEW_FEEDBACK",
            "Intentionally Malformed Record",
            "2026-11-25T10:00:00+05:30",
            "2026-11-25T12:00:00+05:30",
            "Conflicting Python proficiency ratings of nine "
            "and one on a five-point scale. "
            "Synthetic email: employee004@example.invalid."
        ),

        # Future outcome for leakage testing

        document(
            "DOC012", "EMP003", "POST_TRAINING_ASSESSMENT",
            "Future MCP Assessment",
            "2027-01-15T10:00:00+05:30",
            "2027-01-15T12:00:00+05:30",
            "Employee successfully implemented an MCP server "
            "and demonstrated proficiency level four."
        ),
    ]


# ============================================================
# 3. COMPETENCY EVIDENCE
# ============================================================

def build_skill_evidence(documents):

    skill_lookup = load_skill_lookup()

    source_lookup = {
        row["source_id"]: row
        for row in documents
    }

    evidence = []

    def add(
        employee_id,
        skill_name,
        level,
        confidence,
        source_id,
        feedback_type,
        description,
        status="APPROVED",
        allow_invalid_skill=False,
    ):

        source = source_lookup[source_id]

        if source["employee_id"] != employee_id:
            raise ValueError("Document employee mismatch")

        # Resolve the skill using authoritative master data.
        if allow_invalid_skill:
            skill_id = "SK_UNKNOWN"
        else:
            skill_id = skill_lookup[skill_name]

        evidence.append({
            "evidence_id": f"EV{len(evidence) + 1:03d}",
            "employee_id": employee_id,
            "skill_id": skill_id,
            "skill_name": skill_name,
            "proficiency_level": level,
            "confidence": confidence,
            "source_id": source_id,
            "source_type": source["source_type"],
            "feedback_type": feedback_type,
            "evidence_text": description,
            "effective_at": source["effective_at"],
            "available_at": source["available_at"],
            "review_status": status,
            "record_version": DATASET_VERSION,
        })

    # EMP001 - Onboarding

    add(
        "EMP001", "Python", 2, 0.75, "DOC001",
        "OBSERVATION", "Basic Python scripting.", "PENDING"
    )

    add(
        "EMP001", "Python", 2, 0.90, "DOC002",
        "IMPROVEMENT", "Requires applied Python practice."
    )

    add(
        "EMP001", "SQL", 3, 0.90, "DOC002",
        "STRENGTH", "Intermediate SQL capability."
    )

    add(
        "EMP001", "Supply Planning", 4, 0.95, "DOC002",
        "STRENGTH", "Strong supply planning knowledge."
    )

    add(
        "EMP001", "ERP Integration", 1, 0.85, "DOC002",
        "IMPROVEMENT", "Limited ERP troubleshooting ability."
    )

    add(
        "EMP001", "Batch Monitoring", None, 0.0, "DOC003",
        "OBSERVATION", "Current proficiency not assessed.",
        "PENDING"
    )

    # EMP002 - Promotion

    add(
        "EMP002", "Supply Planning", 4, 0.95, "DOC004",
        "STRENGTH", "Strong functional delivery capability."
    )

    add(
        "EMP002", "Product Strategy", 2, 0.90, "DOC004",
        "IMPROVEMENT", "Requires product strategy development."
    )

    add(
        "EMP002", "AI System Architecture", 2, 0.85, "DOC006",
        "IMPROVEMENT", "Limited independent architecture experience."
    )

    add(
        "EMP002", "Stakeholder Management", 2, 0.85, "DOC005",
        "IMPROVEMENT", "Requires stakeholder alignment practice."
    )

    add(
        "EMP002", "AI Governance", 1, 0.80, "DOC005",
        "IMPROVEMENT", "Limited responsible AI knowledge."
    )

    # EMP003 - PoC transition

    add(
        "EMP003", "Python", 4, 0.95, "DOC007",
        "STRENGTH", "Experienced Python developer."
    )

    add(
        "EMP003", "REST API Development", 4, 0.90, "DOC007",
        "STRENGTH", "Experienced REST API developer."
    )

    add(
        "EMP003", "RAG Engineering", 2, 0.80, "DOC007",
        "IMPROVEMENT", "Introductory RAG experience."
    )

    add(
        "EMP003", "LangGraph Workflows", 1, 0.90, "DOC009",
        "IMPROVEMENT", "Introductory LangGraph knowledge."
    )

    add(
        "EMP003", "MCP Integration", 0, 0.95, "DOC009",
        "IMPROVEMENT", "No demonstrated MCP proficiency."
    )

    add(
        "EMP003", "AI Evaluation", 0, 0.90, "DOC009",
        "IMPROVEMENT", "Unable to implement agent evaluation."
    )

    add(
        "EMP003", "AI Evaluation", None, 0.0, "DOC009",
        "OBSERVATION",
        "Basic logging experience; tracing proficiency "
        "has not been independently assessed.",
        "PENDING"
    )

    # EMP004 - Negative testing fixtures

    add(
        "EMP004", "Python", 9, 0.95, "DOC011",
        "OBSERVATION", "Invalid proficiency rating."
    )

    add(
        "EMP004", "Python", 1, 1.50, "DOC011",
        "OBSERVATION", "Invalid confidence and conflicting rating."
    )

    add(
        "EMP004", "Unknown competency", 3, 0.80, "DOC011",
        "OBSERVATION", "Unrecognized competency.",
        allow_invalid_skill=True
    )

    # Future evidence - must be excluded at baseline cutoff

    add(
        "EMP003", "MCP Integration", 4, 0.95, "DOC012",
        "STRENGTH", "Successful future MCP assessment."
    )

    return evidence


# ============================================================
# 4. ADDITIONAL ROLE REQUIREMENTS
# ============================================================

def build_additional_requirements():

    skills = load_skill_lookup()

    requirements = []

    for number, skill_name in enumerate(
        ["ERP Integration", "Batch Monitoring"],
        start=1,
    ):

        requirements.append({
            "requirement_id": f"REQ{number:03d}",
            "employee_id": "EMP001",
            "journey_id": "J001",
            "skill_id": skills[skill_name],
            "skill_name": skill_name,
            "required_level": 3,
            "source_id": "DOC003",
            "requirement_type": "WEEK1_UNSAID",
            "review_status": "PENDING",
            "effective_at": "2026-12-04T10:00:00+05:30",
            "available_at": "2026-12-04T12:00:00+05:30",
            "record_version": DATASET_VERSION,
        })

    return requirements


# ============================================================
# 5. WRITE SOURCE DOCUMENTS
# ============================================================

def write_source_documents(documents):

    metadata = []

    for document in documents:

        relative_path = (
            f"documents/{document['source_id']}.txt"
        )

        write_text(
            document["text"],
            relative_path,
        )

        record = {
            key: value
            for key, value in document.items()
            if key != "text"
        }

        record["file_path"] = relative_path

        metadata.append(record)

    write_json(
        metadata,
        "evidence/source_documents.json",
    )


# ============================================================
# 6. MAIN GENERATOR
# ============================================================

def generate_evidence_data():

    print("\nGenerating competency evidence")

    documents = build_source_documents()
    evidence = build_skill_evidence(documents)
    requirements = build_additional_requirements()

    write_source_documents(documents)

    write_json(
        evidence,
        "evidence/skill_evidence.json",
    )

    write_json(
        requirements,
        "evidence/additional_requirements.json",
    )

    summary = {
        "source_documents": len(documents),
        "skill_evidence": len(evidence),
        "additional_requirements": len(requirements),
    }

    print(f"Scenario snapshot: {SNAPSHOT_AT}")

    for name, count in summary.items():
        print(f"{name}: {count}")

    return summary


if __name__ == "__main__":
    generate_evidence_data()
