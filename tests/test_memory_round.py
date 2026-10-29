"""The memory and retrieval round (memory research R6-R23): time phrases, the context budget,
follow-ups, the weekly tidy-up, corrections that flow through, pieces, enrichment, the
reranker, weak matches and one search over everything."""

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.agent.context import fit, small_talk, standalone
from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity import followups, tidy
from assistant.continuity.when import date_range
from assistant.core.clock import FrozenClock
from assistant.core.contracts import OwnerContext
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.retrieval import embeddings, enrich, rerank
from assistant.sources.models import SourceInput
from model_fakes import DONE, GatedModel, set_budget, text, usage

# What he entered himself (companion C1: only the owner certifies his own statement).
OWN = {"origin": "owner", "basis": "owner_statement"}

NOW = datetime(2026, 10, 29, 6, 0, tzinfo=UTC)  # Thursday, 11:30 in Kolkata
HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def app(tmp_path):
    made = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=FrozenClock(NOW)
    )
    yield made
    agent_jobs.configure({})
    embeddings.configure(None)
    rerank.configure(None)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    owner = services.identity.ensure_local_owner()
    ctx = OwnerContext(owner_id=owner, auth_session_id="test")
    services.settings.update(ctx, {"timezone": "Asia/Kolkata"}, "tz")
    return ctx


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Java", "w1")["id"]


def live(services, ctx, *replies):
    set_budget(services.workspaces.db, services.workspaces.clock, ctx)
    model = GatedModel(*[[text(json.dumps(r)), usage(400, 100), DONE] for r in replies], paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


async def drain(services):
    while await run_once(services.jobs, HANDLERS, "w1"):
        pass


def tool(services, ctx, workspace, name, arguments, role="study", call_id="c1"):
    registry = services.conversations.runner.registry
    return asyncio.run(
        registry.execute(ctx, workspace, call_id, name, arguments, role=role, message_id="m1")
    )


# Time phrases (R7)


def test_time_phrases_become_date_ranges():
    today = date(2026, 10, 29)  # a Thursday
    assert date_range("what did we do yesterday?", today).since == date(2026, 10, 28)
    tuesday = date_range("the thing from last Tuesday", today)
    assert (tuesday.since, tuesday.until, tuesday.rest) == (
        date(2026, 10, 27), date(2026, 10, 27), "the thing from"
    )  # fmt: skip
    week = date_range("kafka notes last week", today)
    assert (week.since, week.until) == (date(2026, 10, 19), date(2026, 10, 25))
    assert week.rest == "kafka notes"
    assert date_range("on 3 Nov", today).since == date(2025, 11, 3)  # not yet this year
    assert date_range("pichle hafte kya padha", today).since == date(2026, 10, 19)
    assert date_range("2 days ago", today).since == date(2026, 10, 27)
    assert date_range("how do locks work", today) is None


# The context budget and the standalone question (R22, R14)


def test_small_talk_gets_a_slim_context_and_the_budget_drops_material_first():
    assert small_talk("thanks!") and small_talk("ok cool")
    assert not small_talk("explain that again") and not small_talk("what is a mutex")
    blocks = [("today", "t" * 10), ("bookmark", "b"), ("material", "m" * 30_000), ("learn", "l")]
    kept, dropped = fit(blocks)
    assert [n for n, _ in kept] == ["today", "bookmark", "learn"] and dropped == ["material"]
    kept, dropped = fit(blocks[:2], slim=True)
    assert [n for n, _ in kept] == ["bookmark"] and dropped == ["today"]


def test_a_follow_up_is_searched_with_the_question_before_it():
    assert standalone("and in kafka?", "how does ordering work in rabbitmq") == (
        "how does ordering work in rabbitmq and in kafka?"
    )
    assert standalone("how do partitions keep order", "earlier") == "how do partitions keep order"


# Recall, follow-ups and use (R6, R9)


def test_context_shows_dated_memories_and_due_follow_ups_and_notes_their_use(
    services, ctx, workspace
):
    me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
    services.memory.remember(ctx, "fact", "Interview with Acme on 29 Oct.", [], "m1",
                             **OWN,
                             event_on="2026-10-29")  # fmt: skip
    db = services.workspaces.db
    with db.write() as conn:
        conn.execute(
            "INSERT INTO follow_ups (id, owner_id, workspace_id, personal, text, due_on, state,"
            " revision, created_at, updated_at) VALUES ('f1', ?, ?, 1, 'How did the doctor visit"
            " go?', '2026-10-29', 'open', 'r', ?, ?)",
            (ctx.owner_id, me, NOW.isoformat(), NOW.isoformat()),
        )
    thread = services.workspaces.create_thread(ctx, me, "Me", "mentor", "t-me")["id"]
    slow, volatile = services.conversations.context_layers(ctx, me, thread, "mentor", "hey")
    assert "Interview with Acme on 29 Oct. (about 29 Oct 2026, today: you don't know yet" in slow
    assert "How did the doctor visit go?" in volatile
    # A learning thread never sees the personal follow-up.
    study = services.workspaces.create_thread(ctx, workspace, "J", "study", "t-s")["id"]
    _, learning = services.conversations.context_layers(ctx, workspace, study, "study", "hey")
    assert "doctor" not in learning
    with db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES ('turn-x', ?, ?, ?, 'rx', 'mentor',"
            " 'completed', 'mx', ?)",
            (ctx.owner_id, thread, me, NOW.isoformat()),
        )
        conn.execute(
            "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text, state,"
            " created_at) VALUES ('reply-1', ?, ?, 'turn-x', 0, 'assistant', 'Good luck with"
            " the Acme interview today!', 'complete', ?)",
            (ctx.owner_id, thread, NOW.isoformat()),
        )
        turn = conn.execute("SELECT * FROM turns WHERE id = 'turn-x'").fetchone()
        for hook in services.conversations.after_reply:
            hook(conn, ctx, turn, "reply-1", "Good luck with the Acme interview today!")
        state = conn.execute("SELECT state FROM follow_ups WHERE id = 'f1'").fetchone()["state"]
        sizes = conn.execute("SELECT * FROM context_sizes WHERE turn_id = 'turn-x'").fetchone()
    assert state == "asked"  # asked once, never again
    assert sizes is not None and "slow" in json.loads(sizes["blocks_json"])
    used = services.memory.used_by(ctx, "reply-1")
    assert any(u["used"] and "Acme" in u["text"] for u in used)
    with db.read() as conn:
        assert followups.due(conn, ctx, date(2026, 10, 29), me, True) == []


def test_follow_ups_due_today_go_in_the_telegram_morning_plan(services, ctx):
    db, clock = services.workspaces.db, services.workspaces.clock
    with db.write() as conn:
        conn.execute(
            "INSERT INTO follow_ups (id, owner_id, personal, text, due_on, state, revision,"
            " created_at, updated_at) VALUES ('f1', ?, 1, 'Ask about the dentist', '2026-10-29',"
            " 'open', 'r', ?, ?)",
            (ctx.owner_id, NOW.isoformat(), NOW.isoformat()),
        )
        assert followups.telegram_lines(conn, ctx, clock) == [
            "Today, you mentioned:", "• Ask about the dentist"
        ]  # fmt: skip
    followups.FollowUpService(db, clock).set_switches(ctx, {"follow_ups_telegram": False})
    with db.read() as conn:
        assert followups.telegram_lines(conn, ctx, clock) == []


# Past sessions (R7)


def test_conversation_search_reads_dates_and_session_summaries(services, ctx, workspace):
    db = services.workspaces.db
    thread = services.workspaces.create_thread(ctx, workspace, "Locks", "study", "t1")["id"]
    yesterday = (NOW - timedelta(days=1)).isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES ('tu', ?, ?, ?, 'r', 'study', 'completed',"
            " 'mu', ?)",
            (ctx.owner_id, thread, workspace, yesterday),
        )
        for i, (who, words, at) in enumerate([
            ("user", "how does a semaphore differ from a mutex", yesterday),
            ("user", "and what about a semaphore permit leak", NOW.isoformat()),
        ]):  # fmt: skip
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, ?, 'tu', ?, ?, ?, 'complete', ?)",
                (f"m{i}", ctx.owner_id, thread, i, who, words, at),
            )
        conn.execute(
            "INSERT INTO episodes (id, owner_id, workspace_id, personal, level, starts_on,"
            " ends_on, title, summary, origin, revision, created_at, updated_at) VALUES"
            " ('e1', ?, ?, 0, 'session', '2026-10-28', '2026-10-28', 'Semaphores',"
            " 'Compared semaphores and mutexes.', 'rules', 'r', ?, ?)",
            (ctx.owner_id, workspace, NOW.isoformat(), NOW.isoformat()),
        )
    out = tool(services, ctx, workspace, "search_conversations",
               {"query": "semaphore yesterday"})["result"]  # fmt: skip
    assert out["dates"]["from"] == "2026-10-28"
    assert [h["text"] for h in out["hits"]] == ["how does a semaphore differ from a mutex"]
    assert out["sessions"][0]["title"] == "Semaphores"
    recent = tool(services, ctx, workspace, "recent_sessions", {}, call_id="c2")["result"]
    assert recent["sessions"][0]["summary"] == "Compared semaphores and mutexes."


# Weekly tidy-up, chapters, corrections (R10-R12, R23)


async def test_the_weekly_run_suggests_clearing_stale_guesses_and_writes_a_week_chapter(
    services, ctx, workspace
):
    db = services.workspaces.db
    old = (NOW - timedelta(days=90)).isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO memory_records (id, owner_id, kind, text, refs_json, personal, origin,"
            " state, revision, created_at, updated_at, basis) VALUES ('old', ?, 'note',"
            " 'Seems to dislike graphs.', '[]', 0, 'assistant', 'active', 'r', ?, ?,"
            " 'assistant_hypothesis')",
            (ctx.owner_id, old, old),
        )
        for i, day in enumerate(["2026-10-26", "2026-10-28"]):
            conn.execute(
                "INSERT INTO episodes (id, owner_id, workspace_id, personal, level, starts_on,"
                " ends_on, title, summary, origin, revision, created_at, updated_at)"
                " VALUES (?, ?, ?, 0, 'session', ?, ?, ?, 'x', 'rules', 'r', ?, ?)",
                (f"s{i}", ctx.owner_id, workspace, day, day, f"Topic {i}", old, old),
            )
    job = services.jobs.enqueue(ctx, None, tidy.MEMORY_WEEK, {"week_of": "2026-10-26"}, "wk")
    await drain(services)
    assert services.jobs.get(ctx, job.id).state == "succeeded"
    proposals = services.memory.proposals(ctx)
    assert [(p["op"], p["update_record_id"]) for p in proposals] == [("retire", "old")]
    with db.read() as conn:
        week = conn.execute("SELECT * FROM episodes WHERE level = 'week'").fetchone()
        rolled = conn.execute("SELECT COUNT(*) FROM episodes WHERE rolled_into = ?",
                              (week["id"],)).fetchone()[0]  # fmt: skip
    assert week["summary"] == "Worked on: Topic 0; Topic 1." and rolled == 2


def test_a_correction_removes_the_summaries_that_cited_the_old_wording(services, ctx, workspace):
    db = services.workspaces.db
    made = services.memory.remember(
        ctx, "fact", "Works at Acme.", [], "m1", **OWN
    )
    with db.write() as conn:
        for episode_id, level, rolled in [("s1", "session", "w1"), ("w1", "week", None)]:
            conn.execute(
                "INSERT INTO episodes (id, owner_id, workspace_id, personal, level, starts_on,"
                " ends_on, title, summary, origin, sources_json, rolled_into, revision,"
                " created_at, updated_at) VALUES (?, ?, ?, 0, ?, '2026-10-28', '2026-10-28',"
                " 't', 'Mentioned Acme.', 'rules', ?, ?, 'r', ?, ?)",
                (episode_id, ctx.owner_id, workspace, level,
                 json.dumps({"memories": [made["id"]]} if level == "session" else {}), rolled,
                 NOW.isoformat(), NOW.isoformat()),
            )  # fmt: skip
    services.memory.edit(ctx, made["id"], "Works at Globex.", made["revision"], "e1")
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0] == 0


# Pieces, enrichment, reranking, weak matches (R15-R20)


def test_long_chunks_are_cut_into_pieces_at_sentence_ends():
    text_ = " ".join(f"Sentence {i} explains one more detail about locks." for i in range(30))
    parts = embeddings.pieces(text_)
    assert len(parts) > 2 and all(len(p) <= embeddings.PIECE_CHARS + 80 for p in parts)
    assert embeddings.pieces("short") == []


def test_qwen3_embeddings_get_an_instruction_on_the_query_only():
    qwen = embeddings.OllamaEmbedder("http://x", "qwen3-embedding:0.6b")
    assert qwen._prefix(True).startswith("Instruct:") and qwen._prefix(False) == ""
    assert embeddings.OllamaEmbedder("http://x")._prefix(True) == "search_query: "


LOCKS = "# Locks\n\n## Mutex\n\nA mutex lets one thread in."


def ingest(services, ctx, workspace, name, body):
    return services.sources.ingest(
        ctx, workspace, SourceInput("markdown", name, body.encode()), uuid.uuid4().hex
    )


async def test_enrichment_adds_context_sentences_and_summaries_that_search_finds(
    services, ctx, workspace
):
    db, clock = services.workspaces.db, services.workspaces.clock
    assert enrich.queue_due(db, clock, services.jobs) == []  # demo mode: nothing
    body = "# Playbook\n\n" + "\n\n".join(
        f"## Part {i}\n\nThe second option is cheaper in case {i}." for i in range(4)
    )
    made = ingest(services, ctx, workspace, "playbook.md", body)
    with db.read() as conn:
        chunks = conn.execute(
            "SELECT location_id FROM source_chunks WHERE source_id = ? ORDER BY ordinal",
            (made.source_id,),
        ).fetchall()
    locations = [c["location_id"] for c in chunks]
    contexts = {"contexts": [{"location_id": loc, "context": f"From the playbook on idempotent"
                              f" payments, part {i}."} for i, loc in enumerate(locations)]
                + [{"location_id": "invented", "context": "x"}]}  # fmt: skip
    summaries = {"document": "A playbook about payment retries.",
                 "sections": [{"location_id": locations[1], "summary": "Webhooks and"
                               " deduplication of payment events."}]}  # fmt: skip
    live(services, ctx, contexts, summaries)
    assert len(enrich.queue_due(db, clock, services.jobs)) == 1
    await drain(services)
    assert enrich.queue_due(db, clock, services.jobs) == []  # once per revision
    hits = services.retrieval.search(ctx, workspace, "idempotent payments")
    assert hits and hits[0].source_id == made.source_id and not hits[0].score < 2
    found = services.retrieval.search(ctx, workspace, "webhooks deduplication")
    assert found[0].location_id == locations[1]
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM chunk_contexts").fetchone()[0] == len(locations)


def test_weak_matches_are_marked_and_kept_as_missing_topics(services, ctx, workspace):
    ingest(services, ctx, workspace, "locks.md", LOCKS)
    hits = services.retrieval.search(ctx, workspace, "thread pools and kafka consumers")
    assert hits and all(h.score < 2 for h in hits)
    services.retrieval.search(ctx, workspace, "zookeeper quorum")
    missing = services.retrieval.missing_topics(ctx, workspace)
    asked = {m["query"] for m in missing}
    assert asked == {"thread pools and kafka consumers", "zookeeper quorum"}
    chunks = services.retrieval.context_chunks(ctx, workspace, "thread kafka consumers")
    assert chunks and chunks[0]["weak"] is True


def test_the_reranker_reorders_and_a_dead_one_changes_nothing():
    class Hit:
        def __init__(self, name, score):
            self.name, self.score = name, score

    class Fake:
        def order(self, query, texts):
            return [2, 0, 1]

    hits = [Hit("exact", 4.5), Hit("a", 3), Hit("b", 2.9), Hit("c", 2.8)]
    rerank.configure(Fake())
    try:
        order = [h.name for h in rerank.apply("q", hits, lambda h: h.name)]
        assert order == ["exact", "c", "a", "b"]
    finally:
        rerank.configure(None)
    dead = rerank.HttpReranker("http://127.0.0.1:9")
    assert dead.order("q", ["a", "b"]) is None
    assert dead.order("q", ["a", "b"]) is None  # quiet now, no second wait


def test_one_search_over_everything(app, services, ctx, workspace):
    ingest(services, ctx, workspace, "locks.md", LOCKS)
    services.memory.remember(ctx, "difficulty", "Mixes up mutex and semaphore.", [], "m",
                             **OWN)  # fmt: skip
    with TestClient(app) as client:
        found = client.get(
            f"/api/v1/workspaces/{workspace}/search/all", params={"q": "mutex"}, headers=HEADERS
        ).json()
    assert found["material"][0]["heading"].endswith("Mutex")
    assert found["memories"][0]["text"] == "Mixes up mutex and semaphore."
