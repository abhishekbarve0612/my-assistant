"""SQLite access: WAL, foreign keys, and short write transactions.

Never hold a write transaction across model or network work: do that work first, then
open `write()` to record the result.

Each thread keeps one connection per database and reuses it. Opening a connection and
setting its four pragmas cost about 5 ms on the real schema, and a short reply opened 80 of
them. The connection is reopened if the file is replaced (a restore), and a `write()` inside
a `write()` on the same thread raises instead of waiting out the busy timeout.
"""

import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class UnsupportedSchemaError(RuntimeError):
    """The database was written by a newer version of the app. Nothing is reset."""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    def _conn(self) -> sqlite3.Connection:
        """This thread's connection, opened on first use or when the file was replaced."""
        state = self._local
        conn: sqlite3.Connection | None = getattr(state, "conn", None)
        if conn is not None and getattr(state, "ident", None) != _identity(self.path):
            self.close()
            conn = None
        if conn is None:
            conn = self.connect()
            state.conn = conn
            state.ident = _identity(self.path)
        return conn

    def close(self) -> None:
        """Close this thread's connection. The next use opens a new one."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        self._local.conn = None
        if conn is not None:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        yield self._conn()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One immediate transaction: committed on success, rolled back on any exception."""
        conn = self._conn()
        if conn.in_transaction:
            raise RuntimeError("write() opened inside another write() on the same thread")
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")


def _identity(path: Path) -> tuple[int, int] | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return (stat.st_dev, stat.st_ino)
