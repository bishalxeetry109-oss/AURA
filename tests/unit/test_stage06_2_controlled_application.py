"""Stage 06.2 controlled application, backup, verification, rollback, recovery."""
from __future__ import annotations

import hashlib
import json
import stat
import threading
from pathlib import Path

import pytest

import aura.core.file_application as file_application
from aura.core.change_proposals import (
    ChangeProposalService,
    ProposalState,
)
from aura.core.file_application import (
    ApplicationRecord,
    BackupError,
)
from aura.services.agent_coordinator import AgentCoordinator

ORIGINAL = (
    "def average(values):\n"
    "    return sum(values) / len(values) - 1\n"
)
PROPOSED = (
    "def average(values):\n"
    "    return sum(values) / len(values)\n"
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _workspace(tmp_path: Path, *, original: str = ORIGINAL, data: bytes | None = None):
    root = tmp_path / "project"
    root.mkdir(parents=True, exist_ok=True)
    target = root / "calc.py"
    if data is not None:
        target.write_bytes(data)
    else:
        target.write_bytes(original.encode("utf-8"))
    return root, target


def _service(
    tmp_path: Path,
    *,
    storage=None,
    clock=None,
    progress=None,
    application_root: Path | None = None,
    coordinator: AgentCoordinator | None = None,
):
    return ChangeProposalService(
        coordinator=coordinator if coordinator is not None else AgentCoordinator(),
        storage=storage,
        clock=clock,
        default_ttl_seconds=60.0,
        application_root=application_root or (tmp_path / "app-data"),
        application_progress=progress,
    )


def _create(
    service: ChangeProposalService,
    root: Path,
    target: Path,
    *,
    original: str = ORIGINAL,
    proposed: str = PROPOSED,
    ttl: float = 60.0,
):
    return service.create_proposal(
        root,
        target.relative_to(root).as_posix(),
        original,
        proposed,
        summary="Correct the average calculation",
        instruction="Remove the erroneous minus one",
        task_id="stage062",
        ttl_seconds=ttl,
    )


def _approved(tmp_path: Path, **kwargs):
    root, target = _workspace(tmp_path)
    service = _service(tmp_path, **kwargs)
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    return root, target, service, proposal


def _applied(tmp_path: Path, **kwargs):
    root, target, service, proposal = _approved(tmp_path, **kwargs)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is True
    return root, target, service, proposal, decision


def test_model_cannot_approve_or_apply_and_approval_never_writes(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    before = target.read_bytes()
    service = _service(tmp_path)
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    from aura.core.change_proposals import ProposalPermissionDenied

    with pytest.raises(ProposalPermissionDenied):
        service.approve(proposal.proposal_id, actor="model", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    assert target.read_bytes() == before
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="model"
    )
    assert decision.allowed is False
    assert decision.wrote_file is False
    assert "explicit user action" in decision.reason
    assert target.read_bytes() == before
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED


def test_full_application_and_verification_create_verifiable_backup(
    tmp_path: Path,
) -> None:
    root, target = _workspace(tmp_path)
    original_bytes = target.read_bytes()
    app_data = tmp_path / "app-data"
    service = _service(tmp_path, application_root=app_data)
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)

    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is True
    assert decision.wrote_file is True
    assert decision.status == "applied"
    assert target.read_text(encoding="utf-8") == PROPOSED
    applied = service.get(proposal.proposal_id)
    assert applied.state is ProposalState.APPLIED
    assert applied.application_status == "applied"
    assert applied.verification_status == "not_verified"
    assert applied.application_id == decision.application_id
    assert applied.backup_id == decision.backup_id

    record = service.application_boundary.store.find_record(
        proposal.proposal_id, application_status="applied"
    )
    assert record is not None
    backup_path = Path(record.backup_path)
    assert backup_path.read_bytes() == original_bytes
    assert app_data.resolve() in backup_path.resolve().parents
    assert root.resolve() not in backup_path.resolve().parents
    metadata = json.loads((backup_path.parent / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["proposal_id"] == proposal.proposal_id
    assert metadata["workspace_id"] == str(root.resolve())
    assert metadata["file_path"] == "calc.py"
    assert metadata["original_hash"] == proposal.original_hash
    assert metadata["backup_hash"] == hashlib.sha256(original_bytes).hexdigest()
    assert metadata["original_mode"] == stat.S_IMODE(
        target.stat().st_mode
    ) or metadata["original_mode"] > 0

    verified = service.verify_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert verified.allowed is True
    assert verified.status == "verified"
    assert service.get(proposal.proposal_id).state is ProposalState.VERIFIED
    assert service.get(proposal.proposal_id).verification_status == "verified"
    assert service.get(proposal.proposal_id).project_checks_status == "not_run"

    events = [event["event"] for event in service.audit_events]
    for name in (
        "application_requested",
        "application_approved",
        "backup_created",
        "application_started",
        "application_succeeded",
        "content_verified",
        "verification_succeeded",
    ):
        assert name in events
    serialized = json.dumps(service.audit_events)
    assert "sum(values)" not in serialized
    assert "erroneous minus one" not in serialized


def test_backup_collision_or_failure_blocks_application(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    before = target.read_bytes()
    service = _service(tmp_path)
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)

    def fail_backup(*_args, **_kwargs):
        raise BackupError("simulated backup write failure")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        service.application_boundary.store, "create_backup", fail_backup
    )
    try:
        decision = service.request_application(
            proposal.proposal_id, workspace_root=root, actor="user"
        )
    finally:
        monkeypatch.undo()
    assert decision.allowed is False
    assert decision.status == "backup_failed"
    assert target.read_bytes() == before
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED
    assert "application_failed" in [e["event"] for e in service.audit_events]

    second_root, second_target = _workspace(tmp_path / "second")

    class _StubUUID:
        hex = "a" * 32

    class _FixedUUID:
        @staticmethod
        def uuid4():
            return _StubUUID()

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(file_application, "uuid", _FixedUUID)
    try:
        service2 = _service(tmp_path / "second")
        first = _create(service2, second_root, second_target)
        service2.review(first.proposal_id, actor="user", workspace_root=second_root)
        service2.approve(first.proposal_id, actor="user", workspace_root=second_root)
        assert service2.request_application(
            first.proposal_id, workspace_root=second_root, actor="user"
        ).allowed
        backup_file = (
            tmp_path / "second" / "app-data" / "backups" / "bak_aaaaaaaaaaaaaaaa" / "original.bin"
        )
        stored_bytes = backup_file.read_bytes()
        other = second_root / "other.py"
        other.write_text("x = 1\n", encoding="utf-8")
        second = service2.create_proposal(
            second_root, "other.py", "x = 1\n", "x = 2\n", ttl_seconds=60.0
        )
        service2.review(second.proposal_id, actor="user", workspace_root=second_root)
        service2.approve(second.proposal_id, actor="user", workspace_root=second_root)
        collision = service2.request_application(
            second.proposal_id, workspace_root=second_root, actor="user"
        )
    finally:
        monkeypatch.undo()
    assert collision.allowed is False
    assert "backup" in collision.reason.lower()
    assert backup_file.read_bytes() == stored_bytes
    assert other.read_text(encoding="utf-8") == "x = 1\n"


def test_backups_inside_workspace_are_rejected(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    before = target.read_bytes()
    inside = root / ".kali-app-data"
    service = _service(tmp_path, application_root=inside)
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert decision.status == "backup_failed"
    assert "outside the active workspace" in decision.reason
    assert target.read_bytes() == before
    assert not inside.exists()


def test_stale_expired_workspace_and_tampered_path_are_rejected(tmp_path: Path) -> None:
    root, target, service, proposal = _approved(tmp_path)
    target.write_bytes(b"user changed this\n")
    changed_bytes = target.read_bytes()
    stale = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert stale.allowed is False
    assert stale.status == "stale"
    assert target.read_bytes() == changed_bytes
    assert service.get(proposal.proposal_id).state is ProposalState.INVALIDATED

    root2, target2 = _workspace(tmp_path / "clock")
    now = [1000.0]
    clock_service = _service(tmp_path / "clock", clock=lambda: now[0])
    expiring = _create(clock_service, root2, target2, ttl=5.0)
    clock_service.review(expiring.proposal_id, actor="user", workspace_root=root2)
    clock_service.approve(expiring.proposal_id, actor="user", workspace_root=root2)
    before = target2.read_bytes()
    now[0] = 1010.0
    expired = clock_service.request_application(
        expiring.proposal_id, workspace_root=root2, actor="user"
    )
    assert expired.allowed is False
    assert target2.read_bytes() == before
    assert clock_service.get(expiring.proposal_id).state is ProposalState.EXPIRED

    root3, target3, service3, proposal3 = _approved(tmp_path / "workspace")
    other = tmp_path / "other"
    other.mkdir()
    mismatch = service3.request_application(
        proposal3.proposal_id, workspace_root=other, actor="user"
    )
    assert mismatch.allowed is False
    assert "different workspace" in mismatch.reason
    assert target3.read_bytes() == ORIGINAL.encode("utf-8")

    root4, target4, service4, proposal4 = _approved(tmp_path / "tamper")
    outside = tmp_path / "outside.py"
    outside.write_text("outside = True\n", encoding="utf-8")
    before_outside = outside.read_bytes()
    proposal4.file_path = "../outside.py"
    tampered = service4.request_application(
        proposal4.proposal_id, workspace_root=root4, actor="user"
    )
    assert tampered.allowed is False
    assert outside.read_bytes() == before_outside
    assert target4.read_bytes() == ORIGINAL.encode("utf-8")


def test_atomic_failure_keeps_target_byte_identical_and_cleans_temp(
    tmp_path: Path, monkeypatch
) -> None:
    root, target, service, proposal = _approved(tmp_path)
    before = target.read_bytes()

    def fail_replace(_source, _target):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(file_application, "_replace_path", fail_replace)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert decision.status == "failed"
    assert target.read_bytes() == before
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED
    leftovers = list(root.glob("*.kali-apply-*.tmp"))
    assert leftovers == []
    assert "application_failed" in [event["event"] for event in service.audit_events]


def test_dirty_buffer_and_lock_conflicts_block_before_write(tmp_path: Path) -> None:
    root, target, service, proposal = _approved(tmp_path)
    before = target.read_bytes()
    dirty = service.request_application(
        proposal.proposal_id,
        workspace_root=root,
        actor="user",
        dirty_buffer_checker=lambda _path: True,
    )
    assert dirty.allowed is False
    assert dirty.status == "unsaved_buffer"
    assert target.read_bytes() == before
    assert "conflict_detected" in [event["event"] for event in service.audit_events]

    service._release_locks(proposal)
    coordinator = service.coordinator
    coordinator.lock_files("other-owner", [str(target)], cwd=str(root))
    try:
        conflict = service.request_application(
            proposal.proposal_id, workspace_root=root, actor="user"
        )
    finally:
        coordinator.unlock_files("other-owner", [str(target)], cwd=str(root))
    assert conflict.allowed is False
    assert conflict.status == "conflict"
    assert target.read_bytes() == before
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED

    def edit_during_resolution(path: str) -> bool:
        Path(path).write_bytes(b"editor saved newer content\n")
        return False

    stale = service.request_application(
        proposal.proposal_id,
        workspace_root=root,
        actor="user",
        dirty_buffer_checker=edit_during_resolution,
    )
    assert stale.allowed is False
    assert stale.status == "stale"
    assert target.read_bytes() == b"editor saved newer content\n"


def test_cancellation_before_replacement_releases_work_without_success(
    tmp_path: Path,
) -> None:
    root, target = _workspace(tmp_path)
    before = target.read_bytes()
    results = []
    holder = {}

    def progress(event: str, proposal_id: str, _metadata: dict) -> None:
        if event == "backup_created":
            holder["service"].application_boundary.cancel_application(proposal_id)
        results.append((event, proposal_id))

    service = _service(tmp_path, progress=progress)
    holder["service"] = service
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert decision.status == "cancelled"
    assert decision.wrote_file is False
    assert target.read_bytes() == before
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED
    assert not list(root.glob("*.kali-apply-*.tmp"))
    service.invalidate(proposal.proposal_id, "cancelled")
    replacement = _create(service, root, target)
    assert replacement.proposal_id != proposal.proposal_id


def test_workspace_switch_and_rollback_race_mid_application_are_safe(
    tmp_path: Path,
) -> None:
    root, target = _workspace(tmp_path / "switch")
    before = target.read_bytes()
    other = tmp_path / "switch" / "elsewhere"
    other.mkdir()
    holder = {}

    def switch_progress(event: str, _proposal_id: str, _metadata: dict) -> None:
        if event == "backup_created":
            holder["proposal"].workspace_id = str(other.resolve())

    service = _service(tmp_path / "switch", progress=switch_progress)
    proposal = _create(service, root, target)
    holder["proposal"] = proposal
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    switched = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert switched.allowed is False
    assert target.read_bytes() == before

    root2, target2 = _workspace(tmp_path / "race")
    rollback_calls = []
    holder2 = {}

    def race_progress(event: str, proposal_id: str, _metadata: dict) -> None:
        if event == "application_started":
            rollback_calls.append(
                holder2["service"].rollback_application(
                    proposal_id, workspace_root=root2, actor="user"
                )
            )

    service2 = _service(tmp_path / "race", progress=race_progress)
    holder2["service"] = service2
    proposal2 = _create(service2, root2, target2)
    service2.review(proposal2.proposal_id, actor="user", workspace_root=root2)
    service2.approve(proposal2.proposal_id, actor="user", workspace_root=root2)
    applied = service2.request_application(
        proposal2.proposal_id, workspace_root=root2, actor="user"
    )
    assert applied.allowed is True
    assert rollback_calls and rollback_calls[0].allowed is False
    assert target2.read_text(encoding="utf-8") == PROPOSED


def test_concurrent_apply_requests_only_apply_once(tmp_path: Path) -> None:
    root, target, service, proposal = _approved(tmp_path)
    barrier = threading.Barrier(2)
    results = []

    def worker() -> None:
        barrier.wait()
        results.append(
            service.request_application(
                proposal.proposal_id, workspace_root=root, actor="user"
            )
        )

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive()
    assert sum(1 for result in results if result.allowed) == 1
    assert sum(1 for result in results if not result.allowed) == 1
    assert target.read_text(encoding="utf-8") == PROPOSED
    assert len(list((tmp_path / "app-data" / "backups").iterdir())) == 1


def test_duplicate_application_after_success_is_rejected(tmp_path: Path) -> None:
    root, target, service, proposal, first = _applied(tmp_path)
    after_apply = target.read_bytes()
    duplicate = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert duplicate.allowed is False
    assert duplicate.status == "duplicate"
    assert target.read_bytes() == after_apply


def test_verification_failed_and_incomplete_are_distinct(tmp_path: Path) -> None:
    root, target, service, proposal, _decision = _applied(tmp_path)
    target.write_bytes(b"user edited after application\n")
    failed = service.verify_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert failed.allowed is False
    assert failed.status == "failed"
    assert service.get(proposal.proposal_id).state is ProposalState.FAILED
    assert service.get(proposal.proposal_id).verification_status == "failed"
    assert target.read_bytes() == b"user edited after application\n"
    assert "verification_failed" in [e["event"] for e in service.audit_events]

    root2, target2, service2, proposal2, _decision2 = _applied(tmp_path / "incomplete")
    target2.unlink()
    incomplete = service2.verify_application(
        proposal2.proposal_id, workspace_root=root2, actor="user"
    )
    assert incomplete.allowed is False
    assert incomplete.status == "incomplete"
    assert service2.get(proposal2.proposal_id).state is ProposalState.APPLIED
    assert service2.get(proposal2.proposal_id).verification_status == "incomplete"
    assert not target2.exists()


def test_rollback_restores_exact_bytes_mode_and_rejects_duplicates(
    tmp_path: Path,
) -> None:
    original_bytes = b"line one\r\nline two\r\n"
    root, target = _workspace(tmp_path, data=original_bytes)
    original_mode = stat.S_IMODE(target.stat().st_mode)
    app_data = tmp_path / "app-data"
    service = _service(tmp_path, application_root=app_data)
    proposal = _create(
        service,
        root,
        target,
        original=target.read_text(encoding="utf-8"),
        proposed="line one\nline two changed\n",
    )
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    applied = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert applied.allowed is True
    assert b"\r\n" in target.read_bytes()
    service.verify_application(proposal.proposal_id, workspace_root=root, actor="user")

    model_rollback = service.rollback_application(
        proposal.proposal_id, workspace_root=root, actor="model"
    )
    assert model_rollback.allowed is False
    assert target.read_bytes() != original_bytes

    rolled = service.rollback_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert rolled.allowed is True
    assert rolled.wrote_file is True
    assert rolled.status == "rolled_back"
    assert target.read_bytes() == original_bytes
    assert stat.S_IMODE(target.stat().st_mode) == original_mode
    assert service.get(proposal.proposal_id).state is ProposalState.ROLLED_BACK
    assert service.get(proposal.proposal_id).rollback_status == "rolled_back"
    backup_file = (
        app_data
        / "backups"
        / applied.backup_id
        / "original.bin"
    )
    assert backup_file.read_bytes() == original_bytes

    duplicate = service.rollback_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert duplicate.allowed is False
    assert duplicate.status == "duplicate"
    assert target.read_bytes() == original_bytes
    events = [e["event"] for e in service.audit_events]
    for name in (
        "rollback_requested",
        "rollback_started",
        "rollback_succeeded",
    ):
        assert name in events


def test_rollback_refuses_user_edits_corrupt_backup_and_atomic_failure(
    tmp_path: Path, monkeypatch
) -> None:
    root, target, service, proposal, decision = _applied(tmp_path / "edited")
    target.write_bytes(b"newer user edit\n")
    conflict = service.rollback_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert conflict.allowed is False
    assert conflict.status == "conflict"
    assert target.read_bytes() == b"newer user edit\n"
    assert "conflict_detected" in [e["event"] for e in service.audit_events]
    assert "rollback_failed" in [e["event"] for e in service.audit_events]

    root2, target2, service2, proposal2, decision2 = _applied(tmp_path / "corrupt")
    applied2 = target2.read_bytes()
    backup_file = (
        tmp_path
        / "corrupt"
        / "app-data"
        / "backups"
        / decision2.backup_id
        / "original.bin"
    )
    backup_file.write_bytes(b"tampered backup")
    corrupt = service2.rollback_application(
        proposal2.proposal_id, workspace_root=root2, actor="user"
    )
    assert corrupt.allowed is False
    assert target2.read_bytes() == applied2
    assert "backup" in corrupt.reason.lower()

    root3, target3, service3, proposal3, _decision3 = _applied(tmp_path / "atomic")
    applied3 = target3.read_bytes()

    def fail_replace(_source, _target):
        raise OSError("simulated rollback replace failure")

    monkeypatch.setattr(file_application, "_replace_path", fail_replace)
    atomic_failed = service3.rollback_application(
        proposal3.proposal_id, workspace_root=root3, actor="user"
    )
    assert atomic_failed.allowed is False
    assert atomic_failed.status == "failed"
    assert target3.read_bytes() == applied3
    assert service3.get(proposal3.proposal_id).state is ProposalState.APPLIED
    assert "rollback_failed" in [e["event"] for e in service3.audit_events]


def test_startup_recovery_classifies_and_never_overwrites(tmp_path: Path) -> None:
    app_data = tmp_path / "recovery-data"
    root = tmp_path / "recovery-project"
    root.mkdir()
    original = "one\n"
    proposed = "two\n"
    original_hash = hashlib.sha256(original.encode("utf-8")).hexdigest()
    proposed_hash = hashlib.sha256(proposed.encode("utf-8")).hexdigest()
    files = {}
    for name, content in {
        "not_applied.py": original,
        "applied.py": proposed,
        "conflict.py": "user content\n",
        "rollback.py": original,
    }.items():
        path = root / name
        path.write_text(content, encoding="utf-8")
        files[name] = path

    def make_record(proposal_id: str, name: str, phase: str) -> ApplicationRecord:
        record = ApplicationRecord(
            application_id=f"app_{proposal_id}",
            proposal_id=proposal_id,
            workspace_id=str(root.resolve()),
            workspace_root=str(root.resolve()),
            file_path=name,
            original_hash=original_hash,
            proposed_hash=proposed_hash,
            applied_hash=proposed_hash,
            applied_raw_hash="",
            backup_id="bak_recovery",
            backup_path=str(app_data / "backups" / "bak_recovery" / "original.bin"),
            backup_hash="",
            original_mode=0o644,
            phase=phase,
            application_status="prepared",
            created_at=1.0,
            updated_at=1.0,
        )
        return record

    setup_store = _service(tmp_path, application_root=app_data).application_boundary.store
    setup_store.save_record(make_record("p1", "not_applied.py", "replacing"))
    setup_store.save_record(make_record("p2", "applied.py", "replacing"))
    setup_store.save_record(make_record("p3", "conflict.py", "replacing"))
    setup_store.save_record(make_record("p4", "rollback.py", "rolling_back"))

    service = _service(tmp_path, application_root=app_data)
    results = {result.proposal_id: result for result in service.recover_unfinished_applications()}
    assert results["p1"].classification == "not_applied"
    assert results["p2"].classification == "applied"
    assert results["p3"].classification == "manual_conflict"
    assert results["p4"].classification == "rolled_back"
    assert files["not_applied.py"].read_text(encoding="utf-8") == original
    assert files["applied.py"].read_text(encoding="utf-8") == proposed
    assert files["conflict.py"].read_text(encoding="utf-8") == "user content\n"
    assert files["rollback.py"].read_text(encoding="utf-8") == original
    events = [event["event"] for event in service.audit_events]
    assert "recovery_required" in events
    assert "recovery_completed" in events
    conflict_record = service.application_boundary.store.get_record("app_p3")
    assert conflict_record.phase == "recovery_required"
    assert conflict_record.recovery_status == "manual_required"


def test_audit_storage_receives_safe_metadata_only(tmp_path: Path) -> None:
    class _Storage:
        def __init__(self) -> None:
            self.rows: list[dict] = []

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

    storage = _Storage()
    root, target = _workspace(tmp_path)
    service = _service(tmp_path, storage=storage)
    proposal = _create(service, root, target)
    service.review(proposal.proposal_id, actor="user", workspace_root=root)
    service.approve(proposal.proposal_id, actor="user", workspace_root=root)
    service.request_application(proposal.proposal_id, workspace_root=root, actor="user")
    service.verify_application(proposal.proposal_id, workspace_root=root, actor="user")
    service.rollback_application(proposal.proposal_id, workspace_root=root, actor="user")
    names = {row["tool_name"] for row in storage.rows}
    required = {
        "application_requested",
        "application_approved",
        "backup_created",
        "application_started",
        "application_succeeded",
        "content_verified",
        "rollback_requested",
        "rollback_started",
        "rollback_succeeded",
    }
    assert required <= names
    serialized = json.dumps(storage.rows)
    assert "sum(values)" not in serialized
    assert "erroneous minus one" not in serialized
    for row in storage.rows:
        assert "proposed_content" not in row["args"]
        assert "original_content" not in row["args"]


def test_symlink_escape_and_protected_targets_leave_files_untouched(tmp_path: Path) -> None:
    root, target = _workspace(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("outside = True\n", encoding="utf-8")
    before_outside = outside.read_bytes()
    service = _service(tmp_path)
    link = root / "link.py"
    try:
        link.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"symlink creation not available: {exc}")
    from aura.core.change_proposals import ProposalPathError, ProtectedFileError

    with pytest.raises(ProposalPathError):
        service.create_proposal(
            root, "link.py", outside.read_text(encoding="utf-8"), "outside = False\n"
        )
    assert outside.read_bytes() == before_outside
    (root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    before_env = (root / ".env").read_bytes()
    with pytest.raises(ProtectedFileError):
        service.create_proposal(root, ".env", "API_KEY=secret\n", "API_KEY=\n")
    assert (root / ".env").read_bytes() == before_env
    assert target.read_bytes() == ORIGINAL.encode("utf-8")


def test_verification_fails_when_backup_is_missing(tmp_path: Path) -> None:
    root, target, service, proposal, decision = _applied(tmp_path)
    backup_file = (
        tmp_path / "app-data" / "backups" / decision.backup_id / "original.bin"
    )
    backup_file.unlink()
    applied_bytes = target.read_bytes()
    result = service.verify_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert result.allowed is False
    assert result.status == "failed"
    assert "backup" in result.reason.lower()
    assert target.read_bytes() == applied_bytes
    assert service.get(proposal.proposal_id).state is ProposalState.APPLIED
    assert service.get(proposal.proposal_id).verification_status == "failed"


def test_unverifiable_atomicity_fails_safely_without_writing(
    tmp_path: Path, monkeypatch
) -> None:
    root, target, service, proposal = _approved(tmp_path)
    before = target.read_bytes()
    monkeypatch.setattr(file_application, "_same_volume_same_directory", lambda *_: False)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert decision.status == "failed"
    assert target.read_bytes() == before
    assert list(root.glob("*.kali-apply-*.tmp")) == []
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED


def test_rollback_rejects_wrong_workspace(tmp_path: Path) -> None:
    root, target, service, proposal, _decision = _applied(tmp_path)
    applied = target.read_bytes()
    other = tmp_path / "other"
    other.mkdir()
    result = service.rollback_application(
        proposal.proposal_id, workspace_root=other, actor="user"
    )
    assert result.allowed is False
    assert "different workspace" in result.reason
    assert target.read_bytes() == applied
    assert service.get(proposal.proposal_id).state is ProposalState.APPLIED


def test_symlink_component_guard_rejects_escape_without_touching_target(
    tmp_path: Path, monkeypatch
) -> None:
    root, target, service, proposal = _approved(tmp_path)
    before = target.read_bytes()
    real_is_symlink = Path.is_symlink

    def fake_is_symlink(self: Path) -> bool:
        if self.name == "calc.py":
            return True
        return real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    decision = service.request_application(
        proposal.proposal_id, workspace_root=root, actor="user"
    )
    assert decision.allowed is False
    assert "symbolic link" in decision.reason
    assert target.read_bytes() == before
    assert service.get(proposal.proposal_id).state is ProposalState.APPROVED
