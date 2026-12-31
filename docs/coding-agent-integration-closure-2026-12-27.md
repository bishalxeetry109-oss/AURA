# KALI coding-agent integration — closure verification (Stage 08)

_Date: 2026-12-27 (18:55–20:15 NST) · Branch `main`, HEAD `2cf13abe` · Windows ARM64,
Python 3.13.4, PySide6 6.11.0, Kilo CLI 7.8.40, Ollama 0.40.21_

This stage closes the gap register of
[`docs/coding-agent-integration-audit-2026-12-27.md`](coding-agent-integration-audit-2026-12-27.md)
with fresh execution evidence: every repair is re-checked in the current tree (the tree is
under concurrent edit), the full unit and UI suites are re-run, and the live multi-file
certification result is folded in.

## 1. Gap register closeout

| ID | At audit | Now | Evidence |
| --- | --- | --- | --- |
| G-01 | WORKING | WORKING | `tests/unit/test_kilo_acp.py`, `test_acp_protocol.py`; live ACP runs in Stage 07 |
| G-02 | WORKING | WORKING | `tests/unit/test_ollama_tool_bridge.py` (21 tests, 10/10 oversized-body repeats) |
| G-03 | WORKING | WORKING | `tests/unit/test_ide_context_server.py`, `tests/unit/test_stage06_9_1_security.py` |
| G-04 | BROKEN → fixed | **RESOLVED** | `FlowLayout.addStretch()` present; `tests/ui/test_stage06_5_5_session_ui.py` passes |
| G-05 | PARTIALLY INTEGRATED | **RESOLVED** | `ChatPanel.set_editor_context_provider` + `MainWindow._chat_editor_context_block`; `build_compact_chat_context`; `tests/ui/test_chat_editor_context.py` (5), `tests/unit/test_editor_context.py` (9) |
| G-06 | PARTIALLY INTEGRATED | **RESOLVED** | `src/aura/core/unsaved_overlay.py`; `ide_context_server` `--overlay`/`AURA_IDE_OVERLAY`; `tests/unit/test_unsaved_overlay.py` (7), `tests/ui/test_unsaved_overlay_wiring.py` (4) |
| G-07 | PARTIALLY INTEGRATED | **RESOLVED** | workspace-switch retirement guards in `chat_panel.py`; `tests/ui/test_workspace_switch_isolation.py` (11) |
| G-08 | MISSING | **RESOLVED** | `ide_diagnostics`, `ide_test_results`, `ide_dependencies`, `ide_open_files` in `ide_context_server` (17-tool read-only surface); `tests/unit/test_ide_context_state_tools.py` (6), `tests/ui/test_ide_state_wiring.py` (4) |
| G-09 | PARTIALLY INTEGRATED | **RESOLVED** (concurrent work) | `chat_panel_kilo.py::_auto_diagnostics_context`, wired in `chat_panel.py::_compose_prompt_with_attachments` |
| G-10 | PARTIALLY INTEGRATED | **RESOLVED** (concurrent work) | `chat_panel_kilo.py::_git_context_for_prompt`, wired in `_compose_prompt_with_attachments` |
| G-11 | PARTIALLY INTEGRATED | **RESOLVED** via G-08 | `ide_open_files` |
| G-12 | PARTIALLY INTEGRATED | **RESOLVED** | `agent_instructions.ask_instruction/debug_instruction/review_instruction/mode_request_instruction`; `_mode_contract_key`/`_apply_mode_contract`; `tests/ui/test_agent_mode_contracts.py` (4) |
| G-13 | PARTIALLY INTEGRATED | **RESOLVED** | `attach_context(..., source=...)` + digest; `_refresh_stale_attachments` (now in `chat_panel_context.py` mixin); `tests/ui/test_attachment_freshness.py` (5) |
| G-14 | BROKEN (concurrent WIP) | **RESOLVED** (concurrent work) | `tests/ui/test_agent_frontend_upgrade.py` passes (see §3) |
| G-15 | PARTIALLY INTEGRATED | unchanged | model params bar — outside the coding-agent integration scope |
| G-16 | FLAKY TEST | **RESOLVED** | `test_bridge_rejects_oversized_request_body` passed 10/10 sequentially; drain already handles the oversized body |
| G-17 | MODEL-LIMITED | unchanged | `qwen3:4b` / 3B planning limits — model/hardware boundary |
| G-18 | ENVIRONMENT-BLOCKED | unchanged | CPU prefill latency / cold ACP (~24 s initialize on this host) |
| G-19 | PARTIALLY INTEGRATED | partially addressed (concurrent work) | `chat_panel_context.py` mixin extracted; `chat_panel.py` still large |

## 2. Repairs verified present in the current tree

Re-checked after the concurrent edits by grep against the live source, not just the docs:

- `flow_layout.py`: `addStretch` defined (line 22).
- `main_window.py`: `set_editor_context_provider` wired (line 1098), `_chat_editor_context_block`
  (line 4986), `_dirty_editor_buffers`, `_ide_context_state_for_mcp`, `_attachment_fresh_text`.
- `chat_panel.py`: `_discard_retired_kilo_turn`, `_on_workspace_changed_coding_tasks`,
  `_kilo_mcp_specs` (overlay arg), `_compose_prompt_with_attachments` (editor context, git
  context, auto diagnostics), `_apply_mode_contract`, `set_unsaved_buffers_provider`,
  `set_ide_state_provider`.
- `chat_panel_context.py`: `_refresh_stale_attachments`.
- `chat_panel_kilo.py`: `set_editor_context_provider`, `_git_context_for_prompt`,
  `_auto_diagnostics_context`, `_on_verify_finished`.
- `ide_context_server.py`: `AURA_IDE_OVERLAY` / `--overlay`; 4 new tools registered and
  dispatched; `READ_ONLY_TOOL_NAMES` = 17.
- `agent_instructions.py`: `ask_instruction`, `debug_instruction`, `review_instruction`.

## 3. Verification runs (this stage)

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit -q` | **EXIT 0** (after fixing two concurrent defects, see §4) — 869 collected unit tests |
| Full UI suite, offscreen Qt, 4 chunks (253 test files, 990 tests collected) | **all four chunks EXIT 0** (`ui_chunk2_00`, `_01`, `_02b`, `_03b`) |
| `python -m pytest tests/unit/test_stage06_3_change_sets.py tests/unit/test_stage06_5_8_e2e_workflow.py tests/integration/test_stage07_live_multifile_certification.py -q` | **24 passed, 1 skipped** (opt-in live) |
| `tests/ui` gap-focused files (`test_workspace_switch_isolation`, `test_chat_editor_context`, `test_unsaved_overlay_wiring`, `test_ide_state_wiring`, `test_agent_mode_contracts`, `test_attachment_freshness`, `test_stage06_5_5_session_ui`, `test_agent_frontend_upgrade`) | **53 passed** (exit 0) |
| `python -m ruff check src scripts tests` | clean at stage start; touched files re-checked after edits |
| Live multi-file certification (`KALI_STAGE07_MULTIFILE_LIVE=1`, `granite4.1:3b`) | **PASS** — plan → proposal → apply (2 files) → verify (`{add: 5, summarize: 'sum=5'}`) → rollback → `rolled_back` on restart (549.6 s) |

### 3a. Gap-focused UI tests

`QT_QPA_PLATFORM=offscreen python -m pytest` on the eight gap-related UI files above →
**53 passed** in 230.9 s (exit 0).

Note on the single-process UI run: `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q`
in one process is cut off by this environment at ~29 min (`exit 127`). The suite is therefore
run in chunks; chunk 02 and 03 also hit the limit only when two chunks shared the CPU in
parallel, and both completed with `EXIT 0` when run alone. The numbers above are from the
chunked run, not a single-process run.

## 4. Defects found and fixed during closure (concurrent work)

Three items were broken in the tree while the closure runs were executing; each was fixed
narrowly:

1. **`src/aura/core/proposal_drafts.py` contained a raw NUL byte** in
   `if "\x00" in content:`. The module failed to import (`SyntaxError: source code string
   cannot contain null bytes`), which broke `tests/unit/test_mcp_server_stdio.py::test_proposal_server_stdio_round_trip` and every consumer of the proposal tools. Replaced
   the raw byte with the escape sequence `\x00` (file compiles, 12 114 bytes).
2. **`tests/unit/test_mcp_server_stdio.py`** asserted the proposal server exposes only
   `ide_propose_edit` and `ide_list_proposals`. The server now also exposes
   `ide_propose_file` (new-file proposals, used by the `ide_propose_file` draft flow), so the
   expected set was updated to the server's actual three-tool surface.
3. **`tests/unit/test_stage06_5_3_scope_enforcement.py::test_unsupported_operations_are_rejected_at_parse`** used `operation="create"` as its
   "unsupported" example; `create` (and `delete`) are now supported proposal operations, so
   the test failed with "Target file already exists" instead of a parse error. It now uses
   `operation="rename"`, preserving the test's intent (an unsupported operation is rejected
   at parse).

No production behavior was weakened for these; the proposal/draft contract additions are the
concurrent agent's feature work and the tests were updated to match it.

## 5. Live certification folded in (Stage 07, same day)

`docs/stage-07-multifile-live-certification.md` now records a **pass** on a disposable
two-file workspace with `granite4.1:3b` in 549.6 s: the model reads both files through
`kali-ide-context_ide_read_file`, produces a valid two-file plan and proposal, the ChangeSet
is applied only after the user actor approves, verification imports the patched modules
(`add(2,3)==5`, `summarize(2,3)=='sum=5'`), rollback restores both files, and the persisted
task reconciles to `rolled_back`. `qwen2.5-coder:3b` still produces zero tool events; the
failure boundary is model quality, not a gate.

## 6. Remaining limitations (honest)

- **Model quality**: small local models (`qwen2.5-coder:3b`, `qwen3:4b`) do not reliably call
  tools or emit contract-shaped JSON. `granite4.1:3b` passes multi-file certification but
  needs minutes of CPU prefill per turn (~171 s plan, ~162 s proposal on this host).
- **Cold ACP start**: `kilo acp initialize` takes ~24 s on this host (raised to
  `startup_timeout=90.0` in the live harness; production keeps its own timeout).
- **G-05 prompt cost**: the compact editor-context block is capped at 12 000 chars (~3k
  tokens), which is a real cost on CPU local models; it is skipped when the file is attached.
- **G-15 / G-19**: model params bar and chat-panel size are out of this repair's scope
  (`chat_panel.py` was partly decomposed by the concurrent agent into `chat_panel_context.py`).
- **UI suite**: single-process run exceeds this environment's ~29 min process limit; use the
  chunked invocation.
- Nothing was committed, pushed or reset; the tree keeps hundreds of pre-existing
  uncommitted/untracked files, and concurrent edits in `chat_panel.py`, `chat_panel_kilo.py`,
  `main_window.py`, `ide_context_server.py`, `proposal_tool_server.py`, `proposal_drafts.py`
  were preserved.

## 7. Acceptance-test readiness (updated)

| Acceptance test | Readiness | Notes |
| --- | --- | --- |
| 1. Agent understands currently open file | **READY** | G-05 editor context block + G-06 unsaved overlay; tested |
| 2. Investigate a bug across files via real tools | **READY** | live-certified tool path; Stage 07 reads two files |
| 3. Structured plan grounded in project | **READY (model caveat)** | read-before-plan validator; `granite4.1:3b` passes live |
| 4. Correct reviewable multi-file proposal | **READY (model caveat)** | live-certified on two files with `granite4.1:3b` |
| 5. Approve → apply → verify → report | **READY** | live-certified (single and multi-file) |

**Bottom line:** the coding-agent integration gaps from the audit are closed with regression
tests and live evidence; the remaining gaps are model-quality and host-speed limits, not
integration defects.
