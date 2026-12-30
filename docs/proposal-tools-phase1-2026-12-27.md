# Phase 1 — Proposal-only MCP tools for model-initiated edits

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Why

The coding agent could only propose edits by emitting a `kali_change_proposal` JSON envelope in
assistant text, which small local models (3B class) fail. Phase 1 adds a tool-based path that
records drafts without touching workspace files, so the user-approval / transaction-engine
boundary is unchanged.

## What was added

### `src/aura/core/proposal_drafts.py`

- `propose_edit(store, workspace_root, path, edits, expected_sha=..., summary=...)` applies exact
  search/replace edits **in memory** and stores the draft in the app-data JSON store.
  - Rejects absolute paths, traversal/escapes, secret-like file names, binary/UTF-8-invalid
    files, files over 512 KB, empty edit lists, search text that is missing or ambiguous
    (matches more than one location), and a mismatched `expected_sha`.
  - A second edit to the same path chains on top of the existing draft's proposed content while
    keeping the on-disk original content/hash for the change-set validator.
  - Cap: 20 drafted files per session.
- `load_drafts`, `clear_drafts`, `summarize_drafts`.
- `build_proposal_envelope(drafts, task_id=...)` renders drafts as the existing
  `kali_change_proposal` envelope so validation/scope checks/diff review stay in one path.

### `src/aura/integrations/proposal_tool_server.py`

Stdio MCP server (`kali-ide-proposals`, JSON-RPC 2.0, same shape as the IDE context server):

| Tool | Purpose |
| --- | --- |
| `ide_propose_edit` | Draft exact search/replace edits to an existing workspace file. |
| `ide_list_proposals` | List pending drafts for the current workspace. |

It has no write/delete/shell capability; its only output is the app-data draft store.

### Chat panel wiring

- `ChatPanel._kilo_mcp_specs()` adds the `kali-ide-proposals` server spec with
  `--root <workspace> --drafts <data_dir>/proposal_drafts.json --session <id>`.
- `ChatPanel._kilo_mcp_read_only_tools()` appends
  `kali-ide-proposals_{ide_propose_edit,ide_list_proposals}` to the compact agent allowlist
  (also kept in the lean profile so editing remains possible for small models).
- `ChatPanel._consume_proposal_drafts(session_id)` runs when a Kilo turn completes without a
  text proposal: it loads drafts for the turn's workspace, converts them to the existing
  envelope, clears the store, and calls `_handle_kilo_change_proposal` — so plan-scope checks,
  duplicate/lock checks, diff review and user-only approval are all reused unchanged.

## Tests

- `tests/unit/test_proposal_drafts.py` (11): draft creation without touching the workspace,
  chained edits, stale `expected_sha`, missing/ambiguous search, empty edits, path escape and
  secret-file refusal, missing file / workspace mismatch, envelope validation via
  `parse_proposal_response`, summarize + clear.
- `tests/unit/test_proposal_tool_server.py` (5): tool names are proposal-only, initialize /
  tools/list, successful draft call leaves the file untouched, invalid path returns an `isError`
  tool result, list/unknown tool.
- `tests/ui/test_proposal_tools_wiring.py` (4): MCP spec args, allowlist entries, draft
  consumption builds the change-proposal envelope and clears the store, empty-store no-op.
- Updated existing allowlist/spec-list assertions in `test_lean_local_tools.py`,
  `test_kilo_runtime_parameters.py`, `test_mcp_startup_failure_cache.py`,
  `test_stage05_14_mcp_project_settings.py` for the new server.

## Verification

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit/test_proposal_drafts.py tests/unit/test_proposal_tool_server.py -q` | 18 passed |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_proposal_tools_wiring.py -q` | 4 passed |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_lean_local_tools.py tests/ui/test_kilo_runtime_parameters.py tests/ui/test_mcp_startup_failure_cache.py tests/ui/test_stage05_14_mcp_project_settings.py tests/ui/test_unsaved_overlay_wiring.py -q` | passed |
| `python -m ruff check …` on changed/new files | clean |

## Follow-up (same day): create / delete drafts

The change-set and proposal validators now accept `create` and `delete` operations, so the
proposal server exposes two more proposal-only tools:

- `ide_propose_file(path, content)` — draft a brand-new file (must not exist yet).
- `ide_propose_delete(path)` — draft deletion of an existing file (still requires approval).

`proposal_drafts.propose_file` / `propose_delete` store the drafts with the matching
`operation`, and `build_proposal_envelope` forwards the operation. Tests:
`test_proposal_drafts.py::test_create_and_delete_drafts_validate_as_envelopes`,
`test_proposal_tool_server.py::test_create_and_delete_tools_draft_without_touching_files`
(both verify nothing is written/deleted before approval), plus updated allowlist
expectations in `test_kilo_runtime_parameters.py` / `test_mcp_startup_failure_cache.py`.

## Not done yet / next

- **Live certification:** a real Kilo + Ollama turn calling `ide_propose_edit` end to end.
- **Scope linkage:** drafts carry no plan `step_ids` yet; accepted-plan scope validation still
  runs through the existing envelope path.
