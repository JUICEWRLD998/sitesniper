"""SQLite-backed dedup + lead status.

Statuses: new -> (contacted | skipped). `is_seen` lets the poller skip tokens it already
processed so the same lead never gets pushed to Telegram twice.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import config
from qualify import Lead

_SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    address     TEXT PRIMARY KEY,
    symbol      TEXT,
    name        TEXT,
    twitter     TEXT,
    telegram    TEXT,
    liquidity   REAL,
    volume_24h  REAL,
    holders     INTEGER,
    score       INTEGER,
    pitch       TEXT,
    status      TEXT DEFAULT 'new',
    first_seen  TEXT,
    last_seen   TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str | None = None) -> None:
        self.conn = sqlite3.connect(path or config.DB_PATH)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(_SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def is_seen(self, address: str) -> bool:
        cur = self.conn.execute("SELECT 1 FROM leads WHERE address = ?", (address,))
        return cur.fetchone() is not None

    def save_lead(self, lead: Lead) -> None:
        """Insert a newly qualified lead. No-op if already present (touch last_seen)."""
        now = _now()
        if self.is_seen(lead.address):
            self.conn.execute(
                "UPDATE leads SET last_seen = ? WHERE address = ?", (now, lead.address)
            )
        else:
            self.conn.execute(
                """INSERT INTO leads
                   (address, symbol, name, twitter, telegram, liquidity, volume_24h,
                    holders, score, pitch, status, first_seen, last_seen)
                   VALUES (?,?,?,?,?,?,?,?,?,?, 'new', ?, ?)""",
                (
                    lead.address, lead.symbol, lead.name, lead.twitter, lead.telegram,
                    lead.liquidity, lead.volume_24h, lead.holders, lead.score, lead.pitch,
                    now, now,
                ),
            )
        self.conn.commit()

    def set_status(self, address: str, status: str) -> None:
        self.conn.execute(
            "UPDATE leads SET status = ?, last_seen = ? WHERE address = ?",
            (status, _now(), address),
        )
        self.conn.commit()

    def update_pitch(self, address: str, pitch: str) -> None:
        self.conn.execute(
            "UPDATE leads SET pitch = ?, last_seen = ? WHERE address = ?",
            (pitch, _now(), address),
        )
        self.conn.commit()

    def get(self, address: str) -> sqlite3.Row | None:
        cur = self.conn.execute("SELECT * FROM leads WHERE address = ?", (address,))
        return cur.fetchone()

    def status_counts(self) -> dict[str, int]:
        cur = self.conn.execute("SELECT status, COUNT(*) AS n FROM leads GROUP BY status")
        return {row["status"]: row["n"] for row in cur.fetchall()}
