"""Role-based access and DPDP helpers.

Kept small on purpose. The actual rules live in config/privacy_policy.yaml;
this module reads them and answers one question - "can this person see
this piece of data?" If anything is unknown (role, category, employee),
the answer is no.

People sign in through src/governance/identity.py. In a real deployment the
viewer would come from SSO / the HR directory, and the same checks would sit
in the API layer instead of the dashboard.
"""
import json
import os
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = PROJECT_ROOT / "config" / "privacy_policy.yaml"
EVERYONE = "*"
RESTRICTED = "[RESTRICTED]"


@dataclass(frozen=True)
class Viewer:
    user_id: str
    label: str
    role: str
    # None means "every employee"; otherwise only these ids.
    employees: frozenset | None
    # Set while someone is previewing this person's view ("Viewing as").
    preview_by: str | None = None

    def covers(self, employee_id):
        return self.employees is None or employee_id in self.employees


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


@lru_cache(maxsize=4)
def load_policy(path=POLICY_PATH):
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    # A broken policy should stop the app, not quietly open things up.
    for key in ("roles", "users", "source_type_categories", "dpdp_register"):
        if not isinstance(data.get(key), dict) or not data[key]:
            raise ValueError(f"privacy policy is missing '{key}'")
    for user_id, user in data["users"].items():
        if user.get("role") not in data["roles"]:
            raise ValueError(f"user '{user_id}' has an unknown role")
    return data


def _viewer(user_id, user):
    scope = user.get("employees")
    employees = None if scope == EVERYONE else frozenset(scope or ())
    return Viewer(user_id, user.get("label", user_id), user["role"], employees)


def list_viewers(policy=None):
    policy = policy or load_policy()
    return [_viewer(uid, u) for uid, u in policy["users"].items()]


def get_viewer(user_id, policy=None):
    policy = policy or load_policy()
    if user_id not in policy["users"]:
        raise KeyError(f"unknown user '{user_id}'")
    return _viewer(user_id, policy["users"][user_id])


def role_categories(role, policy=None):
    policy = policy or load_policy()
    return frozenset(policy["roles"].get(role, {}).get("categories", ()))


def can_preview_as(actor, target, policy=None):
    """"Viewing as" only works downwards.

    The target must see a subset of what the actor sees, in both data
    categories and employees. So a preview never shows the actor anything
    they couldn't already open themselves.
    """
    if actor.user_id == target.user_id:
        return True
    policy = policy or load_policy()
    if not role_categories(target.role, policy) <= role_categories(actor.role, policy):
        return False
    if actor.employees is None:
        return True
    return target.employees is not None and target.employees <= actor.employees


def preview_options(actor, policy=None):
    return [
        viewer for viewer in list_viewers(policy)
        if viewer.user_id != actor.user_id
        and can_preview_as(actor, viewer, policy)
    ]


def as_preview(actor, target):
    return replace(target, preview_by=actor.user_id)


def allowed_pages(viewer, page_names, policy=None):
    policy = policy or load_policy()
    pages = policy["roles"].get(viewer.role, {}).get("pages", ())
    if EVERYONE in pages:
        return list(page_names)
    # Keep the registry order so the sidebar doesn't jump around.
    return [name for name in page_names if name in pages]


def category_for(source_type, policy=None):
    policy = policy or load_policy()
    return policy["source_type_categories"].get(source_type)


def can_view(viewer, category, employee_id=None, policy=None):
    policy = policy or load_policy()
    if viewer is None or viewer.role not in policy["roles"]:
        return Decision(False, "unknown viewer")
    if not category:
        return Decision(False, "unclassified data is never shown")
    if category not in role_categories(viewer.role, policy):
        return Decision(False, f"{viewer.role} cannot see {category}")
    if employee_id is not None and not viewer.covers(employee_id):
        return Decision(False, "employee is outside your scope")
    return Decision(True, "allowed")


def journey_in_scope(viewer, journey_id, policy=None):
    policy = policy or load_policy()
    if viewer.employees is None:
        return True
    owner = policy.get("journey_owners", {}).get(journey_id)
    # A journey we can't place belongs to nobody in particular, so hide it.
    return owner is not None and viewer.covers(owner)


def mask_fields(record, viewer, policy=None):
    """Return a copy with sensitive fields blanked for this viewer."""
    policy = policy or load_policy()
    masked = dict(record)
    for field, category in policy.get("field_categories", {}).items():
        if field in masked and not can_view(
            viewer, category, record.get("employee_id"), policy
        ).allowed:
            masked[field] = RESTRICTED
    return masked


def retain_until(category, effective_at, policy=None):
    """Date after which the record should be erased (DPDP s.8(7))."""
    policy = policy or load_policy()
    days = policy["dpdp_register"].get(category, {}).get("retention_days")
    if days is None or not effective_at:
        return None
    start = date.fromisoformat(str(effective_at)[:10])
    return (start + timedelta(days=int(days))).isoformat()


def personal_data_summary(employee_id, documents, policy=None):
    """What we hold about one employee - metadata only, never the text.

    This is the "summary of personal data" an employee can ask for. The
    Act only makes it mandatory for consent-based processing (s.11), but
    giving it for s.7(i) data too costs nothing and builds trust.
    """
    policy = policy or load_policy()
    register = policy["dpdp_register"]
    rows = []
    for doc in documents:
        if doc.get("employee_id") != employee_id:
            continue
        category = category_for(doc.get("source_type"), policy)
        entry = register.get(category, {})
        rows.append({
            "source_id": doc.get("source_id"),
            "source_type": doc.get("source_type"),
            "category": category or "UNCLASSIFIED",
            "purpose": entry.get("purpose", "-"),
            "lawful_basis": entry.get("lawful_basis", "-"),
            "retain_until": retain_until(category, doc.get("effective_at"), policy),
        })
    return rows


# --- access audit ---------------------------------------------------------
# One JSON line per decision. We log who/what/when/outcome and never the
# content itself, so the log doesn't become a second copy of the HR data.

def audit_path():
    override = os.environ.get("SKILLPATH_AUDIT_LOG")
    if override:
        return Path(override)
    return Path.home() / "skillpath-demo-runs" / "governance" / "access_audit.jsonl"


def record_access(viewer, action, target, decision, employee_id=None,
                  category=None, note=None):
    entry = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "user_id": viewer.user_id if viewer else None,
        "role": viewer.role if viewer else None,
        "action": action,
        "target": target,
        "employee_id": employee_id,
        "category": category,
        "allowed": decision.allowed,
        "reason": decision.reason,
    }
    if viewer and viewer.preview_by:
        entry["preview_by"] = viewer.preview_by
    if note:
        entry["note"] = note
    path = audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
    return entry


def read_audit(limit=500):
    path = audit_path()
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(line) for line in reversed(lines) if line.strip()]
