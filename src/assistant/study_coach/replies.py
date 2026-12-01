"""Bounded Gmail reply reads, anchored to messages the coach actually sent."""

import base64
import re
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses

from googleapiclient.errors import HttpError

MAX_MESSAGE_BYTES = 64 * 1024
ID_DOMAIN = "study-coach.invalid"
STUDY_ID = re.compile(r"<[a-f0-9]{32}@study-coach\.invalid>")
HEADERS = ["From", "To", "Message-ID", "In-Reply-To", "References", "Subject"]


def study_message_id(delivery_id: str) -> str:
    return f"<{delivery_id}@{ID_DOMAIN}>"


def is_study_header(values: dict) -> bool:
    return any(
        STUDY_ID.search(values.get(key, ""))
        for key in (
            "message-id",
            "in-reply-to",
            "references",
        )
    )


def _headers(message: dict) -> dict:
    result = {}
    for header in message.get("payload", {}).get("headers", []):
        name = header["name"].lower()
        if name in result:
            return {}
        result[name] = header["value"]
    return result


def _owner_message(message: dict, headers: dict, address: str) -> bool:
    labels = set(message.get("labelIds", []))
    return (
        "SENT" in labels
        and not labels.intersection({"DRAFT", "TRASH", "SPAM"})
        and all(
            [value.casefold() for _, value in getaddresses([headers.get(field, "")])] == [address]
            for field in ("from", "to")
        )
    )


def _new_text(raw: dict) -> str:
    encoded = raw.get("raw", "")
    if not encoded or len(encoded) > MAX_MESSAGE_BYTES * 4 // 3:
        return ""
    try:
        message = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
        parts = list(message.walk())
        if len(parts) > 10 or any(
            part.defects or part.is_attachment() or part.get_content_maintype() == "message"
            for part in parts
        ):
            return ""
        part = message.get_body(preferencelist=("plain",))
        if part is None:
            return ""
        lines = []
        text = part.get_content()
        if re.search(r"(?im)^\s*[- ]*(?:Begin )?Forwarded message\s*[-: ]*$", text):
            return ""
        text = re.split(r"(?im)^On [^>]{1,350}? wrote:\s*$", text, maxsplit=1)[0]
        for line in text.splitlines():
            if re.match(
                r"^\s*(On .+ wrote:|[- ]*Forwarded message|[- ]*Original Message)", line, re.I
            ):
                break
            if not line.lstrip().startswith(">"):
                lines.append(line)
        return "\n".join(lines).strip()[:2000]
    except (AttributeError, LookupError, ValueError):
        return ""


def poll_delivery(users, address: str, delivery: dict, consume) -> None:
    messages = users.messages()
    try:
        anchor = messages.get(
            userId="me",
            id=delivery["provider_ref"],
            format="metadata",
            metadataHeaders=HEADERS,
        ).execute()
        headers = _headers(anchor)
        message_id = study_message_id(delivery["id"])
        if headers.get("message-id") != message_id or not _owner_message(anchor, headers, address):
            return
        thread_id = anchor.get("threadId")
        if not thread_id:
            return
        thread = (
            users.threads()
            .get(
                userId="me",
                id=thread_id,
                format="metadata",
                metadataHeaders=HEADERS,
            )
            .execute()
        )
        for candidate in thread.get("messages", [])[-20:]:
            candidate_id = candidate.get("id")
            timestamp_ms = int(candidate.get("internalDate", 0))
            if (
                not candidate_id
                or candidate_id == anchor["id"]
                or candidate_id in delivery.get("reply_ids", [])
                or candidate.get("threadId") != thread_id
                or timestamp_ms < int(anchor.get("internalDate", 0))
            ):
                continue
            fields = _headers(candidate)
            if (
                fields.get("in-reply-to", "").strip() != message_id
                or fields.get("subject", "").casefold()
                != f"re: {headers.get('subject', '')}".casefold()
                or not _owner_message(candidate, fields, address)
                or int(candidate.get("sizeEstimate", 0)) > MAX_MESSAGE_BYTES
            ):
                continue
            raw = messages.get(userId="me", id=candidate_id, format="raw").execute()
            if raw.get("id") == candidate_id and raw.get("threadId") == thread_id:
                sent_at = datetime.fromtimestamp(timestamp_ms / 1000, UTC) if timestamp_ms else None
                consume(delivery["id"], candidate_id, _new_text(raw), sent_at)
    except HttpError as exc:
        if exc.resp.status != 404:
            raise
