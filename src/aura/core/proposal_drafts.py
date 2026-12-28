"""App-data draft store for model-initiated change proposals.

The proposal MCP server never writes workspace files. It records search/replace
drafts here; the IDE later turns a draft into the usual user-reviewed change
set. Paths are workspace-relative, secret-like targets are refused, and every
draft remembers the original content hash so a stale draft cannot be applied.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

MAX_DRAFT_FILES = 20
MAX_DRAFT_CONTENT_BYTES = 512_000
DRAFTS_FILENAME = "proposal_drafts.json"


def proposal_drafts_path(base_dir: Path | str, task_id: str = "") -> Path:
    """Return a draft store path scoped to one coding task.

    Without a task id the historical workspace-wide path is kept for
    standalone callers; active agent turns always supply their task id.
    """
    base = Path(base_dir)
    key = re.sub(r"[^A-Za-z0-9._-]+", "-", str(task_id or "").strip()).strip(".-")[:64]
    if not key:
        return base / DRAFTS_FILENAME
    digest = hashlib.sha256(str(task_id).encode("utf-8")).hexdigest()[:12]
    return base / "proposal_drafts" / f"{key}-{digest}.json"


class ProposalDraftError(ValueError):
    """Raised when a proposed edit cannot be drafted safely."""


@dataclass
class ProposalDraft:
    file_path: str
    operation: str
    summary: str
    original_content: str
    proposed_content: str
    original_hash: str
    proposed_hash: str
    updated_at: float = 0.0

    def to_change_set_entry(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "original_content": self.original_content,
            "proposed_content": self.proposed_content,
            "summary": self.summary or f"Proposed change to {self.file_path}",
            "operation": self.operation,
        }


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolve_workspace_path(workspace_root: Path | str, raw: str) -> tuple[Path, str]:
    root = Path(workspace_root).resolve()
    value = str(raw or "").strip()
    if not value:
        raise ProposalDraftError("'path' is required")
    candidate = Path(value)
    if candidate.is_absolute():
        raise ProposalDraftError("path must be workspace-relative")
    try:
        target = (root / candidate).resolve()
    except OSError as exc:
        raise ProposalDraftError(f"cannot resolve path {value!r}: {exc}") from exc
    try:
        relative = target.relative_to(root).as_posix()
    except ValueError:
        raise ProposalDraftError(f"path escapes the workspace: {value}") from None
    from aura.core.project_index import _is_secret

    if _is_secret(target.name):
        raise ProposalDraftError(f"refusing to propose changes to secret-like file: {relative}")
    return target, relative


def apply_draft_edits(original: str, edits: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if not isinstance(edits, list) or not edits:
        raise ProposalDraftError("'edits' must be a non-empty list of search/replace objects")
    text = original
    applied: list[str] = []
    for index, raw in enumerate(edits, start=1):
        if not isinstance(raw, dict):
            raise ProposalDraftError(f"edit #{index} must be an object")
        search = raw.get("search", raw.get("find"))
        if not isinstance(search, str) or not search:
            raise ProposalDraftError(f"edit #{index} requires a non-empty 'search' string")
        replace = raw.get("replace", raw.get("replacement", ""))
        if not isinstance(replace, str):
            raise ProposalDraftError(f"edit #{index} 'replace' must be a string")
        count = text.count(search)
        if count == 0:
            raise ProposalDraftError(
                f"edit #{index}: search text was not found in the current file"
            )
        if count > 1:
            raise ProposalDraftError(
                f"edit #{index}: search text matches {count} locations; include more context"
            )
        text = text.replace(search, replace, 1)
        applied.append(f"#{index}")
    return text, applied


def _store_root(path: Path) -> Path | None:
    store = _read_store(path)
    root = store.get("workspace")
    return Path(root) if isinstance(root, str) and root else None


def _read_store(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def load_drafts(
    path: Path | str, workspace_root: Path | str | None = None
) -> list[ProposalDraft]:
    store = _read_store(Path(path))
    if workspace_root is not None:
        stored_root = _store_root(Path(path))
        if stored_root is None:
            return []
        try:
            if stored_root.resolve() != Path(workspace_root).resolve():
                return []
        except OSError:
            return []
    drafts: list[ProposalDraft] = []
    raw_drafts = store.get("drafts")
    if not isinstance(raw_drafts, list):
        return []
    for item in raw_drafts:
        if not isinstance(item, dict):
            continue
        try:
            drafts.append(
                ProposalDraft(
                    file_path=str(item["file_path"]),
                    operation=str(item.get("operation") or "replace"),
                    summary=str(item.get("summary") or ""),
                    original_content=str(item.get("original_content") or ""),
                    proposed_content=str(item.get("proposed_content") or ""),
                    original_hash=str(item.get("original_hash") or ""),
                    proposed_hash=str(item.get("proposed_hash") or ""),
                    updated_at=float(item.get("updated_at") or 0.0),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return drafts


def _write_store(
    path: Path, workspace_root: Path | str, drafts: list[ProposalDraft], session: str = ""
) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "workspace": str(Path(workspace_root).resolve()),
        "session": session,
        "updated_at": time.time(),
        "drafts": [asdict(item) for item in drafts],
    }
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)


def propose_edit(
    path: Path | str,
    workspace_root: Path | str,
    file_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_sha: str = "",
    summary: str = "",
    session: str = "",
) -> ProposalDraft:
    """Validate and record a search/replace draft for an existing workspace file."""
    root = Path(workspace_root).resolve()
    target, relative = resolve_workspace_path(root, file_path)
    if not target.is_file():
        raise ProposalDraftError(f"file does not exist in the workspace: {relative}")
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise ProposalDraftError(f"could not read {relative}: {exc}") from exc
    if b"\x00" in raw[:8192]:
        raise ProposalDraftError(f"binary files are not supported: {relative}")
    try:
        original = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProposalDraftError(f"only UTF-8 text files are supported: {relative}") from exc
    if len(raw) > MAX_DRAFT_CONTENT_BYTES:
        raise ProposalDraftError(
            f"file exceeds the draft size limit ({MAX_DRAFT_CONTENT_BYTES} bytes): {relative}"
        )
    original_hash = sha256_text(original)
    if expected_sha and expected_sha.strip() != original_hash:
        raise ProposalDraftError(
            f"stale edit for {relative}: expected_sha does not match the current file"
        )
    drafts = load_drafts(path, workspace_root=root)
    existing = next((d for d in drafts if d.file_path == relative), None)
    base_text = existing.proposed_content if existing is not None else original
    proposed, applied = apply_draft_edits(base_text, edits)
    if "\x00" in proposed:
        raise ProposalDraftError(f"proposed content contains binary data: {relative}")
    if len(proposed.encode("utf-8")) > MAX_DRAFT_CONTENT_BYTES:
        raise ProposalDraftError(
            f"proposed content exceeds the draft size limit ({MAX_DRAFT_CONTENT_BYTES} bytes)"
        )
    draft = ProposalDraft(
        file_path=relative,
        operation="replace",
        summary=summary.strip() or f"Edit {relative} ({len(applied)} change(s))",
        original_content=original,
        proposed_content=proposed,
        original_hash=original_hash,
        proposed_hash=sha256_text(proposed),
        updated_at=time.time(),
    )
    merged = [d for d in drafts if d.file_path != relative]
    merged.append(draft)
    if len(merged) > MAX_DRAFT_FILES:
        raise ProposalDraftError(
            f"too many drafted files ({MAX_DRAFT_FILES}); keep one task focused"
        )
    _write_store(path, root, sorted(merged, key=lambda d: d.file_path), session=session)
    return draft


def propose_file(
    path: Path | str,
    workspace_root: Path | str,
    file_path: str,
    content: str,
    *,
    summary: str = "",
    session: str = "",
) -> ProposalDraft:
    """Validate and record a new-file draft for a workspace-relative path."""
    root = Path(workspace_root).resolve()
    target, relative = resolve_workspace_path(root, file_path)
    if target.exists():
        raise ProposalDraftError(f"file already exists in the workspace: {relative}")
    if not isinstance(content, str):
        raise ProposalDraftError("'content' must be a string")
    if "\x00" in content:
        raise ProposalDraftError("proposed content contains binary data")
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_DRAFT_CONTENT_BYTES:
        raise ProposalDraftError(
            f"proposed content exceeds the draft size limit ({MAX_DRAFT_CONTENT_BYTES} bytes)"
        )
    original_hash = sha256_text("")
    draft = ProposalDraft(
        file_path=relative,
        operation="create",
        summary=summary.strip() or f"Create {relative}",
        original_content="",
        proposed_content=content,
        original_hash=original_hash,
        proposed_hash=sha256_text(content),
        updated_at=time.time(),
    )
    drafts = load_drafts(path, workspace_root=root)
    merged = [d for d in drafts if d.file_path != relative]
    merged.append(draft)
    if len(merged) > MAX_DRAFT_FILES:
        raise ProposalDraftError(
            f"too many drafted files ({MAX_DRAFT_FILES}); keep one task focused"
        )
    _write_store(path, root, sorted(merged, key=lambda d: d.file_path), session=session)
    return draft


def propose_delete(
    path: Path | str,
    workspace_root: Path | str,
    file_path: str,
    *,
    summary: str = "",
    session: str = "",
) -> ProposalDraft:
    """Validate and record a draft that deletes an existing workspace file."""
    root = Path(workspace_root).resolve()
    target, relative = resolve_workspace_path(root, file_path)
    if not target.is_file():
        raise ProposalDraftError(f"file does not exist in the workspace: {relative}")
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise ProposalDraftError(f"could not read {relative}: {exc}") from exc
    if b"\x00" in raw[:8192]:
        raise ProposalDraftError(f"binary files are not supported: {relative}")
    try:
        original = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProposalDraftError(f"only UTF-8 text files are supported: {relative}") from exc
    if len(raw) > MAX_DRAFT_CONTENT_BYTES:
        raise ProposalDraftError(
            f"file exceeds the draft size limit ({MAX_DRAFT_CONTENT_BYTES} bytes): {relative}"
        )
    draft = ProposalDraft(
        file_path=relative,
        operation="delete",
        summary=summary.strip() or f"Delete {relative}",
        original_content=original,
        proposed_content="",
        original_hash=sha256_text(original),
        proposed_hash=sha256_text(""),
        updated_at=time.time(),
    )
    drafts = load_drafts(path, workspace_root=root)
    merged = [d for d in drafts if d.file_path != relative]
    merged.append(draft)
    if len(merged) > MAX_DRAFT_FILES:
        raise ProposalDraftError(
            f"too many drafted files ({MAX_DRAFT_FILES}); keep one task focused"
        )
    _write_store(path, root, sorted(merged, key=lambda d: d.file_path), session=session)
    return draft


def propose_rename(
    path: Path | str,
    workspace_root: Path | str,
    file_path: str,
    new_path: str,
    *,
    summary: str = "",
    session: str = "",
) -> tuple[ProposalDraft, ProposalDraft]:
    """Draft a rename as a new-file create plus a delete of the old path."""
    root = Path(workspace_root).resolve()
    source, source_rel = resolve_workspace_path(root, file_path)
    if not source.is_file():
        raise ProposalDraftError(f"file does not exist in the workspace: {source_rel}")
    destination, dest_rel = resolve_workspace_path(root, new_path)
    if dest_rel == source_rel:
        raise ProposalDraftError("rename source and destination are the same path")
    if destination.exists():
        raise ProposalDraftError(f"file already exists in the workspace: {dest_rel}")
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise ProposalDraftError(f"could not read {source_rel}: {exc}") from exc
    if b"\x00" in raw[:8192]:
        raise ProposalDraftError(f"binary files are not supported: {source_rel}")
    try:
        original = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProposalDraftError(f"only UTF-8 text files are supported: {source_rel}") from exc
    if len(raw) > MAX_DRAFT_CONTENT_BYTES:
        raise ProposalDraftError(
            f"file exceeds the draft size limit ({MAX_DRAFT_CONTENT_BYTES} bytes): {source_rel}"
        )
    original_hash = sha256_text(original)
    label = summary.strip() or f"Rename {source_rel} to {dest_rel}"
    created = ProposalDraft(
        file_path=dest_rel,
        operation="create",
        summary=label,
        original_content="",
        proposed_content=original,
        original_hash=sha256_text(""),
        proposed_hash=original_hash,
        updated_at=time.time(),
    )
    removed = ProposalDraft(
        file_path=source_rel,
        operation="delete",
        summary=label,
        original_content=original,
        proposed_content="",
        original_hash=original_hash,
        proposed_hash=sha256_text(""),
        updated_at=time.time(),
    )
    drafts = load_drafts(path, workspace_root=root)
    merged = [d for d in drafts if d.file_path not in {source_rel, dest_rel}]
    merged.extend([created, removed])
    if len(merged) > MAX_DRAFT_FILES:
        raise ProposalDraftError(
            f"too many drafted files ({MAX_DRAFT_FILES}); keep one task focused"
        )
    _write_store(path, root, sorted(merged, key=lambda d: d.file_path), session=session)
    return created, removed


def clear_drafts(path: Path | str) -> None:
    try:
        Path(path).unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def summarize_drafts(drafts: list[ProposalDraft]) -> str:
    if not drafts:
        return "No pending proposals."
    lines = []
    for draft in drafts:
        lines.append(
            f"- {draft.file_path} ({draft.summary}; original {draft.original_hash[:12]}, "
            f"proposed {draft.proposed_hash[:12]})"
        )
    return "\n".join(lines)


def _normalized_rel(value: object) -> str:
    text = str(value or "").replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    return text


def build_proposal_envelope(
    drafts: list[ProposalDraft],
    *,
    task_id: str = "",
    rationale: str = "Proposed through the KALI proposal tools.",
    plan: Any | None = None,
    inspected_files: list[str] | tuple[str, ...] | None = None,
) -> str:
    """Render drafts as the existing ``kali_change_proposal`` envelope.

    When an accepted plan exists, attach the plan revision, step mapping and
    inspection evidence the scope validator requires. The model only has to
    operate the proposal tools; the host supplies this provenance.
    """
    plan_id = str(getattr(plan, "plan_id", "") or "")
    try:
        plan_revision = int(getattr(plan, "revision", 0) or 0)
    except (TypeError, ValueError):
        plan_revision = 0
    steps = list(getattr(plan, "steps", []) or []) if plan is not None else []
    inspected = [_normalized_rel(item) for item in (inspected_files or []) if str(item).strip()]
    if not inspected and plan is not None:
        inspected = [
            _normalized_rel(item)
            for item in (getattr(plan, "files_to_inspect", []) or [])
            if str(item).strip()
        ]
    inspected_set = set(inspected)
    fallback_steps = (
        [str(getattr(steps[0], "step_id", "") or "")]
        if steps and getattr(steps[0], "step_id", "")
        else []
    )
    files: list[dict[str, Any]] = []
    for draft in drafts:
        rel = _normalized_rel(draft.file_path)
        entry: dict[str, Any] = {
            "path": draft.file_path,
            "explanation": draft.summary,
            "operation": draft.operation,
            "proposed_content": draft.proposed_content,
        }
        if plan_id:
            mapped_steps: list[str] = []
            for step in steps:
                expected = {
                    _normalized_rel(item)
                    for item in (getattr(step, "expected_files", []) or [])
                }
                step_id = str(getattr(step, "step_id", "") or "")
                if step_id and rel in expected:
                    mapped_steps.append(step_id)
            evidence = [draft.file_path] if rel in inspected_set else list(inspected[:1])
            entry.update(
                {
                    "plan_id": plan_id,
                    "plan_revision": plan_revision,
                    "step_ids": mapped_steps or fallback_steps,
                    "evidence": evidence,
                }
            )
        files.append(entry)
    payload: dict[str, Any] = {
        "type": "kali_change_proposal",
        "version": 1,
        "summary": (
            drafts[0].summary
            if len(drafts) == 1
            else f"Proposed changes to {len(drafts)} files"
        ),
        "rationale": rationale,
        "task_id": str(task_id or ""),
        "files": files,
    }
    if plan_id:
        payload["plan_id"] = plan_id
        payload["plan_revision"] = plan_revision
    return json.dumps(payload, ensure_ascii=False)
