"""A note in its other forms, through the app: printable page with an answer key, PDF, the
one-page sheet, an Anki deck and a listen script."""

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.notes import forms
from assistant.sources.models import SourceInput
from test_notes_engine import ARTICLE, FINISH, TEACHER_BLOCKS, outline_fields
from v3_support import HEADERS, run_jobs

# The headless shell prints like Chrome; the full browser waits on the network here.
CHROME = next(
    Path("/opt/pw-browsers").glob("chromium_headless_shell-*/*/chrome-headless-shell"),
    Path("/none"),
)


@pytest.fixture
def app(tmp_path, clock):
    agent_jobs.configure({})
    yield create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    agent_jobs.configure({})


def teacher_build() -> dict:
    spec = {**outline_fields([{"heading": "Why", "point_ids": ["p1"], "blocks": TEACHER_BLOCKS}]),
            **FINISH}  # fmt: skip
    points = {"p1": {"title": "hashing.md", "heading": "Why", "page": None, "quote": "1/n"}}
    return {"spec": spec, "points": points, "report": {"left_out": [], "known": []},
            "style": "clean"}  # fmt: skip


def test_the_printed_page_moves_answers_to_a_key():
    page = forms.print_page(teacher_build())
    assert "Answer key" in page and "Q1" in page and 'class="answer-lines"' in page
    assert page.index("What moves when a server joins?") < page.index("About 1/n.")
    assert '<details class="card" open' in page


def test_the_sheet_collects_what_the_teacher_marked():
    page = forms.sheet(teacher_build())
    assert "Must remember" in page and "only about 1/n of the keys" in page
    assert "Traps" in page and "Modulo hashing moves almost everything." in page
    assert "Glossary" in page and 'class="sheet"' in page


def test_the_anki_deck_holds_every_question_once():
    deck = forms.anki(teacher_build())
    lines = deck.splitlines()
    assert lines[0] == "#separator:tab" and "#deck:Consistent hashing" in lines
    cards = [line for line in lines if not line.startswith("#")]
    assert "What moves when a server joins?\tAbout 1/n." in cards
    assert len(cards) == len({c.split("\t")[0] for c in cards}) == 4


def test_the_listen_script_reads_marks_as_words():
    parts = forms.listen(teacher_build())
    said = " ".join(parts)
    assert "[[" not in said and "[^" not in said
    assert "Watch out: Modulo hashing" in said and "Pause and answer" in said


@pytest.mark.skipif(not CHROME.exists(), reason="no local Chromium")
def test_a_pdf_is_printed_by_the_local_browser(monkeypatch):
    monkeypatch.setenv("ASSISTANT_CHROME", str(CHROME))
    data = forms.pdf(forms.print_page(teacher_build()))
    assert data.startswith(b"%PDF")


def test_without_a_browser_the_pdf_says_how_to_print(monkeypatch):
    monkeypatch.setattr(forms, "chrome", lambda: None)
    with pytest.raises(Exception, match="Print, Save as PDF"):
        forms.pdf("<p>x</p>")


def test_make_estimate_build_and_forms_through_the_app(app):
    services = app.state.services
    ctx = services.identity.local_context()
    workspace = services.workspaces.create(ctx, "Systems", "w1")["id"]
    source = services.sources.ingest(
        ctx, workspace, SourceInput("markdown", "hashing.md", ARTICLE), uuid.uuid4().hex
    )
    client = TestClient(app)
    estimate = client.post(
        f"/api/v1/workspaces/{workspace}/notes/estimate",
        json={"source_ids": [source.source_id]},
        headers=HEADERS,
    )
    assert estimate.status_code == 200 and estimate.json()["live"] is False
    made = client.post(
        f"/api/v1/workspaces/{workspace}/notes/make",
        json={"source_ids": [source.source_id], "request_id": "m1"},
        headers=HEADERS,
    )
    assert made.status_code == 202, made.text
    run_jobs(services)
    job = services.jobs.get(ctx, made.json()["job"]["id"])
    assert job.state == "succeeded", job.error
    note_id = job.result["note_id"]
    build = client.get(f"/api/v1/notes/{note_id}/build").json()
    assert build["report"]["made_by"] == "extractive" and build["points"]
    printed = client.get(f"/api/v1/notes/{note_id}/forms/print")
    assert printed.status_code == 200 and "Answer key" in printed.text
    assert "sandbox" in printed.headers["content-security-policy"]
    deck = client.get(f"/api/v1/notes/{note_id}/forms/anki")
    assert deck.headers["content-disposition"].endswith('hashing-md.txt"')
    listen = client.get(f"/api/v1/notes/{note_id}/forms/listen").json()
    assert listen["parts"] and listen["title"] == "hashing.md"
    assert client.get(f"/api/v1/notes/{note_id}/forms/poster").status_code == 422
