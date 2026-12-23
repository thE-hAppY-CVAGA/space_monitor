import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Optional


class SQLiteCache:
    def __init__(self, path: str, ttl_seconds: int):
        self.path = Path(path)
        self.ttl_seconds = ttl_seconds
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS cache_entries (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )

    def get(self, key: str) -> Optional[str]:
        now = time.time()
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT value, created_at FROM cache_entries WHERE key = ?",
                (key,),
            ).fetchone()
        if not row or now - row[1] > self.ttl_seconds:
            return None
        return row[0]

    def set(self, key: str, value: str) -> None:
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO cache_entries(key, value, created_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        created_at = excluded.created_at
                    """,
                    (key, value, time.time()),
                )
