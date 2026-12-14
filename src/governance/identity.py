"""Dashboard sign-in.

A small SQLite table of accounts with salted PBKDF2 password hashes. Python's
standard library covers all of it, so it adds no new dependencies, and it uses
SQLite like the rest of the OLTP layer. The accounts mirror the users in
config/privacy_policy.yaml: the policy file still decides who can see what.
This module only checks that people are who they say they are.

On a real deployment this would be swapped for SSO (Azure AD, Okta and so on).
The dashboard would then read the already-verified identity from the proxy,
much like SKILLPATH_AUTH_USER does for headless test runs.

Run `python -m src.governance.identity seed` to create the demo accounts, or
`python -m src.governance.identity set-password emp001` to change one.
"""
import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.governance.access_policy import load_policy

ITERATIONS = 200_000
MIN_PASSWORD_LENGTH = 8

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    user_id          TEXT PRIMARY KEY,
    salt             BLOB NOT NULL,
    password_hash    BLOB NOT NULL,
    failed_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until     TEXT,
    last_sign_in     TEXT,
    updated_at       TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class SignInResult:
    ok: bool
    reason: str


def identity_db_path():
    override = os.environ.get("SKILLPATH_IDENTITY_DB")
    if override:
        return Path(override)
    return Path.home() / "skillpath-demo-runs" / "governance" / "identity.sqlite"


def auth_settings(policy=None):
    policy = policy or load_policy()
    auth = policy.get("auth") or {}
    return {
        # The environment wins, so a shared demo can use its own password.
        "demo_password": os.environ.get("SKILLPATH_DEMO_PASSWORD")
        or auth.get("demo_password"),
        "max_failed_attempts": int(auth.get("max_failed_attempts", 5)),
        "lockout_minutes": int(auth.get("lockout_minutes", 15)),
    }


def _now():
    return datetime.now(timezone.utc)


def _hash(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, ITERATIONS
    )


def _connect(path=None):
    path = Path(path or identity_db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(SCHEMA)
    return connection


def set_password(user_id, password, path=None, policy=None):
    policy = policy or load_policy()
    if user_id not in policy["users"]:
        raise KeyError(f"unknown user '{user_id}'")
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"password must be at least {MIN_PASSWORD_LENGTH} characters"
        )
    salt = secrets.token_bytes(16)
    with closing(_connect(path)) as connection, connection:
        connection.execute(
            """
            INSERT INTO accounts (user_id, salt, password_hash, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET
                salt = excluded.salt,
                password_hash = excluded.password_hash,
                failed_attempts = 0,
                locked_until = NULL,
                updated_at = excluded.updated_at
            """,
            (user_id, salt, _hash(password, salt),
             _now().isoformat(timespec="seconds")),
        )


def seed_demo_accounts(path=None, policy=None):
    """Create an account for every policy user that doesn't have one yet.

    Existing passwords are never touched, so a password someone changed
    survives a restart.
    """
    policy = policy or load_policy()
    password = auth_settings(policy)["demo_password"]
    if not password:
        return 0
    with closing(_connect(path)) as connection:
        existing = {
            row[0] for row in connection.execute("SELECT user_id FROM accounts")
        }
    missing = [user_id for user_id in policy["users"] if user_id not in existing]
    for user_id in missing:
        set_password(user_id, password, path, policy)
    return len(missing)


def authenticate(user_id, password, path=None, policy=None):
    policy = policy or load_policy()
    settings = auth_settings(policy)
    user_id = (user_id or "").strip()
    password = password or ""

    if user_id not in policy["users"]:
        # Spend the same effort as a real check, so a wrong user id and a
        # wrong password take about as long.
        _hash(password, b"\0" * 16)
        return SignInResult(False, "unknown user")

    seed_demo_accounts(path, policy)
    now = _now()
    with closing(_connect(path)) as connection, connection:
        row = connection.execute(
            "SELECT salt, password_hash, failed_attempts, locked_until "
            "FROM accounts WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            return SignInResult(False, "no account")

        salt, stored, failed, locked_until = row
        if locked_until and datetime.fromisoformat(locked_until) > now:
            return SignInResult(False, "account locked")

        if hmac.compare_digest(_hash(password, salt), stored):
            connection.execute(
                "UPDATE accounts SET failed_attempts = 0, locked_until = NULL, "
                "last_sign_in = ? WHERE user_id = ?",
                (now.isoformat(timespec="seconds"), user_id),
            )
            return SignInResult(True, "signed in")

        failed += 1
        lock = None
        if failed >= settings["max_failed_attempts"]:
            lock = (
                now + timedelta(minutes=settings["lockout_minutes"])
            ).isoformat(timespec="seconds")
            failed = 0
        connection.execute(
            "UPDATE accounts SET failed_attempts = ?, locked_until = ? "
            "WHERE user_id = ?",
            (failed, lock, user_id),
        )
        return SignInResult(False, "account locked" if lock else "wrong password")


def main(argv=None):
    import argparse
    import getpass

    parser = argparse.ArgumentParser(description="Manage dashboard sign-in accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="create demo accounts for every policy user")
    change = commands.add_parser("set-password", help="set one user's password")
    change.add_argument("user_id")
    args = parser.parse_args(argv)

    if args.command == "seed":
        created = seed_demo_accounts()
        print(f"{created} account(s) created in {identity_db_path()}")
    else:
        set_password(args.user_id, getpass.getpass("New password: "))
        print("Password updated.")


if __name__ == "__main__":
    main()
