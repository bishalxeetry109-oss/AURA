"""Coordinator file locks, orphan cleanup and coordination telemetry."""
from __future__ import annotations

from pathlib import Path

import pytest

from aura.core.file_application import ApplicationStore
from aura.services.agent_coordinator import (
    AgentCoordinator,
    FileLockConflict,
    normalize_path,
)


def _ws(tmp_path: Path, name: str = "workspace") -> Path:
    root = tmp_path / name
    root.mkdir(parents=True)
    (root / "a.py").write_text("A = 1\n", encoding="utf-8")
    (root / "b.py").write_text("B = 1\n", encoding="utf-8")
    return root


def _stored_coordinator(tmp_path: Path):
    store = ApplicationStore(tmp_path / "app-data")
    return AgentCoordinator(workflow_store=store), store


def test_file_lock_conflict_and_non_conflicting_lock_behavior(tmp_path: Path) -> None:
    coordinator = AgentCoordinator()
    root = _ws(tmp_path)
    path_a = root / "a.py"
    path_b = root / "b.py"
    coordinator.lock_files("task-1", [str(path_a)])
    with pytest.raises(FileLockConflict):
        coordinator.lock_files("task-2", [str(path_a)])
    # Non-conflicting path can be locked independently.
    assert coordinator.lock_files("task-2", [str(path_b)]) == [normalize_path(path_b)]
    assert coordinator.lock_owner(str(path_b)) == "task-2"


def test_orphaned_locks_are_released(tmp_path: Path) -> None:
    coordinator = AgentCoordinator()
    root = _ws(tmp_path)
    coordinator.lock_files("ghost-task", [str(root / "a.py")])
    orphaned = coordinator.orphaned_locks()
    assert normalize_path(root / "a.py") in orphaned
    released = coordinator.release_orphaned_locks()
    assert released
    assert coordinator.orphaned_locks() == {}


def test_telemetry_persistence_duplicate_bounds_malformed_and_failure(
    tmp_path: Path, monkeypatch
) -> None:
    coordinator, store = _stored_coordinator(tmp_path)
    first = coordinator.record_coordination_event(
        workspace_id="ws",
        task_id="t1",
        category="arbitration",
        outcome="granted",
        reason="ok",
        event_id="evt-1",
    )
    duplicate = coordinator.record_coordination_event(
        workspace_id="ws",
        task_id="t1",
        category="arbitration",
        outcome="granted",
        reason="different",
        event_id="evt-1",
    )
    assert duplicate is first
    assert first.persisted is True
    for index in range(510):
        coordinator.record_coordination_event(
            task_id="t1",
            category="test",
            outcome="ok",
            event_id=f"e-{index}",
        )
    assert len(coordinator.coordination_events(1000)) <= 500
    # Malformed persisted telemetry is reported, not fatal.
    path = tmp_path / "app-data" / "coding_workflow.json"
    import json

    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["sections"]["coordination_events"]["events"].append({"bad": True})
    path.write_text(json.dumps(raw), encoding="utf-8")
    restored = AgentCoordinator(
        workflow_store=ApplicationStore(tmp_path / "app-data")
    )
    assert restored.recovery_issues
    # Persistence failure does not break execution and records received-but-not-persisted.
    failing, _store = _stored_coordinator(tmp_path / "failing")

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(failing, "_persist_events_locked", fail)
    event = failing.record_coordination_event(
        task_id="t1", category="test", outcome="ok"
    )
    assert event.persisted is False
    assert failing.last_telemetry_error


def test_resource_monitor_warnings_are_reported(tmp_path: Path) -> None:
    coordinator = AgentCoordinator()
    coordinator.configure_resource_monitor(lambda: ["low memory warning"])
    snapshot = coordinator.coordination_snapshot()
    assert snapshot["resource_warnings"] == ["low memory warning"]
    assert not hasattr(coordinator, "force_unlock")
    assert not hasattr(coordinator, "force_release_all")
