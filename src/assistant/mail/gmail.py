"""Gmail behind a small port, and the sign-in that connects it (V4 task J1, J2).

The scope is `gmail.readonly`, which Google cannot narrow to one label, so the app narrows
it: every list asks only for the chosen label, and a message whose labels do not include it
is dropped unread. Tokens live in their own local file (separate from the calendar's), so
disconnecting mail never touches the calendar. In Google's testing mode the sign-in expires
after 7 days; a refresh that fails then marks the connection as needing a reconnect.
"""

from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from assistant.calendar.google import GoogleOAuth

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
LIST_LIMIT = 25


@dataclass(frozen=True)
class MailMessage:
    id: str
    label_ids: tuple[str, ...]
    received_at: datetime
    subject: str
    sender: str
    body: str

    @property
    def link(self) -> str:
        return f"https://mail.google.com/mail/u/0/#all/{self.id}"


class ReconnectNeeded(Exception):
    """The stored sign-in no longer works (expired in testing mode, or revoked)."""


class MailBlocked(Exception):
    """Google refused for a reason only the owner can fix (the Gmail API is turned off in
    their Cloud project, or read access was not granted). Retrying cannot help."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


API_OFF = (
    "Google says the Gmail API is turned off in your Google Cloud project. Open Google Cloud"
    " Console, go to APIs & Services > Library, enable Gmail API for the project that holds"
    " your OAuth client, then choose Check now."
)
NO_ACCESS = (
    "Google did not give the assistant read access to Gmail. Connect Gmail again and allow"
    " reading your mail on Google's screen."
)


def _execute(request):
    """Run a Gmail request, turning refusals the owner must fix into MailBlocked."""
    from googleapiclient.errors import HttpError

    try:
        return request.execute()
    except HttpError as exc:
        if exc.resp.status != 403:
            raise
        detail = str(exc)
        if any(
            m in detail for m in ("accessNotConfigured", "SERVICE_DISABLED", "has not been used")
        ):
            raise MailBlocked(API_OFF) from exc
        if any(m in detail for m in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT")):
            raise MailBlocked(NO_ACCESS) from exc
        raise


class MailPort(Protocol):
    def labels(self) -> list[dict]: ...

    def list_ids(self, label_id: str) -> list[str]: ...

    def get(self, message_id: str) -> MailMessage: ...


class GoogleGmail:
    def __init__(self, service) -> None:
        self.service = service

    def labels(self) -> list[dict]:
        found = _execute(self.service.users().labels().list(userId="me")).get("labels", [])
        return [{"id": label["id"], "name": label["name"]} for label in found]

    def list_ids(self, label_id: str) -> list[str]:
        listed = _execute(
            self.service.users()
            .messages()
            .list(userId="me", labelIds=[label_id], maxResults=LIST_LIMIT, q="newer_than:30d")
        )
        return [m["id"] for m in listed.get("messages", [])]

    def get(self, message_id: str) -> MailMessage:
        raw = _execute(
            self.service.users().messages().get(userId="me", id=message_id, format="full")
        )
        payload = raw.get("payload", {})
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        return MailMessage(
            id=raw["id"],
            label_ids=tuple(raw.get("labelIds", [])),
            received_at=datetime.fromtimestamp(int(raw.get("internalDate", 0)) / 1000, UTC),
            subject=headers.get("subject", "")[:300],
            sender=headers.get("from", "")[:300],
            body=_body(payload),
        )

    def is_study_correspondence(self, message_id: str) -> bool:
        from assistant.study_coach.replies import is_study_header

        message = _execute(
            self.service.users().messages().get(
                userId="me", id=message_id, format="metadata",
                metadataHeaders=["Message-ID", "In-Reply-To", "References"],
            )
        )
        return any(
            is_study_header({header["name"].lower(): header["value"]})
            for header in message.get("payload", {}).get("headers", [])
        )


def _body(payload: dict) -> str:
    """Plain text from a message payload: text/plain when there is one, else HTML as text."""
    plain, rich = [], []

    def walk(part: dict) -> None:
        data = part.get("body", {}).get("data")
        if data:
            text = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
                "utf-8", "replace"
            )
            if part.get("mimeType") == "text/plain":
                plain.append(text)
            elif part.get("mimeType") == "text/html":
                rich.append(text)
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    if plain:
        return "\n".join(plain)
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", "\n".join(rich))
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", text)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


class FakeGmail:
    """A Gmail for tests and demo: messages in memory, with the label rule kept."""

    def __init__(self, messages: list[MailMessage] | None = None) -> None:
        self.messages = {m.id: m for m in messages or []}
        self.listed: list[str] = []
        self.fetched: list[str] = []

    def labels(self) -> list[dict]:
        names = sorted({label for m in self.messages.values() for label in m.label_ids})
        return [{"id": name, "name": name} for name in names]

    def list_ids(self, label_id: str) -> list[str]:
        self.listed.append(label_id)
        return [m.id for m in self.messages.values() if label_id in m.label_ids]

    def get(self, message_id: str) -> MailMessage:
        self.fetched.append(message_id)
        return self.messages[message_id]


def gmail_oauth(client_secrets_file: Path, redirect_uri: str, data_dir: Path) -> GoogleOAuth:
    return GoogleOAuth(
        client_secrets_file,
        redirect_uri,
        data_dir / "secrets" / "google-gmail-token.json",
        scopes=SCOPES,
    )


def google_mail_factory(oauth: GoogleOAuth):
    def factory() -> MailPort | None:
        from google.auth.exceptions import RefreshError
        from googleapiclient.discovery import build

        try:
            creds = oauth.credentials()
        except RefreshError as exc:
            raise ReconnectNeeded() from exc
        if creds is None:
            return None
        service = build(
            "gmail", "v1", credentials=creds, static_discovery=True, cache_discovery=False
        )
        return GoogleGmail(service)

    return factory
