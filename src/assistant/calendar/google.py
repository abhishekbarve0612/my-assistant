"""Google Calendar behind the CalendarPort, and the OAuth sign-in that connects it.

The scope is `calendar.app.created`: the app can make its own secondary calendars and
manage events on them, and cannot read or change any other calendar. Event IDs are derived
from the reminder key, so a retried write updates the event it already made. Tokens live
in a local file under the data directory, outside exports, and are deleted on disconnect.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from assistant.calendar.port import CALENDAR_NAME, CalendarSync
from assistant.config import Settings
from assistant.core.clock import Clock
from assistant.core.db import Database

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.app.created"]
EVENT_MINUTES = 15
GONE = {404, 410}


def event_id_for(key: str) -> str:
    """A valid Google event ID (base32hex characters) that is stable for a key."""
    return base64.b32hexencode(key.encode()).decode().lower().rstrip("=")


class GoogleCalendar:
    def __init__(self, service, calendar_id: str | None, timezone: str) -> None:
        self.service = service
        self.calendar_id = calendar_id
        self.timezone = timezone

    def ensure_calendar(self) -> str:
        if self.calendar_id is None:
            created = (
                self.service.calendars()
                .insert(body={"summary": CALENDAR_NAME, "timeZone": self.timezone})
                .execute()
            )
            self.calendar_id = created["id"]
        return self.calendar_id

    def upsert_event(self, key: str, title: str, start: datetime, end: datetime | None) -> str:
        calendar_id = self.ensure_calendar()
        event_id = event_id_for(key)
        end = end or start + timedelta(minutes=EVENT_MINUTES)
        body = {
            "summary": title,
            "status": "confirmed",
            "start": {"dateTime": start.isoformat(), "timeZone": self.timezone},
            "end": {"dateTime": end.isoformat(), "timeZone": self.timezone},
            "extendedProperties": {"private": {"assistantKey": key}},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 0}]},
        }
        events = self.service.events()
        try:
            events.update(calendarId=calendar_id, eventId=event_id, body=body).execute()
        except HttpError as exc:
            if exc.resp.status not in GONE:
                raise
            events.insert(calendarId=calendar_id, body={**body, "id": event_id}).execute()
        return event_id

    def delete_event(self, key: str) -> None:
        calendar_id = self.ensure_calendar()
        try:
            self.service.events().delete(
                calendarId=calendar_id, eventId=event_id_for(key)
            ).execute()
        except HttpError as exc:
            if exc.resp.status not in GONE:
                raise


class GoogleOAuth:
    """The owner's Google sign-in, with tokens kept in one local file."""

    def __init__(
        self,
        client_secrets_file: Path,
        redirect_uri: str,
        token_path: Path,
        *,
        scopes: list[str] | None = None,
    ) -> None:
        self.client_secrets_file = Path(client_secrets_file)
        self.redirect_uri = redirect_uri
        self.token_path = Path(token_path)
        # Mail uses the same client with its own scope and token file (mail/gmail.py).
        self.scopes = scopes or SCOPES

    def _flow(self, code_verifier: str | None = None):
        return Flow.from_client_secrets_file(
            str(self.client_secrets_file),
            scopes=self.scopes,
            redirect_uri=self.redirect_uri,
            code_verifier=code_verifier,
            autogenerate_code_verifier=code_verifier is None,
        )

    def authorization_url(self, state: str) -> tuple[str, str | None]:
        flow = self._flow()
        url, _ = flow.authorization_url(
            state=state, access_type="offline", prompt="consent", include_granted_scopes="false"
        )
        return url, flow.code_verifier

    def exchange(self, code: str, code_verifier: str | None) -> None:
        flow = self._flow(code_verifier)
        flow.fetch_token(code=code)
        self._save(flow.credentials.to_json())

    def credentials(self):
        """Stored credentials, refreshed when needed, or None before the owner connects."""
        if not self.token_path.exists():
            return None
        creds = Credentials.from_authorized_user_file(str(self.token_path), self.scopes)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            self._save(creds.to_json())
        return creds

    def revoke(self) -> None:
        if not self.token_path.exists():
            return
        token = json.loads(self.token_path.read_text()).get("refresh_token")
        self.token_path.unlink()
        if token:
            requests.post(
                "https://oauth2.googleapis.com/revoke", params={"token": token}, timeout=10
            )

    def _save(self, token_json: str) -> None:
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(token_json)


def google_port_factory(db, oauth: GoogleOAuth):
    """Build a GoogleCalendar for an owner whose calendar is connected."""

    def factory(ctx):
        creds = oauth.credentials()
        if creds is None:
            return None
        with db.read() as conn:
            link = conn.execute(
                "SELECT calendar_id FROM calendar_links WHERE owner_id = ?", (ctx.owner_id,)
            ).fetchone()
            owner = conn.execute(
                "SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)
            ).fetchone()
        service = build(
            "calendar", "v3", credentials=creds, static_discovery=True, cache_discovery=False
        )
        return GoogleCalendar(service, link["calendar_id"] if link else None, owner["timezone"])

    return factory


def build_calendar(db: Database, clock: Clock, settings: Settings) -> CalendarSync:
    """The calendar sync, with Google wired in when an OAuth client file is configured."""
    if settings.google_client_secrets_file is None:
        return CalendarSync(db, clock)
    oauth = GoogleOAuth(
        settings.google_client_secrets_file,
        settings.google_redirect_uri,
        settings.data_dir / "secrets" / "google-calendar-token.json",
    )
    return CalendarSync(db, clock, port_factory=google_port_factory(db, oauth), oauth=oauth)
