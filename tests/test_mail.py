"""Gmail, one label, read-only (V4 task J): mail without the label is never processed, every
suggestion quotes its source line, no body is stored, accepting makes a dated to-do, and
disconnecting removes the sign-in and the data."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.mail import jobs as mail_jobs
from assistant.mail.gmail import (
    API_OFF,
    FakeGmail,
    MailBlocked,
    MailMessage,
    ReconnectNeeded,
    _execute,
)
from assistant.mail.service import MailService
from v3_support import HEADERS, live, run_jobs

LABEL = "Assistant"
BILL = (
    "Hello,\n\nYour electricity bill of Rs. 2,340 is due on 5 November 2026.\n"
    "Secret account note: 99-SECRET-12\n"
)
UNLABELLED = "Your interview is on 2026-11-09 at 10:00. Private detail: NOT-FOR-THE-APP\n"


def message(mid: str, labels: tuple[str, ...], subject: str, body: str) -> MailMessage:
    return MailMessage(mid, labels, datetime(2026, 10, 20, 9, tzinfo=UTC), subject, "x@y", body)


class FakeOAuth:
    def __init__(self) -> None:
        self.revoked = False

    def authorization_url(self, state: str) -> tuple[str, str | None]:
        return f"https://accounts.example/auth?state={state}", "verifier"

    def exchange(self, code: str, code_verifier: str | None) -> None:
        assert code_verifier == "verifier"

    def revoke(self) -> None:
        self.revoked = True


@pytest.fixture
def setup(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    workspace = services.workspaces.create(ctx, "Life", "w1")["id"]
    gmail = FakeGmail(
        [
            message("m1", (LABEL, "INBOX"), "Electricity bill", BILL),
            message("m2", ("INBOX",), "Interview", UNLABELLED),
        ]
    )
    oauth = FakeOAuth()
    services.mail = MailService(
        app.state.db, clock, port_factory=lambda: gmail, oauth=oauth, jobs=services.jobs
    )
    mail_jobs.configure(services.mail.port_factory)
    yield app, services, ctx, workspace, gmail, oauth
    mail_jobs.configure(None)


def connect(client) -> None:
    started = client.post("/api/v1/mail/connect", json={"request_id": "c1"}, headers=HEADERS)
    state = started.json()["auth_url"].split("state=")[1]
    page = client.get(f"/api/v1/mail/callback?state={state}&code=ok", headers=HEADERS)
    assert page.status_code == 200


def all_text(db) -> str:
    """Every value in every table, to prove what was (not) kept."""
    with db.read() as conn:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return json.dumps(
            [[list(r) for r in conn.execute(f"SELECT * FROM [{n}]")] for n in names], default=str
        )


def test_only_the_label_is_read_and_each_suggestion_quotes_its_line(setup):
    app, services, ctx, workspace, gmail, _ = setup
    with TestClient(app) as client:
        connect(client)
        run_jobs(services)
        body = client.get("/api/v1/mail/items", headers=HEADERS).json()
        status = client.get("/api/v1/mail", headers=HEADERS).json()

    assert gmail.listed == [LABEL] and gmail.fetched == ["m1"]  # m2 was never read
    (item,) = body
    assert item["kind"] == "bill" and item["due_date"] == "2026-11-05"
    assert item["amount"] == "Rs. 2,340"
    assert item["quote"] in " ".join(BILL.split())
    assert item["link"].endswith("/m1")
    assert status["state"] == "connected" and status["suggested"] == 1
    stored = all_text(app.state.db)
    assert "99-SECRET-12" not in stored and "NOT-FOR-THE-APP" not in stored


def test_a_message_that_lost_the_label_is_dropped_unread(setup, clock):
    _, services, ctx, _, gmail, _ = setup
    services.mail.start_connect(ctx)
    with services.mail.db.write() as conn:
        conn.execute("UPDATE mail_links SET state = 'connected', label_id = ?", (LABEL,))

    class Racy(FakeGmail):
        def list_ids(self, label_id):  # listed under the label, relabelled before the read
            return ["m2"]

    racy = Racy(list(gmail.messages.values()))
    mail_jobs.configure(lambda: racy)
    services.mail.queue_scan(ctx, "now")
    run_jobs(services)
    assert services.mail.items(ctx) == []
    with services.mail.db.read() as conn:
        assert conn.execute("SELECT message_id FROM mail_seen").fetchone()[0] == "m2"


def test_the_policy_reads_the_mail_with_a_live_model_and_must_quote_it(setup, clock):
    app, services, ctx, workspace, gmail, _ = setup
    services.mail.start_connect(ctx)
    with app.state.db.write() as conn:
        conn.execute("UPDATE mail_links SET state = 'connected'")
    quote = "Your electricity bill of Rs. 2,340 is due on 5 November 2026."
    reply = {
        "items": [
            {"kind": "bill", "title": "Pay electricity", "due_date": "2026-11-05",
             "amount": "Rs. 2,340", "quote": quote},
        ]
    }  # fmt: skip
    model = live(app, clock, ctx, agent_jobs, reply)
    services.mail.queue_scan(ctx, "now")
    run_jobs(services)
    (item,) = services.mail.items(ctx)
    assert item["title"] == "Pay electricity" and item["quote"] == quote
    request = model.requests[0]
    assert "99-SECRET-12" in json.dumps([m.content for m in request.messages])  # read once...
    assert "99-SECRET-12" not in all_text(app.state.db)  # ...never kept


def test_accepting_makes_a_dated_todo_and_dismissing_drops_it(setup):
    app, services, ctx, workspace, _, _ = setup
    with TestClient(app) as client:
        connect(client)
        run_jobs(services)
        (item,) = client.get("/api/v1/mail/items", headers=HEADERS).json()
        accepted = client.post(
            f"/api/v1/mail/items/{item['id']}/accept",
            json={"workspace_id": workspace, "request_id": "a1"},
            headers=HEADERS,
        ).json()
        again = client.post(
            f"/api/v1/mail/items/{item['id']}/accept",
            json={"workspace_id": workspace, "request_id": "a1"},
            headers=HEADERS,
        ).json()
    assert accepted["state"] == "accepted" and again["action_id"] == accepted["action_id"]
    with app.state.db.read() as conn:
        action = conn.execute(
            "SELECT kind, due_at, title FROM actions WHERE id = ?", (accepted["action_id"],)
        ).fetchone()
    assert action["kind"] == "todo" and action["due_at"].startswith("2026-11-05")
    assert "Rs. 2,340" in action["title"]


def test_disconnect_revokes_and_deletes_everything_extracted(setup):
    app, services, ctx, workspace, _, oauth = setup
    with TestClient(app) as client:
        connect(client)
        run_jobs(services)
        (item,) = client.get("/api/v1/mail/items", headers=HEADERS).json()
        accepted = client.post(
            f"/api/v1/mail/items/{item['id']}/accept",
            json={"workspace_id": workspace, "request_id": "a1"},
            headers=HEADERS,
        ).json()
        status = client.request(
            "DELETE", "/api/v1/mail", json={"keep_todos": False, "request_id": "d1"},
            headers=HEADERS,
        ).json()  # fmt: skip
    assert oauth.revoked and status["state"] == "disconnected"
    with app.state.db.read() as conn:
        for table in ("mail_items", "mail_seen", "mail_links"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        state = conn.execute(
            "SELECT state FROM actions WHERE id = ?", (accepted["action_id"],)
        ).fetchone()[0]
    assert state == "dropped"


def test_an_expired_sign_in_asks_for_a_reconnect(setup):
    _, services, ctx, _, _, _ = setup
    services.mail.start_connect(ctx)
    with services.mail.db.write() as conn:
        conn.execute("UPDATE mail_links SET state = 'connected'")

    def expired():
        raise ReconnectNeeded()

    services.mail.port_factory = expired
    assert services.mail.new_messages(ctx) is None
    assert services.mail.status(ctx)["state"] == "needs_reconnect"


def test_gmail_api_turned_off_reads_as_a_problem_the_owner_can_fix():
    from googleapiclient.errors import HttpError
    from httplib2 import Response

    body = (
        b'{"error": {"code": 403, "message": "Gmail API has not been used in project 535 before'
        b' or it is disabled.", "errors": [{"reason": "accessNotConfigured"}]}}'
    )

    class Refused:
        def execute(self):
            raise HttpError(Response({"status": 403}), body)

    with pytest.raises(MailBlocked) as caught:
        _execute(Refused())
    assert caught.value.message == API_OFF


def test_a_blocked_gmail_pauses_hourly_checks_until_check_now(setup):
    app, services, ctx, _, gmail, _ = setup
    services.mail.start_connect(ctx)
    with services.mail.db.write() as conn:
        conn.execute("UPDATE mail_links SET state = 'connected'")

    class Blocked(FakeGmail):
        def labels(self):
            raise MailBlocked(API_OFF)

    services.mail.port_factory = lambda: Blocked()
    assert services.mail.new_messages(ctx) is None
    status = services.mail.status(ctx)
    assert status["state"] == "connected" and status["problem"] == API_OFF

    def queued() -> int:
        with services.mail.db.read() as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'mail.scan'").fetchone()[0]

    before = queued()
    services.mail.queue_scan(ctx, "hourly")
    assert queued() == before  # the hourly check does not retry a standing problem
    services.mail.queue_scan(ctx, "owner", retry=True)
    assert queued() == before + 1  # Check now does

    services.mail.port_factory = lambda: gmail  # the owner turned the API on
    assert services.mail.new_messages(ctx) is not None
    assert services.mail.status(ctx)["problem"] is None


def test_only_the_mentor_sees_pending_mail(setup):
    app, services, ctx, workspace, _, _ = setup
    with TestClient(app) as client:
        connect(client)
        run_jobs(services)
    packer = services.conversations.context_layers
    thread = services.workspaces.create_thread(ctx, workspace, "Me", "mentor", "t1")["id"]
    _, mentor = packer(ctx, workspace, thread, "mentor", "what is due?")
    _, tutor = packer(ctx, workspace, thread, "tutor", "what is due?")
    assert "Electricity bill" in mentor and "Electricity bill" not in tutor


def test_without_an_oauth_client_connect_explains_what_is_missing(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    with TestClient(app) as client:
        response = client.post("/api/v1/mail/connect", json={"request_id": "c"}, headers=HEADERS)
        status = client.get("/api/v1/mail", headers=HEADERS).json()
    assert response.status_code == 422 and response.json()["code"] == "mail_not_configured"
    assert status == {
        "configured": False, "state": "disconnected", "label": "Assistant",
        "last_scan_at": None, "suggested": 0, "problem": None, "problem_at": None,
    }  # fmt: skip
