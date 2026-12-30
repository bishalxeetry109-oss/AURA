# KALI Stage 02 — Architecture Cleanup Report

Date: 2026-12-29
Branch: `feat/agent-chat-3d` at `768a53e3`
Scope: follow-up to Stage 01 findings — reduce import cycles, remove duplicated
MCP JSON-RPC helpers, and stabilize the three parallel-flaky UI tests.

## 1. Changes implemented

### Import-cycle reduction

- Extracted rail icon SVG rendering out of `aura/ui/main_window.py` into
  `aura/ui/widgets/rail_icons.py` (`RAIL_ICONS`, `RAIL_ICON_SVG`,
  `RAIL_ICON_GLYPHS`, `rail_icon`).
- `main_window_rail.py` and `main_window_titlebar.py` now import the shared
  renderer directly instead of calling back into `aura.ui.main_window`.
- This removes both `main_window` ↔ `main_window_rail` and `main_window` ↔
  `main_window_titlebar` two-module import cycles.
- Also removed the unused duplicate `_RAIL_ICON_GLYPHS` dictionary from
  `main_window.py`.

Remaining static cycles deliberately retained:

- `change_proposals` → `file_application` is a function-scoped lazy import in
  `ApplicationBoundary`; the module-level runtime dependency is one-way.
- `code_editor_workers` → `code_editor` is a `TYPE_CHECKING`-only annotation
  import, not a runtime cycle.
- `chat_panel_session_store` → `chat_panel` is a function-scoped lazy import.

No runtime import behavior or ACP architecture was changed.

### Duplicate JSON-RPC helpers removed

- Added `aura/integrations/jsonrpc.py` with shared `result` and `error`
  envelope builders.
- `ide_context_server.py` and `proposal_tool_server.py` now use the shared
  helpers instead of carrying identical `_result`/`_error` definitions.

### Parallel-flaky UI tests stabilized

- `tests/ui/test_minimap_ripple.py`: replaced fixed 380 ms waits with a bounded
  polling helper that waits for the ripple animation to report completion
  (`ripple_progress() >= 1.0`) while keeping the same assertions.
- `tests/ui/test_ui18_design_language.py`:
  - added short event-loop settling after window resizes before checking
    status-bar compaction.
  - cleared the background watcher marker after opening the temporary
    workspace so the indexing-status assertions test the mapping directly
    instead of racing a background watcher.

## 2. Files added / modified

Added:

- `src/aura/integrations/jsonrpc.py`
- `src/aura/ui/widgets/rail_icons.py`
- `docs/kali-stage-02-architecture-cleanup-report.md`

Modified:

- `src/aura/ui/main_window.py`
- `src/aura/ui/widgets/main_window_rail.py`
- `src/aura/ui/widgets/main_window_titlebar.py`
- `src/aura/integrations/ide_context_server.py`
- `src/aura/integrations/proposal_tool_server.py`
- `tests/ui/test_minimap_ripple.py`
- `tests/ui/test_ui18_design_language.py`
- `pyproject.toml` (line-length ignore for inline SVG path constants in
  `rail_icons.py`)

Removed: none.

## 3. Verification

- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src tests scripts` — exit 0.
- Targeted tests:
  - HTTP/JSON-RPC server tests: `test_ide_context_state_tools.py`,
    `test_proposal_tool_server.py`, `test_mcp_server_stdio.py` — passed.
  - Main-window chrome tests: `test_main_window.py`,
    `test_main_window_chrome.py`, `test_rail_header.py`,
    `test_workbench_shell.py` — passed.
  - Flaky test files under parallel mode (`-n 3 --dist loadfile`) — passed.
  - Stabilized design/ripple tests — passed.
- Full serial suite `python -m pytest -q` — exit 0, no failures
  (pre-existing warnings only).

## 4. Remaining technical debt

- The lazy import boundaries listed above are intentionally retained.
- Frontend modernization can now build on a codebase with fewer top-level
  cross-module cycles and a single shared JSON-RPC response helper.
