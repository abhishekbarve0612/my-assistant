import hashlib
import os

import pytest


def test_put_returns_sha256_and_reads_back(blobs):
    digest = blobs.put(b"<h1>Hello</h1>")
    assert digest == hashlib.sha256(b"<h1>Hello</h1>").hexdigest()
    assert blobs.read(digest) == b"<h1>Hello</h1>"
    assert blobs.put(b"<h1>Hello</h1>") == digest


def test_interrupted_write_exposes_no_blob_and_no_row(db, owner, blobs, clock, monkeypatch):
    def crash(src, dst):
        raise OSError("power cut")

    monkeypatch.setattr(os, "replace", crash)
    with pytest.raises(OSError), db.write() as conn:
        digest = blobs.put(b"partial")
        conn.execute(
            "INSERT INTO provenance_links (owner_id, from_kind, from_id, to_kind, to_id,"
            " relation, created_at) VALUES (?, 'blob', ?, 'x', 'y', 'r', ?)",
            (owner.owner_id, digest, clock.now().isoformat()),
        )
    monkeypatch.undo()
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM provenance_links").fetchone()[0] == 0
    assert not blobs.exists(hashlib.sha256(b"partial").hexdigest())


def test_rejects_malformed_digests(blobs):
    with pytest.raises(ValueError):
        blobs.read("../../etc/passwd")
