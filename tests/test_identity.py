"""Sign-in accounts and the downward-only "Viewing as" rule."""

import pytest

from src.governance import identity
from src.governance.access_policy import (
    can_preview_as,
    get_viewer,
    preview_options,
    record_access,
    Decision,
    read_audit,
    as_preview,
)

PASSWORD = "correct-horse-battery"

POLICY = {
    "users": {
        "alice": {"role": "EMPLOYEE", "employees": ["EMP001"]},
        "bob": {"role": "MANAGER", "employees": ["EMP001"]},
    },
    "auth": {
        "demo_password": PASSWORD,
        "max_failed_attempts": 3,
        "lockout_minutes": 15,
    },
}


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("SKILLPATH_DEMO_PASSWORD", raising=False)
    return tmp_path / "identity.sqlite"


def test_seeding_creates_each_account_once(db):
    assert identity.seed_demo_accounts(db, POLICY) == 2
    assert identity.seed_demo_accounts(db, POLICY) == 0


def test_passwords_are_salted_hashes_not_plain_text(db):
    identity.seed_demo_accounts(db, POLICY)
    raw = db.read_bytes()
    assert PASSWORD.encode() not in raw


def test_right_password_signs_in(db):
    result = identity.authenticate("alice", PASSWORD, db, POLICY)
    assert result.ok


@pytest.mark.parametrize(
    "user_id, password, reason",
    [
        ("alice", "wrong-password", "wrong password"),
        ("mallory", PASSWORD, "unknown user"),
        ("", "", "unknown user"),
    ],
)
def test_bad_sign_in_is_refused(db, user_id, password, reason):
    result = identity.authenticate(user_id, password, db, POLICY)
    assert not result.ok
    assert result.reason == reason


def test_repeated_failures_lock_the_account(db):
    for _ in range(2):
        assert identity.authenticate("bob", "nope-nope", db, POLICY).reason == "wrong password"
    assert identity.authenticate("bob", "nope-nope", db, POLICY).reason == "account locked"
    # Even the right password is refused until the lock expires.
    assert identity.authenticate("bob", PASSWORD, db, POLICY).reason == "account locked"
    # Other accounts are not affected.
    assert identity.authenticate("alice", PASSWORD, db, POLICY).ok


def test_changed_password_survives_reseeding(db):
    identity.seed_demo_accounts(db, POLICY)
    identity.set_password("alice", "a-brand-new-one", db, POLICY)
    identity.seed_demo_accounts(db, POLICY)
    assert identity.authenticate("alice", "a-brand-new-one", db, POLICY).ok
    assert not identity.authenticate("alice", PASSWORD, db, POLICY).ok


def test_short_passwords_and_unknown_users_are_rejected(db):
    with pytest.raises(ValueError):
        identity.set_password("alice", "short", db, POLICY)
    with pytest.raises(KeyError):
        identity.set_password("mallory", "long-enough-password", db, POLICY)


def test_every_policy_user_can_sign_in_with_the_demo_password(db):
    from src.governance.access_policy import load_policy

    policy = load_policy()
    password = policy["auth"]["demo_password"]
    for user_id in policy["users"]:
        assert identity.authenticate(user_id, password, db).ok, user_id


# "Viewing as" may only narrow access, never widen it.

@pytest.mark.parametrize(
    "actor, target, allowed",
    [
        ("lnd_partner", "mgr_supply", True),
        ("lnd_partner", "sme_assessor", True),
        ("lnd_partner", "emp001", False),          # calendar details
        ("lnd_partner", "hr_committee", False),    # promotion inputs
        ("lnd_partner", "privacy_officer", False), # access log
        ("mgr_supply", "sme_assessor", False),     # wider employee scope
        ("mgr_supply", "emp001", False),
        ("hr_committee", "sme_assessor", False),
        ("emp001", "emp002", False),
        ("privacy_officer", "lnd_partner", False),
    ],
)
def test_preview_only_goes_downwards(actor, target, allowed):
    assert can_preview_as(get_viewer(actor), get_viewer(target)) is allowed


def test_preview_options_for_each_role():
    def options(user_id):
        return sorted(v.user_id for v in preview_options(get_viewer(user_id)))

    assert options("lnd_partner") == ["mgr_poc", "mgr_supply", "sme_assessor"]
    assert options("emp001") == []
    assert options("privacy_officer") == []


def test_audit_names_who_was_previewing(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLPATH_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    viewer = as_preview(get_viewer("lnd_partner"), get_viewer("mgr_supply"))
    record_access(viewer, "open_record", "DOC001", Decision(True, "allowed"))
    entry = read_audit()[0]
    assert entry["user_id"] == "mgr_supply"
    assert entry["preview_by"] == "lnd_partner"
