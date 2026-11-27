"""Separately consented Gmail sending for self-only Study Coach check-ins."""

from __future__ import annotations

import base64
import secrets
import sqlite3
from collections.abc import Callable
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

import requests
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from assistant.calendar.google import GoogleOAuth
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.study_coach.service import StudyCoachService

SCOPES = ["https://www.googleapis.com/auth/gmail.send", "openid", "email"]
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


class StudyMailReconnect(RuntimeError):
    """The owner must reconnect Gmail before another send can be attempted."""


class StudyMailRejected(RuntimeError):
    """Google definitively rejected this send request."""


class StudyMailUnknown(RuntimeError):
    """The request may have been accepted; never retry it automatically."""


class StudyMailSender(Protocol):
    def send(self, recipient: str, subject: str, body: str) -> str:
        ...


class GoogleStudyMailSender(StudyMailSender):
    def __init__(self, oauth: GoogleOAuth) -> None:
        self.oauth = oauth

    def send(self, recipient: str, subject: str, body: str) -> str:
        try:
            credentials = self.oauth.credentials()
        except RefreshError as exc:
            raise StudyMailReconnect(
                "Reconnect Gmail to continue sending study check-ins."
            ) from exc
        if credentials is None:
            raise StudyMailReconnect("Connect Gmail before sending study check-ins.")
        message = EmailMessage()
        message["To"] = recipient
        message["From"] = recipient
        message["Subject"] = subject[:180]
        message.set_content(body[:12_000])
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")
        try:
            service = build(
                "gmail", "v1", credentials=credentials,
                static_discovery=True, cache_discovery=False,
            )
            result = (
                service.users()
                .messages()
                .send(userId="me", body={"raw": raw})
                .execute()
            )
        except HttpError as exc:
            status = exc.resp.status
            if status == 401:
                raise StudyMailReconnect(
                    "Google needs you to reconnect Gmail before sending study check-ins."
                ) from exc
            if 400 <= status < 500:
                raise StudyMailRejected(
                    "Google rejected the study email. Check Gmail API and send permission."
                ) from exc
            raise StudyMailUnknown(
                "Google's response was inconclusive; this email will not be sent again "
                "automatically."
            ) from exc
        except (requests.RequestException, OSError) as exc:
            raise StudyMailUnknown(
                "The Gmail response was lost; this email will not be sent again automatically."
            ) from exc
        except Exception as exc:
            raise StudyMailUnknown(
                "The Gmail response could not be confirmed; this email will not be sent "
                "again automatically."
            ) from exc
        return str(result.get("id", ""))


SenderFactory = Callable[[], StudyMailSender | None]


class StudyEmailService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        coach: StudyCoachService,
        *,
        oauth: GoogleOAuth | None = None,
        sender_factory: SenderFactory | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.coach = coach
        self.oauth = oauth
        self.sender_factory = sender_factory

    def status(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = self._link(conn, ctx)
        settings = self.coach.settings(ctx)
        state = row["state"] if row else "disconnected"
        if state == "connected" and not settings.get("email_address"):
            state = "disconnected"
        elif state == "connected" and (
            self.oauth is None and self.sender_factory is None
            or (
                (token_path := getattr(self.oauth, "token_path", None)) is not None
                and not token_path.is_file()
            )
        ):
            state = "needs_reconnect"
        return {
            "configured": self.oauth is not None,
            "state": state,
            "address": settings.get("email_address"),
        }

    def start_connect(self, ctx: OwnerContext, request_id: str) -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        if self.oauth is None:
            raise DomainError(
                "mail_not_configured",
                "Gmail send is not configured. Add the Google OAuth client file first.",
            )
        self.coach.settings(ctx)
        state = secrets.token_urlsafe(24)
        url, verifier = self.oauth.authorization_url(state)
        with self.db.write() as conn:
            conn.execute(
                """INSERT INTO study_mail_links
                   (owner_id, state, oauth_state, code_verifier, updated_at)
                   VALUES (?, 'pending', ?, ?, ?)
                   ON CONFLICT(owner_id) DO UPDATE SET
                       state = 'pending', oauth_state = excluded.oauth_state,
                       code_verifier = excluded.code_verifier,
                       updated_at = excluded.updated_at""",
                (ctx.owner_id, state, verifier, stamp(self.clock.now())),
            )
        return {"auth_url": url}

    def finish_connect(self, ctx: OwnerContext, state: str, code: str) -> dict:
        with self.db.write() as conn:
            row = self._link(conn, ctx)
            if (
                row is None
                or row["state"] != "pending"
                or not row["oauth_state"]
                or not secrets.compare_digest(row["oauth_state"], state)
            ):
                raise DomainError("forbidden", "This Gmail sign-in link is no longer valid.")
            verifier = row["code_verifier"]
            conn.execute(
                "UPDATE study_mail_links SET oauth_state = NULL, code_verifier = NULL"
                " WHERE owner_id = ?",
                (ctx.owner_id,),
            )
        if self.oauth is None:
            raise DomainError("mail_not_configured", "Gmail send is not configured.")
        try:
            self.oauth.exchange(code, verifier)
            credentials = self.oauth.credentials()
            if credentials is None:
                raise StudyMailReconnect("Google did not return usable Gmail credentials.")
            response = AuthorizedSession(credentials).get(USERINFO_URL, timeout=10)
            response.raise_for_status()
            identity = response.json()
        except (requests.RequestException, ValueError, RefreshError, StudyMailReconnect) as exc:
            self.oauth.revoke()
            raise DomainError(
                "mail_not_configured",
                "Google could not verify the Gmail account. Try connecting again.",
            ) from exc
        if not identity.get("email_verified") or not identity.get("email"):
            self.oauth.revoke()
            raise DomainError(
                "mail_not_configured",
                "Google did not confirm an email address for this account.",
            )
        self.coach.set_verified_email(ctx, str(identity["email"]))
        with self.db.write() as conn:
            conn.execute(
                "UPDATE study_mail_links SET state = 'connected', connected_at = ?,"
                " updated_at = ? WHERE owner_id = ?",
                (stamp(self.clock.now()), stamp(self.clock.now()), ctx.owner_id),
            )
        return self.status(ctx)

    def disconnect(self, ctx: OwnerContext, request_id: str) -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        self.coach.settings(ctx)
        with self.db.write() as conn:
            conn.execute("DELETE FROM study_mail_links WHERE owner_id = ?", (ctx.owner_id,))
        self.coach.clear_verified_email(ctx)
        if self.oauth is not None:
            self.oauth.revoke()
        return self.status(ctx)

    def send(self, ctx: OwnerContext, recipient: str, subject: str, body: str) -> str:
        with self.db.read() as conn:
            row = self._link(conn, ctx)
        address = self.coach.settings(ctx).get("email_address")
        if (
            row is None
            or row["state"] != "connected"
            or not address
            or recipient.casefold() != address.casefold()
        ):
            raise StudyMailRejected(
                "Study Coach email is not connected to its verified owner address."
            )
        if self.sender_factory is None:
            raise StudyMailReconnect("Connect Gmail before sending study check-ins.")
        sender = self.sender_factory()
        if sender is None:
            raise StudyMailReconnect("Connect Gmail before sending study check-ins.")
        try:
            return sender.send(address, subject, body)
        except StudyMailReconnect:
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE study_mail_links SET state = 'needs_reconnect', updated_at = ?"
                    " WHERE owner_id = ?",
                    (stamp(self.clock.now()), ctx.owner_id),
                )
            raise

    @staticmethod
    def _link(conn: sqlite3.Connection, ctx: OwnerContext) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT * FROM study_mail_links WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()


def study_mail_oauth(client_secrets_file: Path, redirect_uri: str, data_dir: Path) -> GoogleOAuth:
    return GoogleOAuth(
        client_secrets_file,
        redirect_uri,
        data_dir / "secrets" / "google-study-mail-token.json",
        scopes=SCOPES,
    )


def build_study_email(
    db: Database, clock: Clock, settings, coach: StudyCoachService
) -> StudyEmailService:
    if settings.google_client_secrets_file is None:
        return StudyEmailService(db, clock, coach)
    oauth = study_mail_oauth(
        settings.google_client_secrets_file,
        settings.google_study_mail_redirect_uri,
        settings.data_dir,
    )
    return StudyEmailService(
        db, clock, coach, oauth=oauth, sender_factory=lambda: GoogleStudyMailSender(oauth)
    )
