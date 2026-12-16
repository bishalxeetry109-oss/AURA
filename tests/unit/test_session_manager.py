"""Tests for session organisation metadata (pin/archive/rename) in storage."""
from __future__ import annotations

from aura.storage.db import LATEST_VERSION, SessionRecord, Storage


def _record(session_id: str = "s1", **kwargs) -> SessionRecord:
    return SessionRecord(
        id=session_id,
        workspace_root="/tmp/ws",
        mode="code",
        messages=[{"role": "user", "content": "hello"}],
        **kwargs,
    )


class TestSessionMetadata:
    def test_fresh_db_has_latest_schema_version(self, tmp_path) -> None:
        storage = Storage(tmp_path / "state.db")
        assert storage.schema_version == LATEST_VERSION

    def test_title_pin_archive_round_trip(self, tmp_path) -> None:
        storage = Storage(tmp_path / "state.db")
        storage.save_session(_record(title="Fix login", pinned=True))
        loaded = storage.load_session("s1")
        assert loaded is not None
        assert loaded.title == "Fix login"
        assert loaded.pinned is True
        assert loaded.archived is False

    def test_pin_archive_rename_updates(self, tmp_path) -> None:
        storage = Storage(tmp_path / "state.db")
        storage.save_session(_record())
        storage.set_session_pinned("s1", True)
        storage.set_session_archived("s1", True)
        storage.rename_session("s1", "  Renamed task  ")
        loaded = storage.load_session("s1")
        assert loaded is not None
        assert loaded.pinned and loaded.archived
        assert loaded.title == "Renamed task"  # stripped

    def test_resave_preserves_flags_from_record(self, tmp_path) -> None:
        storage = Storage(tmp_path / "state.db")
        storage.save_session(_record(pinned=True))
        # A later save of a record loaded from the DB keeps the flags.
        loaded = storage.load_session("s1")
        assert loaded is not None
        loaded.messages.append({"role": "assistant", "content": "done"})
        storage.save_session(loaded)
        again = storage.load_session("s1")
        assert again is not None
        assert again.pinned and again.messages[-1]["role"] == "assistant"

    def test_list_sessions_includes_metadata(self, tmp_path) -> None:
        storage = Storage(tmp_path / "state.db")
        storage.save_session(_record("s1", title="A", pinned=True))
        storage.save_session(_record("s2", title="B", archived=True))
        sessions = {s.id: s for s in storage.list_sessions("/tmp/ws")}
        assert sessions["s1"].pinned and not sessions["s1"].archived
        assert sessions["s2"].archived and not sessions["s2"].pinned

    def test_migrates_existing_pre_v7_database(self, tmp_path) -> None:
        storage = Storage(tmp_path / "state.db")
        storage.save_session(_record())
        # Force the DB back to the pre-metadata schema to simulate an upgrade.
        import sqlite3

        with sqlite3.connect(tmp_path / "state.db") as conn:
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("DROP TABLE sessions")
            conn.execute(
                """
                CREATE TABLE sessions (
                    id TEXT PRIMARY KEY,
                    workspace_root TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'code',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    messages_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO sessions VALUES ('old', '/tmp/ws', 'code', 1, 1, '[]')"
            )
            conn.execute("PRAGMA user_version = 6")
        reopened = Storage(tmp_path / "state.db")
        assert reopened.schema_version == LATEST_VERSION
        loaded = reopened.load_session("old")
        assert loaded is not None
        assert loaded.title == "" and not loaded.pinned and not loaded.archived
        reopened.rename_session("old", "Upgraded")
        assert reopened.load_session("old").title == "Upgraded"  # type: ignore[union-attr]
