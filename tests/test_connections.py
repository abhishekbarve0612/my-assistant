"""Connections health (scope review item 15): each outside service's state from the records
features keep, with a free on-demand test whose result is kept."""

import asyncio
import json
from types import SimpleNamespace

from assistant.config import Settings
from assistant.connections.service import Connections, Ports
from assistant.core.contracts import DomainError


def settings(tmp_path, **extra):
    return Settings(_env_file=None, data_dir=tmp_path, **extra)


def by_key(report):
    return {c["key"]: c for c in report["connections"]}


def test_nothing_set_up_reads_as_off_not_broken(db, clock, owner, tmp_path):
    report = Connections(db, clock, Ports(settings(tmp_path, embeddings_model="off"))).status(owner)
    items = by_key(report)
    assert report["problems"] == 0
    assert items["chat_model"]["state"] == "off"  # demo mode
    assert items["gmail"]["state"] == "off" and items["telegram"]["state"] == "off"
    assert items["ollama"]["state"] == "off"
    # Each one that needs setting up says how.
    assert all(items[k]["fix"] for k in ("telegram", "speech", "search", "calendar", "phone_push"))


def test_a_gmail_problem_and_failing_jobs_show_as_problems(db, clock, owner, tmp_path):
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO mail_links (owner_id, state, label_name, last_scan_at, problem,"
            " problem_at, updated_at) VALUES (?, 'connected', 'Assistant', NULL,"
            " 'Enable the Gmail API in your Google Cloud project.', ?, ?)",
            (owner.owner_id, now, now),
        )
        for n, state in enumerate(["succeeded", "failed", "failed"]):
            conn.execute(
                "INSERT INTO jobs (id, owner_id, kind, payload_json, request_id, state,"
                " error_json, created_at, updated_at) VALUES (?, ?, 'continuity.bookmark', '{}',"
                " ?, ?, ?, ?, ?)",
                (f"j{n}", owner.owner_id, f"r{n}", state,
                 json.dumps({"message": "did not match its contract"}) if state == "failed"
                 else None, now, f"2026-10-22T04:3{n}:00+00:00"),
            )  # fmt: skip
    report = Connections(db, clock, Ports(settings(tmp_path))).status(owner)
    items = by_key(report)
    assert items["gmail"]["state"] == "problem"
    assert "Gmail API" in items["gmail"]["summary"]
    jobs = items["jobs"]
    assert jobs["state"] == "problem" and "2 background jobs failed" in jobs["summary"]
    assert jobs["last_error"] == "continuity.bookmark: did not match its contract"
    assert report["problems"] == 2


def test_a_test_result_is_kept_and_a_later_success_clears_it(db, clock, owner, tmp_path):
    answers = iter([500, 200])
    ports = Ports(
        settings(tmp_path, embeddings_model="nomic-embed-text"), http=lambda url: next(answers)
    )
    connections = Connections(db, clock, ports)
    failed = asyncio.run(connections.test(owner, "ollama"))
    assert failed["state"] == "problem" and failed["tested"] == {
        "ok": False, "error": "Ollama answered 500."
    }  # fmt: skip
    assert by_key(connections.status(owner))["ollama"]["last_error"] == "Ollama answered 500."
    clock.advance(seconds=60)
    passed = asyncio.run(connections.test(owner, "ollama"))
    assert passed["state"] == "ok" and passed["tested"]["ok"]


def test_speech_and_telegram_tests_use_their_ports(db, clock, owner, tmp_path):
    async def status():
        return {"reachable": False}

    speech = SimpleNamespace(configured=True, config=SimpleNamespace(url="http://s"),
                             status=status)  # fmt: skip
    bot = SimpleNamespace(me=lambda: {"ok": True})
    connections = Connections(db, clock, Ports(settings(tmp_path), speech=speech,
                                               telegram_bot=bot))  # fmt: skip
    assert asyncio.run(connections.test(owner, "speech"))["tested"]["error"] == (
        "The speech server isn't answering."
    )
    assert asyncio.run(connections.test(owner, "telegram"))["tested"]["ok"]


def test_gmail_test_calls_the_zero_argument_port_factory(db, clock, owner, tmp_path):
    calls = []
    port = SimpleNamespace(labels=lambda: ["Assistant"])

    def factory():
        calls.append("called")
        return port

    mail = SimpleNamespace(port_factory=factory)
    connections = Connections(db, clock, Ports(settings(tmp_path), mail=mail))

    result = asyncio.run(connections.test(owner, "gmail"))

    assert result["tested"]["ok"]
    assert calls == ["called"]


def test_a_connection_that_is_not_set_up_has_nothing_to_test(db, clock, owner, tmp_path):
    connections = Connections(db, clock, Ports(settings(tmp_path)))
    try:
        asyncio.run(connections.test(owner, "gmail"))
    except DomainError as exc:
        assert exc.code == "not_set_up"
    else:
        raise AssertionError("expected a refusal")
