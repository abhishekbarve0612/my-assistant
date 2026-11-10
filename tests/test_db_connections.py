"""One reused SQLite connection per thread: fast, and still correct."""

import sqlite3
import threading

import pytest

from assistant.core.db import Database


@pytest.fixture
def database(tmp_path) -> Database:
    db = Database(tmp_path / "x.sqlite3")
    with db.write() as conn:
        conn.execute("CREATE TABLE t (n INTEGER)")
    return db


def test_a_thread_reuses_its_connection_and_other_threads_get_their_own(database):
    with database.read() as one:
        pass
    with database.write() as two:
        pass
    assert one is two
    seen = []
    thread = threading.Thread(target=lambda: seen.append(database._conn()))
    thread.start()
    thread.join()
    assert seen[0] is not one


def test_a_failed_write_rolls_back_and_the_connection_still_works(database):
    with pytest.raises(ValueError), database.write() as conn:
        conn.execute("INSERT INTO t VALUES (1)")
        raise ValueError("boom")
    with database.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0
    with database.write() as conn:
        conn.execute("INSERT INTO t VALUES (2)")
    with database.read() as conn:
        assert conn.execute("SELECT n FROM t").fetchone()[0] == 2


def test_a_write_inside_a_write_on_one_thread_fails_at_once(database):
    with database.write(), pytest.raises(RuntimeError), database.write():
        pass
    with database.write() as conn:  # the outer one rolled back cleanly: the next works
        conn.execute("INSERT INTO t VALUES (3)")


def test_a_read_sees_other_threads_commits(database):
    with database.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0

    def add():
        with database.write() as other:
            other.execute("INSERT INTO t VALUES (4)")

    thread = threading.Thread(target=add)
    thread.start()
    thread.join()
    with database.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1


def test_the_connection_is_reopened_when_the_file_is_replaced(database, tmp_path):
    with database.read() as old:
        pass
    replacement = tmp_path / "new.sqlite3"
    other = sqlite3.connect(replacement)
    other.execute("CREATE TABLE t (n INTEGER)")
    other.execute("INSERT INTO t VALUES (9)")
    other.commit()
    other.close()
    for suffix in ("-wal", "-shm"):  # as restore does
        database.path.with_name(database.path.name + suffix).unlink(missing_ok=True)
    replacement.replace(database.path)
    with database.read() as conn:
        assert conn is not old
        assert conn.execute("SELECT n FROM t").fetchone()[0] == 9


def test_close_drops_this_threads_connection(database):
    with database.read() as one:
        pass
    database.close()
    with database.read() as two:
        assert two is not one
