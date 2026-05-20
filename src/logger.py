"""Mood logger — anonymous SQLite storage. Timestamp + zone only."""
import sqlite3
import os
import time

class MoodLogger:
    def __init__(self, db_path):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS mood_log (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                ts      INTEGER NOT NULL,
                zone    TEXT NOT NULL,
                emotion TEXT
            )
        """)
        self._conn.commit()

    def log(self, zone, emotion=None):
        self._conn.execute(
            "INSERT INTO mood_log (ts, zone, emotion) VALUES (?, ?, ?)",
            (int(time.time()), zone, emotion)
        )
        self._conn.commit()

    def recent(self, limit=50):
        """Return recent entries as list of dicts."""
        cur = self._conn.execute(
            "SELECT id, ts, zone, emotion FROM mood_log ORDER BY ts DESC LIMIT ?",
            (limit,)
        )
        return [{"id": r[0], "ts": r[1], "zone": r[2], "emotion": r[3]} for r in cur.fetchall()]

    def zone_counts(self, since_ts=0):
        """Return zone → count dict since a timestamp."""
        cur = self._conn.execute(
            "SELECT zone, COUNT(*) FROM mood_log WHERE ts >= ? GROUP BY zone",
            (since_ts,)
        )
        return dict(cur.fetchall())

    def total_count(self):
        cur = self._conn.execute("SELECT COUNT(*) FROM mood_log")
        return cur.fetchone()[0]

    def zone_counts_for_date(self, date_str):
        """Return zone → count dict for a specific date (YYYY-MM-DD)."""
        cur = self._conn.execute(
            "SELECT zone, COUNT(*) FROM mood_log "
            "WHERE date(ts, 'unixepoch', 'localtime') = ? GROUP BY zone",
            (date_str,)
        )
        return dict(cur.fetchall())

    def available_dates(self):
        """Return list of date strings (YYYY-MM-DD) that have data, newest first."""
        cur = self._conn.execute(
            "SELECT DISTINCT date(ts, 'unixepoch', 'localtime') as d "
            "FROM mood_log ORDER BY d DESC"
        )
        return [r[0] for r in cur.fetchall()]

    def close(self):
        self._conn.close()
