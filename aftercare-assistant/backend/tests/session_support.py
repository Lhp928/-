"""Synthetic signed sessions for ownership/authentication regression tests."""

from time import time

from app.core.sessions import issue_session_cookie

TEST_SESSION_SECRET = "synthetic-session-key-for-tests-only-0123456789"


def signed_session(user_id: str) -> dict[str, str]:
    return {
        "aftercare_session": issue_session_cookie(
            user_id, TEST_SESSION_SECRET, expires_at=int(time()) + 3600
        )
    }
