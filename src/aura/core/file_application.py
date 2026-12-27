"""Journaled file application, backup, verification, and rollback.

The model may propose changes, but only an explicit user Review -> Approve ->
Apply sequence can reach this module. Application writes one file through an
atomic same-directory replacement after a verified backup exists, and records
every phase in an application-managed journal under the app data directory.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from aura.core.agent_capabilities import (
    USER_ACTOR,
    AgentCapability,
)
from aura.core.change_proposals import (
    ApplicationDecision,
    ChangeProposal,
    ChangeProposalService,
    ProposalError,
    ProposalPathError,
    ProposalState,
    StaleProposalError,
    WorkspaceMismatchError,
    _normalize_newlines,
    _sha256_path,
    _sha256_text,
    resolve_proposal_path,
)
from aura.services.agent_coordinator import FileLockConflict

_APPLICATION_PHASES = {"prepared", "replacing", "rolling_back"}


class FileApplicationError(ProposalError):
    """Base error for the Stage 06.2 file application subsystem."""


class ApplicationDenied(FileApplicationError):
    pass


class BackupError(FileApplicationError):
    pass


class AtomicWriteError(FileApplicationError):
    pass


class VerificationError(FileApplicationError):
    pass


class RollbackError(FileApplicationError):
    pass


class RollbackConflict(RollbackError):
    pass


class ApplicationRecoveryError(FileApplicationError):
    pass


@dataclass
class BackupRecord:
    backup_id: str
    proposal_id: str
    workspace_id: str
    workspace_root: str
    file_path: str
    original_hash: str
    backup_hash: str
    backup_size: int
    backup_path: str
    original_mode: int
    created_at: float
    status: str = "available"
    transaction_id: str = ""
    change_set_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ApplicationRecord:
    application_id: str
    proposal_id: str
    workspace_id: str
    workspace_root: str
    file_path: str
    original_hash: str
    proposed_hash: str
    applied_hash: str
    applied_raw_hash: str
    backup_id: str
    backup_path: str
    backup_hash: str
    original_mode: int
    phase: str
    application_status: str
    created_at: float
    updated_at: float
    applied_at: float = 0.0
    verified_at: float = 0.0
    rolled_back_at: float = 0.0
    verification_status: str = "not_verified"
    verification_details: str = ""
    project_checks_status: str = "not_run"
    rollback_status: str = "not_rolled_back"
    recovery_status: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ApplicationRecord:
        fields = cls.__dataclass_fields__
        return cls(**{key: value for key, value in data.items() if key in fields})


@dataclass
class RecoveryResult:
    application_id: str
    proposal_id: str
    classification: str
    reason: str
    phase: str = ""
    record: ApplicationRecord | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "application_id": self.application_id,
            "proposal_id": self.proposal_id,
            "classification": self.classification,
            "reason": self.reason,
            "phase": self.phase,
        }


class TransactionState(StrEnum):
    PREPARING = "preparing"
    PREPARED = "prepared"
    APPLYING = "applying"
    COMMITTED = "committed"
    ROLLING_BACK = "rolling_back"
    ROLLED_BACK = "rolled_back"
    PARTIAL_FAILURE = "partial_failure"
    MANUAL_RECOVERY_REQUIRED = "manual_recovery_required"
    FAILED = "failed"


@dataclass
class TransactionFileRecord:
    proposal_id: str
    file_path: str
    original_hash: str
    proposed_hash: str
    backup_id: str = ""
    backup_path: str = ""
    backup_hash: str = ""
    original_mode: int = 0
    status: str = "pending"
    applied_hash: str = ""
    error: str = ""
    operation: str = "modify"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TransactionFileRecord:
        fields = cls.__dataclass_fields__
        return cls(**{key: value for key, value in data.items() if key in fields})


@dataclass
class FileTransactionRecord:
    transaction_id: str
    change_set_id: str
    workspace_id: str
    workspace_root: str
    state: str
    files: list[TransactionFileRecord] = field(default_factory=list)
    created_at: float = 0.0
    updated_at: float = 0.0
    started_at: float = 0.0
    finished_at: float = 0.0
    rolled_back_at: float = 0.0
    verification_status: str = "not_verified"
    verification_details: str = ""
    rollback_status: str = "not_rolled_back"
    recovery_status: str = ""
    recovery_classification: str = ""
    partial_failure: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "transaction_id": self.transaction_id,
            "change_set_id": self.change_set_id,
            "workspace_id": self.workspace_id,
            "workspace_root": self.workspace_root,
            "state": self.state,
            "files": [item.to_dict() for item in self.files],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "rolled_back_at": self.rolled_back_at,
            "verification_status": self.verification_status,
            "verification_details": self.verification_details,
            "rollback_status": self.rollback_status,
            "recovery_status": self.recovery_status,
            "recovery_classification": self.recovery_classification,
            "partial_failure": self.partial_failure,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FileTransactionRecord:
        files = [
            TransactionFileRecord.from_dict(item)
            for item in data.get("files", [])
            if isinstance(item, dict)
        ]
        return cls(
            transaction_id=str(data.get("transaction_id", "")),
            change_set_id=str(data.get("change_set_id", "")),
            workspace_id=str(data.get("workspace_id", "")),
            workspace_root=str(data.get("workspace_root", "")),
            state=str(data.get("state", TransactionState.PREPARING.value)),
            files=files,
            created_at=float(data.get("created_at", 0.0)),
            updated_at=float(data.get("updated_at", 0.0)),
            started_at=float(data.get("started_at", 0.0)),
            finished_at=float(data.get("finished_at", 0.0)),
            rolled_back_at=float(data.get("rolled_back_at", 0.0)),
            verification_status=str(data.get("verification_status", "not_verified")),
            verification_details=str(data.get("verification_details", "")),
            rollback_status=str(data.get("rollback_status", "not_rolled_back")),
            recovery_status=str(data.get("recovery_status", "")),
            recovery_classification=str(data.get("recovery_classification", "")),
            partial_failure=bool(data.get("partial_failure", False)),
            error=str(data.get("error", "")),
        )


@dataclass
class TransactionDecision:
    allowed: bool
    reason: str
    transaction_id: str = ""
    change_set_id: str = ""
    status: str = ""
    applied_files: list[str] = field(default_factory=list)
    failed_files: list[str] = field(default_factory=list)
    conflicting_files: list[str] = field(default_factory=list)
    partial_failure: bool = False
    requires_manual_recovery: bool = False
    wrote_file: bool = False


@dataclass
class TransactionRecoveryResult:
    transaction_id: str
    change_set_id: str
    classification: str
    reason: str
    state: str = ""
    files: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "transaction_id": self.transaction_id,
            "change_set_id": self.change_set_id,
            "classification": self.classification,
            "reason": self.reason,
            "state": self.state,
            "files": self.files,
        }


def validate_workspace_target(workspace_root: Path | str, relative_path: str) -> Path:
    root = Path(workspace_root).resolve()
    target = resolve_proposal_path(root, relative_path)
    current = root
    for part in Path(relative_path).parts:
        current = current / part
        if current.is_symlink():
            raise ProposalPathError("Proposal target cannot be a symbolic link")
    if not target.exists() or not target.is_file():
        raise StaleProposalError("Target file is missing")
    return target


def validate_workspace_destination(workspace_root: Path | str, relative_path: str) -> Path:
    """Validate a target path for a brand-new file that must not exist yet."""
    root = Path(workspace_root).resolve()
    target = resolve_proposal_path(root, relative_path)
    current = root
    for part in Path(relative_path).parts:
        current = current / part
        if current.is_symlink():
            raise ProposalPathError("Proposal target cannot be a symbolic link")
    if target.is_dir():
        raise ProposalPathError("Proposal target is a directory")
    if target.exists():
        raise StaleProposalError("Target file already exists")
    return target


def _raw_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _replace_path(source: str | Path, target: str | Path) -> None:
    os.replace(str(source), str(target))


def _fsync_directory(directory: Path) -> None:
    if os.name == "nt":
        return
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temp_path), str(path))
    finally:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass


def _same_volume_same_directory(temp_path: Path, target_path: Path) -> bool:
    try:
        temp_parent = temp_path.resolve().parent
        target_parent = target_path.resolve().parent
    except OSError:
        return False
    if temp_parent != target_parent:
        return False
    if os.name == "nt":
        return os.path.splitdrive(str(temp_path))[0].casefold() == os.path.splitdrive(
            str(target_path)
        )[0].casefold()
    try:
        return os.stat(str(temp_path)).st_dev == os.stat(str(target_path)).st_dev
    except OSError:
        return False


def _encode_like_original(text: str, original_bytes: bytes) -> bytes:
    normalized = _normalize_newlines(text)
    encoding = "utf-8-sig" if original_bytes.startswith(b"\xef\xbb\xbf") else "utf-8"
    if b"\r\n" in original_bytes:
        normalized = normalized.replace("\n", "\r\n")
    return normalized.encode(encoding)


def _write_temp_candidate(target: Path, data: bytes, mode: int) -> Path:
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.kali-apply-", suffix=".tmp", dir=str(target.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_path, stat.S_IMODE(mode))
        except OSError:
            pass
        return temp_path
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_replace_bytes(
    target: Path,
    data: bytes,
    mode: int,
    *,
    expected_normalized_hash: str,
    allow_missing: bool = False,
) -> None:
    if target.is_symlink() or (not target.is_file() and not (allow_missing and not target.exists())):
        raise AtomicWriteError("target is not a regular file")
    temp_path: Path | None = None
    try:
        temp_path = _write_temp_candidate(target, data, mode)
        temp_bytes = temp_path.read_bytes()
        if _raw_sha256(temp_bytes) != _raw_sha256(data):
            raise AtomicWriteError("temporary file content could not be verified")
        temp_text = temp_bytes.decode("utf-8", errors="replace")
        if _sha256_text(temp_text) != expected_normalized_hash:
            raise AtomicWriteError("temporary file does not match the proposed content")
        if not _same_volume_same_directory(temp_path, target):
            raise AtomicWriteError(
                "atomic same-directory replacement cannot be guaranteed on this filesystem"
            )
        _replace_path(temp_path, target)
        temp_path = None
        _fsync_directory(target.parent)
    except AtomicWriteError:
        raise
    except OSError as exc:
        raise AtomicWriteError(f"atomic replacement failed: {exc}") from exc
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


class ApplicationStore:
    """Restricted on-disk backup and journal storage owned by the app."""

    def __init__(self, root: Path | str | None = None) -> None:
        if root is None:
            from aura.core.config import data_dir

            root = data_dir() / "change_applications"
        self.root = Path(root).resolve()
        self.backups_dir = self.root / "backups"
        self.journal_path = self.root / "journal.json"
        self.transactions_path = self.root / "transactions.json"
        self.workflow_path = self.root / "coding_workflow.json"
        self._lock = threading.RLock()
        self._records = self._load()
        self.transactions_journal_incomplete = False
        self._transactions = self._load_transactions()
        self.workflow_load_error = ""
        self._workflow = self._load_workflow()

    def _load(self) -> dict[str, ApplicationRecord]:
        if not self.journal_path.is_file():
            return {}
        try:
            raw = json.loads(self.journal_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        records: dict[str, ApplicationRecord] = {}
        if isinstance(raw, dict):
            items = raw.get("applications", [])
        else:
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                record = ApplicationRecord.from_dict(item)
            except (TypeError, ValueError):
                continue
            records[record.application_id] = record
        return records

    def _persist_locked(self) -> None:
        payload = {
            "version": 1,
            "applications": [record.to_dict() for record in self._records.values()],
        }
        _write_json_atomic(self.journal_path, payload)

    def _load_transactions(self) -> dict[str, FileTransactionRecord]:
        if not self.transactions_path.is_file():
            return {}
        try:
            raw = json.loads(self.transactions_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.transactions_journal_incomplete = True
            return {}
        if not isinstance(raw, dict) or not isinstance(raw.get("transactions"), list):
            self.transactions_journal_incomplete = True
            return {}
        records: dict[str, FileTransactionRecord] = {}
        for item in raw.get("transactions", []):
            if not isinstance(item, dict):
                self.transactions_journal_incomplete = True
                continue
            try:
                record = FileTransactionRecord.from_dict(item)
            except (TypeError, ValueError):
                self.transactions_journal_incomplete = True
                continue
            if not record.transaction_id:
                self.transactions_journal_incomplete = True
                continue
            records[record.transaction_id] = record
        return records

    def _persist_transactions_locked(self) -> None:
        payload = {
            "version": 1,
            "transactions": [record.to_dict() for record in self._transactions.values()],
        }
        _write_json_atomic(self.transactions_path, payload)

    def _load_workflow(self) -> dict[str, Any]:
        if not self.workflow_path.is_file():
            return {"version": 1, "sections": {}}
        try:
            raw = json.loads(self.workflow_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self.workflow_load_error = f"workflow state could not be read: {exc}"
            return {"version": 1, "sections": {}}
        if not isinstance(raw, dict) or raw.get("version") != 1:
            self.workflow_load_error = "workflow state version or shape is incompatible"
            return {"version": 1, "sections": {}}
        sections = raw.get("sections")
        if not isinstance(sections, dict):
            self.workflow_load_error = "workflow state sections are malformed"
            return {"version": 1, "sections": {}}
        return {"version": 1, "sections": dict(sections)}

    def get_workflow_section(self, name: str) -> Any:
        with self._lock:
            payload = self._workflow.get("sections", {}).get(str(name))
            if payload is None:
                return None
            return json.loads(json.dumps(payload))

    def save_workflow_section(self, name: str, payload: Any) -> None:
        with self._lock:
            sections = dict(self._workflow.get("sections", {}))
            sections[str(name)] = json.loads(json.dumps(payload))
            candidate = {"version": 1, "sections": sections}
            _write_json_atomic(self.workflow_path, candidate)
            self._workflow = candidate

    def save_transaction(self, record: FileTransactionRecord) -> None:
        with self._lock:
            record.updated_at = time.time()
            self._transactions[record.transaction_id] = record
            self._persist_transactions_locked()

    def list_transactions(self) -> list[FileTransactionRecord]:
        with self._lock:
            return list(self._transactions.values())

    def get_transaction(self, transaction_id: str) -> FileTransactionRecord | None:
        with self._lock:
            return self._transactions.get(str(transaction_id))

    def find_transaction_for_change_set(
        self, change_set_id: str
    ) -> FileTransactionRecord | None:
        with self._lock:
            matches = [
                record
                for record in self._transactions.values()
                if record.change_set_id == str(change_set_id)
            ]
        if not matches:
            return None
        matches.sort(key=lambda record: record.created_at, reverse=True)
        return matches[0]

    def save_record(self, record: ApplicationRecord) -> None:
        with self._lock:
            record.updated_at = time.time()
            self._records[record.application_id] = record
            self._persist_locked()

    def list_records(self) -> list[ApplicationRecord]:
        with self._lock:
            return list(self._records.values())

    def get_record(self, application_id: str) -> ApplicationRecord | None:
        with self._lock:
            return self._records.get(str(application_id))

    def find_record(
        self,
        proposal_id: str,
        *,
        application_status: str | None = None,
        phase: str | None = None,
    ) -> ApplicationRecord | None:
        with self._lock:
            matches = [
                record
                for record in self._records.values()
                if record.proposal_id == str(proposal_id)
                and (application_status is None or record.application_status == application_status)
                and (phase is None or record.phase == phase)
            ]
        if not matches:
            return None
        matches.sort(key=lambda record: record.created_at, reverse=True)
        return matches[0]

    def create_backup(
        self,
        proposal: ChangeProposal,
        original_bytes: bytes,
        original_mode: int,
    ) -> BackupRecord:
        return self.create_backup_for(
            proposal_id=proposal.proposal_id,
            workspace_id=proposal.workspace_id,
            workspace_root=proposal.workspace_root,
            file_path=proposal.file_path,
            original_hash=proposal.original_hash,
            original_bytes=original_bytes,
            original_mode=original_mode,
        )

    def create_backup_for(
        self,
        *,
        proposal_id: str,
        workspace_id: str,
        workspace_root: str,
        file_path: str,
        original_hash: str,
        original_bytes: bytes,
        original_mode: int,
        transaction_id: str = "",
        change_set_id: str = "",
    ) -> BackupRecord:
        with self._lock:
            backup_id = f"bak_{uuid.uuid4().hex[:16]}"
            self.backups_dir.mkdir(parents=True, exist_ok=True)
            backup_dir = self.backups_dir / backup_id
            if backup_dir.exists():
                raise BackupError("backup identifier collision; refusing to overwrite")
            backup_dir.mkdir(parents=True, exist_ok=False)
            backup_path = backup_dir / "original.bin"
            metadata_path = backup_dir / "metadata.json"
            try:
                if backup_path.exists():
                    raise BackupError("backup target already exists; refusing to overwrite")
                with backup_path.open("xb") as handle:
                    handle.write(original_bytes)
                    handle.flush()
                    os.fsync(handle.fileno())
                stored = backup_path.read_bytes()
                backup_hash = _raw_sha256(stored)
                if stored != original_bytes or backup_hash != _raw_sha256(original_bytes):
                    raise BackupError("backup integrity verification failed")
                if _sha256_text(stored.decode("utf-8", errors="replace")) != original_hash:
                    raise BackupError("backup content does not match the proposal original")
                record = BackupRecord(
                    backup_id=backup_id,
                    proposal_id=proposal_id,
                    workspace_id=workspace_id,
                    workspace_root=workspace_root,
                    file_path=file_path,
                    original_hash=original_hash,
                    backup_hash=backup_hash,
                    backup_size=len(stored),
                    backup_path=str(backup_path),
                    original_mode=int(original_mode),
                    created_at=time.time(),
                    transaction_id=transaction_id,
                    change_set_id=change_set_id,
                )
                _write_json_atomic(metadata_path, record.to_dict())
                return record
            except BackupError:
                shutil.rmtree(backup_dir, ignore_errors=True)
                raise
            except OSError as exc:
                shutil.rmtree(backup_dir, ignore_errors=True)
                raise BackupError(f"failed to create recoverable backup: {exc}") from exc

    def verify_backup_path(self, backup_path: str | Path, expected_hash: str) -> bool:
        try:
            path = Path(backup_path).resolve()
            path.relative_to(self.backups_dir.resolve())
        except (OSError, ValueError):
            return False
        if not path.is_file():
            return False
        try:
            return _raw_sha256(path.read_bytes()) == expected_hash
        except OSError:
            return False

    def verify_backup(self, record: BackupRecord) -> bool:
        return self.verify_backup_path(record.backup_path, record.backup_hash)


class FileApplicationService:
    """Validated atomic replacement with backups, verification, and rollback."""

    def __init__(
        self,
        service: ChangeProposalService,
        *,
        application_root: Path | str | None = None,
        progress_callback: Callable[[str, str, dict[str, Any]], Any] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.service = service
        self.store = ApplicationStore(application_root)
        self.clock = clock or time.time
        self._progress_callback = progress_callback
        self._closed = False
        self._operation_lock = threading.RLock()
        self._in_flight: set[str] = set()
        self._cancelled: set[str] = set()

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True

    def set_progress_callback(
        self, callback: Callable[[str, str, dict[str, Any]], Any] | None
    ) -> None:
        self._progress_callback = callback

    def cancel_application(self, proposal_id: str) -> None:
        self._cancelled.add(str(proposal_id))

    def _progress(self, event: str, proposal_id: str, metadata: dict[str, Any]) -> None:
        callback = self._progress_callback
        if callback is None:
            return
        try:
            callback(event, str(proposal_id), metadata)
        except Exception:
            pass

    def _audit(
        self,
        event: str,
        proposal: ChangeProposal | None,
        *,
        reason: str = "",
        allowed: bool | None = None,
        metadata: dict[str, Any] | None = None,
        proposal_id: str | None = None,
        workspace_id: str | None = None,
        file_path: str | None = None,
    ) -> dict[str, Any]:
        return self.service._audit(
            event,
            proposal,
            reason=reason,
            allowed=allowed,
            metadata=metadata,
            proposal_id=proposal_id,
            workspace_id=workspace_id,
            file_path=file_path,
        )

    def _deny(
        self,
        proposal: ChangeProposal | None,
        proposal_id: str,
        reason: str,
        *,
        status: str = "denied",
        conflict: bool = False,
    ) -> ApplicationDecision:
        if conflict:
            self._audit(
                "conflict_detected",
                proposal,
                reason=reason,
                allowed=False,
                metadata={"conflict": status},
                proposal_id=proposal_id,
            )
        self._audit(
            "application_denied",
            proposal,
            reason=reason,
            allowed=False,
            proposal_id=proposal_id,
        )
        self._audit(
            "application_failed",
            proposal,
            reason=reason,
            allowed=False,
            metadata={"status": status},
            proposal_id=proposal_id,
        )
        if proposal is not None:
            proposal.last_error = reason
        return ApplicationDecision(str(proposal_id), False, reason, status=status)

    def _validate_live_target(
        self, proposal: ChangeProposal, workspace_root: Path | str | None
    ) -> Path:
        if workspace_root is not None:
            current = str(Path(workspace_root).resolve())
            if current != proposal.workspace_id:
                raise WorkspaceMismatchError("Proposal belongs to a different workspace")
        root = Path(proposal.workspace_root).resolve()
        target = resolve_proposal_path(root, proposal.file_path)
        current = root
        for part in Path(proposal.file_path).parts:
            current = current / part
            if current.is_symlink():
                raise ProposalPathError("Proposal target cannot be a symbolic link")
        if not target.exists() or not target.is_file():
            raise StaleProposalError("Target file is missing")
        return target

    def _ensure_managed_backup_location(self, workspace_root: Path) -> None:
        workspace = workspace_root.resolve()
        backup_root = self.store.root.resolve()
        try:
            backup_root.relative_to(workspace)
        except ValueError:
            return
        raise BackupError(
            "application backups must be stored outside the active workspace"
        )

    def _acquire_coordinator_lock(
        self, proposal: ChangeProposal, target: Path
    ) -> bool:
        coordinator = self.service.coordinator
        if coordinator is None:
            return False
        owner = coordinator.lock_owner(str(target), cwd=proposal.workspace_root)
        if owner not in (None, proposal.proposal_id):
            raise ProposalError(
                f"target file is locked by another operation: {owner}"
            )
        try:
            coordinator.lock_files(
                proposal.proposal_id, [str(target)], cwd=proposal.workspace_root
            )
        except FileLockConflict as exc:
            raise ProposalError(str(exc)) from exc
        return True

    def _release_coordinator_lock(
        self, proposal: ChangeProposal, target: Path, acquired: bool
    ) -> None:
        if not acquired:
            return
        coordinator = self.service.coordinator
        if coordinator is None:
            return
        try:
            coordinator.unlock_files(
                proposal.proposal_id, [str(target)], cwd=proposal.workspace_root
            )
        except Exception:
            pass

    def _new_record(
        self,
        proposal: ChangeProposal,
        backup: BackupRecord,
    ) -> ApplicationRecord:
        now = self.clock()
        return ApplicationRecord(
            application_id=f"app_{uuid.uuid4().hex[:16]}",
            proposal_id=proposal.proposal_id,
            workspace_id=proposal.workspace_id,
            workspace_root=proposal.workspace_root,
            file_path=proposal.file_path,
            original_hash=proposal.original_hash,
            proposed_hash=proposal.proposed_hash,
            applied_hash="",
            applied_raw_hash="",
            backup_id=backup.backup_id,
            backup_path=backup.backup_path,
            backup_hash=backup.backup_hash,
            original_mode=backup.original_mode,
            phase="prepared",
            application_status="prepared",
            created_at=now,
            updated_at=now,
        )

    def apply(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
        dirty_buffer_checker: Callable[[str], bool] | None = None,
    ) -> ApplicationDecision:
        service = self.service
        proposal = service.get(proposal_id)
        self._audit(
            "application_boundary_requested",
            proposal,
            reason=f"requested by {actor}",
            proposal_id=str(proposal_id),
        )
        self._audit(
            "application_requested",
            proposal,
            reason=f"requested by {actor}",
            allowed=None,
            metadata={"actor": actor},
            proposal_id=str(proposal_id),
        )
        if self._closed or service.closed:
            return self._deny(proposal, str(proposal_id), "application boundary is closed")
        if proposal is None:
            return self._deny(None, str(proposal_id), "unknown proposal")
        with self._operation_lock:
            self._cancelled.discard(str(proposal_id))
            if str(proposal_id) in self._in_flight:
                return self._deny(
                    proposal, str(proposal_id), "duplicate application request", status="duplicate"
                )
            self._in_flight.add(str(proposal_id))
            try:
                return self._apply_locked(
                    proposal,
                    workspace_root=workspace_root,
                    actor=actor,
                    dirty_buffer_checker=dirty_buffer_checker,
                )
            finally:
                self._in_flight.discard(str(proposal_id))

    def _apply_locked(
        self,
        proposal: ChangeProposal,
        *,
        workspace_root: Path | str,
        actor: str,
        dirty_buffer_checker: Callable[[str], bool] | None,
    ) -> ApplicationDecision:
        service = self.service
        proposal_id = proposal.proposal_id
        applied_record = self.store.find_record(proposal_id, application_status="applied")
        if proposal.state in {
            ProposalState.APPLIED,
            ProposalState.VERIFIED,
            ProposalState.ROLLED_BACK,
        } or applied_record is not None:
            return self._deny(
                proposal, proposal_id, "duplicate application request", status="duplicate"
            )
        if actor != USER_ACTOR:
            return self._deny(
                proposal,
                proposal_id,
                "application requires a fresh explicit user action",
                status="permission_denied",
            )
        if proposal.state is not ProposalState.APPROVED:
            return self._deny(
                proposal,
                proposal_id,
                f"proposal is not approved (state={proposal.state.value})",
                status="invalid_state",
            )
        if not service.permissions.can_execute(
            AgentCapability.APPLY_APPROVED_CHANGE,
            actor=actor,
            proposal_state=proposal.state.value,
        ):
            return self._deny(
                proposal, proposal_id, "apply capability is not permitted", status="permission_denied"
            )
        try:
            service._ensure_workspace(proposal, workspace_root)
            service._ensure_fresh(proposal)
            target = self._validate_live_target(proposal, workspace_root)
        except ProposalError as exc:
            return self._deny(proposal, proposal_id, str(exc), status="invalid")
        if dirty_buffer_checker is not None:
            try:
                dirty = bool(dirty_buffer_checker(str(target)))
            except Exception:
                dirty = True
            if dirty:
                return self._deny(
                    proposal,
                    proposal_id,
                    "unsaved editor buffer must be resolved before applying",
                    status="unsaved_buffer",
                    conflict=True,
                )
        try:
            service._ensure_target_unchanged(proposal)
        except StaleProposalError as exc:
            return self._deny(
                proposal, proposal_id, str(exc), status="stale", conflict=True
            )
        except ProposalError as exc:
            return self._deny(proposal, proposal_id, str(exc), status="stale")
        try:
            self._ensure_managed_backup_location(Path(proposal.workspace_root))
        except BackupError as exc:
            return self._deny(proposal, proposal_id, str(exc), status="backup_failed")
        try:
            coord_locked = self._acquire_coordinator_lock(proposal, target)
        except ProposalError as exc:
            return self._deny(
                proposal, proposal_id, str(exc), status="conflict", conflict=True
            )
        record: ApplicationRecord | None = None
        try:
            try:
                original_bytes = target.read_bytes()
                original_mode = target.stat().st_mode
                if _sha256_path(target) != proposal.original_hash:
                    raise StaleProposalError("Target file changed after approval")
            except OSError as exc:
                return self._deny(
                    proposal, proposal_id, f"cannot read target file: {exc}", status="invalid"
                )
            except StaleProposalError as exc:
                service._invalidate_locked(proposal, str(exc))
                return self._deny(
                    proposal, proposal_id, str(exc), status="stale", conflict=True
                )
            try:
                backup = self.store.create_backup(proposal, original_bytes, original_mode)
                if not self.store.verify_backup(backup):
                    raise BackupError("backup integrity verification failed")
            except BackupError as exc:
                return self._deny(proposal, proposal_id, str(exc), status="backup_failed")
            self._audit(
                "backup_created",
                proposal,
                reason="recoverable backup created and verified",
                allowed=True,
                metadata={
                    "backup_id": backup.backup_id,
                    "original_hash": proposal.original_hash,
                    "proposed_hash": proposal.proposed_hash,
                },
            )
            record = self._new_record(proposal, backup)
            self.store.save_record(record)
            self._progress("backup_created", proposal_id, {"backup_id": backup.backup_id})
            if str(proposal_id) in self._cancelled:
                record.phase = "cancelled"
                record.application_status = "failed"
                record.error = "application cancelled before replacement"
                self.store.save_record(record)
                return self._deny(
                    proposal, proposal_id, record.error, status="cancelled"
                )
            try:
                service._ensure_workspace(proposal, workspace_root)
                live_target = self._validate_live_target(proposal, workspace_root)
                if _sha256_path(live_target) != proposal.original_hash:
                    raise StaleProposalError(
                        "Target file changed while the application was being prepared"
                    )
            except ProposalError as exc:
                record.phase = "failed"
                record.application_status = "failed"
                record.error = str(exc)
                self.store.save_record(record)
                if isinstance(exc, StaleProposalError) and not proposal.terminal:
                    service._invalidate_locked(proposal, str(exc))
                return self._deny(
                    proposal, proposal_id, str(exc), status="stale", conflict=True
                )
            record.phase = "replacing"
            record.updated_at = self.clock()
            self.store.save_record(record)
            self._audit(
                "application_started",
                proposal,
                reason="atomic replacement started",
                allowed=True,
                metadata={
                    "application_id": record.application_id,
                    "backup_id": backup.backup_id,
                },
            )
            self._progress(
                "application_started",
                proposal_id,
                {"application_id": record.application_id},
            )
            proposed_bytes = _encode_like_original(proposal.proposed_content, original_bytes)
            try:
                _atomic_replace_bytes(
                    live_target,
                    proposed_bytes,
                    original_mode,
                    expected_normalized_hash=proposal.proposed_hash,
                )
            except AtomicWriteError as exc:
                record.phase = "failed"
                record.application_status = "failed"
                record.error = str(exc)
                self.store.save_record(record)
                self._audit(
                    "application_failed",
                    proposal,
                    reason=str(exc),
                    allowed=False,
                    metadata={"application_id": record.application_id},
                )
                proposal.last_error = str(exc)
                return ApplicationDecision(
                    proposal_id,
                    False,
                    str(exc),
                    application_id=record.application_id,
                    backup_id=backup.backup_id,
                    status="failed",
                )
            record.phase = "applied"
            record.application_status = "applied"
            record.applied_hash = proposal.proposed_hash
            record.applied_raw_hash = _raw_sha256(proposed_bytes)
            record.applied_at = self.clock()
            self.store.save_record(record)
            with service._lock:
                service._transition(
                    proposal, ProposalState.APPLIED, reason="approved change applied atomically"
                )
                proposal.application_requested = True
                proposal.application_status = "applied"
                proposal.application_id = record.application_id
                proposal.backup_id = backup.backup_id
                proposal.applied_hash = proposal.proposed_hash
                proposal.application_time = record.applied_at
                proposal.verification_status = "not_verified"
                proposal.last_error = ""
            self._audit(
                "application_succeeded",
                proposal,
                reason="approved change applied atomically; verification is a separate action",
                allowed=True,
                metadata={
                    "application_id": record.application_id,
                    "backup_id": backup.backup_id,
                    "applied_hash": proposal.proposed_hash,
                },
            )
            self._progress(
                "application_applied",
                proposal_id,
                {"application_id": record.application_id},
            )
            return ApplicationDecision(
                proposal_id,
                True,
                "approved change applied; run Verify to validate the resulting file",
                wrote_file=True,
                application_id=record.application_id,
                backup_id=backup.backup_id,
                status="applied",
            )
        finally:
            self._release_coordinator_lock(proposal, target, coord_locked)

    def verify(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> ApplicationDecision:
        service = self.service
        proposal = service.get(proposal_id)
        self._audit(
            "verification_requested",
            proposal,
            reason=f"requested by {actor}",
            proposal_id=str(proposal_id),
        )
        if self._closed or service.closed:
            return self._verification_failure(
                proposal, str(proposal_id), "application service is closed", "incomplete"
            )
        if proposal is None:
            return self._verification_failure(
                None, str(proposal_id), "unknown proposal", "failed"
            )
        with self._operation_lock:
            if actor != USER_ACTOR:
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    "verification requires an explicit user action",
                    "failed",
                )
            if proposal.state is not ProposalState.APPLIED:
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    f"proposal is not awaiting verification (state={proposal.state.value})",
                    "failed",
                )
            if not service.permissions.can_execute(
                AgentCapability.VERIFY_CHANGE,
                actor=actor,
                proposal_state=proposal.state.value,
            ):
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    "verification capability is not permitted",
                    "failed",
                )
            try:
                service._ensure_workspace(proposal, workspace_root)
                target = self._validate_live_target(proposal, workspace_root)
            except StaleProposalError as exc:
                return self._verification_failure(
                    proposal, proposal_id, str(exc), "incomplete"
                )
            except ProposalError as exc:
                return self._verification_failure(
                    proposal, proposal_id, str(exc), "failed"
                )
            record = self.store.find_record(proposal_id, application_status="applied")
            try:
                actual_hash = _sha256_path(target)
            except OSError as exc:
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    f"could not re-read the applied file: {exc}",
                    "incomplete",
                )
            content_ok = actual_hash == proposal.proposed_hash
            record_ok = (
                record is not None
                and record.proposal_id == proposal.proposal_id
                and record.workspace_id == proposal.workspace_id
                and record.file_path == proposal.file_path
                and record.applied_hash == proposal.proposed_hash
            )
            backup_ok = bool(record is not None and self.store.verify_backup_path(
                record.backup_path, record.backup_hash
            ))
            if not content_ok:
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    "applied file content does not match the approved proposal",
                    "failed",
                    record=record,
                    mark_failed=True,
                )
            if record is None or not record_ok:
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    "application journal record is missing or inconsistent",
                    "failed",
                    record=record,
                )
            if not backup_ok:
                return self._verification_failure(
                    proposal,
                    proposal_id,
                    "application backup is missing or corrupted",
                    "failed",
                    record=record,
                )
            now = self.clock()
            proposal.verification_status = "verified"
            proposal.verification_details = (
                "content hash, workspace containment, journal record, and backup verified"
            )
            proposal.project_checks_status = "not_run"
            proposal.verified_at = now
            proposal.last_error = ""
            with service._lock:
                service._transition(
                    proposal, ProposalState.VERIFIED, reason="post-application verification passed"
                )
            record.phase = "verified"
            record.verification_status = "verified"
            record.verification_details = proposal.verification_details
            record.project_checks_status = "not_run"
            record.verified_at = now
            self.store.save_record(record)
            service._release_locks(proposal)
            self._audit(
                "content_verified",
                proposal,
                reason="applied content matches the approved proposal",
                allowed=True,
                metadata={
                    "application_id": record.application_id,
                    "backup_id": record.backup_id,
                    "applied_hash": actual_hash,
                    "verification_status": "verified",
                },
            )
            self._audit(
                "verification_succeeded",
                proposal,
                reason="required verification checks passed",
                allowed=True,
                metadata={"verification_status": "verified"},
            )
            self._progress(
                "verification_succeeded",
                proposal_id,
                {"application_id": record.application_id},
            )
            return ApplicationDecision(
                proposal_id,
                True,
                "content, containment, journal record, and backup verification passed",
                application_id=record.application_id,
                backup_id=record.backup_id,
                status="verified",
            )

    def _verification_failure(
        self,
        proposal: ChangeProposal | None,
        proposal_id: str,
        reason: str,
        status: str,
        *,
        record: ApplicationRecord | None = None,
        mark_failed: bool = False,
    ) -> ApplicationDecision:
        if proposal is not None:
            proposal.verification_status = status
            proposal.verification_details = reason
            proposal.last_error = reason
            if mark_failed and proposal.state is ProposalState.APPLIED:
                with self.service._lock:
                    self.service._transition(
                        proposal, ProposalState.FAILED, reason=reason
                    )
        if record is not None:
            record.verification_status = status
            record.verification_details = reason
            record.error = reason
            if mark_failed:
                record.phase = "verification_failed"
            self.store.save_record(record)
        self._audit(
            "verification_failed",
            proposal,
            reason=reason,
            allowed=False,
            metadata={"verification_status": status},
            proposal_id=proposal_id,
        )
        return ApplicationDecision(proposal_id, False, reason, status=status)

    def rollback(
        self,
        proposal_id: str,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> ApplicationDecision:
        service = self.service
        proposal = service.get(proposal_id)
        self._audit(
            "rollback_requested",
            proposal,
            reason=f"requested by {actor}",
            proposal_id=str(proposal_id),
        )
        if self._closed or service.closed:
            return self._rollback_failure(
                proposal, str(proposal_id), "application service is closed", "failed"
            )
        if proposal is None:
            return self._rollback_failure(
                None, str(proposal_id), "unknown proposal", "failed"
            )
        with self._operation_lock:
            if actor != USER_ACTOR:
                return self._rollback_failure(
                    proposal,
                    proposal_id,
                    "rollback requires an explicit user action",
                    "permission_denied",
                )
            if proposal.state is ProposalState.ROLLED_BACK or proposal.rollback_status == "rolled_back":
                return self._rollback_failure(
                    proposal, proposal_id, "proposal was already rolled back", "duplicate"
                )
            if proposal.state not in {
                ProposalState.APPLIED,
                ProposalState.VERIFIED,
                ProposalState.FAILED,
            }:
                return self._rollback_failure(
                    proposal,
                    proposal_id,
                    f"proposal has no applied change to roll back (state={proposal.state.value})",
                    "invalid_state",
                )
            if not service.permissions.can_execute(
                AgentCapability.ROLLBACK_CHANGE,
                actor=actor,
                proposal_state=proposal.state.value,
            ):
                return self._rollback_failure(
                    proposal,
                    proposal_id,
                    "rollback capability is not permitted",
                    "permission_denied",
                )
            record = self.store.find_record(proposal_id, application_status="applied")
            if record is None:
                return self._rollback_failure(
                    proposal, proposal_id, "no applied application record exists", "failed"
                )
            try:
                service._ensure_workspace(proposal, workspace_root)
                target = self._validate_live_target(proposal, workspace_root)
            except ProposalError as exc:
                return self._rollback_failure(
                    proposal, proposal_id, str(exc), "invalid", record=record
                )
            try:
                coord_locked = self._acquire_coordinator_lock(proposal, target)
            except ProposalError as exc:
                return self._rollback_failure(
                    proposal, proposal_id, str(exc), "conflict", record=record, conflict=True
                )
            try:
                if not self.store.verify_backup_path(record.backup_path, record.backup_hash):
                    return self._rollback_failure(
                        proposal,
                        proposal_id,
                        "backup is missing or corrupted; refusing to restore",
                        "failed",
                        record=record,
                    )
                try:
                    backup_bytes = Path(record.backup_path).read_bytes()
                    current_hash = _sha256_path(target)
                except OSError as exc:
                    return self._rollback_failure(
                        proposal,
                        proposal_id,
                        f"could not read target or backup: {exc}",
                        "failed",
                        record=record,
                    )
                expected_hash = record.applied_hash or proposal.proposed_hash
                if current_hash != expected_hash:
                    if proposal.state is not ProposalState.FAILED:
                        pass
                    proposal.rollback_status = "conflict"
                    record.rollback_status = "conflict"
                    record.error = (
                        "target changed after application; rollback would overwrite user edits"
                    )
                    self.store.save_record(record)
                    self._audit(
                        "conflict_detected",
                        proposal,
                        reason=record.error,
                        allowed=False,
                        metadata={"conflict": "rollback_target_changed"},
                    )
                    self._audit(
                        "rollback_failed",
                        proposal,
                        reason=record.error,
                        allowed=False,
                        metadata={"rollback_status": "conflict"},
                    )
                    proposal.last_error = record.error
                    return ApplicationDecision(
                        proposal_id,
                        False,
                        record.error,
                        application_id=record.application_id,
                        backup_id=record.backup_id,
                        status="conflict",
                    )
                record.phase = "rolling_back"
                record.rollback_status = "rolling_back"
                self.store.save_record(record)
                self._audit(
                    "rollback_started",
                    proposal,
                    reason="atomic restore from verified backup started",
                    allowed=True,
                    metadata={
                        "application_id": record.application_id,
                        "backup_id": record.backup_id,
                    },
                )
                self._progress(
                    "rollback_started",
                    proposal_id,
                    {"application_id": record.application_id},
                )
                try:
                    _atomic_replace_bytes(
                        target,
                        backup_bytes,
                        record.original_mode,
                        expected_normalized_hash=proposal.original_hash,
                    )
                except AtomicWriteError as exc:
                    return self._rollback_failure(
                        proposal,
                        proposal_id,
                        str(exc),
                        "failed",
                        record=record,
                    )
                try:
                    restored_normalized = _sha256_path(target)
                    restored_raw = _raw_sha256(target.read_bytes())
                except OSError as exc:
                    record.phase = "recovery_required"
                    record.rollback_status = "failed"
                    record.recovery_status = "manual_required"
                    record.error = f"restored file could not be verified: {exc}"
                    self.store.save_record(record)
                    self._audit(
                        "rollback_failed",
                        proposal,
                        reason=record.error,
                        allowed=False,
                        metadata={"rollback_status": "failed"},
                    )
                    self._audit(
                        "recovery_required",
                        proposal,
                        reason=record.error,
                        allowed=False,
                    )
                    proposal.last_error = record.error
                    return ApplicationDecision(
                        proposal_id,
                        False,
                        record.error,
                        application_id=record.application_id,
                        backup_id=record.backup_id,
                        status="recovery_required",
                    )
                if (
                    restored_normalized != proposal.original_hash
                    or restored_raw != record.backup_hash
                ):
                    record.phase = "recovery_required"
                    record.rollback_status = "failed"
                    record.recovery_status = "manual_required"
                    record.error = "restored file did not match the backup"
                    self.store.save_record(record)
                    self._audit(
                        "rollback_failed",
                        proposal,
                        reason=record.error,
                        allowed=False,
                        metadata={"rollback_status": "failed"},
                    )
                    self._audit(
                        "recovery_required",
                        proposal,
                        reason=record.error,
                        allowed=False,
                    )
                    proposal.last_error = record.error
                    return ApplicationDecision(
                        proposal_id,
                        False,
                        record.error,
                        application_id=record.application_id,
                        backup_id=record.backup_id,
                        status="recovery_required",
                    )
                now = self.clock()
                record.phase = "rolled_back"
                record.rollback_status = "rolled_back"
                record.rolled_back_at = now
                record.recovery_status = ""
                record.error = ""
                self.store.save_record(record)
                with service._lock:
                    service._transition(
                        proposal,
                        ProposalState.ROLLED_BACK,
                        reason="explicit user rollback restored the verified backup",
                    )
                    proposal.rollback_status = "rolled_back"
                    proposal.application_status = "rolled_back"
                    proposal.rolled_back_at = now
                    proposal.last_error = ""
                service._release_locks(proposal)
                self._audit(
                    "rollback_succeeded",
                    proposal,
                    reason="verified backup restored atomically",
                    allowed=True,
                    metadata={
                        "application_id": record.application_id,
                        "backup_id": record.backup_id,
                        "rollback_status": "rolled_back",
                    },
                )
                self._progress(
                    "rollback_succeeded",
                    proposal_id,
                    {"application_id": record.application_id},
                )
                return ApplicationDecision(
                    proposal_id,
                    True,
                    "original file restored from the verified backup",
                    wrote_file=True,
                    application_id=record.application_id,
                    backup_id=record.backup_id,
                    status="rolled_back",
                )
            finally:
                self._release_coordinator_lock(proposal, target, coord_locked)

    def _rollback_failure(
        self,
        proposal: ChangeProposal | None,
        proposal_id: str,
        reason: str,
        status: str,
        *,
        record: ApplicationRecord | None = None,
        audit: bool = True,
        conflict: bool = False,
    ) -> ApplicationDecision:
        if conflict:
            self._audit(
                "conflict_detected",
                proposal,
                reason=reason,
                allowed=False,
                metadata={"conflict": status},
                proposal_id=proposal_id,
            )
        if proposal is not None:
            proposal.rollback_status = status if status in {"conflict", "failed"} else proposal.rollback_status
            proposal.last_error = reason
        if record is not None and status in {"conflict", "failed"}:
            record.rollback_status = status
            record.error = reason
            if record.phase == "rolling_back":
                record.phase = "rollback_failed"
            self.store.save_record(record)
        if audit:
            self._audit(
                "rollback_failed",
                proposal,
                reason=reason,
                allowed=False,
                metadata={"rollback_status": status},
                proposal_id=proposal_id,
            )
        return ApplicationDecision(
            proposal_id,
            False,
            reason,
            application_id=record.application_id if record else "",
            backup_id=record.backup_id if record else "",
            status=status,
        )

    def recover_unfinished(self) -> list[RecoveryResult]:
        results: list[RecoveryResult] = []
        with self._operation_lock:
            for record in self.store.list_records():
                if record.phase not in _APPLICATION_PHASES:
                    continue
                results.append(self._recover_record(record))
        return results

    def _recover_record(self, record: ApplicationRecord) -> RecoveryResult:
        proposal = self.service.get(record.proposal_id)
        target = Path(record.workspace_root) / record.file_path
        try:
            actual_hash = _sha256_path(target)
        except OSError:
            actual_hash = ""
        if record.phase in {"prepared", "replacing"}:
            if actual_hash == record.original_hash:
                record.phase = "failed"
                record.application_status = "failed"
                record.recovery_status = "not_applied"
                record.error = "recovery: change was never applied"
                self.store.save_record(record)
                self._audit(
                    "recovery_completed",
                    proposal,
                    reason="unfinished application was never applied",
                    allowed=False,
                    metadata={
                        "application_id": record.application_id,
                        "recovery_status": "not_applied",
                    },
                    proposal_id=record.proposal_id,
                    workspace_id=record.workspace_id,
                    file_path=record.file_path,
                )
                return RecoveryResult(
                    record.application_id,
                    record.proposal_id,
                    "not_applied",
                    record.error,
                    record.phase,
                    record,
                )
            if actual_hash and actual_hash == record.proposed_hash:
                record.phase = "applied"
                record.application_status = "applied"
                record.applied_hash = record.proposed_hash
                record.applied_at = record.applied_at or self.clock()
                record.recovery_status = "recovered"
                record.error = "recovery: atomic replacement completed before the journal update"
                self.store.save_record(record)
                self._sync_recovered_proposal(proposal, record, "applied")
                self._audit(
                    "recovery_completed",
                    proposal,
                    reason="unfinished application completed successfully",
                    allowed=True,
                    metadata={
                        "application_id": record.application_id,
                        "recovery_status": "recovered",
                    },
                    proposal_id=record.proposal_id,
                    workspace_id=record.workspace_id,
                    file_path=record.file_path,
                )
                return RecoveryResult(
                    record.application_id,
                    record.proposal_id,
                    "applied",
                    record.error,
                    record.phase,
                    record,
                )
            record.phase = "recovery_required"
            record.application_status = "recovery_required"
            record.recovery_status = "manual_required"
            record.error = "recovery: target content matches neither original nor proposed"
            self.store.save_record(record)
            self._audit(
                "recovery_required",
                proposal,
                reason=record.error,
                allowed=False,
                metadata={"application_id": record.application_id},
                proposal_id=record.proposal_id,
                workspace_id=record.workspace_id,
                file_path=record.file_path,
            )
            return RecoveryResult(
                record.application_id,
                record.proposal_id,
                "manual_conflict",
                record.error,
                record.phase,
                record,
            )
        if record.phase == "rolling_back":
            if actual_hash == record.original_hash:
                record.phase = "rolled_back"
                record.application_status = "rolled_back"
                record.rollback_status = "rolled_back"
                record.rolled_back_at = self.clock()
                record.recovery_status = "recovered"
                self.store.save_record(record)
                self._sync_recovered_proposal(proposal, record, "rolled_back")
                self._audit(
                    "recovery_completed",
                    proposal,
                    reason="unfinished rollback completed successfully",
                    allowed=True,
                    metadata={
                        "application_id": record.application_id,
                        "recovery_status": "recovered",
                    },
                    proposal_id=record.proposal_id,
                    workspace_id=record.workspace_id,
                    file_path=record.file_path,
                )
                return RecoveryResult(
                    record.application_id,
                    record.proposal_id,
                    "rolled_back",
                    "rollback completed",
                    record.phase,
                    record,
                )
            if actual_hash and actual_hash == record.applied_hash:
                record.phase = "rollback_failed"
                record.rollback_status = "failed"
                record.recovery_status = "not_applied"
                record.error = "recovery: rollback did not complete; applied content remains intact"
                self.store.save_record(record)
                self._audit(
                    "recovery_completed",
                    proposal,
                    reason=record.error,
                    allowed=False,
                    metadata={
                        "application_id": record.application_id,
                        "recovery_status": "not_applied",
                    },
                    proposal_id=record.proposal_id,
                    workspace_id=record.workspace_id,
                    file_path=record.file_path,
                )
                return RecoveryResult(
                    record.application_id,
                    record.proposal_id,
                    "rollback_not_applied",
                    record.error,
                    record.phase,
                    record,
                )
            record.phase = "recovery_required"
            record.rollback_status = "failed"
            record.recovery_status = "manual_required"
            record.error = "recovery: target content matches neither original nor applied content"
            self.store.save_record(record)
            self._audit(
                "recovery_required",
                proposal,
                reason=record.error,
                allowed=False,
                metadata={"application_id": record.application_id},
                proposal_id=record.proposal_id,
                workspace_id=record.workspace_id,
                file_path=record.file_path,
            )
            return RecoveryResult(
                record.application_id,
                record.proposal_id,
                "manual_conflict",
                record.error,
                record.phase,
                record,
            )
        return RecoveryResult(
            record.application_id,
            record.proposal_id,
            "ignored",
            "already settled",
            record.phase,
            record,
        )

    def _sync_recovered_proposal(
        self,
        proposal: ChangeProposal | None,
        record: ApplicationRecord,
        outcome: str,
    ) -> None:
        if proposal is None:
            return
        with self.service._lock:
            if outcome == "applied" and proposal.state is ProposalState.APPROVED:
                self.service._transition(
                    proposal, ProposalState.APPLIED, reason="recovered completed application"
                )
                proposal.application_status = "applied"
                proposal.application_id = record.application_id
                proposal.backup_id = record.backup_id
                proposal.applied_hash = record.proposed_hash
                proposal.application_time = record.applied_at
            elif outcome == "rolled_back" and proposal.state in {
                ProposalState.APPLIED,
                ProposalState.VERIFIED,
                ProposalState.FAILED,
            }:
                self.service._transition(
                    proposal, ProposalState.ROLLED_BACK, reason="recovered completed rollback"
                )
                proposal.rollback_status = "rolled_back"
                proposal.application_status = "rolled_back"
                proposal.rolled_back_at = record.rolled_back_at


class ChangeSetTransactionEngine:
    """Recoverable multi-file transaction orchestrator over Stage 06.2 primitives."""

    def __init__(
        self,
        *,
        store: ApplicationStore,
        coordinator: Any | None = None,
        permissions: Any | None = None,
        clock: Callable[[], float] | None = None,
        audit_callback: Callable[[str, dict[str, Any]], Any] | None = None,
        progress_callback: Callable[[str, str, dict[str, Any]], Any] | None = None,
    ) -> None:
        self.store = store
        self.coordinator = coordinator
        self.permissions = permissions
        self.clock = clock or time.time
        self._audit_callback = audit_callback
        self._progress_callback = progress_callback
        self._closed = False
        self._operation_lock = threading.RLock()

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True

    def set_progress_callback(
        self, callback: Callable[[str, str, dict[str, Any]], Any] | None
    ) -> None:
        self._progress_callback = callback

    def _audit(
        self,
        event: str,
        *,
        change_set_id: str = "",
        transaction_id: str = "",
        file_path: str = "",
        reason: str = "",
        allowed: bool | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        callback = self._audit_callback
        if callback is None:
            return
        payload: dict[str, Any] = {
            "change_set_id": change_set_id,
            "transaction_id": transaction_id,
            "file_path": file_path,
            "reason": reason,
            "allowed": allowed,
        }
        if metadata:
            payload.update(metadata)
        try:
            callback(event, payload)
        except Exception:
            pass

    def _progress(self, event: str, transaction_id: str, metadata: dict[str, Any]) -> None:
        callback = self._progress_callback
        if callback is None:
            return
        try:
            callback(event, transaction_id, metadata)
        except Exception:
            pass

    @staticmethod
    def _state_value(state: Any) -> str:
        return str(getattr(state, "value", state))

    @staticmethod
    def _included_files(change_set: Any) -> list[Any]:
        return [file for file in change_set.files if getattr(file, "included", True)]

    @staticmethod
    def _file_key(file_path: str) -> str:
        return str(file_path).replace("\\", "/").casefold()

    def _can_execute(
        self, capability: AgentCapability, *, actor: str, state: str
    ) -> bool:
        if actor != USER_ACTOR:
            return False
        if self.permissions is None:
            return True
        return bool(
            self.permissions.can_execute(
                capability, actor=actor, proposal_state=state
            )
        )

    def _deny(
        self,
        change_set: Any,
        *,
        reason: str,
        status: str,
        transaction_id: str = "",
        failed_files: list[str] | None = None,
        conflicting_files: list[str] | None = None,
        requires_manual_recovery: bool = False,
        partial_failure: bool = False,
        wrote_file: bool = False,
    ) -> TransactionDecision:
        self._audit(
            "file_application_failed",
            change_set_id=getattr(change_set, "change_set_id", ""),
            transaction_id=transaction_id,
            reason=reason,
            allowed=False,
            metadata={"status": status},
        )
        return TransactionDecision(
            False,
            reason,
            transaction_id=transaction_id,
            change_set_id=getattr(change_set, "change_set_id", ""),
            status=status,
            failed_files=list(failed_files or []),
            conflicting_files=list(conflicting_files or []),
            partial_failure=partial_failure,
            requires_manual_recovery=requires_manual_recovery,
            wrote_file=wrote_file,
        )

    def _acquire_locks(
        self,
        owner: str,
        targets: list[Path],
        workspace_root: str,
    ) -> bool:
        coordinator = self.coordinator
        if coordinator is None or not targets:
            return False
        normalized = [str(target) for target in targets]
        for path in normalized:
            existing = coordinator.lock_owner(path, cwd=workspace_root)
            if existing not in (None, owner):
                raise ProposalError(f"target file is locked by another operation: {existing}")
        coordinator.lock_files(owner, normalized, cwd=workspace_root)
        return True

    def _release_locks(
        self,
        owner: str,
        targets: list[Path],
        workspace_root: str,
        acquired: bool,
    ) -> None:
        if not acquired or self.coordinator is None:
            return
        try:
            self.coordinator.unlock_files(
                owner, [str(target) for target in targets], cwd=workspace_root
            )
        except Exception:
            pass

    def _validate_live_files(
        self,
        change_set: Any,
        workspace_root: str,
    ) -> tuple[list[Any], dict[str, Path], list[str]]:
        files = self._included_files(change_set)
        targets: dict[str, Path] = {}
        stale: list[str] = []
        for item in files:
            try:
                if str(getattr(item, "operation", "") or "").lower() == "create":
                    target = validate_workspace_destination(workspace_root, item.file_path)
                    targets[item.file_path] = target
                    continue
                target = validate_workspace_target(workspace_root, item.file_path)
                if _sha256_path(target) != item.original_hash:
                    stale.append(item.file_path)
                else:
                    targets[item.file_path] = target
            except (ProposalError, OSError):
                stale.append(item.file_path)
        return files, targets, stale

    def apply(
        self,
        change_set: Any,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
        dirty_buffer_checker: Callable[[str], bool] | None = None,
    ) -> TransactionDecision:
        change_set_id = getattr(change_set, "change_set_id", "")
        self._audit(
            "transaction_requested",
            change_set_id=change_set_id,
            reason=f"requested by {actor}",
            metadata={"actor": actor},
        )
        if self._closed or getattr(change_set, "closed", False):
            return self._deny(change_set, reason="transaction engine is closed", status="closed")
        root = str(Path(workspace_root).resolve())
        if root != str(getattr(change_set, "workspace_id", "")):
            return self._deny(
                change_set, reason="change set belongs to a different workspace", status="workspace_mismatch"
            )
        state = self._state_value(getattr(change_set, "state", ""))
        if state != "approved" or getattr(change_set, "approval_status", "") != "approved":
            return self._deny(
                change_set,
                reason=f"change set is not approved (state={state})",
                status="invalid_state",
            )
        if actor != USER_ACTOR or not self._can_execute(
            AgentCapability.APPLY_APPROVED_CHANGE, actor=actor, state=state
        ):
            return self._deny(
                change_set,
                reason="application requires a fresh explicit user action",
                status="permission_denied",
            )
        if hasattr(change_set, "is_expired") and change_set.is_expired(self.clock()):
            return self._deny(change_set, reason="change set has expired", status="expired")
        files = self._included_files(change_set)
        if not files:
            return self._deny(
                change_set, reason="change set has no included file changes", status="invalid"
            )
        existing = self.store.find_transaction_for_change_set(change_set_id)
        if existing is not None and existing.state != TransactionState.FAILED.value:
            return self._deny(
                change_set,
                reason="duplicate transaction request for this change set",
                status="duplicate",
                transaction_id=existing.transaction_id,
            )
        with self._operation_lock:
            files, targets, stale = self._validate_live_files(change_set, root)
            if stale:
                self._audit(
                    "conflict_detected",
                    change_set_id=change_set_id,
                    reason="one or more target files changed before application",
                    allowed=False,
                    metadata={"conflict": "stale_targets", "stale_files": stale},
                )
                return self._deny(
                    change_set,
                    reason="one or more target files changed before application",
                    status="stale",
                    failed_files=stale,
                    conflicting_files=stale,
                )
            if dirty_buffer_checker is not None:
                dirty: list[str] = []
                for item in files:
                    try:
                        if bool(dirty_buffer_checker(str(targets[item.file_path]))):
                            dirty.append(item.file_path)
                    except Exception:
                        dirty.append(item.file_path)
                if dirty:
                    self._audit(
                        "conflict_detected",
                        change_set_id=change_set_id,
                        reason="unsaved editor buffers must be resolved before applying",
                        allowed=False,
                        metadata={"conflict": "dirty_buffers", "conflicting_files": dirty},
                    )
                    return self._deny(
                        change_set,
                        reason="unsaved editor buffers must be resolved before applying",
                        status="conflict",
                        conflicting_files=dirty,
                    )
            try:
                lock_owner = change_set_id
                locked = self._acquire_locks(
                    lock_owner, list(targets.values()), root
                )
            except ProposalError as exc:
                return self._deny(
                    change_set,
                    reason=str(exc),
                    status="conflict",
                    conflicting_files=[str(exc)],
                )
            transaction_id = f"tx_{uuid.uuid4().hex[:16]}"
            tx = FileTransactionRecord(
                transaction_id=transaction_id,
                change_set_id=change_set_id,
                workspace_id=root,
                workspace_root=root,
                state=TransactionState.PREPARING.value,
                files=[
                    TransactionFileRecord(
                        proposal_id=item.proposal_id,
                        file_path=item.file_path,
                        original_hash=item.original_hash,
                        proposed_hash=item.proposed_hash,
                        operation=str(getattr(item, "operation", "") or "modify").lower(),
                    )
                    for item in files
                ],
                created_at=self.clock(),
            )
            try:
                files, targets, stale = self._validate_live_files(change_set, root)
                if stale:
                    return self._deny(
                        change_set,
                        reason="one or more target files changed while locks were being acquired",
                        status="stale",
                        transaction_id=transaction_id,
                        failed_files=stale,
                        conflicting_files=stale,
                    )
                original_data: dict[str, tuple[bytes, int]] = {}
                try:
                    for item, tx_file in zip(files, tx.files, strict=False):
                        target = targets[item.file_path]
                        if tx_file.operation == "create":
                            original_bytes = b""
                            original_mode = 0o644
                        else:
                            original_bytes = target.read_bytes()
                            original_mode = target.stat().st_mode
                            if _sha256_text(original_bytes.decode("utf-8", errors="replace")) != item.original_hash:
                                raise StaleProposalError(
                                    f"target changed while preparing backups: {item.file_path}"
                                )
                        backup = self.store.create_backup_for(
                            proposal_id=item.proposal_id,
                            workspace_id=change_set.workspace_id,
                            workspace_root=change_set.workspace_root,
                            file_path=item.file_path,
                            original_hash=item.original_hash,
                            original_bytes=original_bytes,
                            original_mode=original_mode,
                            transaction_id=transaction_id,
                            change_set_id=change_set_id,
                        )
                        if not self.store.verify_backup(backup):
                            raise BackupError(
                                f"backup integrity verification failed for {item.file_path}"
                            )
                        original_data[item.file_path] = (original_bytes, original_mode)
                        tx_file.backup_id = backup.backup_id
                        tx_file.backup_path = backup.backup_path
                        tx_file.backup_hash = backup.backup_hash
                        tx_file.original_mode = int(original_mode)
                        tx_file.status = "backup_created"
                        self.store.save_transaction(tx)
                except (BackupError, ProposalError, OSError) as exc:
                    tx.state = TransactionState.FAILED.value
                    tx.error = str(exc)
                    tx.finished_at = self.clock()
                    self.store.save_transaction(tx)
                    return self._deny(
                        change_set,
                        reason=str(exc),
                        status="failed",
                        transaction_id=transaction_id,
                        failed_files=[str(exc)],
                    )
                prepared: list[tuple[TransactionFileRecord, Path, Path]] = []
                try:
                    for item, tx_file in zip(files, tx.files, strict=False):
                        target = targets[item.file_path]
                        original_bytes, original_mode = original_data[item.file_path]
                        proposed_bytes = _encode_like_original(item.proposed_content, original_bytes)
                        if tx_file.operation == "create":
                            target.parent.mkdir(parents=True, exist_ok=True)
                        temp_path = _write_temp_candidate(target, proposed_bytes, original_mode)
                        temp_bytes = temp_path.read_bytes()
                        if _raw_sha256(temp_bytes) != _raw_sha256(proposed_bytes):
                            raise AtomicWriteError(
                                f"temporary content verification failed for {item.file_path}"
                            )
                        if _sha256_text(temp_bytes.decode("utf-8", errors="replace")) != item.proposed_hash:
                            raise AtomicWriteError(
                                f"prepared file does not match the proposal for {item.file_path}"
                            )
                        if not _same_volume_same_directory(temp_path, target):
                            raise AtomicWriteError(
                                f"atomic replacement cannot be guaranteed for {item.file_path}"
                            )
                        prepared.append((tx_file, target, temp_path))
                except (AtomicWriteError, OSError) as exc:
                    for _tx_file, _target, temp_path in prepared:
                        try:
                            temp_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    tx.state = TransactionState.FAILED.value
                    tx.error = str(exc)
                    tx.finished_at = self.clock()
                    self.store.save_transaction(tx)
                    return self._deny(
                        change_set,
                        reason=str(exc),
                        status="failed",
                        transaction_id=transaction_id,
                        failed_files=[str(exc)],
                    )
                tx.state = TransactionState.PREPARED.value
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_prepared",
                    change_set_id=change_set_id,
                    transaction_id=transaction_id,
                    reason="all backups and prepared replacements are ready",
                    allowed=True,
                    metadata={
                        "backups": [
                            {"file_path": tf.file_path, "backup_id": tf.backup_id}
                            for tf in tx.files
                        ]
                    },
                )
                tx.state = TransactionState.APPLYING.value
                tx.started_at = self.clock()
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_started",
                    change_set_id=change_set_id,
                    transaction_id=transaction_id,
                    reason="transaction replacement started",
                    allowed=True,
                )
                self._progress("transaction_started", transaction_id, {"files": len(prepared)})
                applied_files: list[str] = []
                failed_file = ""
                failure_reason = ""
                pending_prepared = list(prepared)
                for index, (tx_file, target, temp_path) in enumerate(prepared):
                    try:
                        current_root = str(Path(workspace_root).resolve())
                        if current_root != change_set.workspace_id:
                            raise WorkspaceMismatchError(
                                "workspace changed during transaction"
                            )
                        if tx_file.operation == "create":
                            if target.exists():
                                raise StaleProposalError(
                                    f"target was created before replacement: {tx_file.file_path}"
                                )
                        else:
                            validate_workspace_target(root, tx_file.file_path)
                            if _sha256_path(target) != tx_file.original_hash:
                                raise StaleProposalError(
                                    f"target changed before replacement: {tx_file.file_path}"
                                )
                        if tx_file.operation == "delete":
                            target.unlink()
                            temp_path.unlink(missing_ok=True)
                        else:
                            _replace_path(temp_path, target)
                        tx_file.status = "applied"
                        tx_file.applied_hash = tx_file.proposed_hash
                        tx_file.error = ""
                        self.store.save_transaction(tx)
                        applied_files.append(tx_file.file_path)
                        self._audit(
                            "file_application_succeeded",
                            change_set_id=change_set_id,
                            transaction_id=transaction_id,
                            file_path=tx_file.file_path,
                            reason="file replacement succeeded",
                            allowed=True,
                            metadata={
                                "applied_hash": tx_file.proposed_hash,
                                "backup_id": tx_file.backup_id,
                            },
                        )
                        self._progress(
                            "file_applied",
                            transaction_id,
                            {
                                "file_path": tx_file.file_path,
                                "index": index,
                                "applied": index + 1,
                                "total": len(prepared),
                            },
                        )
                        pending_prepared = pending_prepared[1:]
                    except (ProposalError, AtomicWriteError, OSError) as exc:
                        failed_file = tx_file.file_path
                        failure_reason = str(exc)
                        tx_file.status = "failed"
                        tx_file.error = failure_reason
                        try:
                            temp_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                        self._audit(
                            "file_application_failed",
                            change_set_id=change_set_id,
                            transaction_id=transaction_id,
                            file_path=failed_file,
                            reason=failure_reason,
                            allowed=False,
                        )
                        self.store.save_transaction(tx)
                        break
                for _tx_file, _target, temp_path in pending_prepared:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                if failed_file:
                    tx.partial_failure = bool(applied_files)
                    tx.error = failure_reason
                    if applied_files:
                        self._audit(
                            "transaction_partial_failure",
                            change_set_id=change_set_id,
                            transaction_id=transaction_id,
                            reason=failure_reason,
                            allowed=False,
                            metadata={
                                "applied_files": applied_files,
                                "failed_file": failed_file,
                            },
                        )
                        restored_ok, conflicts, restored = self._auto_rollback_after_failure(
                            tx, workspace_root=str(workspace_root)
                        )
                        if restored_ok:
                            return TransactionDecision(
                                False,
                                "application failed after partial replacement; all applied files were rolled back",
                                transaction_id=transaction_id,
                                change_set_id=change_set_id,
                                status="rolled_back",
                                applied_files=applied_files,
                                failed_files=[failed_file],
                                partial_failure=True,
                                wrote_file=True,
                            )
                        tx.state = TransactionState.PARTIAL_FAILURE.value
                        tx.rollback_status = "partial"
                        tx.recovery_status = "manual_required"
                        tx.recovery_classification = "some_files_replaced"
                        tx.finished_at = self.clock()
                        self.store.save_transaction(tx)
                        self._audit(
                            "transaction_recovery_required",
                            change_set_id=change_set_id,
                            transaction_id=transaction_id,
                            reason="partial application could not be fully rolled back",
                            allowed=False,
                            metadata={
                                "conflicting_files": conflicts,
                                "restored_files": restored,
                            },
                        )
                        return TransactionDecision(
                            False,
                            "partial application requires manual recovery",
                            transaction_id=transaction_id,
                            change_set_id=change_set_id,
                            status="partial_failure",
                            applied_files=applied_files,
                            failed_files=[failed_file],
                            conflicting_files=conflicts,
                            partial_failure=True,
                            requires_manual_recovery=True,
                            wrote_file=True,
                        )
                    tx.state = TransactionState.FAILED.value
                    tx.finished_at = self.clock()
                    self.store.save_transaction(tx)
                    return TransactionDecision(
                        False,
                        failure_reason or "application failed before any replacement",
                        transaction_id=transaction_id,
                        change_set_id=change_set_id,
                        status="failed",
                        failed_files=[failed_file],
                        partial_failure=False,
                    )
                verification_failures = self._verify_applied_result(
                    tx, files, workspace_root=str(workspace_root)
                )
                if verification_failures:
                    tx.partial_failure = True
                    tx.error = "resulting file verification failed: " + ", ".join(
                        item["file_path"] for item in verification_failures
                    )
                    self._audit(
                        "transaction_partial_failure",
                        change_set_id=change_set_id,
                        transaction_id=transaction_id,
                        reason=tx.error,
                        allowed=False,
                        metadata={"failed_files": [item["file_path"] for item in verification_failures]},
                    )
                    restored_ok, conflicts, restored = self._auto_rollback_after_failure(
                        tx, workspace_root=str(workspace_root)
                    )
                    if restored_ok:
                        return TransactionDecision(
                            False,
                            "resulting file verification failed; all applied files were rolled back",
                            transaction_id=transaction_id,
                            change_set_id=change_set_id,
                            status="rolled_back",
                            applied_files=[item["file_path"] for item in verification_failures],
                            failed_files=[item["file_path"] for item in verification_failures],
                            partial_failure=True,
                            wrote_file=True,
                        )
                    tx.state = TransactionState.PARTIAL_FAILURE.value
                    tx.rollback_status = "partial"
                    tx.recovery_status = "manual_required"
                    tx.recovery_classification = "some_files_replaced"
                    tx.finished_at = self.clock()
                    self.store.save_transaction(tx)
                    self._audit(
                        "transaction_recovery_required",
                        change_set_id=change_set_id,
                        transaction_id=transaction_id,
                        reason="post-replacement verification failed and rollback was incomplete",
                        allowed=False,
                        metadata={"conflicting_files": conflicts, "restored_files": restored},
                    )
                    return TransactionDecision(
                        False,
                        "post-replacement verification failed; manual recovery is required",
                        transaction_id=transaction_id,
                        change_set_id=change_set_id,
                        status="partial_failure",
                        failed_files=[item["file_path"] for item in verification_failures],
                        conflicting_files=conflicts,
                        partial_failure=True,
                        requires_manual_recovery=True,
                        wrote_file=True,
                    )
                for item, tx_file in zip(files, tx.files, strict=False):
                    item.application_status = "applied"
                    item.verification_status = "not_verified"
                    item.validation_status = "valid"
                    tx_file.status = "applied"
                    tx_file.applied_hash = item.proposed_hash
                tx.state = TransactionState.COMMITTED.value
                tx.finished_at = self.clock()
                tx.verification_status = "not_verified"
                tx.rollback_status = "not_rolled_back"
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_committed",
                    change_set_id=change_set_id,
                    transaction_id=transaction_id,
                    reason="all files were replaced and passed post-write content checks",
                    allowed=True,
                    metadata={"file_count": len(files)},
                )
                self._progress(
                    "transaction_committed",
                    transaction_id,
                    {"file_count": len(files)},
                )
                return TransactionDecision(
                    True,
                    "change set applied transactionally; run Verify to validate all files",
                    transaction_id=transaction_id,
                    change_set_id=change_set_id,
                    status="applied",
                    applied_files=[item.file_path for item in files],
                    wrote_file=True,
                )
            finally:
                self._release_locks(lock_owner, list(targets.values()), root, locked)

    def _verify_applied_result(
        self,
        tx: FileTransactionRecord,
        files: list[Any],
        *,
        workspace_root: str,
    ) -> list[dict[str, Any]]:
        failures: list[dict[str, Any]] = []
        for item, tx_file in zip(files, tx.files, strict=False):
            if tx_file.status != "applied":
                failures.append(
                    {"file_path": item.file_path, "reason": "file was not applied"}
                )
                continue
            try:
                operation = str(getattr(item, "operation", "") or "").lower()
                if operation == "delete":
                    if (Path(workspace_root) / item.file_path).exists():
                        failures.append(
                            {"file_path": item.file_path, "reason": "deleted file still exists"}
                        )
                    continue
                target = validate_workspace_target(workspace_root, item.file_path)
                if _sha256_path(target) != item.proposed_hash:
                    failures.append(
                        {"file_path": item.file_path, "reason": "post-write hash mismatch"}
                    )
            except (ProposalError, OSError) as exc:
                failures.append({"file_path": item.file_path, "reason": str(exc)})
        return failures

    def _auto_rollback_after_failure(
        self,
        tx: FileTransactionRecord,
        *,
        workspace_root: str,
    ) -> tuple[bool, list[str], list[str]]:
        self._audit(
            "transaction_rollback_started",
            change_set_id=tx.change_set_id,
            transaction_id=tx.transaction_id,
            reason="automatic rollback after partial application failure",
            allowed=True,
        )
        restored: list[str] = []
        conflicts: list[str] = []
        for tx_file in tx.files:
            target = Path(workspace_root) / tx_file.file_path
            if tx_file.status not in {"applied"}:
                if tx_file.operation == "create":
                    continue
                try:
                    target = validate_workspace_target(workspace_root, tx_file.file_path)
                    actual = _sha256_path(target)
                except (ProposalError, OSError) as exc:
                    tx_file.status = "manual_recovery"
                    tx_file.error = str(exc)
                    conflicts.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                    continue
                if actual != tx_file.original_hash:
                    tx_file.status = "conflict"
                    tx_file.error = "file changed unexpectedly during rollback"
                    conflicts.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                continue
            if tx_file.operation == "create":
                try:
                    if target.exists():
                        target.unlink()
                    tx_file.status = "rolled_back"
                    tx_file.error = ""
                    restored.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                except OSError as exc:
                    tx_file.status = "manual_recovery"
                    tx_file.error = f"rollback failed: {exc}"
                    conflicts.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                continue
            if tx_file.operation == "delete":
                if target.exists():
                    tx_file.status = "conflict"
                    tx_file.error = "target reappeared during rollback"
                    conflicts.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                    continue
                try:
                    backup_bytes = Path(tx_file.backup_path).read_bytes()
                    _atomic_replace_bytes(
                        target,
                        backup_bytes,
                        tx_file.original_mode,
                        expected_normalized_hash=tx_file.original_hash,
                        allow_missing=True,
                    )
                    if _sha256_path(target) != tx_file.original_hash:
                        raise RollbackError("restored content hash mismatch")
                    tx_file.status = "rolled_back"
                    tx_file.error = ""
                    restored.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                except (ProposalError, OSError, RollbackError) as exc:
                    tx_file.status = "manual_recovery"
                    tx_file.error = f"rollback failed: {exc}"
                    conflicts.append(tx_file.file_path)
                    self.store.save_transaction(tx)
                continue
            try:
                target = validate_workspace_target(workspace_root, tx_file.file_path)
                actual = _sha256_path(target)
            except (ProposalError, OSError) as exc:
                tx_file.status = "manual_recovery"
                tx_file.error = str(exc)
                conflicts.append(tx_file.file_path)
                self.store.save_transaction(tx)
                continue
            expected = tx_file.applied_hash or tx_file.proposed_hash
            if actual != expected:
                tx_file.status = "conflict"
                tx_file.error = "target changed since replacement; refusing to overwrite"
                conflicts.append(tx_file.file_path)
                self.store.save_transaction(tx)
                continue
            if not self.store.verify_backup_path(tx_file.backup_path, tx_file.backup_hash):
                tx_file.status = "manual_recovery"
                tx_file.error = "backup is missing or corrupted"
                conflicts.append(tx_file.file_path)
                self.store.save_transaction(tx)
                continue
            try:
                backup_bytes = Path(tx_file.backup_path).read_bytes()
                _atomic_replace_bytes(
                    target,
                    backup_bytes,
                    tx_file.original_mode,
                    expected_normalized_hash=tx_file.original_hash,
                )
                if _sha256_path(target) != tx_file.original_hash:
                    raise RollbackError("restored hash mismatch")
                tx_file.status = "rolled_back"
                tx_file.error = ""
                restored.append(tx_file.file_path)
                self.store.save_transaction(tx)
            except (ProposalError, OSError, RollbackError) as exc:
                tx_file.status = "manual_recovery"
                tx_file.error = f"rollback failed: {exc}"
                conflicts.append(tx_file.file_path)
                self.store.save_transaction(tx)
        all_restored = not conflicts and all(
            tx_file.status != "applied" for tx_file in tx.files
        )
        if all_restored:
            tx.state = TransactionState.ROLLED_BACK.value
            tx.rollback_status = "rolled_back"
            tx.rolled_back_at = self.clock()
            tx.finished_at = self.clock()
            tx.recovery_status = "auto_rollback_completed"
            self.store.save_transaction(tx)
            self._audit(
                "transaction_rollback_succeeded",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason="all applied files were restored after failure",
                allowed=True,
                metadata={"restored_files": restored},
            )
        else:
            tx.rollback_status = "partial" if restored else "failed"
            tx.recovery_status = "manual_required"
            self.store.save_transaction(tx)
            self._audit(
                "transaction_rollback_failed",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason="automatic rollback did not restore every applied file",
                allowed=False,
                metadata={"restored_files": restored, "conflicting_files": conflicts},
            )
        return all_restored, conflicts, restored

    def verify(
        self,
        change_set: Any,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> TransactionDecision:
        change_set_id = getattr(change_set, "change_set_id", "")
        state = self._state_value(getattr(change_set, "state", ""))
        if self._closed:
            return self._deny(change_set, reason="transaction engine is closed", status="closed")
        if state != "applied":
            return self._deny(
                change_set,
                reason=f"change set is not awaiting verification (state={state})",
                status="invalid_state",
            )
        if actor != USER_ACTOR or not self._can_execute(
            AgentCapability.VERIFY_CHANGE, actor=actor, state=state
        ):
            return self._deny(
                change_set,
                reason="verification requires an explicit user action",
                status="permission_denied",
            )
        if str(Path(workspace_root).resolve()) != str(change_set.workspace_id):
            return self._deny(
                change_set, reason="change set belongs to a different workspace", status="workspace_mismatch"
            )
        tx = self.store.find_transaction_for_change_set(change_set_id)
        if tx is None or tx.state != TransactionState.COMMITTED.value:
            return self._deny(
                change_set,
                reason="no committed transaction exists for this change set",
                status="failed",
            )
        files = self._included_files(change_set)
        failed: list[str] = []
        incomplete: list[str] = []
        for item, tx_file in zip(files, tx.files, strict=False):
            if str(getattr(item, "operation", "") or "").lower() == "delete":
                target = Path(workspace_root) / item.file_path
                record_ok = (
                    tx_file.file_path == item.file_path
                    and tx_file.proposed_hash == item.proposed_hash
                    and tx_file.original_hash == item.original_hash
                    and tx_file.applied_hash == item.proposed_hash
                    and tx_file.status in {"applied", "verified"}
                )
                backup_ok = self.store.verify_backup_path(
                    tx_file.backup_path, tx_file.backup_hash
                )
                if target.exists():
                    failed.append(item.file_path)
                    item.verification_status = "failed"
                    item.validation_status = "deleted file still exists"
                    continue
                if not backup_ok or not record_ok:
                    failed.append(item.file_path)
                    item.verification_status = "failed"
                    item.validation_status = (
                        "backup integrity or journal consistency check failed"
                    )
                    continue
                item.verification_status = "verified"
                item.validation_status = "valid"
                item.application_status = "applied"
                tx_file.status = "verified"
                continue
            try:
                target = validate_workspace_target(workspace_root, item.file_path)
                actual = _sha256_path(target)
            except OSError as exc:
                incomplete.append(item.file_path)
                item.verification_status = "incomplete"
                item.validation_status = f"incomplete: {exc}"
                continue
            except ProposalError as exc:
                failed.append(item.file_path)
                item.verification_status = "failed"
                item.validation_status = str(exc)
                continue
            backup_ok = self.store.verify_backup_path(
                tx_file.backup_path, tx_file.backup_hash
            )
            record_ok = (
                tx_file.file_path == item.file_path
                and tx_file.proposed_hash == item.proposed_hash
                and tx_file.original_hash == item.original_hash
                and tx_file.applied_hash == item.proposed_hash
                and tx_file.status in {"applied", "verified"}
            )
            if actual != item.proposed_hash:
                failed.append(item.file_path)
                item.verification_status = "failed"
                item.validation_status = "content hash mismatch"
                continue
            if not backup_ok or not record_ok:
                failed.append(item.file_path)
                item.verification_status = "failed"
                item.validation_status = (
                    "backup integrity or journal consistency check failed"
                )
                continue
            item.verification_status = "verified"
            item.validation_status = "valid"
            item.application_status = "applied"
            tx_file.status = "verified"
        if incomplete and not failed:
            tx.verification_status = "incomplete"
            tx.verification_details = "one or more files could not be read"
            self.store.save_transaction(tx)
            return TransactionDecision(
                False,
                "verification incomplete: one or more files could not be read",
                transaction_id=tx.transaction_id,
                change_set_id=change_set_id,
                status="incomplete",
                failed_files=incomplete,
                conflicting_files=incomplete,
            )
        if failed:
            tx.verification_status = "failed"
            tx.verification_details = "verification failed for: " + ", ".join(failed)
            self.store.save_transaction(tx)
            self._audit(
                "file_application_failed",
                change_set_id=change_set_id,
                transaction_id=tx.transaction_id,
                reason=tx.verification_details,
                allowed=False,
                metadata={"failed_files": failed},
            )
            return TransactionDecision(
                False,
                tx.verification_details,
                transaction_id=tx.transaction_id,
                change_set_id=change_set_id,
                status="failed",
                failed_files=failed,
                conflicting_files=failed,
            )
        tx.verification_status = "verified"
        tx.verification_details = "all files, backups, and journal records verified"
        self.store.save_transaction(tx)
        self._progress(
            "transaction_verified",
            tx.transaction_id,
            {"change_set_id": change_set_id},
        )
        return TransactionDecision(
            True,
            "all files and transaction records verified",
            transaction_id=tx.transaction_id,
            change_set_id=change_set_id,
            status="verified",
            applied_files=[item.file_path for item in files],
        )

    def _build_rollback_plan(
        self, tx: FileTransactionRecord, workspace_root: str
    ) -> tuple[list[TransactionFileRecord], list[str]]:
        restore: list[TransactionFileRecord] = []
        conflicts: list[str] = []
        for tx_file in tx.files:
            if tx_file.operation == "create":
                target = Path(workspace_root) / tx_file.file_path
                if not target.exists():
                    continue
                try:
                    actual = _sha256_path(target)
                except OSError:
                    conflicts.append(tx_file.file_path)
                    continue
                if actual == tx_file.proposed_hash:
                    restore.append(tx_file)
                else:
                    conflicts.append(tx_file.file_path)
                continue
            if tx_file.operation == "delete":
                target = Path(workspace_root) / tx_file.file_path
                if not target.exists():
                    restore.append(tx_file)
                    continue
                try:
                    actual = _sha256_path(target)
                except OSError:
                    conflicts.append(tx_file.file_path)
                    continue
                if actual == tx_file.original_hash:
                    continue
                conflicts.append(tx_file.file_path)
                continue
            try:
                target = validate_workspace_target(workspace_root, tx_file.file_path)
                actual = _sha256_path(target)
            except (ProposalError, OSError):
                conflicts.append(tx_file.file_path)
                continue
            if actual == tx_file.original_hash:
                continue
            if actual == tx_file.proposed_hash:
                restore.append(tx_file)
                continue
            conflicts.append(tx_file.file_path)
        return restore, conflicts

    def rollback(
        self,
        change_set: Any,
        *,
        workspace_root: Path | str,
        actor: str = USER_ACTOR,
    ) -> TransactionDecision:
        change_set_id = getattr(change_set, "change_set_id", "")
        state = self._state_value(getattr(change_set, "state", ""))
        self._audit(
            "transaction_requested",
            change_set_id=change_set_id,
            reason=f"rollback requested by {actor}",
            metadata={"actor": actor, "operation": "rollback"},
        )
        if self._closed:
            return self._deny(change_set, reason="transaction engine is closed", status="closed")
        if getattr(change_set, "rollback_status", "") == "rolled_back" or state == "rolled_back":
            return self._deny(
                change_set, reason="change set was already rolled back", status="duplicate"
            )
        if actor != USER_ACTOR or not self._can_execute(
            AgentCapability.ROLLBACK_CHANGE, actor=actor, state=state
        ):
            return self._deny(
                change_set,
                reason="rollback requires an explicit user action",
                status="permission_denied",
            )
        if str(Path(workspace_root).resolve()) != str(change_set.workspace_id):
            return self._deny(
                change_set, reason="change set belongs to a different workspace", status="workspace_mismatch"
            )
        tx = self.store.find_transaction_for_change_set(change_set_id)
        if tx is None:
            return self._deny(
                change_set, reason="no transaction exists for this change set", status="failed"
            )
        with self._operation_lock:
            restore_plan, conflicts = self._build_rollback_plan(tx, str(workspace_root))
            if conflicts:
                tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
                tx.recovery_status = "manual_required"
                tx.recovery_classification = "conflicting_user_content"
                tx.rollback_status = "conflict"
                tx.error = "one or more files changed after application"
                self.store.save_transaction(tx)
                self._audit(
                    "conflict_detected",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason=tx.error,
                    allowed=False,
                    metadata={"conflicting_files": conflicts},
                )
                self._audit(
                    "transaction_rollback_failed",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason=tx.error,
                    allowed=False,
                    metadata={"conflicting_files": conflicts},
                )
                self._audit(
                    "transaction_recovery_required",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason="rollback requires manual recovery for conflicting files",
                    allowed=False,
                    metadata={"conflicting_files": conflicts},
                )
                return TransactionDecision(
                    False,
                    "target files contain newer content; rollback would overwrite user changes",
                    transaction_id=tx.transaction_id,
                    change_set_id=change_set_id,
                    status="conflict",
                    conflicting_files=conflicts,
                    requires_manual_recovery=True,
                )
            missing_backups = [
                tx_file.file_path
                for tx_file in restore_plan
                if not self.store.verify_backup_path(
                    tx_file.backup_path, tx_file.backup_hash
                )
            ]
            if missing_backups:
                tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
                tx.recovery_status = "manual_required"
                tx.recovery_classification = "backup_missing_or_corrupt"
                tx.rollback_status = "failed"
                tx.error = "backup is missing or corrupted"
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_rollback_failed",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason=tx.error,
                    allowed=False,
                    metadata={"failed_files": missing_backups},
                )
                self._audit(
                    "transaction_recovery_required",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason="rollback backup is missing or corrupted",
                    allowed=False,
                    metadata={"failed_files": missing_backups},
                )
                return TransactionDecision(
                    False,
                    "backup is missing or corrupted; refusing to restore",
                    transaction_id=tx.transaction_id,
                    change_set_id=change_set_id,
                    status="backup_failed",
                    failed_files=missing_backups,
                    conflicting_files=missing_backups,
                    requires_manual_recovery=True,
                )
            targets: list[Path] = []
            try:
                for tx_file in tx.files:
                    if tx_file.operation in {"create", "delete"}:
                        candidate = Path(workspace_root) / tx_file.file_path
                        if not candidate.exists():
                            continue
                    targets.append(validate_workspace_target(workspace_root, tx_file.file_path))
            except ProposalError as exc:
                return self._deny(
                    change_set,
                    reason=str(exc),
                    status="failed",
                    transaction_id=tx.transaction_id,
                )
            try:
                locked = self._acquire_locks(
                    change_set_id, targets, str(workspace_root)
                )
            except ProposalError as exc:
                return self._deny(
                    change_set,
                    reason=str(exc),
                    status="conflict",
                    transaction_id=tx.transaction_id,
                    conflicting_files=[str(exc)],
                )
            try:
                restore_plan, conflicts = self._build_rollback_plan(tx, str(workspace_root))
                if conflicts:
                    tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
                    tx.recovery_status = "manual_required"
                    tx.rollback_status = "conflict"
                    tx.error = "target changed while acquiring rollback locks"
                    self.store.save_transaction(tx)
                    self._audit(
                        "transaction_rollback_failed",
                        change_set_id=change_set_id,
                        transaction_id=tx.transaction_id,
                        reason=tx.error,
                        allowed=False,
                        metadata={"conflicting_files": conflicts},
                    )
                    return TransactionDecision(
                        False,
                        tx.error,
                        transaction_id=tx.transaction_id,
                        change_set_id=change_set_id,
                        status="conflict",
                        conflicting_files=conflicts,
                        requires_manual_recovery=True,
                    )
                if not restore_plan:
                    tx.state = TransactionState.ROLLED_BACK.value
                    tx.rollback_status = "rolled_back"
                    tx.rolled_back_at = self.clock()
                    tx.finished_at = self.clock()
                    self.store.save_transaction(tx)
                    self._audit(
                        "transaction_rollback_succeeded",
                        change_set_id=change_set_id,
                        transaction_id=tx.transaction_id,
                        reason="all files already match their original content",
                        allowed=True,
                    )
                    return TransactionDecision(
                        True,
                        "all files already match the original content",
                        transaction_id=tx.transaction_id,
                        change_set_id=change_set_id,
                        status="rolled_back",
                        applied_files=[item.file_path for item in tx.files],
                    )
                tx.state = TransactionState.ROLLING_BACK.value
                tx.rollback_status = "rolling_back"
                tx.error = ""
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_rollback_started",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason="explicit user rollback started",
                    allowed=True,
                    metadata={"file_count": len(restore_plan)},
                )
                restored: list[str] = []
                failed: list[str] = []
                for tx_file in restore_plan:
                    target = Path(workspace_root) / tx_file.file_path
                    try:
                        if tx_file.operation == "create":
                            target.unlink(missing_ok=True)
                            if target.exists():
                                raise RollbackError("new file could not be removed")
                        else:
                            backup_bytes = Path(tx_file.backup_path).read_bytes()
                            _atomic_replace_bytes(
                                target,
                                backup_bytes,
                                tx_file.original_mode,
                                expected_normalized_hash=tx_file.original_hash,
                                allow_missing=tx_file.operation == "delete",
                            )
                            if _sha256_path(target) != tx_file.original_hash:
                                raise RollbackError("restored content hash mismatch")
                        tx_file.status = "rolled_back"
                        tx_file.error = ""
                        restored.append(tx_file.file_path)
                        self.store.save_transaction(tx)
                    except (ProposalError, OSError, RollbackError) as exc:
                        tx_file.status = "rollback_failed"
                        tx_file.error = str(exc)
                        failed.append(tx_file.file_path)
                        self.store.save_transaction(tx)
                        break
                if failed:
                    tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
                    tx.rollback_status = "partial" if restored else "failed"
                    tx.recovery_status = "manual_required"
                    tx.recovery_classification = (
                        "partial_rollback" if restored else "rollback_failed"
                    )
                    tx.error = "rollback failed for one or more files"
                    tx.finished_at = self.clock()
                    self.store.save_transaction(tx)
                    self._audit(
                        "transaction_rollback_failed",
                        change_set_id=change_set_id,
                        transaction_id=tx.transaction_id,
                        reason=tx.error,
                        allowed=False,
                        metadata={
                            "restored_files": restored,
                            "failed_files": failed,
                        },
                    )
                    self._audit(
                        "transaction_recovery_required",
                        change_set_id=change_set_id,
                        transaction_id=tx.transaction_id,
                        reason="rollback is partial and requires manual recovery",
                        allowed=False,
                        metadata={
                            "restored_files": restored,
                            "failed_files": failed,
                        },
                    )
                    return TransactionDecision(
                        False,
                        "rollback did not restore every intended file",
                        transaction_id=tx.transaction_id,
                        change_set_id=change_set_id,
                        status="partial_failure" if restored else "failed",
                        failed_files=failed,
                        conflicting_files=failed,
                        partial_failure=bool(restored),
                        requires_manual_recovery=True,
                        wrote_file=bool(restored),
                    )
                remaining_conflicts = []
                for tx_file in tx.files:
                    try:
                        if tx_file.operation == "create":
                            if (Path(workspace_root) / tx_file.file_path).exists():
                                remaining_conflicts.append(tx_file.file_path)
                            continue
                        target = validate_workspace_target(workspace_root, tx_file.file_path)
                        if _sha256_path(target) != tx_file.original_hash:
                            remaining_conflicts.append(tx_file.file_path)
                    except (ProposalError, OSError):
                        remaining_conflicts.append(tx_file.file_path)
                if remaining_conflicts:
                    tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
                    tx.rollback_status = "partial"
                    tx.recovery_status = "manual_required"
                    tx.recovery_classification = "partial_rollback"
                    self.store.save_transaction(tx)
                    self._audit(
                        "transaction_rollback_failed",
                        change_set_id=change_set_id,
                        transaction_id=tx.transaction_id,
                        reason="not every file matches its original after rollback",
                        allowed=False,
                        metadata={"conflicting_files": remaining_conflicts},
                    )
                    return TransactionDecision(
                        False,
                        "rollback verification failed for one or more files",
                        transaction_id=tx.transaction_id,
                        change_set_id=change_set_id,
                        status="partial_failure",
                        conflicting_files=remaining_conflicts,
                        requires_manual_recovery=True,
                        wrote_file=True,
                    )
                tx.state = TransactionState.ROLLED_BACK.value
                tx.rollback_status = "rolled_back"
                tx.rolled_back_at = self.clock()
                tx.finished_at = self.clock()
                tx.recovery_status = ""
                tx.error = ""
                for tx_file in tx.files:
                    if tx_file.status not in {"rolled_back"}:
                        tx_file.status = "rolled_back"
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_rollback_succeeded",
                    change_set_id=change_set_id,
                    transaction_id=tx.transaction_id,
                    reason="all files were restored and verified from backups",
                    allowed=True,
                    metadata={"restored_files": [item.file_path for item in tx.files]},
                )
                self._progress(
                    "transaction_rolled_back",
                    tx.transaction_id,
                    {"file_count": len(tx.files)},
                )
                return TransactionDecision(
                    True,
                    "all files restored and verified from backups",
                    transaction_id=tx.transaction_id,
                    change_set_id=change_set_id,
                    status="rolled_back",
                    applied_files=[item.file_path for item in tx.files],
                    wrote_file=True,
                )
            finally:
                self._release_locks(change_set_id, targets, str(workspace_root), locked)

    def recover_unfinished(self) -> list[TransactionRecoveryResult]:
        results: list[TransactionRecoveryResult] = []
        if self.store.transactions_journal_incomplete:
            results.append(
                TransactionRecoveryResult(
                    "",
                    "",
                    "incomplete_journal",
                    "transaction journal could not be read completely; manual review required",
                    TransactionState.MANUAL_RECOVERY_REQUIRED.value,
                )
            )
            self._audit(
                "transaction_recovery_required",
                reason="transaction journal is incomplete or corrupt",
                allowed=False,
            )
        with self._operation_lock:
            unsettled = {
                TransactionState.PREPARING.value,
                TransactionState.PREPARED.value,
                TransactionState.APPLYING.value,
                TransactionState.ROLLING_BACK.value,
            }
            for tx in sorted(
                self.store.list_transactions(), key=lambda record: record.created_at
            ):
                if tx.state not in unsettled:
                    continue
                results.append(self._recover_transaction(tx))
        return results

    def _recover_transaction(
        self, tx: FileTransactionRecord
    ) -> TransactionRecoveryResult:
        if not tx.files:
            tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
            tx.recovery_status = "manual_required"
            tx.recovery_classification = "incomplete_journal"
            self.store.save_transaction(tx)
            self._audit(
                "transaction_recovery_required",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason="transaction record has no file entries",
                allowed=False,
            )
            return TransactionRecoveryResult(
                tx.transaction_id,
                tx.change_set_id,
                "incomplete_journal",
                "transaction record has no file entries",
                tx.state,
            )
        states: dict[str, str] = {}
        conflicts: list[str] = []
        for tx_file in tx.files:
            if tx_file.operation == "create":
                target = Path(tx.workspace_root) / tx_file.file_path
                if not target.exists():
                    states[tx_file.file_path] = "original"
                    continue
                try:
                    actual = _sha256_path(target)
                except OSError:
                    conflicts.append(tx_file.file_path)
                    states[tx_file.file_path] = "unreadable"
                    continue
                if actual == tx_file.proposed_hash:
                    states[tx_file.file_path] = "proposed"
                else:
                    states[tx_file.file_path] = "conflict"
                    conflicts.append(tx_file.file_path)
                continue
            if tx_file.operation == "delete":
                target = Path(tx.workspace_root) / tx_file.file_path
                if not target.exists():
                    states[tx_file.file_path] = "proposed"
                    continue
                try:
                    actual = _sha256_path(target)
                except OSError:
                    conflicts.append(tx_file.file_path)
                    states[tx_file.file_path] = "unreadable"
                    continue
                if actual == tx_file.original_hash:
                    states[tx_file.file_path] = "original"
                else:
                    states[tx_file.file_path] = "conflict"
                    conflicts.append(tx_file.file_path)
                continue
            try:
                target = validate_workspace_target(tx.workspace_root, tx_file.file_path)
                actual = _sha256_path(target)
            except (ProposalError, OSError):
                conflicts.append(tx_file.file_path)
                states[tx_file.file_path] = "unreadable"
                continue
            if actual == tx_file.original_hash:
                states[tx_file.file_path] = "original"
            elif actual == tx_file.proposed_hash:
                states[tx_file.file_path] = "proposed"
            else:
                states[tx_file.file_path] = "conflict"
                conflicts.append(tx_file.file_path)
        file_rows = [
            {"file_path": tx_file.file_path, "state": states.get(tx_file.file_path, "")}
            for tx_file in tx.files
        ]
        if conflicts:
            classification = "conflicting_user_content"
            tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
            tx.recovery_status = "manual_required"
            tx.recovery_classification = classification
            tx.error = "recovery found user content that matches neither original nor proposed"
            self.store.save_transaction(tx)
            self._audit(
                "transaction_recovery_required",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason=tx.error,
                allowed=False,
                metadata={"conflicting_files": conflicts, "files": file_rows},
            )
            return TransactionRecoveryResult(
                tx.transaction_id,
                tx.change_set_id,
                classification,
                tx.error,
                tx.state,
                file_rows,
            )
        values = set(states.values())
        if values == {"original"}:
            if tx.state == TransactionState.ROLLING_BACK.value:
                classification = "all_files_restored"
                tx.state = TransactionState.ROLLED_BACK.value
                tx.rollback_status = "rolled_back"
                tx.rolled_back_at = self.clock()
                for tx_file in tx.files:
                    tx_file.status = "rolled_back"
            else:
                classification = "no_files_replaced"
                tx.state = TransactionState.FAILED.value
                for tx_file in tx.files:
                    tx_file.status = "not_applied"
            tx.finished_at = self.clock()
            tx.recovery_status = "recovered"
            tx.recovery_classification = classification
            self.store.save_transaction(tx)
            self._audit(
                "transaction_recovery_completed",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason=classification,
                allowed=True,
                metadata={"classification": classification, "files": file_rows},
            )
            return TransactionRecoveryResult(
                tx.transaction_id,
                tx.change_set_id,
                classification,
                "recovery classified the transaction without writing files",
                tx.state,
                file_rows,
            )
        if values == {"proposed"}:
            missing = [
                tx_file.file_path
                for tx_file in tx.files
                if not self.store.verify_backup_path(
                    tx_file.backup_path, tx_file.backup_hash
                )
            ]
            if missing:
                classification = "backup_missing_or_corrupt"
                tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
                tx.recovery_status = "manual_required"
                tx.recovery_classification = classification
                tx.error = "recovery could not verify every backup"
                self.store.save_transaction(tx)
                self._audit(
                    "transaction_recovery_required",
                    change_set_id=tx.change_set_id,
                    transaction_id=tx.transaction_id,
                    reason=tx.error,
                    allowed=False,
                    metadata={"failed_files": missing},
                )
                return TransactionRecoveryResult(
                    tx.transaction_id,
                    tx.change_set_id,
                    classification,
                    tx.error,
                    tx.state,
                    file_rows,
                )
            classification = "all_files_replaced"
            tx.state = TransactionState.COMMITTED.value
            tx.recovery_status = "recovered"
            tx.recovery_classification = classification
            tx.finished_at = self.clock()
            tx.verification_status = "not_verified"
            for tx_file in tx.files:
                tx_file.status = "applied"
                tx_file.applied_hash = tx_file.proposed_hash
            self.store.save_transaction(tx)
            self._audit(
                "transaction_recovery_completed",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason="all files were replaced before interruption",
                allowed=True,
                metadata={"classification": classification, "files": file_rows},
            )
            return TransactionRecoveryResult(
                tx.transaction_id,
                tx.change_set_id,
                classification,
                "all files match the proposed content",
                tx.state,
                file_rows,
            )
        if values == {"original", "proposed"}:
            classification = (
                "some_files_restored"
                if tx.state == TransactionState.ROLLING_BACK.value
                else "some_files_replaced"
            )
            tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
            tx.recovery_status = "manual_required"
            tx.recovery_classification = classification
            tx.error = "recovery found a partially applied transaction"
            for tx_file in tx.files:
                tx_file.status = (
                    "applied"
                    if states.get(tx_file.file_path) == "proposed"
                    else "not_applied"
                )
            self.store.save_transaction(tx)
            self._audit(
                "transaction_recovery_required",
                change_set_id=tx.change_set_id,
                transaction_id=tx.transaction_id,
                reason=tx.error,
                allowed=False,
                metadata={"classification": classification, "files": file_rows},
            )
            return TransactionRecoveryResult(
                tx.transaction_id,
                tx.change_set_id,
                classification,
                tx.error,
                tx.state,
                file_rows,
            )
        classification = "incomplete_journal"
        tx.state = TransactionState.MANUAL_RECOVERY_REQUIRED.value
        tx.recovery_status = "manual_required"
        tx.recovery_classification = classification
        self.store.save_transaction(tx)
        self._audit(
            "transaction_recovery_required",
            change_set_id=tx.change_set_id,
            transaction_id=tx.transaction_id,
            reason="recovery could not classify the transaction",
            allowed=False,
            metadata={"files": file_rows},
        )
        return TransactionRecoveryResult(
            tx.transaction_id,
            tx.change_set_id,
            classification,
            "recovery could not classify the transaction",
            tx.state,
            file_rows,
        )
