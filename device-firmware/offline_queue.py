#!/usr/bin/env python3
"""On-device SQLite queue for events that can't reach the backend.

Events that fail to upload are buffered here and retried by CloudSync when
connectivity returns (idempotent by a per-event UUID).
"""

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "offline_queue.db"


class OfflineQueue:
    def __init__(self, db_path=None, client=None):
        self.db_path = Path(db_path) if db_path else DB_PATH
        self.client = client
        self._lock = threading.Lock()
        self._init()

    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self):
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_events (
                    id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    details TEXT,
                    image_url TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def enqueue(self, event_type, title, details="", image_url=None):
        event_id = uuid.uuid4().hex
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO pending_events "
                "(id, event_type, title, details, image_url, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (event_id, event_type, title, details, image_url,
                 datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        return event_id

    def size(self):
        with self._lock, self._connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM pending_events"
            ).fetchone()[0]

    def flush(self):
        """Attempt to upload queued events in order. Returns (sent, remaining)."""
        with self._lock, self._connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM pending_events ORDER BY created_at ASC"
                ).fetchall()
            ]
        if self.client is None or not rows:
            return 0, len(rows)

        sent = 0
        for row in rows:
            ok, _ = self.client.send_event(
                row["event_type"], row["title"], row["details"], row["image_url"]
            )
            if not ok:
                break  # backend still unreachable; stop and retry later
            with self._lock, self._connect() as conn:
                conn.execute("DELETE FROM pending_events WHERE id = ?", (row["id"],))
                conn.commit()
            sent += 1
        return sent, len(rows) - sent
