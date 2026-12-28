"""Proposal-only MCP server: records model edits as drafts, never writes files.

Tools:
  ide_propose_edit  record one or more exact search/replace edits to an existing file
  ide_propose_file  record a draft for a new file that does not exist yet
  ide_propose_delete  record a draft that deletes an existing file (still needs approval)
  ide_propose_rename  record a rename as a create + delete draft pair
  ide_list_proposals  list the drafts queued for the current workspace

Security boundary: drafts live in the app data directory (``--drafts``); the
workspace is read-only from this server, paths are workspace-contained and
secret-like files are refused. Approval and application still happen only in
the IDE through the existing ChangeSet transaction engine.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from aura.core.proposal_drafts import (
    ProposalDraftError,
    load_drafts,
    propose_delete,
    propose_edit,
    propose_file,
    propose_rename,
    summarize_drafts,
)
from aura.integrations.ide_context_server import MCP_PROTOCOL_VERSION

MAX_EDITS = 50

_TOOLS: list[dict[str, Any]] = [
    {
        "name": "ide_propose_edit",
        "description": (
            "Draft a change to an existing workspace file as exact search/replace edits. "
            "The user reviews and approves the diff in the IDE afterwards; workspace files "
            "are not modified by this tool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path of the existing file.",
                },
                "edits": {
                    "type": "array",
                    "description": "Exact search/replace edits applied in order.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "search": {"type": "string"},
                            "replace": {"type": "string"},
                        },
                        "required": ["search", "replace"],
                    },
                },
                "expected_sha": {
                    "type": "string",
                    "description": "Optional sha256 of the file as read; guards against stale edits.",
                },
                "summary": {"type": "string", "description": "Short explanation of the change."},
            },
            "required": ["path", "edits"],
        },
    },
    {
        "name": "ide_propose_file",
        "description": (
            "Draft a brand-new workspace file with full content. The file must not exist yet; "
            "the user reviews and approves the diff before anything is written."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path of the file to create.",
                },
                "content": {
                    "type": "string",
                    "description": "Complete UTF-8 content for the new file.",
                },
                "summary": {"type": "string", "description": "Short explanation of the new file."},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "ide_propose_delete",
        "description": (
            "Draft the deletion of an existing workspace file. The user reviews the diff "
            "and approves before the file is removed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path of the file to delete.",
                },
                "summary": {"type": "string", "description": "Short reason for the deletion."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "ide_propose_rename",
        "description": (
            "Draft a rename: the file is recreated at the new path and removed from the "
            "old path. The user reviews the diff and approves before anything changes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative path of the existing file.",
                },
                "new_path": {
                    "type": "string",
                    "description": "Workspace-relative destination path (must not exist).",
                },
                "summary": {"type": "string", "description": "Short reason for the rename."},
            },
            "required": ["path", "new_path"],
        },
    },
    {
        "name": "ide_list_proposals",
        "description": "List the drafted edits waiting for review in the IDE.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

_TOOL_NAMES = {tool["name"] for tool in _TOOLS}
PROPOSAL_TOOL_NAMES: tuple[str, ...] = tuple(tool["name"] for tool in _TOOLS)


class DraftContext:
    def __init__(self, root: Path | str, drafts_path: str, session: str = "") -> None:
        self.root = Path(root).resolve()
        self.drafts_path = str(drafts_path or "")
        self.session = str(session or "")

    def drafts(self):
        if not self.drafts_path:
            return []
        return load_drafts(self.drafts_path, workspace_root=self.root)

    def propose_file(self, arguments: dict[str, Any]) -> str:
        if not self.drafts_path:
            return "Error: no draft store is configured for this session."
        draft = propose_file(
            self.drafts_path,
            self.root,
            str(arguments.get("path") or ""),
            arguments.get("content"),
            summary=str(arguments.get("summary") or ""),
            session=self.session,
        )
        return (
            f"Drafted new file {draft.file_path} ({len(draft.proposed_content)} chars, "
            f"proposed {draft.proposed_hash[:12]}). The user will review the diff in the IDE; "
            "the file has not been modified."
        )

    def propose_delete(self, arguments: dict[str, Any]) -> str:
        if not self.drafts_path:
            return "Error: no draft store is configured for this session."
        draft = propose_delete(
            self.drafts_path,
            self.root,
            str(arguments.get("path") or ""),
            summary=str(arguments.get("summary") or ""),
            session=self.session,
        )
        return (
            f"Drafted deletion of {draft.file_path}: original {draft.original_hash[:12]}. "
            "The user will review the diff in the IDE; the file has not been modified."
        )

    def propose_rename(self, arguments: dict[str, Any]) -> str:
        if not self.drafts_path:
            return "Error: no draft store is configured for this session."
        created, removed = propose_rename(
            self.drafts_path,
            self.root,
            str(arguments.get("path") or ""),
            str(arguments.get("new_path") or ""),
            summary=str(arguments.get("summary") or ""),
            session=self.session,
        )
        return (
            f"Drafted rename {removed.file_path} -> {created.file_path}. "
            "The user will review the diff in the IDE; the file has not been modified."
        )

    def propose_edit(self, arguments: dict[str, Any]) -> str:
        if not self.drafts_path:
            return "Error: no draft store is configured for this session."
        edits = arguments.get("edits")
        if isinstance(edits, list) and len(edits) > MAX_EDITS:
            return f"Error: too many edits in one call (max {MAX_EDITS})."
        draft = propose_edit(
            self.drafts_path,
            self.root,
            str(arguments.get("path") or ""),
            edits if isinstance(edits, list) else [],
            expected_sha=str(arguments.get("expected_sha") or ""),
            summary=str(arguments.get("summary") or ""),
            session=self.session,
        )
        return (
            f"Drafted {draft.file_path}: original {draft.original_hash[:12]} -> "
            f"proposed {draft.proposed_hash[:12]}. The user will review the diff in the IDE; "
            "the file has not been modified."
        )


def _log(message: str) -> None:
    try:
        sys.stderr.write(f"[kali-ide-proposals] {message}\n")
        sys.stderr.flush()
    except Exception:
        pass


def _call_tool(ctx: DraftContext, name: str, arguments: dict[str, Any]) -> str:
    if name == "ide_propose_edit":
        return ctx.propose_edit(arguments)
    if name == "ide_propose_file":
        return ctx.propose_file(arguments)
    if name == "ide_propose_delete":
        return ctx.propose_delete(arguments)
    if name == "ide_propose_rename":
        return ctx.propose_rename(arguments)
    if name == "ide_list_proposals":
        return summarize_drafts(ctx.drafts())
    return f"Error: unknown tool {name!r}"


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _dispatch(ctx: DraftContext, message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    if not isinstance(method, str):
        return None
    if request_id is None:
        return None
    params = message.get("params") or {}
    if not isinstance(params, dict):
        params = {}
    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "kali-ide-proposals", "version": "1.0.0"},
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": list(_TOOLS)})
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        if name not in _TOOL_NAMES:
            return _error(request_id, -32602, f"Unknown tool: {name}")
        try:
            text = _call_tool(ctx, name, arguments)
            is_error = False
        except ProposalDraftError as exc:
            text = f"Error: {exc}"
            is_error = True
        except Exception as exc:
            _log(f"tool {name} failed: {exc}")
            text = f"Error: {type(exc).__name__}: {exc}"
            is_error = True
        return _result(
            request_id,
            {"content": [{"type": "text", "text": text}], "isError": is_error},
        )
    if method in {"resources/list", "resources/templates/list", "prompts/list"}:
        key = method.split("/")[0]
        return _result(request_id, {key: []})
    return _error(request_id, -32601, f"Method not found: {method}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KALI proposal-only MCP server")
    parser.add_argument("--root", default="", help="Workspace root (default: cwd)")
    parser.add_argument("--drafts", default="", help="Draft store JSON path in the app data dir")
    parser.add_argument("--session", default="", help="ACP session identifier")
    args = parser.parse_args(argv)
    root = Path(args.root or os.environ.get("AURA_IDE_ROOT") or os.getcwd())
    drafts = args.drafts or os.environ.get("AURA_PROPOSAL_DRAFTS", "")
    ctx = DraftContext(root, drafts, session=args.session)
    _log(f"serving proposal drafts for {ctx.root}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(message, dict):
            continue
        try:
            response = _dispatch(ctx, message)
        except Exception as exc:
            _log(f"dispatch failed: {exc}")
            response = _error(message.get("id"), -32603, f"Internal error: {exc}")
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
