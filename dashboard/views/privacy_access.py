"""Privacy & Access page - RBAC and DPDP controls in one place.

Everything shown here comes from the governed Silver layer (already
PII-scrubbed by the quality gate). Role checks then decide which of
those records a viewer may open. Raw Bronze files are never read.
"""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from dashboard.services.session_manager import (
    get_active_context,
    get_viewer,
)
from src.governance.access_policy import (
    Decision,
    can_view,
    category_for,
    load_policy,
    personal_data_summary,
    read_audit,
    record_access,
    retain_until,
)
from src.quality.privacy import PATTERNS


TAB_NAMES = [
    "My Access",
    "Governed Records",
    "DPDP Register",
    "My Data & Rights",
    "Access Audit",
]


def load_sanitized_documents(quality_directory):
    """Read document metadata + scrubbed text from a quality run."""

    root = Path(quality_directory).resolve()
    metadata = root / "evidence" / "source_documents.json"
    if not metadata.exists():
        return []

    documents = []
    for doc in json.loads(metadata.read_text(encoding="utf-8")):
        expected = f"documents/{doc.get('source_id')}.txt"
        path = (root / expected).resolve()
        # Only trust files sitting exactly where the quality gate wrote them.
        if doc.get("file_path") != expected or root not in path.parents:
            continue
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        documents.append({**doc, "text": text})
    return documents


def audit_once(viewer, action, target, decision, **details):
    """Streamlit reruns a lot; log each decision once per session."""

    seen = st.session_state.setdefault("_access_audited", set())
    key = (viewer.user_id, action, target, decision.allowed)
    if key not in seen:
        record_access(viewer, action, target, decision, **details)
        seen.add(key)


def render_my_access(viewer, policy):

    st.subheader("Who you are in this session")

    columns = st.columns(3)
    columns[0].metric("Role", viewer.role)
    columns[1].metric(
        "Employee scope",
        "All" if viewer.employees is None else len(viewer.employees),
    )
    columns[2].metric(
        "Data categories",
        len(policy["roles"][viewer.role]["categories"]),
    )

    if viewer.preview_by:
        st.info(
            f"{viewer.preview_by} is previewing this view as "
            f"{viewer.label}. The access log records both names."
        )

    st.caption(
        "Signed in with a local account (salted PBKDF2 hash in SQLite). "
        "In production the identity would come from SSO / the HR "
        "directory, and the same checks would run in the API layer."
    )

    st.subheader("Role x data category matrix")

    categories = list(policy["dpdp_register"])
    matrix = pd.DataFrame(
        [
            {
                "Role": role,
                **{
                    category: (
                        "yes" if category in spec["categories"] else "-"
                    )
                    for category in categories
                },
            }
            for role, spec in policy["roles"].items()
        ]
    )
    st.dataframe(matrix, hide_index=True, width="stretch")

    st.caption(
        "Interview notes: hiring manager + L&D only. Promotion inputs "
        "(appraisal, 360): promotion committee only. Calendar reasons "
        "(why hours dropped): the employee only - everyone else sees "
        "just the hours."
    )


def render_records(viewer, context):

    st.subheader("Sensitive records, filtered by your role")

    if context is None:
        st.info(
            "Run the pipeline from the Pipeline Control Center to load "
            "governed documents."
        )
        return

    documents = load_sanitized_documents(context.quality_directory)
    if not documents:
        st.info("No governed documents in this quality run.")
        return

    # Other people's records are dropped entirely. Records about people in
    # your scope stay listed even when restricted, so you know they exist.
    visible = []
    for doc in documents:
        if not viewer.covers(doc.get("employee_id")):
            continue
        category = category_for(doc.get("source_type"))
        decision = can_view(viewer, category, doc.get("employee_id"))
        audit_once(
            viewer, "view_document", doc["source_id"], decision,
            employee_id=doc.get("employee_id"), category=category,
        )
        visible.append((doc, category, decision))

    table = pd.DataFrame(
        [
            {
                "Source": doc["source_id"],
                "Employee": doc.get("employee_id"),
                "Type": doc.get("source_type"),
                "Category": category or "UNCLASSIFIED",
                "Access": "open" if decision.allowed else "restricted",
                "Why": decision.reason,
            }
            for doc, category, decision in visible
        ],
        columns=["Source", "Employee", "Type", "Category", "Access", "Why"],
    )

    columns = st.columns(3)
    columns[0].metric("Records in scope", len(visible))
    columns[1].metric(
        "Open to you", sum(1 for row in visible if row[2].allowed)
    )
    columns[2].metric(
        "Restricted", sum(1 for row in visible if not row[2].allowed)
    )

    st.dataframe(table, hide_index=True, width="stretch")

    for doc, category, decision in visible:
        if decision.allowed:
            with st.expander(
                f"{doc['source_id']} - {doc.get('title', '')}"
            ):
                st.write(doc["text"])
                st.caption(
                    f"{category} · retain until "
                    f"{retain_until(category, doc.get('effective_at'))}"
                )

    st.caption(
        "Text shown here is the post-quality-gate version: emails, "
        "phone numbers, Aadhaar and PAN are already masked."
    )


def render_register(policy):

    st.subheader("DPDP processing register")

    register = pd.DataFrame(
        [
            {
                "Category": category,
                "What we hold": entry["holds"],
                "Purpose": entry["purpose"],
                "Lawful basis": entry["lawful_basis"],
                "Retention (days)": entry["retention_days"],
                "Roles with access": ", ".join(
                    role for role, spec in policy["roles"].items()
                    if category in spec["categories"]
                ) or "-",
            }
            for category, entry in policy["dpdp_register"].items()
        ]
    )
    st.dataframe(register, hide_index=True, width="stretch")

    st.subheader("Controls mapped to the Act")

    st.markdown(
        "- **Purpose limitation & minimisation (s.4, s.8(7))** - each "
        "category has one purpose; calendar reasons are masked because "
        "planning only needs the hours.\n"
        "- **Security safeguards (s.8(5))** - role + scope checks, "
        "deny-by-default for unknown roles or document types, PII masked "
        "at the quality gate (DQ007) before anything reaches Silver.\n"
        "- **Breach readiness (s.8(6))** - every access decision is in the "
        "audit log, so we can tell who saw what.\n"
        "- **Erasure (s.8(7))** - retention per category; records past "
        "their date are due for deletion.\n"
        "- **Accuracy (s.8(3))** - quality gates quarantine contradictory "
        "or malformed records before they can drive a plan.\n"
        "- **Rights & grievance (s.11-s.13)** - employees can see what is "
        "held about them and raise a correction / erasure / grievance "
        "request."
    )

    st.caption(
        "PII detectors active in the quality gate: "
        + ", ".join(sorted(PATTERNS))
    )


def render_rights(viewer, context):

    st.subheader("Your data and your rights")

    if viewer.role != "EMPLOYEE" or not viewer.employees:
        st.info(
            "This tab is for employees (data principals). Switch "
            "'Viewing as' to an employee to try it."
        )
        return

    employee_id = sorted(viewer.employees)[0]

    documents = (
        load_sanitized_documents(context.quality_directory)
        if context is not None else []
    )
    summary = personal_data_summary(employee_id, documents)

    if summary:
        st.dataframe(pd.DataFrame(summary), hide_index=True, width="stretch")
        st.download_button(
            "Download my data summary (JSON)",
            data=json.dumps(summary, indent=2),
            file_name=f"{employee_id}_data_summary.json",
            mime="application/json",
            key="privacy_summary_download",
        )
    else:
        st.info("No governed records loaded for you yet.")

    st.caption(
        "This lists what we hold and why - not the contents of restricted "
        "notes such as interview or committee feedback."
    )

    with st.form("privacy_rights_request"):
        request_type = st.selectbox(
            "Request",
            ["Correction", "Erasure", "Grievance"],
        )
        details = st.text_input("Details (optional)", max_chars=200)
        submitted = st.form_submit_button("Submit request")

    if submitted:
        record_access(
            viewer,
            f"rights_request:{request_type.lower()}",
            employee_id,
            Decision(True, "request received"),
            employee_id=employee_id,
            note=details or None,
        )
        st.success(
            f"{request_type} request logged for the privacy officer."
        )


def render_audit(viewer):

    st.subheader("Access audit log")

    decision = can_view(viewer, "ACCESS_AUDIT")
    audit_once(viewer, "view_audit_log", "access_audit", decision)

    if not decision.allowed:
        st.warning(
            "Only the privacy officer can read the access log."
        )
        return

    entries = read_audit()
    if not entries:
        st.info("Nothing logged yet.")
        return

    frame = pd.DataFrame(entries)
    columns = st.columns(3)
    columns[0].metric("Decisions logged", len(frame))
    columns[1].metric("Denied", int((~frame["allowed"]).sum()))
    columns[2].metric(
        "Rights requests",
        int(frame["action"].str.startswith("rights_request").sum()),
    )
    st.dataframe(frame, hide_index=True, width="stretch")
    st.caption(
        "Metadata only - no document text is ever written to this log."
    )


def render():

    st.title("Privacy & Access")

    st.caption(
        "Role-based access, PII masking and DPDP Act 2023 controls."
    )

    viewer = get_viewer()
    policy = load_policy()
    context = get_active_context()

    tabs = st.tabs(TAB_NAMES)

    with tabs[0]:
        render_my_access(viewer, policy)

    with tabs[1]:
        render_records(viewer, context)

    with tabs[2]:
        render_register(policy)

    with tabs[3]:
        render_rights(viewer, context)

    with tabs[4]:
        render_audit(viewer)
