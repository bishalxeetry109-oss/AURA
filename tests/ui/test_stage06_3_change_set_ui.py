"""Stage 06.3 change-set review UI and editor integration tests."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.widgets.diff_review import ChangeSetReviewDialog


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _setup(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    specs = [
        ("service.py", "def run():\n    return 1\n", "def run():\n    return 2\n"),
        ("models.py", "VALUE = 1\n", "VALUE = 2\n"),
        ("routes.py", "ROUTE = '/a'\n", "ROUTE = '/b'\n"),
    ]
    entries = []
    for name, old, new in specs:
        (root / name).write_text(old, encoding="utf-8")
        entries.append(
            {
                "file_path": name,
                "original_content": old,
                "proposed_content": new,
                "summary": f"Update {name}",
            }
        )
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    service = ChangeSetService(proposal_service)
    change_set = service.create_change_set(
        root,
        entries,
        summary="Update feature across service, model, and route",
        instruction="Keep the feature coordinated",
        task_id="ui-stage063",
        ttl_seconds=60.0,
    )
    return root, service, change_set


def _dialog(qapp, service, change_set, **kwargs):
    dialog = ChangeSetReviewDialog(
        None,
        title="Review change set",
        change_set=change_set,
        change_set_service=service,
        confirm_rollback=lambda: True,
        **kwargs,
    )
    dialog.show()
    qapp.processEvents()
    return dialog


def _hash_all(root: Path, names=("service.py", "models.py", "routes.py")):
    return {name: _sha(root / name) for name in names}


def test_ui_shows_all_files_individual_diffs_and_separates_approval_apply(
    qapp, tmp_path: Path
) -> None:
    root, service, change_set = _setup(tmp_path)
    original = _hash_all(root)
    changed_paths: list[tuple[str, str]] = []
    dialog = _dialog(
        qapp,
        service,
        change_set,
        on_before_apply=lambda: (True, ""),
        on_after_file_change=lambda path, action: changed_paths.append((path, action)),
    )
    assert dialog.file_list.count() == 3
    labels = [dialog.file_list.item(i).text() for i in range(3)]
    assert any("service.py" in label for label in labels)
    assert any("models.py" in label for label in labels)
    assert any("routes.py" in label for label in labels)
    dialog.file_list.setCurrentRow(1)
    qapp.processEvents()
    detail = dialog.file_detail_label.text()
    assert "models.py" in detail
    assert change_set.files[1].original_hash in detail
    assert change_set.files[1].proposed_hash in detail

    assert not dialog.approve_change_set_btn.isEnabled()
    assert not dialog.apply_change_set_btn.isEnabled()
    dialog._review_all()
    assert dialog.approve_change_set_btn.isEnabled()
    assert not dialog.apply_change_set_btn.isEnabled()
    dialog._approve_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.APPROVED
    assert dialog.apply_change_set_btn.isEnabled()
    assert _hash_all(root) == original
    assert "no files were written" in dialog.status_label.text()

    dialog._apply_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.APPLIED
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 2\n"
    assert len(changed_paths) == 3
    assert all(action == "apply" for _path, action in changed_paths)
    assert dialog.verify_change_set_btn.isEnabled()
    assert dialog.rollback_change_set_btn.isEnabled()
    assert not dialog.apply_change_set_btn.isEnabled()
    dialog._verify_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.VERIFIED
    assert "Verification passed" in dialog.status_label.text()
    changed_paths.clear()
    dialog._rollback_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.ROLLED_BACK
    assert _hash_all(root) == original
    assert len(changed_paths) == 3
    assert all(action == "rollback" for _path, action in changed_paths)
    dialog.close()


def test_ui_exclusion_invalidates_approval_and_updates_aggregate(
    qapp, tmp_path: Path
) -> None:
    root, service, change_set = _setup(tmp_path)
    dialog = _dialog(qapp, service, change_set)
    dialog._review_all()
    dialog._approve_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.APPROVED
    assert change_set.total_additions == 3
    dialog.file_list.setCurrentRow(2)
    qapp.processEvents()
    dialog._exclude_selected()
    assert service.get(change_set.change_set_id).state is ChangeSetState.READY_FOR_REVIEW
    assert change_set.approval_status == "not_approved"
    assert change_set.total_additions == 2
    assert not dialog.approve_change_set_btn.isEnabled()
    assert not dialog.apply_change_set_btn.isEnabled()
    assert "approval was invalidated" in dialog.status_label.text()
    denied = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert denied.allowed is False
    dialog.close()


def test_ui_blocks_apply_for_dirty_buffers_and_preserves_files(
    qapp, tmp_path: Path
) -> None:
    root, service, change_set = _setup(tmp_path)
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    before = _hash_all(root)
    dialog = _dialog(
        qapp,
        service,
        change_set,
        on_before_apply=lambda: (False, "unsaved editor buffers: service.py, routes.py"),
    )
    dialog._apply_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.APPROVED
    assert _hash_all(root) == before
    assert "Apply blocked" in dialog.status_label.text()
    assert "unsaved editor buffers" in dialog.status_label.text()
    dialog.close()


def test_ui_renders_partial_failure_and_rollback_conflict_clearly(
    qapp, tmp_path: Path
) -> None:
    root, service, change_set = _setup(tmp_path)
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    dialog = _dialog(qapp, service, change_set)

    def fail_result(_tx, _files, *, workspace_root):
        return [{"file_path": "routes.py", "reason": "simulated final failure"}]

    engine = service.transaction_engine
    original = engine._verify_applied_result
    engine._verify_applied_result = fail_result
    try:
        dialog._apply_change_set()
    finally:
        engine._verify_applied_result = original
    assert service.get(change_set.change_set_id).state is ChangeSetState.ROLLED_BACK
    assert "Partial failure" in dialog.status_label.text()
    assert "routes.py" in dialog.status_label.text()

    root2 = tmp_path / "conflict-project"
    root2.mkdir()
    other_entries = []
    for name, old, new in [
        ("service.py", "def run():\n    return 1\n", "def run():\n    return 2\n"),
        ("models.py", "VALUE = 1\n", "VALUE = 2\n"),
    ]:
        (root2 / name).write_text(old, encoding="utf-8")
        other_entries.append(
            {
                "file_path": name,
                "original_content": old,
                "proposed_content": new,
            }
        )
    service2 = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(),
            application_root=tmp_path / "app-data-2",
        )
    )
    change_set2 = service2.create_change_set(
        root2, other_entries, summary="Conflict test", ttl_seconds=60.0
    )
    service2.review_all(change_set2.change_set_id, workspace_root=root2)
    service2.approve(change_set2.change_set_id, workspace_root=root2)
    dialog2 = _dialog(qapp, service2, change_set2)
    dialog2._apply_change_set()
    assert service2.get(change_set2.change_set_id).state is ChangeSetState.APPLIED
    (root2 / "models.py").write_text("VALUE = 77\n", encoding="utf-8")
    user_hash = _sha(root2 / "models.py")
    dialog2._rollback_change_set()
    assert _sha(root2 / "models.py") == user_hash
    assert service2.get(change_set2.change_set_id).state is ChangeSetState.MANUAL_RECOVERY_REQUIRED
    assert "Partial rollback" in dialog2.status_label.text()
    assert "newer content" in dialog2.status_label.text()
    dialog2.close()
    dialog.close()


def test_ui_rollback_requires_confirmation(qapp, tmp_path: Path) -> None:
    root, service, change_set = _setup(tmp_path)
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    service.apply_change_set(change_set.change_set_id, workspace_root=root)
    applied = _hash_all(root)
    result = {"confirm": False}
    dialog = ChangeSetReviewDialog(
        None,
        change_set=change_set,
        change_set_service=service,
        confirm_rollback=lambda: result["confirm"],
    )
    dialog.show()
    qapp.processEvents()
    dialog._rollback_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.APPLIED
    assert _hash_all(root) == applied
    assert "Rollback cancelled" in dialog.status_label.text()
    result["confirm"] = True
    dialog._rollback_change_set()
    assert service.get(change_set.change_set_id).state is ChangeSetState.ROLLED_BACK
    dialog.close()


def _main_window(qapp, tmp_path: Path):
    from aura.core.state import AppState
    from aura.storage.db import Storage
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.storage = Storage(tmp_path / "state.db")
    state.initialize()
    win = MainWindow(state)
    win.show()
    qapp.processEvents()
    return win


def test_main_window_preserves_dirty_buffers_and_refreshes_clean_tabs(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    from aura.ui.qt import QMessageBox

    root, service, change_set = _setup(tmp_path)
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    win = _main_window(qapp, tmp_path)
    try:
        editor_a = win.editor_tabs.open_file(str(root / "service.py"))
        editor_b = win.editor_tabs.open_file(str(root / "models.py"))
        qapp.processEvents()
        editor_a.editor.setPlainText("def run():\n    return 99\n")
        editor_b.editor.setPlainText("VALUE = 99\n")
        qapp.processEvents()
        assert editor_a.is_dirty() and editor_b.is_dirty()
        monkeypatch.setattr(
            "aura.ui.main_window.QMessageBox.question",
            lambda *args, **kwargs: QMessageBox.StandardButton.Cancel,
        )
        ok, message = win._prepare_change_set_apply(change_set)
        assert ok is False
        assert "service.py" in message and "models.py" in message
        assert editor_a.is_dirty() and editor_b.is_dirty()
        assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"
        assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 1\n"

        monkeypatch.setattr(
            "aura.ui.main_window.QMessageBox.question",
            lambda *args, **kwargs: QMessageBox.StandardButton.Save,
        )
        ok, message = win._prepare_change_set_apply(change_set)
        assert ok is True
        assert message == ""
        assert not editor_a.is_dirty() and not editor_b.is_dirty()
        assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 99\n"
        stale = service.apply_change_set(change_set.change_set_id, workspace_root=root)
        assert stale.allowed is False
        assert stale.status == "stale"

        clean_root = tmp_path / "refresh"
        clean_root.mkdir()
        (clean_root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        editor_c = win.editor_tabs.open_file(str(clean_root / "service.py"))
        qapp.processEvents()
        (clean_root / "service.py").write_text("def run():\n    return 2\n", encoding="utf-8")
        win._after_change_set_file_change(str(clean_root / "service.py"), "apply")
        qapp.processEvents()
        assert editor_c.text().strip() == "def run():\n    return 2"
        (clean_root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        win._after_change_set_file_change(str(clean_root / "service.py"), "rollback")
        qapp.processEvents()
        assert editor_c.text().strip() == "def run():\n    return 1"
    finally:
        win.close()
