import base64
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from assistant.study_coach.directions import interpret_reply
from assistant.study_coach.replies import poll_delivery, study_message_id

ADDRESS = "owner@example.com"
DELIVERY_ID = "1" * 32
RFC_ID = study_message_id(DELIVERY_ID)


@pytest.mark.parametrize(
    "text",
    [
        "I got stuck on retries. I have 15 minutes tomorrow. Thanks!",
        "I have 15 minutes tomorrow. I got stuck on retries. Thanks!",
    ],
)
def test_study_reply_keeps_time_and_blocker_after_courtesy_signoff(text):
    reply = interpret_reply(text)
    assert reply.state == "blocked" and reply.blocker == "retries"
    assert reply.session is not None and reply.session.max_minutes == 15


def metadata(message_id, *, sent=True, **fields):
    headers = {"From": ADDRESS, "To": ADDRESS, **fields}
    return {
        "id": message_id,
        "threadId": "thread",
        "internalDate": "1792701000000",
        "labelIds": ["SENT"] if sent else ["INBOX"],
        "payload": {"headers": [{"name": key, "value": value} for key, value in headers.items()]},
    }


def test_only_self_sent_direct_reply_is_read_and_quotations_are_removed():
    class Gmail:
        def __init__(self):
            self.read = []

        def messages(self):
            return self

        def threads(self):
            return self

        def get(self, *, id, format, **kwargs):
            if id == "anchor":
                return self.response(metadata(id, **{"Message-ID": RFC_ID, "Subject": "Note"}))
            if id == "thread":
                fields = {"In-Reply-To": RFC_ID, "Subject": "Re: Note"}
                return self.response(
                    {
                        "messages": [
                            metadata("spoof", sent=False, **fields),
                            metadata("forward", **{**fields, "Subject": "Fwd: Note"}),
                            metadata("replayed", **fields),
                            metadata("reply", **fields),
                        ]
                    }
                )
            assert format == "raw"
            self.read.append(id)
            email = EmailMessage()
            email.set_content("It was too much.\n\nOn Thursday you wrote:\n> pause")
            return self.response(
                {
                    "id": id,
                    "threadId": "thread",
                    "raw": base64.urlsafe_b64encode(email.as_bytes()).decode(),
                }
            )

        @staticmethod
        def response(value):
            class Response:
                def execute(self):
                    return value

            return Response()

    gmail = Gmail()
    received = []
    poll_delivery(
        gmail,
        ADDRESS,
        {
            "id": DELIVERY_ID,
            "provider_ref": "anchor",
            "reply_ids": ["replayed"],
        },
        lambda *reply: received.append(reply),
    )
    assert gmail.read == ["reply"]
    assert received == [
        (DELIVERY_ID, "reply", "It was too much.", datetime(2026, 10, 22, 20, 30, tzinfo=UTC))
    ]
