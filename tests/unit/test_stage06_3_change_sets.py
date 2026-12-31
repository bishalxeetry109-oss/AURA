"""Stage 06.3 multi-file change sets, transactions, rollback, and recovery."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import aura.core.file_application as file_application
from aura.core.change_proposals import (
    ChangeProposalService,
    ProposalError,
    ProposalPermissionDenied,
)
from aura.core.change_sets import (
    ChangeSetService,
    ChangeSetState,
)
from aura.core.file_application import (
    ApplicationStore,
    FileTransactionRecord,
    TransactionFileRecord,
    TransactionState,
)
from aura.services.agent_coordinator import AgentCoordinator


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _setup(tmp_path: Path, specs: list[tuple[str, str, str]] | None = None):
    specs = specs or [
        ("service.py", "def run():\n    return 1\n", "def run():\n    return 2\n"),
        ("models.py", "VALUE = 1\n", "VALUE = 2\n"),
    ]
    root = tmp_path / "workspace"
    root.mkdir()
    entries = []
    for name, old, new in specs:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(old.encode("utf-8"))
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
    return root, entries, proposal_service, service


def _create(service: ChangeSetService, root: Path, entries: list[dict], **kwargs):
    return service.create_change_set(
        root,
        entries,
        summary="Coordinated multi-file update",
        instruction="Update the feature",
        task_id="stage063",
        ttl_seconds=60.0,
        **kwargs,
    )


def _approved(service: ChangeSetService, root: Path, entries: list[dict]):
    change_set = _create(service, root, entries)
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    return change_set


def _hashes(root: Path, names: list[str]) -> dict[str, str]:
    return {name: _sha(root / name) for name in names}


def test_multi_file_change_set_creation_totals_and_hashes(tmp_path: Path) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _create(service, root, entries)
    assert change_set.change_set_id.startswith("cs_")
    assert change_set.workspace_id == str(root.resolve())
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert [item.file_path for item in change_set.files] == ["service.py", "models.py"]
    assert change_set.total_additions == 2
    assert change_set.total_deletions == 2
    assert "service.py" in change_set.aggregate_diff
    assert "models.py" in change_set.aggregate_diff
    for item in change_set.files:
        assert item.proposal_id.startswith("csf_")
        assert item.original_hash != item.proposed_hash
        assert item.patch
        assert "proposed_content" not in item.to_safe_dict()
    safe = change_set.to_safe_dict()
    assert "proposed_content" not in safe
    assert safe["file_count"] == 2


def test_duplicate_paths_limits_traversal_and_protected_files_rejected(
    tmp_path: Path,
) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    duplicate = [entries[0], dict(entries[0])]
    with pytest.raises(ProposalError, match="Duplicate target path"):
        _create(service, root, duplicate)
    with pytest.raises(ProposalError, match="outside"):
        _create(
            service,
            root,
            [
                {
                    "file_path": "../outside.py",
                    "original_content": "x = 1\n",
                    "proposed_content": "x = 2\n",
                }
            ],
        )
    (root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    with pytest.raises(ProposalError):
        _create(
            service,
            root,
            [
                {
                    "file_path": ".env",
                    "original_content": "API_KEY=secret\n",
                    "proposed_content": "API_KEY=\n",
                }
            ],
        )
    limited = ChangeSetService(
        service.proposal_service, max_files=1, max_total_bytes=10_000
    )
    with pytest.raises(ProposalError, match="maximum file count"):
        _create(limited, root, entries)
    tiny = ChangeSetService(
        service.proposal_service, max_files=10, max_total_bytes=4
    )
    with pytest.raises(ProposalError, match="maximum proposed content size"):
        _create(tiny, root, entries)


def test_review_all_required_and_model_cannot_approve_or_apply(tmp_path: Path) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _create(service, root, entries)
    before = _hashes(root, ["service.py", "models.py"])
    service.review_file(
        change_set.change_set_id,
        change_set.files[0].proposal_id,
        workspace_root=root,
    )
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    with pytest.raises(ProposalError):
        service.approve(change_set.change_set_id, workspace_root=root)
    service.review_all(change_set.change_set_id, workspace_root=root)
    assert change_set.state is ChangeSetState.REVIEWED
    with pytest.raises(ProposalPermissionDenied):
        service.approve(
            change_set.change_set_id, actor="model", workspace_root=root
        )
    service.approve(change_set.change_set_id, workspace_root=root)
    assert change_set.state is ChangeSetState.APPROVED
    assert _hashes(root, ["service.py", "models.py"]) == before
    denied = service.apply_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert denied.allowed is False
    assert denied.wrote_file is False
    assert _hashes(root, ["service.py", "models.py"]) == before
    assert change_set.state is ChangeSetState.APPROVED


def test_exclusion_updates_aggregate_and_invalidates_approval(tmp_path: Path) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    assert change_set.total_additions == 2
    excluded_id = change_set.files[1].proposal_id
    service.exclude_file(change_set.change_set_id, excluded_id, workspace_root=root)
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert change_set.approval_status == "not_approved"
    assert change_set.review_status == "pending"
    assert change_set.files[1].included is False
    assert change_set.total_additions == 1
    assert "models.py" not in change_set.aggregate_diff
    assert all(item.review_status == "pending" for item in change_set.included_files)
    denied = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert denied.allowed is False
    service.review_all(change_set.change_set_id, workspace_root=root)
    service.approve(change_set.change_set_id, workspace_root=root)
    assert change_set.state is ChangeSetState.APPROVED
    service.include_file(change_set.change_set_id, excluded_id, workspace_root=root)
    assert change_set.state is ChangeSetState.READY_FOR_REVIEW
    assert change_set.approval_status == "not_approved"
    assert change_set.total_additions == 2


def test_successful_multi_file_transaction_verify_and_rollback(tmp_path: Path) -> None:
    root, entries, proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    original = _hashes(root, ["service.py", "models.py"])
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is True
    assert decision.wrote_file is True
    assert decision.status == "applied"
    assert decision.transaction_id.startswith("tx_")
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 2\n"
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 2\n"
    assert change_set.state is ChangeSetState.APPLIED
    assert change_set.application_status == "applied"
    assert all(item.application_status == "applied" for item in change_set.files)
    assert all(item.verification_status == "not_verified" for item in change_set.files)
    tx = service.store.get_transaction(decision.transaction_id)
    assert tx is not None
    assert tx.state == TransactionState.COMMITTED.value
    assert all(
        service.store.verify_backup_path(item.backup_path, item.backup_hash)
        for item in tx.files
    )
    backups = list((tmp_path / "app-data" / "backups").iterdir())
    assert len(backups) == 2
    for meta_path in backups:
        metadata = json.loads((meta_path / "metadata.json").read_text(encoding="utf-8"))
        assert metadata["transaction_id"] == decision.transaction_id
        assert metadata["change_set_id"] == change_set.change_set_id

    model_verify = service.verify_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert model_verify.allowed is False
    verified = service.verify_change_set(change_set.change_set_id, workspace_root=root)
    assert verified.allowed is True
    assert change_set.state is ChangeSetState.VERIFIED
    assert change_set.verification_status == "verified"
    assert change_set.project_checks_status == "not_run"
    assert all(item.verification_status == "verified" for item in change_set.files)

    model_rollback = service.rollback_change_set(
        change_set.change_set_id, workspace_root=root, actor="model"
    )
    assert model_rollback.allowed is False
    rolled = service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    assert rolled.allowed is True
    assert rolled.wrote_file is True
    assert change_set.state is ChangeSetState.ROLLED_BACK
    assert change_set.rollback_status == "rolled_back"
    assert _hashes(root, ["service.py", "models.py"]) == original
    duplicate = service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    assert duplicate.allowed is False
    assert duplicate.status == "duplicate"
    events = [event["event"] for event in service.audit_events]
    for name in (
        "change_set_created",
        "change_set_reviewed",
        "change_set_approved",
        "transaction_requested",
        "transaction_prepared",
        "transaction_started",
        "file_application_succeeded",
        "transaction_committed",
        "transaction_rollback_started",
        "transaction_rollback_succeeded",
    ):
        assert name in events
    assert "def run" not in json.dumps(service.audit_events)


def test_duplicate_transaction_request_is_rejected(tmp_path: Path) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    first = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert first.allowed is True
    duplicate = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert duplicate.allowed is False
    assert duplicate.status == "duplicate"
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 2\n"


def test_backup_failure_prevents_all_writes(tmp_path: Path, monkeypatch) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    original = _hashes(root, ["service.py", "models.py"])
    store = service.store
    original_create = store.create_backup_for
    calls = []

    def fail_second(**kwargs):
        calls.append(kwargs["file_path"])
        if len(calls) == 2:
            raise file_application.BackupError("simulated second backup failure")
        return original_create(**kwargs)

    monkeypatch.setattr(store, "create_backup_for", fail_second)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is False
    assert decision.status == "failed"
    assert decision.wrote_file is False
    assert _hashes(root, ["service.py", "models.py"]) == original
    assert change_set.state is ChangeSetState.FAILED
    tx = service.store.find_transaction_for_change_set(change_set.change_set_id)
    assert tx is not None and tx.state == TransactionState.FAILED.value
    assert list(root.glob("*.kali-apply-*.tmp")) == []


def test_failure_before_first_replacement_and_temp_cleanup(
    tmp_path: Path, monkeypatch
) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    original = _hashes(root, ["service.py", "models.py"])

    def fail_first(_source, _target):
        raise OSError("simulated first replacement failure")

    monkeypatch.setattr(file_application, "_replace_path", fail_first)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is False
    assert decision.status == "failed"
    assert decision.partial_failure is False
    assert _hashes(root, ["service.py", "models.py"]) == original
    assert change_set.state is ChangeSetState.FAILED
    assert list(root.glob("*.kali-apply-*.tmp")) == []
    tx = service.store.find_transaction_for_change_set(change_set.change_set_id)
    assert tx is not None and tx.state == TransactionState.FAILED.value


def test_failure_between_replacements_auto_rolls_back_applied_file(
    tmp_path: Path, monkeypatch
) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    original = _hashes(root, ["service.py", "models.py"])
    real_replace = file_application._replace_path
    calls = {"count": 0}

    def fail_second(source, target):
        calls["count"] += 1
        if calls["count"] == 2 and str(target).endswith("models.py"):
            raise OSError("simulated between-files failure")
        return real_replace(source, target)

    monkeypatch.setattr(file_application, "_replace_path", fail_second)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is False
    assert decision.status == "rolled_back"
    assert decision.partial_failure is True
    assert _hashes(root, ["service.py", "models.py"]) == original
    assert change_set.state is ChangeSetState.ROLLED_BACK
    tx = service.store.find_transaction_for_change_set(change_set.change_set_id)
    assert tx is not None
    assert tx.state == TransactionState.ROLLED_BACK.value
    assert tx.rollback_status == "rolled_back"
    events = [event["event"] for event in service.audit_events]
    assert "transaction_partial_failure" in events
    assert "transaction_rollback_succeeded" in events


def test_failure_after_final_replacement_rolls_back_whole_set(
    tmp_path: Path, monkeypatch
) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    original = _hashes(root, ["service.py", "models.py"])
    engine = service.transaction_engine

    def fail_result(_tx, _files, *, workspace_root):
        return [{"file_path": "models.py", "reason": "simulated final verification failure"}]

    monkeypatch.setattr(engine, "_verify_applied_result", fail_result)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is False
    assert decision.partial_failure is True
    assert decision.status == "rolled_back"
    assert _hashes(root, ["service.py", "models.py"]) == original
    assert change_set.state is ChangeSetState.ROLLED_BACK


def test_stale_hash_dirty_buffer_and_lock_conflicts_leave_files_unchanged(
    tmp_path: Path,
) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    original = _hashes(root, ["service.py", "models.py"])
    dirty = service.apply_change_set(
        change_set.change_set_id,
        workspace_root=root,
        dirty_buffer_checker=lambda path: path.endswith("models.py"),
    )
    assert dirty.allowed is False
    assert dirty.status == "conflict"
    assert dirty.conflicting_files
    assert _hashes(root, ["service.py", "models.py"]) == original
    assert change_set.state is ChangeSetState.APPROVED

    coordinator = service.coordinator
    service._release_locks(change_set)
    coordinator.lock_files(
        "other-owner", [str(root / "models.py")], cwd=str(root)
    )
    try:
        conflict = service.apply_change_set(
            change_set.change_set_id, workspace_root=root
        )
    finally:
        coordinator.unlock_files(
            "other-owner", [str(root / "models.py")], cwd=str(root)
        )
    assert conflict.allowed is False
    assert conflict.status == "conflict"
    assert _hashes(root, ["service.py", "models.py"]) == original

    (root / "models.py").write_text("VALUE = 99\n", encoding="utf-8")
    stale_hash = _sha(root / "models.py")
    stale = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert stale.allowed is False
    assert stale.status == "stale"
    assert _sha(root / "models.py") == stale_hash
    assert change_set.state is ChangeSetState.INVALIDATED


def test_rollback_changed_file_conflict_preserves_user_edits(tmp_path: Path) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    service.apply_change_set(change_set.change_set_id, workspace_root=root)
    service.verify_change_set(change_set.change_set_id, workspace_root=root)
    (root / "models.py").write_text("VALUE = 123\n", encoding="utf-8")
    edited_hash = _sha(root / "models.py")
    service_hash = _sha(root / "service.py")
    decision = service.rollback_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert decision.allowed is False
    assert decision.status == "conflict"
    assert decision.wrote_file is False
    assert "models.py" in decision.conflicting_files
    assert _sha(root / "models.py") == edited_hash
    assert _sha(root / "service.py") == service_hash
    assert change_set.state is ChangeSetState.MANUAL_RECOVERY_REQUIRED
    assert change_set.rollback_status == "conflict"
    events = [event["event"] for event in service.audit_events]
    assert "conflict_detected" in events
    assert "transaction_rollback_failed" in events
    assert "transaction_recovery_required" in events


def test_rollback_missing_or_corrupt_backup_leaves_applied_files(
    tmp_path: Path,
) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    applied = _hashes(root, ["service.py", "models.py"])
    tx = service.store.get_transaction(decision.transaction_id)
    first_backup = Path(tx.files[0].backup_path)
    first_backup.write_bytes(b"corrupted backup")
    result = service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    assert result.allowed is False
    assert result.status == "backup_failed"
    assert _hashes(root, ["service.py", "models.py"]) == applied
    assert change_set.state is ChangeSetState.MANUAL_RECOVERY_REQUIRED
    first_backup.unlink()
    second = service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    assert second.allowed is False
    assert _hashes(root, ["service.py", "models.py"]) == applied


def test_partial_rollback_and_workspace_mismatch(tmp_path: Path, monkeypatch) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    service.apply_change_set(change_set.change_set_id, workspace_root=root)
    service.verify_change_set(change_set.change_set_id, workspace_root=root)
    other = tmp_path / "other"
    other.mkdir()
    mismatch = service.rollback_change_set(
        change_set.change_set_id, workspace_root=other
    )
    assert mismatch.allowed is False
    assert "different workspace" in mismatch.reason

    (root / "models.py").write_bytes(
        b"VALUE = 1\n"
    )
    real_replace = file_application._replace_path
    calls = {"count": 0}

    def fail_second(source, target):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("simulated partial rollback failure")
        return real_replace(source, target)

    # only service.py needs restoring in this partial plan; fail first restore
    def fail_any(source, target):
        raise OSError("simulated partial rollback failure")

    monkeypatch.setattr(file_application, "_replace_path", fail_any)
    partial = service.rollback_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert partial.allowed is False
    assert partial.status in {"failed", "partial_failure"}
    assert partial.requires_manual_recovery is True
    assert change_set.state is ChangeSetState.MANUAL_RECOVERY_REQUIRED
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_partial_rollback_restores_safe_file_and_marks_manual(tmp_path: Path, monkeypatch) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    change_set = _approved(service, root, entries)
    service.apply_change_set(change_set.change_set_id, workspace_root=root)
    service.verify_change_set(change_set.change_set_id, workspace_root=root)
    real_replace = file_application._replace_path
    calls = {"count": 0}

    def fail_second(source, target):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("simulated second restore failure")
        return real_replace(source, target)

    monkeypatch.setattr(file_application, "_replace_path", fail_second)
    decision = service.rollback_change_set(
        change_set.change_set_id, workspace_root=root
    )
    assert decision.allowed is False
    assert decision.partial_failure is True
    assert decision.requires_manual_recovery is True
    assert change_set.state is ChangeSetState.MANUAL_RECOVERY_REQUIRED
    assert change_set.rollback_status == "partial"
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 2\n"


def test_audit_storage_receives_safe_transaction_metadata(tmp_path: Path) -> None:
    class _Storage:
        def __init__(self) -> None:
            self.rows = []

        def log_audit(self, session_id, tool_name, args, result=None, approved=False):
            self.rows.append(
                {
                    "session_id": session_id,
                    "tool_name": tool_name,
                    "args": args,
                    "result": result,
                    "approved": approved,
                }
            )

    root, entries, _proposal_service, _service = _setup(tmp_path)
    storage = _Storage()
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(),
        storage=storage,
        application_root=tmp_path / "audit-app-data",
    )
    service = ChangeSetService(proposal_service)
    change_set = _approved(service, root, entries)
    service.apply_change_set(change_set.change_set_id, workspace_root=root)
    service.verify_change_set(change_set.change_set_id, workspace_root=root)
    service.rollback_change_set(change_set.change_set_id, workspace_root=root)
    names = {row["tool_name"] for row in storage.rows}
    required = {
        "change_set_created",
        "change_set_reviewed",
        "change_set_approved",
        "transaction_requested",
        "transaction_prepared",
        "transaction_started",
        "file_application_succeeded",
        "transaction_committed",
        "transaction_rollback_started",
        "transaction_rollback_succeeded",
    }
    assert required <= names
    serialized = json.dumps(storage.rows)
    assert "def run" not in serialized
    assert "VALUE = 1" not in serialized
    assert "proposed_content" not in serialized


def _transaction_record(
    *,
    tx_id: str,
    change_set_id: str,
    root: Path,
    state: str,
    file_entries: list[tuple[str, str, str, str, str]],
) -> FileTransactionRecord:
    return FileTransactionRecord(
        transaction_id=tx_id,
        change_set_id=change_set_id,
        workspace_id=str(root.resolve()),
        workspace_root=str(root.resolve()),
        state=state,
        files=[
            TransactionFileRecord(
                proposal_id=f"p_{index}",
                file_path=name,
                original_hash=original_hash,
                proposed_hash=proposed_hash,
                backup_id=backup_id,
                backup_path=backup_path,
                backup_hash=backup_hash,
                original_mode=0o644,
                status="applied",
            )
            for index, (name, original_hash, proposed_hash, backup_id, backup_path, backup_hash)
            in enumerate(file_entries)
        ],
        created_at=1.0,
        updated_at=1.0,
    )


def test_crash_recovery_classifies_without_overwriting(tmp_path: Path) -> None:
    root = tmp_path / "recovery-workspace"
    root.mkdir()
    file_specs = {
        "none.py": ("a = 1\n", "a = 2\n", "a = 1\n"),
        "partial_a.py": ("b = 1\n", "b = 2\n", "b = 2\n"),
        "partial_b.py": ("c = 1\n", "c = 2\n", "c = 1\n"),
        "conflict.py": ("d = 1\n", "d = 2\n", "d = 99\n"),
        "rollback_all.py": ("e = 1\n", "e = 2\n", "e = 1\n"),
        "rollback_a.py": ("f = 1\n", "f = 2\n", "f = 1\n"),
        "rollback_b.py": ("g = 1\n", "g = 2\n", "g = 2\n"),
    }
    for name, (_old, _new, actual) in file_specs.items():
        (root / name).write_text(actual, encoding="utf-8")
    store = ApplicationStore(tmp_path / "recovery-app-data")
    entries = {}
    for name, (old, new, _actual) in file_specs.items():
        original_hash = hashlib.sha256(old.encode("utf-8")).hexdigest()
        proposed_hash = hashlib.sha256(new.encode("utf-8")).hexdigest()
        backup = store.create_backup_for(
            proposal_id=f"p_{name}",
            workspace_id=str(root.resolve()),
            workspace_root=str(root.resolve()),
            file_path=name,
            original_hash=original_hash,
            original_bytes=old.encode("utf-8"),
            original_mode=0o644,
            transaction_id=f"tx_{name}",
            change_set_id=f"cs_{name}",
        )
        entries[name] = (
            name,
            original_hash,
            proposed_hash,
            backup.backup_id,
            backup.backup_path,
            backup.backup_hash,
        )
    store.save_transaction(
        _transaction_record(
            tx_id="tx_none",
            change_set_id="cs_none",
            root=root,
            state=TransactionState.APPLYING.value,
            file_entries=[entries["none.py"]],
        )
    )
    store.save_transaction(
        _transaction_record(
            tx_id="tx_partial",
            change_set_id="cs_partial",
            root=root,
            state=TransactionState.APPLYING.value,
            file_entries=[entries["partial_a.py"], entries["partial_b.py"]],
        )
    )
    store.save_transaction(
        _transaction_record(
            tx_id="tx_conflict",
            change_set_id="cs_conflict",
            root=root,
            state=TransactionState.APPLYING.value,
            file_entries=[entries["conflict.py"]],
        )
    )
    store.save_transaction(
        _transaction_record(
            tx_id="tx_rollback_all",
            change_set_id="cs_rollback_all",
            root=root,
            state=TransactionState.ROLLING_BACK.value,
            file_entries=[entries["rollback_all.py"]],
        )
    )
    store.save_transaction(
        _transaction_record(
            tx_id="tx_rollback_partial",
            change_set_id="cs_rollback_partial",
            root=root,
            state=TransactionState.ROLLING_BACK.value,
            file_entries=[entries["rollback_a.py"], entries["rollback_b.py"]],
        )
    )
    service = ChangeSetService(application_root=tmp_path / "recovery-app-data")
    results = {result.classification: result for result in service.recover_unfinished()}
    assert "no_files_replaced" in results
    assert "some_files_replaced" in results
    assert "conflicting_user_content" in results
    assert "all_files_restored" in results
    assert "some_files_restored" in results
    assert (root / "none.py").read_text(encoding="utf-8") == "a = 1\n"
    assert (root / "partial_a.py").read_text(encoding="utf-8") == "b = 2\n"
    assert (root / "partial_b.py").read_text(encoding="utf-8") == "c = 1\n"
    assert (root / "conflict.py").read_text(encoding="utf-8") == "d = 99\n"
    assert (root / "rollback_all.py").read_text(encoding="utf-8") == "e = 1\n"
    assert service.store.get_transaction("tx_partial").state == TransactionState.MANUAL_RECOVERY_REQUIRED.value
    events = [event["event"] for event in service.audit_events]
    assert "transaction_recovery_required" in events
    assert "transaction_recovery_completed" in events


def test_crash_after_all_replacements_recovers_committed(tmp_path: Path) -> None:
    root = tmp_path / "all-workspace"
    root.mkdir()
    old = "x = 1\n"
    new = "x = 2\n"
    target = root / "only.py"
    target.write_text(new, encoding="utf-8")
    store = ApplicationStore(tmp_path / "all-app-data")
    original_hash = hashlib.sha256(old.encode("utf-8")).hexdigest()
    proposed_hash = hashlib.sha256(new.encode("utf-8")).hexdigest()
    backup = store.create_backup_for(
        proposal_id="p1",
        workspace_id=str(root.resolve()),
        workspace_root=str(root.resolve()),
        file_path="only.py",
        original_hash=original_hash,
        original_bytes=old.encode("utf-8"),
        original_mode=0o644,
        transaction_id="tx_all",
        change_set_id="cs_all",
    )
    store.save_transaction(
        _transaction_record(
            tx_id="tx_all",
            change_set_id="cs_all",
            root=root,
            state=TransactionState.APPLYING.value,
            file_entries=[
                ("only.py", original_hash, proposed_hash, backup.backup_id, backup.backup_path, backup.backup_hash)
            ],
        )
    )
    service = ChangeSetService(application_root=tmp_path / "all-app-data")
    results = service.recover_unfinished()
    assert len(results) == 1
    assert results[0].classification == "all_files_replaced"
    assert results[0].state == TransactionState.COMMITTED.value
    assert target.read_text(encoding="utf-8") == new


def test_recovery_missing_backup_and_corrupt_journal(tmp_path: Path) -> None:
    root = tmp_path / "missing-workspace"
    root.mkdir()
    old = "x = 1\n"
    new = "x = 2\n"
    (root / "only.py").write_text(new, encoding="utf-8")
    app_data = tmp_path / "missing-app-data"
    store = ApplicationStore(app_data)
    original_hash = hashlib.sha256(old.encode("utf-8")).hexdigest()
    proposed_hash = hashlib.sha256(new.encode("utf-8")).hexdigest()
    backup = store.create_backup_for(
        proposal_id="p1",
        workspace_id=str(root.resolve()),
        workspace_root=str(root.resolve()),
        file_path="only.py",
        original_hash=original_hash,
        original_bytes=old.encode("utf-8"),
        original_mode=0o644,
        transaction_id="tx_missing",
        change_set_id="cs_missing",
    )
    Path(backup.backup_path).unlink()
    store.save_transaction(
        _transaction_record(
            tx_id="tx_missing",
            change_set_id="cs_missing",
            root=root,
            state=TransactionState.APPLYING.value,
            file_entries=[
                ("only.py", original_hash, proposed_hash, backup.backup_id, backup.backup_path, backup.backup_hash)
            ],
        )
    )
    service = ChangeSetService(application_root=app_data)
    results = service.recover_unfinished()
    assert results[0].classification == "backup_missing_or_corrupt"
    assert (root / "only.py").read_text(encoding="utf-8") == new

    corrupt_root = tmp_path / "corrupt"
    corrupt_root.mkdir()
    (corrupt_root / "transactions.json").write_text("{not json", encoding="utf-8")
    corrupt_store = ApplicationStore(corrupt_root)
    assert corrupt_store.transactions_journal_incomplete is True


def test_symlink_guard_and_unrelated_files_unchanged(tmp_path: Path, monkeypatch) -> None:
    root, entries, _proposal_service, service = _setup(tmp_path)
    unrelated = root / "unrelated.py"
    unrelated.write_text("keep = True\n", encoding="utf-8")
    unrelated_hash = _sha(unrelated)
    change_set = _approved(service, root, entries)
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(self: Path) -> bool:
        if self.name == "models.py":
            return True
        return real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    decision = service.apply_change_set(change_set.change_set_id, workspace_root=root)
    assert decision.allowed is False
    assert _sha(unrelated) == unrelated_hash
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"
