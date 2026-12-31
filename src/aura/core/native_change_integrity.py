"""Stage 09: bind approved native Kilo changes to what actually reaches disk.

Stage 08 records a reviewed ChangeSet for a native Kilo ``write``/``edit``
request. Kilo then performs the write itself, so KALI must not treat the ACP
tool-completion event as proof that the approved content landed. Every approved
change is recorded with its provenance and verified against the file on disk
after the tool completes; mismatch, missing and stale outcomes are reported and
never marked verified.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aura.core.native_change_review import NativeChangeReview


def normalize_text(text: str) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str:
    try:
        return content_hash(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""


@dataclass
class NativeChangeRecord:
    """Provenance for one approved native Kilo file change."""

    change_set_id: str
    workspace_root: str
    path: str
    absolute_path: str
    operation: str
    original_hash: str
    proposed_hash: str
    original_content: str = ""
    proposed_content: str = ""
    session_id: str = ""
    tool_call_id: str = ""
    task_id: str = ""
    approved_at: float = 0.0
    completed_at: float = 0.0
    verification_status: str = "pending"
    verification_detail: str = ""
    actual_hash: str = ""
    backup_checkpoint_id: str = ""
    permission_mode: str = "interactive"
    rollback_status: str = ""

    @property
    def auto_allowed(self) -> bool:
        return self.permission_mode not in {"", "interactive", "ask"}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_persisted_dict(self) -> dict[str, Any]:
        """Metadata only: file contents stay in the pre-write checkpoint."""
        payload = asdict(self)
        payload["original_content"] = ""
        payload["proposed_content"] = ""
        payload["verification_detail"] = str(self.verification_detail or "")[:500]
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> NativeChangeRecord:
        known = {item.name for item in cls.__dataclass_fields__.values()}
        return cls(**{key: value for key, value in raw.items() if key in known})


@dataclass
class VerificationOutcome:
    status: str
    detail: str
    actual_hash: str = ""


def records_from_review(
    review: NativeChangeReview,
    *,
    change_set_id: str,
    workspace_root: Path | str,
    session_id: str = "",
    tool_call_id: str = "",
    task_id: str = "",
) -> list[NativeChangeRecord]:
    """Create one provenance record per reviewed file change."""
    root = str(Path(workspace_root)) if str(workspace_root or "").strip() else ""
    records: list[NativeChangeRecord] = []
    for change in review.changes:
        if not change.inside_workspace:
            continue
        records.append(
            NativeChangeRecord(
                change_set_id=change_set_id,
                workspace_root=root,
                path=change.path,
                absolute_path=change.absolute_path,
                operation=change.operation,
                original_hash=content_hash(change.old_text),
                proposed_hash=content_hash(change.new_text),
                original_content=change.old_text,
                proposed_content=change.new_text,
                session_id=session_id,
                tool_call_id=tool_call_id,
                task_id=task_id,
            )
        )
    return records


def _target(record: NativeChangeRecord) -> Path | None:
    root = Path(record.workspace_root).resolve() if record.workspace_root else None
    if root is None:
        return None
    candidate = (root / record.path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def check_baseline(record: NativeChangeRecord) -> tuple[bool, str]:
    """Whether the target still matches the reviewed original content."""
    target = _target(record)
    if target is None:
        return False, "the target is outside the recorded workspace"
    if record.operation == "create":
        if target.exists():
            return False, f"{record.path} already exists on disk"
        return True, ""
    if not target.exists():
        return False, f"{record.path} is missing on disk"
    current = file_hash(target)
    if current != record.original_hash:
        return False, f"{record.path} changed on disk since it was reviewed"
    return True, ""


def verify_record(record: NativeChangeRecord, *, now: float | None = None) -> NativeChangeRecord:
    """Check the file on disk against the approved proposal."""
    record.completed_at = float(now if now is not None else time.time())
    target = _target(record)
    if target is None:
        record.verification_status = "conflict"
        record.verification_detail = "the target is outside the recorded workspace"
        return record
    existed = target.exists()
    if not existed:
        if record.operation == "delete" or not record.proposed_content:
            record.verification_status = "verified"
            record.verification_detail = ""
            record.actual_hash = content_hash("")
            return record
        record.verification_status = "missing"
        record.verification_detail = f"{record.path} does not exist after the approved write"
        record.actual_hash = ""
        return record
    try:
        current_text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        record.verification_status = "unverified"
        record.verification_detail = f"{record.path} could not be read: {exc}"
        return record
    actual = content_hash(current_text)
    record.actual_hash = actual
    if actual == record.proposed_hash:
        record.verification_status = "verified"
        record.verification_detail = ""
    elif actual == record.original_hash:
        record.verification_status = "unchanged"
        record.verification_detail = f"{record.path} still holds the original content; the write did not land"
    else:
        record.verification_status = "mismatch"
        record.verification_detail = (
            f"{record.path} differs from the approved content "
            f"(approved {record.proposed_hash[:12]}, actual {actual[:12]})"
        )
    return record


def rollback_record(record: NativeChangeRecord) -> tuple[bool, str]:
    """Restore the reviewed original when it is safe to do so.

    A file that no longer matches either the approved content or the original is
    reported as a conflict instead of being overwritten.
    """
    target = _target(record)
    if target is None:
        return False, "the target is outside the recorded workspace"
    current = file_hash(target) if target.exists() else ""
    if current == record.original_hash:
        return True, "the file already holds the original content"
    if current != record.proposed_hash:
        return False, f"conflict: {record.path} was modified independently; rollback refused"
    if record.operation == "create" and not record.original_content:
        try:
            target.unlink()
        except OSError as exc:
            return False, f"could not remove {record.path}: {exc}"
        return True, f"removed the created file {record.path}"
    try:
        _atomic_write(target, record.original_content)
    except OSError as exc:
        return False, f"could not restore {record.path}: {exc}"
    if file_hash(target) != record.original_hash:
        return False, f"restored content for {record.path} did not match the original hash"
    return True, f"restored the original content of {record.path}"


def _atomic_write(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    finally:
        try:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        except OSError:
            pass


@dataclass
class NativeChangeLedger:
    """In-memory provenance registry for approved native Kilo changes."""

    records: list[NativeChangeRecord] = field(default_factory=list)

    def add(self, records: list[NativeChangeRecord]) -> None:
        for record in records:
            if record not in self.records:
                self.records.append(record)

    def for_tool_call(self, tool_call_id: str) -> list[NativeChangeRecord]:
        if not tool_call_id:
            return []
        return [r for r in self.records if r.tool_call_id == tool_call_id]

    def pending(self, session_id: str = "") -> list[NativeChangeRecord]:
        return [
            r
            for r in self.records
            if r.verification_status == "pending" and (not session_id or r.session_id == session_id)
        ]

    def verify_tool_call(self, tool_call_id: str, *, now: float | None = None) -> list[NativeChangeRecord]:
        verified = []
        for record in self.for_tool_call(tool_call_id):
            if record.verification_status != "pending":
                continue
            verify_record(record, now=now)
            verified.append(record)
        return verified

    def verify_pending(self, *, session_id: str = "", now: float | None = None) -> list[NativeChangeRecord]:
        verified = []
        for record in self.pending(session_id=session_id):
            verify_record(record, now=now)
            verified.append(record)
        return verified

    def to_dicts(self) -> list[dict[str, Any]]:
        return [record.to_dict() for record in self.records]

    def mark_rolled_back(self, record: NativeChangeRecord, detail: str = "") -> None:
        record.rollback_status = detail or "rolled_back"
        record.verification_status = "rolled_back"

    def prune(self, max_records: int = 100) -> None:
        """Keep the newest terminal records so the file stays bounded."""
        if len(self.records) <= max_records:
            return
        terminal = {"verified", "mismatch", "missing", "unchanged", "rejected", "rolled_back"}
        ordered = sorted(self.records, key=lambda item: item.completed_at or item.approved_at)
        for record in ordered:
            if len(self.records) <= max_records:
                break
            if record.verification_status in terminal:
                self.records.remove(record)

    def save(self, path: Path | str) -> bool:
        target = Path(path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(
                [record.to_persisted_dict() for record in self.records],
                ensure_ascii=False,
            )
            _atomic_write(target, payload)
            return True
        except OSError:
            return False

    @classmethod
    def load(cls, path: Path | str) -> NativeChangeLedger:
        source = Path(path)
        if not source.is_file():
            return cls()
        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        ledger = cls()
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    try:
                        ledger.records.append(NativeChangeRecord.from_dict(item))
                    except TypeError:
                        continue
        return ledger
