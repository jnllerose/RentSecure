#!/usr/bin/env python3
"""On-device SQLite queue for events (and their media) that can't reach the backend.

Events — and optional snapshot/video files — that fail to upload are buffered
here and flushed by CloudSync when connectivity returns.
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
                    media_path TEXT,
                    video_url TEXT,
                    video_path TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            cols = [
                r[1] for r in conn.execute("PRAGMA table_info(pending_events)").fetchall()
            ]
            if "media_path" not in cols:
                conn.execute("ALTER TABLE pending_events ADD COLUMN media_path TEXT")
            if "video_url" not in cols:
                conn.execute("ALTER TABLE pending_events ADD COLUMN video_url TEXT")
            if "video_path" not in cols:
                conn.execute("ALTER TABLE pending_events ADD COLUMN video_path TEXT")
            conn.commit()

    def enqueue(
        self,
        event_type,
        title,
        details="",
        image_url=None,
        media_path=None,
        video_url=None,
        video_path=None,
    ):
        event_id = uuid.uuid4().hex
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO pending_events "
                "(id, event_type, title, details, image_url, media_path, video_url, video_path, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event_id,
                    event_type,
                    title,
                    details,
                    image_url,
                    media_path,
                    video_url,
                    video_path,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        return event_id

    def size(self):
        with self._lock, self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM pending_events").fetchone()[0]

    def flush(self):
        """Upload queued events (and their media) in order. Returns (sent, remaining)."""
        with self._lock, self._connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM pending_events ORDER BY created_at ASC"
                ).fetchall()
            ]
        if self.client is None or not rows:
            return 0, len(rows)

        resolved = []
        for row in rows:
            image_url = row["image_url"]
            if row["media_path"]:
                ok, object_key = self.client.upload_media(row["media_path"])
                if ok:
                    image_url = object_key
            video_url = row.get("video_url")
            if row.get("video_path"):
                ok, object_key = self.client.upload_media(row["video_path"])
                if ok:
                    video_url = object_key
            resolved.append((row, image_url, video_url))

        events = [
            {
                "type": r["event_type"],
                "title": r["title"],
                "details": r["details"],
                "image_url": img_url,
                "video_url": vid_url,
            }
            for r, img_url, vid_url in resolved
        ]

        ok, _ = self.client.send_events_batch(events)
        if not ok:
            return 0, len(rows)

        with self._lock, self._connect() as conn:
            for r, _img, _vid in resolved:
                conn.execute("DELETE FROM pending_events WHERE id = ?", (r["id"],))
            conn.commit()
        return len(resolved), 0
