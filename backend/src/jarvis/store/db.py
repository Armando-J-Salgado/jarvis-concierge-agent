"""Opens the SQLite database with the pragmas Jarvis relies on (D-044)."""

import sqlite3
from pathlib import Path


def connect(path: Path) -> sqlite3.Connection:
    """Open ``path`` (creating its folder) in WAL mode with foreign keys enforced.

    Autocommit is on (``isolation_level=None``): transactions are explicit, see
    ``migrations.migrate``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection
