"""Tests for the read-only-by-default Kilo session DB maintenance script."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from scripts.kilo_db_maintenance import main


def _ms(day: str) -> int:
    dt = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def _make_db(path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(
        """
        create table session (id text primary key, time_created integer);
        create table event (id integer primary key autoincrement,
            aggregate_id text, seq integer, type text, data blob);
        create table part (id text primary key, message_id text, session_id text,
            time_created integer, time_updated integer, data blob);
        create table message (id text primary key, session_id text,
            time_created integer, time_updated integer, data blob);
        """
    )
    old, new = _ms("2026-11-05"), _ms("2026-12-15")
    con.execute("insert into session values ('ses_old', ?)", (old,))
    con.execute("insert into session values ('ses_new', ?)", (new,))
    for sid in ("ses_old", "ses_old", "ses_new"):
        con.execute(
            "insert into event (aggregate_id, seq, type, data) values (?, 1, 'message.part.updated.1', ?)",
            (sid, b"x" * 100),
        )
    con.execute("insert into message values ('m_old', 'ses_old', ?, ?, ?)", (old, old, b"m"))
    con.execute("insert into part values ('p_old', 'm_old', 'ses_old', ?, ?, ?)", (old, old, b"p"))
    con.execute("insert into message values ('m_new', 'ses_new', ?, ?, ?)", (new, new, b"m"))
    con.execute("insert into part values ('p_new', 'm_new', 'ses_new', ?, ?, ?)", (new, new, b"p"))
    con.commit()
    return con


def _counts(path) -> dict:
    con = sqlite3.connect(path)
    try:
        return {
            t: con.execute(f"select count(*) from {t}").fetchone()[0]
            for t in ("session", "event", "part", "message")
        }
    finally:
        con.close()


def test_dry_run_changes_nothing(tmp_path, capsys) -> None:
    db = tmp_path / "kilo.db"
    con = _make_db(db)
    con.close()
    before = _counts(db)

    rc = main(["--db", str(db), "--before", "2026-12-01", "--scope", "sessions"])

    assert rc == 0
    assert _counts(db) == before
    assert "Dry run only" in capsys.readouterr().out


def test_events_scope_removes_only_old_events(tmp_path, capsys) -> None:
    db = tmp_path / "kilo.db"
    con = _make_db(db)
    con.close()

    rc = main(
        ["--db", str(db), "--before", "2026-12-01", "--scope", "events", "--apply", "--no-vacuum"]
    )

    assert rc == 0
    assert _counts(db) == {"session": 2, "event": 1, "part": 2, "message": 2}
    assert list(tmp_path.glob("kilo.db.bak-*"))
    assert "Backup written" in capsys.readouterr().out


def test_sessions_scope_removes_old_sessions_and_children(tmp_path) -> None:
    db = tmp_path / "kilo.db"
    con = _make_db(db)
    con.close()

    rc = main(
        ["--db", str(db), "--before", "2026-12-01", "--scope", "sessions", "--apply", "--no-vacuum"]
    )

    assert rc == 0
    assert _counts(db) == {"session": 1, "event": 1, "part": 1, "message": 1}
