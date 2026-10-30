"""Native companion anchors describe an immutable revision, never a live frame DOM."""

import json

from bs4 import BeautifulSoup


def segment(spec, segment_id):
    anchors, question, diagram, trap = [], None, None, None
    for section_index, section in enumerate(spec.get("sections", []), 1):
        key = f"{segment_id}/section/{section_index}"
        heading = section.get("heading", f"Section {section_index}")
        anchors.append({"key": key, "label": heading, "kind": "section"})
        for block_index, block in enumerate(section.get("blocks", []), 1):
            block_key = f"{key}/block/{block_index}"
            anchors.append(
                {
                    "key": block_key,
                    "label": (
                        block.get("title") or block.get("text") or block.get("type", "Block")
                    )[:160],
                    "kind": block.get("type", "block"),
                }
            )
            if question is None and block.get("type") == "check" and block.get("answer"):
                question = {"key": block_key, "text": block["text"], "answer": block["answer"]}
            if diagram is None and block.get("type") == "figure":
                diagram = {
                    key: block.get(key) for key in ("title", "nodes", "edges", "text", "variant")
                }
            if trap is None and block.get("type") == "sticky" and block.get("variant") == "trap":
                trap = block.get("text")
    return {
        "id": segment_id,
        "title": spec.get("title", ""),
        "summary": spec.get("summary", ""),
        "anchors": anchors,
        "question": question,
        "diagram": diagram,
        "trap": trap,
    }


def record_manifest(conn, job, saved, spec, now):
    previous = None
    if job.payload.get("target_note_id"):
        previous = conn.execute(
            "SELECT manifest_json FROM note_revision_manifests WHERE id = ? AND owner_id = ?",
            (job.input_revision, job.owner_id),
        ).fetchone()
    prior = json.loads(previous[0]) if previous else None
    complete = prior["complete"] if prior else not bool(job.payload.get("target_note_id"))
    segments = list(prior["segments"]) if prior else []
    segments.append(segment(spec, job.id))
    manifest = {"version": 1, "complete": bool(complete), "segments": segments}
    conn.execute(
        "INSERT INTO note_revision_manifests VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            saved.note_revision,
            job.owner_id,
            job.workspace_id,
            saved.id,
            int(complete),
            json.dumps(manifest),
            now,
        ),
    )


def fallback(note, built=None):
    if built and note["revision_number"] == 1 and note["author"] == "assistant":
        return {
            "version": 1,
            "complete": True,
            "segments": [segment(built["spec"], f"legacy-{note['revision']}")],
        }
    soup = BeautifulSoup(note["content"], "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    anchors = [
        {"key": f"section/{i}", "kind": "section", "label": h.get_text(" ", strip=True)[:160]}
        for i, h in enumerate(soup.find_all(["h1", "h2", "h3"]), 1)
    ]
    return {
        "version": 1,
        "complete": False,
        "segments": [
            {
                "id": f"revision-{note['revision']}",
                "title": note["title"],
                "summary": "",
                "anchors": anchors,
                "excerpt": soup.get_text(" ", strip=True)[:500],
                "question": None,
                "diagram": None,
                "trap": None,
            }
        ],
    }
