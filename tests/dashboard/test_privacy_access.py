"""Dashboard checks for role-based navigation and the Privacy & Access page."""

import json
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.services.runtime_context import load_runtime_context
from dashboard.views.privacy_access import TAB_NAMES, load_sanitized_documents


APP_PATH = Path(__file__).resolve().parents[2] / "dashboard" / "app.py"


@pytest.fixture(autouse=True)
def audit_log(tmp_path, monkeypatch):
    # Keep test runs out of the real demo audit log.
    monkeypatch.setenv("SKILLPATH_AUDIT_LOG", str(tmp_path / "audit.jsonl"))


@pytest.fixture(scope="module")
def context():
    run_directory = os.environ.get("DEMO_RUN")
    if not run_directory:
        pytest.skip("DEMO_RUN is not set")
    return load_runtime_context(Path(run_directory))


def start(viewer=None, context=None):
    app = AppTest.from_file(str(APP_PATH), default_timeout=120)
    if viewer:
        app.session_state["viewer_id"] = viewer
    if context is not None:
        app.session_state["active_context"] = context
        app.session_state["active_report"] = json.loads(
            context.report_path.read_text(encoding="utf-8")
        )
    return app.run()


def nav_options(app):
    return next(r for r in app.radio if r.label == "Navigation").options


def open_privacy_page(app):
    next(r for r in app.radio if r.label == "Navigation") \
        .set_value("Privacy & Access").run()
    return app


def test_default_viewer_sees_every_page():
    app = start()
    assert not app.exception
    assert len(nav_options(app)) == 9
    assert "Privacy & Access" in nav_options(app)


def test_employee_only_gets_their_own_pages():
    app = start("emp001")
    assert nav_options(app) == [
        "Employee Learning Planner",
        "Learning Schedule",
        "Privacy & Access",
    ]


def test_privacy_officer_cannot_open_planning_pages():
    options = nav_options(start("privacy_officer"))
    assert "Data Quality" in options
    assert "Employee Learning Planner" not in options
    assert "Assessment & Governance" not in options


def test_privacy_page_renders_without_a_run():
    app = open_privacy_page(start())
    assert not app.exception
    assert [tab.label for tab in app.tabs] == TAB_NAMES
    # L&D partner is not allowed to read the access log.
    assert any("privacy officer" in w.value for w in app.warning)


def test_sanitized_documents_come_from_silver(context):
    documents = load_sanitized_documents(context.quality_directory)
    ids = {doc["source_id"] for doc in documents}

    assert "DOC011" in ids
    # DOC012 is a post-training result dated after the cutoff - deferred.
    assert "DOC012" not in ids
    doc011 = next(d for d in documents if d["source_id"] == "DOC011")
    assert "[REDACTED_EMAIL]" in doc011["text"]
    assert "@example.invalid" not in doc011["text"]


def test_sme_assessor_cannot_read_interview_notes(context):
    app = open_privacy_page(start("sme_assessor", context))
    assert not app.exception

    table = app.dataframe[1].value
    interview = table[table["Type"] == "INTERVIEW_FEEDBACK"]
    assert not interview.empty
    assert set(interview["Access"]) == {"restricted"}

    page_text = " ".join(e.label for e in app.expander)
    assert "DOC002" not in page_text


def test_employee_sees_only_their_own_records(context):
    app = open_privacy_page(start("emp001", context))
    assert not app.exception

    table = app.dataframe[1].value
    assert set(table["Employee"]) == {"EMP001"}
    # Their interview notes exist but stay closed to them.
    assert table.loc[table["Source"] == "DOC002", "Access"].item() \
        == "restricted"


def test_manager_sees_hours_but_not_leave_reason(context):
    app = start("mgr_supply", context)
    next(r for r in app.radio if r.label == "Navigation") \
        .set_value("Dynamic Replanning").run()
    assert not app.exception

    shown = json.dumps([str(j.value) for j in app.json])
    shown += " ".join(str(df.value.to_dict()) for df in app.dataframe)
    assert "OPERATIONAL_PEAK" not in shown
    assert "APPROVED_UNAVAILABILITY" not in shown
    assert "[RESTRICTED]" in shown
