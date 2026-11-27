from pathlib import Path

import pytest

from assistant.calendar.google import GoogleOAuth
from assistant.core.contracts import DomainError
from assistant.study_coach.email import (
    StudyEmailService,
    StudyMailReconnect,
    StudyMailRejected,
)
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.vault import EncryptedStudyVault


class MemoryKeys:
    def __init__(self):
        self.values = {}

    def get(self, owner_id):
        return self.values.get(owner_id)

    def set(self, owner_id, key):
        self.values[owner_id] = key

    def delete(self, owner_id):
        self.values.pop(owner_id, None)


class RecordingSender:
    def __init__(self):
        self.calls = []

    def send(self, recipient, subject, body):
        self.calls.append((recipient, subject, body))
        return "gmail-message-1"


def connected_email(db, clock, owner, coach, sender_factory):
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    coach.set_verified_email(owner, "owner@example.com")
    with db.write() as conn:
        conn.execute(
            "INSERT INTO study_mail_links (owner_id, state, connected_at, updated_at)"
            " VALUES (?, 'connected', ?, ?)",
            (owner.owner_id, clock.now().isoformat(), clock.now().isoformat()),
        )
    return StudyEmailService(db, clock, coach, sender_factory=sender_factory)


def test_gmail_sender_can_only_send_to_the_verified_owner(db, clock, owner):
    coach = StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))
    sender = RecordingSender()
    email = connected_email(db, clock, owner, coach, lambda: sender)

    assert (
        email.send(owner, "OWNER@example.com", "Study plan", "Today's focus")
        == "gmail-message-1"
    )
    assert sender.calls == [("owner@example.com", "Study plan", "Today's focus")]
    with pytest.raises(StudyMailRejected, match="verified owner address"):
        email.send(owner, "someone-else@example.com", "Study plan", "Private content")
    assert len(sender.calls) == 1


def test_gmail_reconnect_and_oauth_state_are_explicit(db, clock, owner, other_owner):
    class OAuth:
        def authorization_url(self, state):
            return "https://accounts.example.test/oauth", "pkce-verifier"

    coach = StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    email = StudyEmailService(db, clock, coach, oauth=OAuth())
    email.start_connect(owner, "connect-1")

    with pytest.raises(DomainError, match="no longer valid"):
        email.finish_connect(owner, "wrong-state", "authorization-code")
    with db.read() as conn:
        state = conn.execute(
            "SELECT state, oauth_state, code_verifier FROM study_mail_links WHERE owner_id = ?",
            (owner.owner_id,),
        ).fetchone()
    assert state["state"] == "pending"
    assert state["oauth_state"]
    assert state["code_verifier"]

    reconnect = connected_email(
        db, clock, other_owner, coach, lambda: _ReconnectSender()
    )
    with pytest.raises(StudyMailReconnect):
        reconnect.send(other_owner, "owner@example.com", "Plan", "Today")
    with db.read() as conn:
        row = conn.execute(
            "SELECT state FROM study_mail_links WHERE owner_id = ?", (other_owner.owner_id,)
        ).fetchone()
    assert row["state"] == "needs_reconnect"


def test_oauth_connect_verifies_the_google_identity_and_enables_self_send(
    db, clock, owner, monkeypatch
):
    class OAuth:
        def authorization_url(self, state):
            return "https://accounts.example.test/oauth", "pkce-verifier"

        def exchange(self, code, verifier):
            assert code == "authorization-code"
            assert verifier == "pkce-verifier"

        def credentials(self):
            return object()

        def revoke(self):
            raise AssertionError("A valid authorization should not be revoked.")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"email": "Owner@Example.com", "email_verified": True}

    class Session:
        def __init__(self, credentials):
            assert credentials is not None

        def get(self, url, timeout):
            assert url.endswith("/userinfo")
            assert timeout == 10
            return Response()

    monkeypatch.setattr("assistant.study_coach.email.AuthorizedSession", Session)
    coach = StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    sender = RecordingSender()
    email = StudyEmailService(
        db, clock, coach, oauth=OAuth(), sender_factory=lambda: sender
    )
    email.start_connect(owner, "connect-success")
    with db.read() as conn:
        state = conn.execute(
            "SELECT oauth_state FROM study_mail_links WHERE owner_id = ?",
            (owner.owner_id,),
        ).fetchone()["oauth_state"]

    assert email.finish_connect(owner, state, "authorization-code") == {
        "configured": True,
        "state": "connected",
        "address": "owner@example.com",
    }
    assert email.send(owner, "owner@example.com", "Study plan", "Today's focus") == (
        "gmail-message-1"
    )
    assert sender.calls == [("owner@example.com", "Study plan", "Today's focus")]


def test_restored_gmail_link_without_its_excluded_token_requires_reconnect(
    db, clock, owner, tmp_path
):
    coach = StudyCoachService(db, clock, EncryptedStudyVault(db, MemoryKeys(), clock.now))
    setup = coach.setup(owner)
    coach.confirm_recovery(owner, setup["recovery_key"])
    coach.set_verified_email(owner, "owner@example.com")
    with db.write() as conn:
        conn.execute(
            "INSERT INTO study_mail_links (owner_id, state, connected_at, updated_at)"
            " VALUES (?, 'connected', ?, ?)",
            (owner.owner_id, clock.now().isoformat(), clock.now().isoformat()),
        )
    oauth = GoogleOAuth(
        Path("unused-client-secrets.json"),
        "http://127.0.0.1:8000/api/v1/study-coach/email/callback",
        tmp_path / "restored-without-secret" / "google-study-mail-token.json",
    )
    email = StudyEmailService(
        db, clock, coach, oauth=oauth, sender_factory=lambda: RecordingSender()
    )

    assert email.status(owner) == {
        "configured": True,
        "state": "needs_reconnect",
        "address": "owner@example.com",
    }


class _ReconnectSender:
    def send(self, recipient, subject, body):
        raise StudyMailReconnect("Reconnect first.")
