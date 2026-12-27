"""Validated structured change proposals emitted by the Kilo coding agent.

Only an explicit ``kali_change_proposal`` JSON envelope is considered. Tool
call JSON and ordinary Markdown remain ordinary assistant output. The model
supplies desired content; KALI re-reads workspace files and computes every
authoritative hash locally before creating a Stage 06.3 change set.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.core.change_proposals import (
    ProposalError,
    _sha256_path,
    _sha256_text,
)
from aura.core.change_sets import ChangeSet, ChangeSetService
from aura.core.file_application import validate_workspace_destination, validate_workspace_target

PROPOSAL_TYPE = "kali_change_proposal"
SUPPORTED_VERSION = 1
MAX_RESPONSE_BYTES = 2_000_000
MAX_FILES = 64
_FENCE_RE = re.compile(
    r"```(?P<lang>kali-change-proposal|json)\s*\n?(?P<body>.*?)```",
    re.DOTALL | re.IGNORECASE,
)
_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class ChangeProposalContractError(ProposalError):
    """A structured Kilo proposal failed conservative validation."""


class ChangeProposalFormatError(ChangeProposalContractError):
    """The model response could not be parsed as the proposal envelope."""


class ProposalProvenanceError(ProposalError):
    """A proposal response is not tied to the completed ACP turn it claims."""


@dataclass(frozen=True)
class ProposalResponseProvenance:
    """Identity of a completed assistant response eligible for proposal parsing."""

    session_id: str
    task_id: str
    workspace_root: str
    conversation_id: str = ""
    response_sha256: str = ""
    source: str = "completed_assistant"
    complete: bool = True


def response_digest(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def validate_proposal_provenance(
    provenance: ProposalResponseProvenance | None,
    *,
    expected_session_id: str = "",
    expected_task_id: str = "",
    expected_workspace: str = "",
    response_text: str | None = None,
) -> None:
    if provenance is None:
        raise ProposalProvenanceError("Completed Kilo response provenance is required")
    if not provenance.complete or provenance.source != "completed_assistant":
        raise ProposalProvenanceError(
            "Only a completed assistant response may propose changes"
        )
    if not provenance.session_id or not provenance.task_id or not provenance.workspace_root:
        raise ProposalProvenanceError("Completed response identity is incomplete")
    if expected_session_id and provenance.session_id != expected_session_id:
        raise ProposalProvenanceError("Proposal response belongs to a different ACP session")
    if expected_task_id and provenance.task_id != expected_task_id:
        raise ProposalProvenanceError("Proposal response belongs to a different user task")
    if expected_workspace:
        try:
            same_workspace = Path(provenance.workspace_root).resolve() == Path(
                expected_workspace
            ).resolve()
        except OSError as exc:
            raise ProposalProvenanceError(
                "Proposal response workspace could not be resolved"
            ) from exc
        if not same_workspace:
            raise ProposalProvenanceError(
                "Proposal response belongs to a different workspace"
            )
    if provenance.response_sha256 and response_text is not None:
        if provenance.response_sha256 != response_digest(response_text):
            raise ProposalProvenanceError(
                "Proposal response does not match the completed assistant message"
            )


@dataclass
class ProposedFileChange:
    path: str
    explanation: str
    operation: str
    original_content: str
    proposed_content: str
    original_hash: str
    proposed_hash: str
    expected_original_hash: str = ""
    proposed_hash_supplied: str = ""
    plan_id: str = ""
    plan_revision: int = 0
    step_ids: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)

    def to_change_set_entry(self) -> dict[str, Any]:
        return {
            "file_path": self.path,
            "original_content": self.original_content,
            "proposed_content": self.proposed_content,
            "summary": self.explanation,
            "operation": self.operation,
            "plan_id": self.plan_id,
            "plan_revision": self.plan_revision,
            "step_ids": list(self.step_ids),
            "evidence": list(self.evidence),
        }


@dataclass
class ValidatedKiloProposal:
    summary: str
    rationale: str
    task_id: str
    verification_suggestions: list[str] = field(default_factory=list)
    files: list[ProposedFileChange] = field(default_factory=list)

    def to_change_set_entries(self) -> list[dict[str, Any]]:
        return [item.to_change_set_entry() for item in self.files]


def _parse_json_object(text: str, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ChangeProposalFormatError(
            f"Malformed {label}: JSON could not be parsed ({exc.msg})"
        ) from exc
    if not isinstance(payload, dict):
        raise ChangeProposalFormatError(f"Malformed {label}: expected a JSON object")
    return payload


def _is_proposal_payload(payload: dict[str, Any]) -> bool:
    return payload.get("type") == PROPOSAL_TYPE or "kali_change_proposal" in payload


def extract_proposal_payload(text: str) -> dict[str, Any] | None:
    """Return a proposal payload only when an explicit KALI envelope is present."""
    raw = (text or "").lstrip("\ufeff")
    if len(raw.encode("utf-8", errors="replace")) > MAX_RESPONSE_BYTES:
        raise ChangeProposalFormatError(
            f"Assistant response exceeds the maximum proposal size ({MAX_RESPONSE_BYTES} bytes)"
        )
    stripped = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not stripped:
        return None
    fences = list(_FENCE_RE.finditer(stripped))
    if fences:
        candidates: list[dict[str, Any]] = []
        for match in fences:
            language = match.group("lang").strip().lower()
            block = match.group("body").strip()
            if language != "kali-change-proposal" and PROPOSAL_TYPE not in block:
                continue
            candidates.append(_parse_json_object(block, label="change proposal fence"))
        if len(candidates) > 1:
            raise ChangeProposalFormatError(
                "Ambiguous response: multiple change proposal payloads were found"
            )
        if candidates:
            payload = candidates[0]
            if not _is_proposal_payload(payload):
                raise ChangeProposalFormatError(
                    "Structured proposal fence is missing the kali_change_proposal marker"
                )
            return payload
    if stripped.startswith("{") or stripped.startswith("```"):
        unboxed = stripped
        if unboxed.startswith("```"):
            unboxed = re.sub(r"^```(?:json)?\s*", "", unboxed, flags=re.IGNORECASE)
            unboxed = re.sub(r"\s*```$", "", unboxed)
        if PROPOSAL_TYPE in unboxed or '"kali_change_proposal"' in unboxed:
            payload = _parse_json_object(unboxed, label="change proposal")
            if not _is_proposal_payload(payload):
                raise ChangeProposalFormatError(
                    "Structured proposal is missing the kali_change_proposal marker"
                )
            return payload
    lowered = stripped.lower()
    if "kali_change_proposal" in lowered or "```kali-change-proposal" in lowered:
        raise ChangeProposalFormatError(
            "Malformed change proposal: expected one fenced kali-change-proposal JSON object"
        )
    return None


def _require_string(payload: dict[str, Any], key: str, *, allow_empty: bool = False) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ChangeProposalFormatError(f"Change proposal field '{key}' must be a string")
    if not allow_empty and not value.strip():
        raise ChangeProposalFormatError(f"Change proposal field '{key}' is required")
    return value


def _validate_hash_option(value: Any, key: str, file_path: str) -> str:
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not _HEX_RE.match(value.strip().lower()):
        raise ChangeProposalFormatError(
            f"Field '{key}' for {file_path} must be a 64-character SHA-256 hex digest"
        )
    return value.strip().lower()


def validate_proposal_payload(
    payload: dict[str, Any],
    workspace_root: Path | str,
    *,
    max_files: int = MAX_FILES,
) -> ValidatedKiloProposal:
    if not isinstance(payload, dict):
        raise ChangeProposalContractError("Change proposal payload must be an object")
    if payload.get("type") != PROPOSAL_TYPE:
        raise ChangeProposalFormatError(
            f"Change proposal type must be '{PROPOSAL_TYPE}'"
        )
    version = payload.get("version", SUPPORTED_VERSION)
    if isinstance(version, bool) or not isinstance(version, int) or version != SUPPORTED_VERSION:
        raise ChangeProposalFormatError(
            f"Unsupported change proposal version: {version!r}"
        )
    summary = _require_string(payload, "summary")
    rationale = _require_string(payload, "rationale", allow_empty=True)
    task_id = payload.get("task_id", "")
    if task_id is None:
        task_id = ""
    if not isinstance(task_id, str):
        raise ChangeProposalContractError("Change proposal field 'task_id' must be a string")
    top_plan_id = payload.get("plan_id", "")
    if top_plan_id is None:
        top_plan_id = ""
    if not isinstance(top_plan_id, str):
        raise ChangeProposalContractError("Change proposal field 'plan_id' must be a string")
    top_plan_revision = payload.get("plan_revision", 0)
    if isinstance(top_plan_revision, bool) or not isinstance(top_plan_revision, int):
        raise ChangeProposalContractError(
            "Change proposal field 'plan_revision' must be an integer"
        )
    suggestions = payload.get("verification_suggestions", [])
    if suggestions is None:
        suggestions = []
    if not isinstance(suggestions, list) or not all(
        isinstance(item, str) for item in suggestions
    ):
        raise ChangeProposalContractError(
            "Change proposal field 'verification_suggestions' must be a list of strings"
        )
    files_payload = payload.get("files")
    if not isinstance(files_payload, list) or not files_payload:
        raise ChangeProposalFormatError("Change proposal must include a non-empty files list")
    if len(files_payload) > max_files:
        raise ChangeProposalFormatError(
            f"Change proposal exceeds the maximum file count ({max_files})"
        )
    root = Path(workspace_root).resolve()
    seen_paths: set[str] = set()
    validated: list[ProposedFileChange] = []
    for index, item in enumerate(files_payload):
        if not isinstance(item, dict):
            raise ChangeProposalFormatError(
                f"File proposal #{index + 1} must be an object"
            )
        raw_path = item.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ChangeProposalFormatError(
                f"File proposal #{index + 1} is missing a file path"
            )
        explanation = _require_string(item, "explanation", allow_empty=True)
        operation = item.get("operation", "replace")
        if not isinstance(operation, str) or operation.strip().lower() not in {
            "replace",
            "create",
            "delete",
        }:
            raise ChangeProposalFormatError(
                f"Unsupported file operation for {raw_path}: {operation!r}"
            )
        operation = operation.strip().lower()
        if "proposed_content" not in item or not isinstance(item["proposed_content"], str):
            raise ChangeProposalFormatError(
                f"File proposal for {raw_path} is missing proposed_content"
            )
        proposed_content = item["proposed_content"]
        if operation == "delete" and proposed_content.strip():
            raise ChangeProposalFormatError(
                f"Delete proposal for {raw_path} must have empty proposed_content"
            )
        if "\x00" in proposed_content:
            raise ChangeProposalFormatError(
                f"Binary content is not supported for {raw_path}"
            )
        item_plan_id = item.get("plan_id", top_plan_id)
        if item_plan_id is None:
            item_plan_id = ""
        if not isinstance(item_plan_id, str):
            raise ChangeProposalContractError(
                f"Plan id for {raw_path} must be a string"
            )
        item_plan_revision = item.get("plan_revision", top_plan_revision)
        if isinstance(item_plan_revision, bool) or not isinstance(
            item_plan_revision, int
        ):
            raise ChangeProposalContractError(
                f"Plan revision for {raw_path} must be an integer"
            )
        step_ids_raw = item.get("step_ids", [])
        if step_ids_raw is None:
            step_ids_raw = []
        if not isinstance(step_ids_raw, list) or not all(
            isinstance(value, str) for value in step_ids_raw
        ):
            raise ChangeProposalContractError(
                f"Field 'step_ids' for {raw_path} must be a list of strings"
            )
        evidence_raw = item.get("evidence", [])
        if evidence_raw is None:
            evidence_raw = []
        if not isinstance(evidence_raw, list) or not all(
            isinstance(value, str) for value in evidence_raw
        ):
            raise ChangeProposalContractError(
                f"Field 'evidence' for {raw_path} must be a list of strings"
            )
        try:
            if operation == "create":
                target = validate_workspace_destination(root, raw_path)
            else:
                target = validate_workspace_target(root, raw_path)
            relative = target.relative_to(root).as_posix()
        except ProposalError as exc:
            raise ChangeProposalContractError(str(exc)) from exc
        key = relative.casefold()
        if key in seen_paths:
            raise ChangeProposalFormatError(
                f"Duplicate target path in change proposal: {relative}"
            )
        seen_paths.add(key)
        if operation == "create":
            original_content = ""
            local_original_hash = _sha256_text("")
        else:
            try:
                raw_bytes = target.read_bytes()
                if b"\x00" in raw_bytes[:8192]:
                    raise ChangeProposalContractError(
                        f"Binary source files are not supported: {relative}"
                    )
                original_content = raw_bytes.decode("utf-8")
            except ChangeProposalContractError:
                raise
            except UnicodeDecodeError as exc:
                raise ChangeProposalContractError(
                    f"Only UTF-8 text files are supported: {relative}"
                ) from exc
            except OSError as exc:
                raise ChangeProposalContractError(
                    f"Target file could not be read: {relative} ({exc})"
                ) from exc
            local_original_hash = _sha256_text(original_content)
            if _sha256_path(target) != local_original_hash:
                raise ChangeProposalContractError(
                    f"Local hash refresh failed for {relative}"
                )
        expected = _validate_hash_option(
            item.get("expected_original_hash"), "expected_original_hash", relative
        )
        if expected and expected != local_original_hash:
            raise ChangeProposalContractError(
                f"Stale proposal for {relative}: expected original hash does not match the workspace"
            )
        local_proposed_hash = _sha256_text(proposed_content)
        supplied_proposed = _validate_hash_option(
            item.get("proposed_hash"), "proposed_hash", relative
        )
        if supplied_proposed and supplied_proposed != local_proposed_hash:
            raise ChangeProposalContractError(
                f"Proposed content hash mismatch for {relative}"
            )
        validated.append(
            ProposedFileChange(
                path=relative,
                explanation=explanation,
                operation=operation,
                original_content=original_content,
                proposed_content=proposed_content,
                original_hash=local_original_hash,
                proposed_hash=local_proposed_hash,
                expected_original_hash=expected,
                proposed_hash_supplied=supplied_proposed,
                plan_id=item_plan_id.strip(),
                plan_revision=int(item_plan_revision),
                step_ids=[value.strip() for value in step_ids_raw if value.strip()],
                evidence=[value.strip() for value in evidence_raw if value.strip()],
            )
        )
    return ValidatedKiloProposal(
        summary=summary,
        rationale=rationale,
        task_id=task_id,
        verification_suggestions=list(suggestions),
        files=validated,
    )


def parse_proposal_response(
    text: str,
    workspace_root: Path | str,
    *,
    max_files: int = MAX_FILES,
) -> ValidatedKiloProposal | None:
    payload = extract_proposal_payload(text)
    if payload is None:
        return None
    return validate_proposal_payload(payload, workspace_root, max_files=max_files)


def create_change_set_from_response(
    text: str,
    change_set_service: ChangeSetService,
    workspace_root: Path | str,
    *,
    task_id: str = "",
) -> ChangeSet | None:
    proposal = parse_proposal_response(
        text,
        workspace_root,
        max_files=getattr(change_set_service, "max_files", MAX_FILES),
    )
    if proposal is None:
        return None
    return change_set_service.create_change_set(
        workspace_root,
        proposal.to_change_set_entries(),
        task_id=proposal.task_id or str(task_id or ""),
        summary=proposal.summary,
        instruction=proposal.rationale,
        verification_suggestions=proposal.verification_suggestions,
    )
