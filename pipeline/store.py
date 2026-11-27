"""SQLite state: remembers every record ever seen so each run emits only NEW or CHANGED ones."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    record_key   TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    data         TEXT NOT NULL,
    first_seen   TEXT NOT NULL,
    last_seen    TEXT NOT NULL,
    last_changed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    county_id    TEXT NOT NULL,
    record_type  TEXT NOT NULL,
    found        INTEGER NOT NULL,
    new          INTEGER NOT NULL,
    changed      INTEGER NOT NULL,
    errors       INTEGER NOT NULL,
    status       TEXT NOT NULL
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA)
    return conn


def upsert(conn: sqlite3.Connection, records: list[dict], run_id: str) -> tuple[list[dict], list[dict]]:
    """Store records. Returns (new, changed); changed rows carry 'changed_fields'."""
    new, changed = [], []
    for record in records:
        row = conn.execute(
            "SELECT content_hash, data FROM records WHERE record_key = ?", (record["record_key"],)
        ).fetchone()
        payload = json.dumps(record, sort_keys=True)
        if row is None:
            conn.execute(
                "INSERT INTO records VALUES (?,?,?,?,?,?)",
                (record["record_key"], record["content_hash"], payload, run_id, run_id, run_id),
            )
            new.append(dict(record, change_type="new", changed_fields=""))
        elif row[0] != record["content_hash"]:
            old = json.loads(row[1])
            diff = sorted(
                k for k in record
                if k not in ("content_hash",) and old.get(k) != record[k]
            )
            conn.execute(
                "UPDATE records SET content_hash=?, data=?, last_seen=?, last_changed=? WHERE record_key=?",
                (record["content_hash"], payload, run_id, run_id, record["record_key"]),
            )
            notes = "; ".join(f"{k}: {old.get(k, '')} -> {record[k]}" for k in diff)
            changed.append(dict(record, change_type="changed", changed_fields=notes))
        else:
            conn.execute("UPDATE records SET last_seen=? WHERE record_key=?", (run_id, record["record_key"]))
    conn.commit()
    return new, changed


def previous_found(conn: sqlite3.Connection, county_id: str, record_type: str) -> int | None:
    row = conn.execute(
        "SELECT found FROM runs WHERE county_id=? AND record_type=? AND status='ok' ORDER BY run_id DESC LIMIT 1",
        (county_id, record_type),
    ).fetchone()
    return row[0] if row else None


def log_run(conn, run_id, cfg, found, new, changed, errors, status) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?)",
        (run_id, cfg["county_id"], cfg["record_type"], found, new, changed, errors, status),
    )
    conn.commit()
