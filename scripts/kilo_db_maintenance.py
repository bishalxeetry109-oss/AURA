"""Report or prune old Kilo CLI session data in kilo.db.

Read-only by default: prints what would be removed and an estimated reclaim.
With ``--apply`` it first copies kilo.db to a timestamped backup, then deletes
the selected rows and runs ``VACUUM``. Close KALI/Kilo before applying.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DB = Path.home() / ".local" / "share" / "kilo" / "kilo.db"
_OLD_SESSIONS = "select id from session where time_created < ?"


def _cutoff_ms(value: str) -> int:
    dt = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def _count(con: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    return int(con.execute(sql, params).fetchone()[0])


def _summary(con: sqlite3.Connection, cutoff_ms: int) -> dict[str, int]:
    return {
        "sessions_total": _count(con, "select count(*) from session"),
        "sessions_old": _count(
            con, "select count(*) from session where time_created < ?", (cutoff_ms,)
        ),
        "events_total": _count(con, "select count(*) from event"),
        "events_old": _count(
            con,
            f"select count(*) from event where aggregate_id in ({_OLD_SESSIONS})",
            (cutoff_ms,),
        ),
        "parts_total": _count(con, "select count(*) from part"),
        "parts_old": _count(
            con,
            f"select count(*) from part where session_id in ({_OLD_SESSIONS})",
            (cutoff_ms,),
        ),
        "messages_total": _count(con, "select count(*) from message"),
        "messages_old": _count(
            con,
            f"select count(*) from message where session_id in ({_OLD_SESSIONS})",
            (cutoff_ms,),
        ),
    }


def _estimate_event_bytes(con: sqlite3.Connection, old_events: int) -> int:
    if old_events <= 0:
        return 0
    max_id = con.execute("select max(rowid) from event").fetchone()[0] or 0
    if max_id <= 0:
        return 0
    step = max(1, max_id // 1000)
    ids = list(range(1, max_id + 1, step))[:1000]
    placeholders = ",".join("?" * len(ids))
    avg = con.execute(
        f"select avg(length(data)) from event where rowid in ({placeholders})", ids
    ).fetchone()[0] or 0
    return int(avg * old_events)


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _prune(con: sqlite3.Connection, cutoff_ms: int, scope: str) -> None:
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("BEGIN")
    con.execute(f"delete from event where aggregate_id in ({_OLD_SESSIONS})", (cutoff_ms,))
    if scope == "sessions":
        con.execute(f"delete from part where session_id in ({_OLD_SESSIONS})", (cutoff_ms,))
        con.execute(f"delete from message where session_id in ({_OLD_SESSIONS})", (cutoff_ms,))
        for table in ("todo", "session_input", "session_message", "session_context_epoch"):
            try:
                con.execute(
                    f"delete from {table} where session_id in ({_OLD_SESSIONS})", (cutoff_ms,)
                )
            except sqlite3.Error:
                pass
        con.execute("delete from session where time_created < ?", (cutoff_ms,))
    con.execute("COMMIT")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Report or prune old Kilo session data")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to kilo.db")
    parser.add_argument(
        "--before",
        required=True,
        help="Cutoff date (YYYY-MM-DD): sessions created before it are targeted",
    )
    parser.add_argument(
        "--scope",
        choices=("events", "sessions"),
        default="events",
        help="events: drop only the event log; sessions: also drop sessions, parts, messages",
    )
    parser.add_argument(
        "--apply", action="store_true", help="Actually delete (default is a dry run)"
    )
    parser.add_argument(
        "--no-vacuum", action="store_true", help="Skip VACUUM after deleting"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db = Path(args.db).expanduser()
    if not db.exists():
        print(f"No Kilo database at {db}")
        return 1
    cutoff_ms = _cutoff_ms(args.before)
    size_before = db.stat().st_size
    con = sqlite3.connect(db)
    try:
        summary = _summary(con, cutoff_ms)
        est_events = _estimate_event_bytes(con, summary["events_old"])
    finally:
        con.close()

    print(f"Database: {db} ({_human(size_before)})")
    print(f"Cutoff: sessions created before {args.before}  scope={args.scope}")
    for key in sorted(summary):
        print(f"  {key}: {summary[key]}")
    print(f"  estimated event data to remove: {_human(est_events)}")
    if not args.apply:
        print("Dry run only — nothing was changed. Re-run with --apply to delete.")
        return 0

    backup = db.with_name(db.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(db, backup)
    print(f"Backup written: {backup}")
    con = sqlite3.connect(db)
    try:
        _prune(con, cutoff_ms, args.scope)
        if not args.no_vacuum:
            con.execute("VACUUM")
    finally:
        con.close()
    size_after = db.stat().st_size
    print(f"Size: {_human(size_before)} -> {_human(size_after)} (freed {_human(size_before - size_after)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
