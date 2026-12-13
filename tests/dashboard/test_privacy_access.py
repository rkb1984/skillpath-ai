"""Dashboard checks for sign-in, role-based navigation and the Privacy & Access page."""

import json
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.services.runtime_context import load_runtime_context
from dashboard.views.privacy_access import TAB_NAMES, load_sanitized_documents
from src.governance.access_policy import load_policy, read_audit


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
        # Same as having signed in through the form.
        app.session_state["auth_user"] = viewer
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


@pytest.fixture
def no_upstream_user(monkeypatch):
    monkeypatch.delenv("SKILLPATH_AUTH_USER", raising=False)


def sign_in_form(app, user_id, password):
    fields = {field.label: field for field in app.text_input}
    fields["User ID"].input(user_id)
    fields["Password"].input(password)
    next(b for b in app.button if b.label == "Sign in").click()
    return app.run()


def test_nothing_renders_before_sign_in(no_upstream_user):
    app = AppTest.from_file(str(APP_PATH), default_timeout=120).run()
    assert not app.exception
    assert [field.label for field in app.text_input] == ["User ID", "Password"]
    assert not [r for r in app.radio if r.label == "Navigation"]


def test_wrong_password_is_refused(no_upstream_user):
    app = AppTest.from_file(str(APP_PATH), default_timeout=120).run()
    app = sign_in_form(app, "emp001", "not-the-password")
    assert any("Invalid user ID or password" in e.value for e in app.error)
    assert not [r for r in app.radio if r.label == "Navigation"]
    assert read_audit()[0]["action"] == "sign_in"
    assert read_audit()[0]["allowed"] is False


def test_sign_in_and_out(no_upstream_user):
    password = load_policy()["auth"]["demo_password"]
    app = AppTest.from_file(str(APP_PATH), default_timeout=120).run()
    app = sign_in_form(app, "emp001", password)
    assert not app.exception
    assert nav_options(app) == [
        "Employee Learning Planner",
        "Learning Schedule",
        "Privacy & Access",
    ]
    # Employees can't preview anyone else.
    assert not [s for s in app.selectbox if s.label == "Viewing as"]

    next(b for b in app.button if b.label == "Sign out").click().run()
    assert [field.label for field in app.text_input] == ["User ID", "Password"]
    actions = [entry["action"] for entry in read_audit()]
    assert actions[:2] == ["sign_out", "sign_in"]


def test_viewing_as_narrows_access_and_is_logged():
    app = start("lnd_partner")
    picker = next(s for s in app.selectbox if s.label == "Viewing as")
    assert sorted(picker.options) == sorted([
        "Myself",
        "Hiring / reporting manager - supply planning team",
        "PoC manager - AI delivery team",
        "SME assessor",
    ])

    picker.set_value("sme_assessor").run()
    assert nav_options(app) == ["Assessment & Governance", "Privacy & Access"]
    entry = read_audit()[0]
    assert entry["action"] == "view_as"
    assert entry["user_id"] == "lnd_partner"
    assert entry["target"] == "sme_assessor"


def test_default_viewer_sees_every_page():
    app = start()
    assert not app.exception
    assert len(nav_options(app)) == 10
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
