"""Shared setup for the dashboard tests."""

import pytest


@pytest.fixture(scope="session", autouse=True)
def signed_in_test_user(tmp_path_factory):
    # Most dashboard tests are about pages, not sign-in, so run them as the
    # L&D partner, as if an SSO proxy had already verified who it is. The
    # sign-in tests clear this to see the login page. The identity database
    # and access log go to a temp folder so test runs never touch the real
    # demo files.
    governance = tmp_path_factory.mktemp("governance")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SKILLPATH_AUTH_USER", "lnd_partner")
        patch.setenv("SKILLPATH_IDENTITY_DB", str(governance / "identity.sqlite"))
        patch.setenv("SKILLPATH_AUDIT_LOG", str(governance / "access_audit.jsonl"))
        patch.delenv("SKILLPATH_DEMO_PASSWORD", raising=False)
        yield
