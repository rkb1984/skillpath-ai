"""RBAC, DPDP register and PII masking checks."""

import json
from pathlib import Path

import pytest

from src.governance.access_policy import (
    RESTRICTED,
    Viewer,
    allowed_pages,
    can_view,
    category_for,
    get_viewer,
    journey_in_scope,
    load_policy,
    mask_fields,
    personal_data_summary,
    read_audit,
    record_access,
    retain_until,
)
from src.quality.privacy import scrub_text


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "source"


@pytest.fixture
def policy():
    return load_policy()


@pytest.fixture
def audit_log(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("SKILLPATH_AUDIT_LOG", str(path))
    return path


# --- the policy file itself ---------------------------------------------

def test_every_source_document_type_is_classified(policy):
    documents = json.loads(
        (SOURCE / "evidence" / "source_documents.json").read_text()
    )
    unclassified = {
        doc["source_type"] for doc in documents
        if category_for(doc["source_type"], policy) is None
    }
    assert not unclassified


def test_every_category_is_in_the_dpdp_register(policy):
    register = set(policy["dpdp_register"])
    used = set(policy["source_type_categories"].values())
    used |= set(policy["field_categories"].values())
    for spec in policy["roles"].values():
        used |= set(spec["categories"])
    assert used <= register
    for entry in policy["dpdp_register"].values():
        assert entry["purpose"] and entry["lawful_basis"]
        assert entry["retention_days"] > 0


def test_every_journey_has_an_owner(policy):
    journeys = json.loads(
        (SOURCE / "master" / "employee_journeys.json").read_text()
    )
    owners = policy["journey_owners"]
    for journey in journeys:
        assert owners[journey["journey_id"]] == journey["employee_id"]


# --- who sees what -------------------------------------------------------

@pytest.mark.parametrize("user_id, category, employee_id, allowed", [
    # interview notes: hiring manager + L&D only
    ("mgr_supply", "INTERVIEW_NOTES", "EMP001", True),
    ("lnd_partner", "INTERVIEW_NOTES", "EMP001", True),
    ("sme_assessor", "INTERVIEW_NOTES", "EMP001", False),
    ("emp001", "INTERVIEW_NOTES", "EMP001", False),
    ("mgr_poc", "INTERVIEW_NOTES", "EMP001", False),  # not their team
    # promotion committee inputs: committee only
    ("hr_committee", "PROMOTION_INPUTS", "EMP002", True),
    ("mgr_supply", "PROMOTION_INPUTS", "EMP002", False),
    ("lnd_partner", "PROMOTION_INPUTS", "EMP002", False),
    ("emp002", "PROMOTION_INPUTS", "EMP002", False),
    # calendar reasons: the employee themselves, nobody else
    ("emp001", "CALENDAR_DETAILS", "EMP001", True),
    ("emp001", "CALENDAR_DETAILS", "EMP002", False),
    ("mgr_supply", "CALENDAR_DETAILS", "EMP001", False),
    ("lnd_partner", "CALENDAR_DETAILS", "EMP001", False),
    # the privacy officer reads the audit log, not HR content
    ("privacy_officer", "ACCESS_AUDIT", None, True),
    ("privacy_officer", "INTERVIEW_NOTES", "EMP001", False),
    ("lnd_partner", "ACCESS_AUDIT", None, False),
])
def test_access_matrix(user_id, category, employee_id, allowed):
    viewer = get_viewer(user_id)
    assert can_view(viewer, category, employee_id).allowed is allowed


def test_unknown_role_and_unclassified_data_are_denied():
    stranger = Viewer("x", "x", "CONTRACTOR", None)
    assert not can_view(stranger, "PROFILE", "EMP001").allowed
    assert not can_view(get_viewer("lnd_partner"), None, "EMP001").allowed
    assert not can_view(None, "PROFILE").allowed


def test_calendar_reason_is_masked_but_hours_are_not():
    event = {
        "employee_id": "EMP001",
        "reason_category": "APPROVED_UNAVAILABILITY",
        "new_learning_hours": 2.0,
    }
    for_manager = mask_fields(event, get_viewer("mgr_supply"))
    for_employee = mask_fields(event, get_viewer("emp001"))

    assert for_manager["reason_category"] == RESTRICTED
    assert for_manager["new_learning_hours"] == 2.0
    assert for_employee["reason_category"] == "APPROVED_UNAVAILABILITY"
    assert event["reason_category"] == "APPROVED_UNAVAILABILITY"


def test_journey_scope():
    employee = get_viewer("emp001")
    assert journey_in_scope(employee, "J001")
    assert not journey_in_scope(employee, "J002")
    assert not journey_in_scope(employee, "J999")
    assert journey_in_scope(get_viewer("mgr_supply"), "J004")
    assert not journey_in_scope(get_viewer("mgr_supply"), "J003")
    assert journey_in_scope(get_viewer("lnd_partner"), "J999")


def test_pages_follow_the_role():
    pages = ["Executive Overview", "Data Quality",
             "Employee Learning Planner", "Learning Schedule",
             "Privacy & Access"]
    assert allowed_pages(get_viewer("lnd_partner"), pages) == pages
    assert allowed_pages(get_viewer("emp001"), pages) == [
        "Employee Learning Planner", "Learning Schedule", "Privacy & Access",
    ]
    assert "Employee Learning Planner" not in allowed_pages(
        get_viewer("privacy_officer"), pages
    )


# --- DPDP helpers --------------------------------------------------------

def test_retention_date():
    assert retain_until("CALENDAR_DETAILS", "2026-12-11T10:00:00+05:30") \
        == "2027-06-09"
    assert retain_until("NOT_A_CATEGORY", "2026-12-11") is None


def test_personal_data_summary_has_no_content():
    documents = [
        {"source_id": "DOC002", "employee_id": "EMP001",
         "source_type": "INTERVIEW_FEEDBACK",
         "effective_at": "2026-11-20T14:00:00+05:30",
         "text": "something private"},
        {"source_id": "DOC004", "employee_id": "EMP002",
         "source_type": "APPRAISAL", "effective_at": "2026-10-15"},
    ]
    summary = personal_data_summary("EMP001", documents)

    assert [row["source_id"] for row in summary] == ["DOC002"]
    assert summary[0]["category"] == "INTERVIEW_NOTES"
    assert "text" not in summary[0]
    assert "something private" not in json.dumps(summary)


def test_audit_log_keeps_metadata_only(audit_log):
    viewer = get_viewer("sme_assessor")
    decision = can_view(viewer, "INTERVIEW_NOTES", "EMP001")
    record_access(viewer, "view_document", "DOC002", decision,
                  employee_id="EMP001", category="INTERVIEW_NOTES")
    record_access(viewer, "view_document", "DOC009",
                  can_view(viewer, "ASSESSMENT_RESULTS", "EMP003"))

    entries = read_audit()
    assert [e["target"] for e in entries] == ["DOC009", "DOC002"]
    assert entries[1]["allowed"] is False
    assert entries[1]["role"] == "SME_ASSESSOR"
    assert set(entries[1]) == {
        "at", "user_id", "role", "action", "target",
        "employee_id", "category", "allowed", "reason",
    }


# --- PII masking at the quality gate -------------------------------------

@pytest.mark.parametrize("text, category", [
    ("Aadhaar 2345 6789 0123 on file", "AADHAAR"),
    ("Aadhaar 234567890123", "AADHAAR"),
    ("PAN ABCPE1234F submitted", "PAN"),
])
def test_indian_identifiers_are_masked(text, category):
    clean, findings = scrub_text(text)
    assert findings == {category: 1}
    assert f"[REDACTED_{category}]" in clean


def test_ids_and_dates_are_not_mistaken_for_pii():
    text = ("EMP001 joined on 2026-11-30, journey J001, module MOD0001, "
            "release FEAT_45e4f047, 25.0 hours")
    clean, findings = scrub_text(text)
    assert findings == {}
    assert clean == text
