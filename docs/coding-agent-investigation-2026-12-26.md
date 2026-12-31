# KALI — project-wide coding-agent failure investigation

_Date: 2026-12-26 · Host: Windows ARM64, Python 3.13.4, PySide6 6.11.0, httpx 0.28.1, pydantic 2.13.4, Kilo CLI 7.8.40, Ollama 0.40.21_

Scope: read-only investigation of the existing KALI repository, one verified repair in the model
tool bridge, and a prioritised register. Nothing was committed; no existing work was reverted.
The working tree was being edited concurrently by another agent (`chat_panel.py`,
`tests/integration/test_stage06_9_live_proposal_certification.py`,
`tests/ui/test_stage06_8_plan_retry_ui.py`), so those files were inspected but not modified.

---

## 1. Repository inventory (verified)

| Area | Location | Count |
| --- | --- | --- |
| Python package | `src/aura` | 156 modules |
| UI widgets | `src/aura/ui/widgets` | 66 files |
| Services | `src/aura/services` | 8 modules |
| Integrations | `src/aura/integrations` | 11 modules |
| Core workflow | `src/aura/core` | 62 modules |
| Tests | `tests/` | 86 unit, ~100 UI, 4 integration, fixtures for ACP/MCP |
| Scripts | `scripts/` | `dev.py`, `check.py`, `diagnose_agent.py`, `verify_stage06_8.py`, probes |
| Docs | `docs/` | 160 stage/feature notes + prior audits |

Entry point: `aura.app:main` (`kali` / `aura-ide` console scripts; `python scripts/dev.py`).
Composition root: `aura.core.application_controller.ApplicationController`.
Agent runtime: Kilo ACP only (`aura.integrations.kilo_acp`), transport `acp_transport`,
process `kilo_process`, config `kilo_config`, tool bridge `ollama_tool_bridge`,
read-only MCP server `ide_context_server` (13 tools).

## 2. Coding-agent execution trace (verified in source)

```
ChatPanel.send_message()                    chat_panel.py
  └─ _compose_prompt_with_attachments()      repo-map + embeddings + attachments
  └─ _route_prompt → _send_kilo → _start_kilo_task   chat_panel_kilo.py
        model capability gate (bridge-backed verification)   ai/model_compatibility.py
        _fit_prompt_to_budget()                             core/agent_budget.py
        /plan contract                                      core/agent_instructions.py
        KiloConfigManager.ensure_local_ollama / ensure_local_agent
            provider.ollama.options.baseURL = bridge http://127.0.0.1:11455/v1
        MCP specs: kali-ide-context + workspace MCP servers (read-only allowlist)
  └─ _KiloConnectWorker → KiloACPClient.connect()/initialize()   (off GUI thread)
  └─ KiloWorker.run() (threading.Thread, not QThread)
        ensure_session / create_session → set_model → session/prompt
  └─ ACPTransport reader thread → KiloACPClient._on_notification → _map_update
  └─ client.on_event = panel._dispatch_acp_event → acp_event signal → _on_kilo_event
  └─ send_prompt returns stopReason → _on_kilo_done
        inspect_assistant_response → _handle_kilo_plan | _handle_kilo_change_proposal
  └─ ChangeSet → diff review → user approval → ChangeSetTransactionEngine → verify
```

Probabilistic model boundary: Ollama `/v1/chat/completions` → `OllamaToolBridge` →
native or text tool calls → ACP tool events → read-only MCP call.

## 3. Verified defect and repair

### DEF-01 · High · Bridge drops native streaming tool calls

| Field | Detail |
| --- | --- |
| Component | `src/aura/integrations/ollama_tool_bridge.py` → `_relay_stream` |
| Symptom | A model response that streams an OpenAI-native `delta.tool_calls` chunk with no text causes KILA to receive an empty stream (only `finish_reason: tool_calls`). The tool is never executed, the assistant bubble stays empty, and the capability verification sees no tool event / no marker. |
| Root cause | `relayed` only became `True` on a non-empty `content` delta. Chunks carrying `delta.tool_calls` (and `delta.role` only) were dropped while waiting for text. Because KALI writes the bridge as the Ollama `baseURL` for every project config and the capability verification also goes through the bridge, any native-tool-calling model was affected while the bridge was running. |
| Reproduction | Local upstream SSE emitting `{"delta": {"tool_calls": [...]}}` → POST through bridge: before the fix the only forwarded event was `finish_reason="tool_calls"`; the tool-call delta was gone. |
| Impact | Agent appears to "not call MCP tools" / "respond with nothing"; capability verification can fail a genuinely tool-capable model; tool results never return to the model. |
| Fix | In `_relay_stream`, when no text has been seen yet and a chunk carries `delta.tool_calls`, relay it unchanged and leave buffering mode. Text-based tool calls are still buffered and rewritten as before. |
| Regression test | `tests/unit/test_ollama_tool_bridge.py::test_bridge_relays_native_streaming_tool_calls` (plus the existing 11 bridge tests) |
| Status | Fixed and verified |

### DEF-02 · Low · Permission/event callbacks could tear down the ACP connection

| Field | Detail |
| --- | --- |
| Component | `src/aura/integrations/kilo_acp.py` → `_on_server_request`, `_emit` |
| Symptom | An exception from a UI callback (`on_permission`, `on_event`) propagated into the transport reader thread, which failed the whole ACP transport and ended the turn; a failed permission callback also left the request unanswered. |
| Fix | `on_permission` is invoked in a try/except that cancels the permission on failure (never auto-approves); `_emit` swallows callback errors. |
| Regression test | `tests/unit/test_kilo_acp.py::test_permission_callback_error_cancels_instead_of_failing_transport` |
| Status | Fixed and verified |

### DEF-03 · Low · Cancelled tool calls stayed "running" in the chat UI

| Field | Detail |
| --- | --- |
| Component | `src/aura/ui/widgets/chat_panel.py` → `_on_kilo_event` tool branch |
| Symptom | ACP `tool_call_update` with status `cancelled` fell into the `else` branch and called `set_running`, so the tool card spun forever. |
| Fix | `cancelled` is treated as a terminal failure status alongside `failed`/`error`. |
| Regression test | `tests/ui/test_stage05_15_readonly_ui.py::test_chat_treats_cancelled_tool_update_as_terminal` |
| Status | Fixed and verified |

## 4. Verified-good boundaries (no defect found)

- `ACPTransport`: request/response correlation, write queue with timeout, protocol validation,
  close/terminate path, stderr tail capture — inspected, deterministic tests pass.
- `KiloACPClient`: initialize handshake (no unsupported `initialized` notification), session
  registry reset on reconnect (`shutdown()` clears capabilities), prompt timeout policy,
  cancel (`session/cancel` + grace timer), permission resolution only against offered options,
  and session/workspace identity checks.
- `KiloWorker`: reconnect → ensure_session → set_model → prompt; explicit model-mismatch
  refusal; cancellation path; coordinator release; queue is drained in `_cleanup_kilo_worker`.
- `ide_context_server`: every tool resolves paths through `_inside()` (realpath containment),
  refuses secret-like files, caps output, never writes; 13 tools match the read-only allowlist.
- `KiloConfigManager`: provider options nested under `provider.ollama.options.baseURL`, atomic
  write, backup, JSONC never overwritten, compact agent denies `*` / `read` and allows only the
  explicit MCP tool names.
- `kilo_change_proposals` / `coding_plans`: envelope-only parsing, provenance and workspace
  validation, hash re-read locally, no model actor can approve/apply/verify.
- `ApplicationController`: startup recovery is reconciliation only; no auto-approval/apply.

## 5. Suspected issues / remaining backlog (not fixed in this pass)

| ID | Severity | Area | Note |
| --- | --- | --- | --- |
| SUS-01 | Low | `ollama_tool_bridge._relay_stream` | A legitimate text response that begins with `{` or `[` is buffered to end-of-stream and replayed as one chunk (no incremental streaming). Correctness is fine; UX only. |
| ~~SUS-02~~ | Fixed as DEF-02 | `kilo_acp._on_server_request` | Permission/event callback exceptions no longer tear down the transport. |
| ~~SUS-03~~ | Fixed as DEF-03 | `kilo_acp._map_update` / `chat_panel` | Cancelled tool updates now render as terminal in the chat card. |
| SUS-04 | Low | `kilo_config.inspect_local_ollama` | `registered_models` is only present when `provider.ollama.models` is a dict; callers already use `.get(...)`, so no crash, but the key is absent from the returned summary. |
| SUS-05 | Info | Model reliability | `qwen3:4b` reasoning stream still hits the prompt timeout; measured prefill (~100 s per ~2.1k tokens) dominates turns on this CPU. Model/environment limitation, not an application defect. |
| SUS-06 | Cosmetic | `chat_panel.py` | Two stacked `@Slot(object)` decorators sit before `_compose_prompt_with_attachments` (file being edited concurrently — left untouched). |

## 6. Environment / dependencies

- Python 3.13.4 on Windows ARM64; PySide6 6.11.0; httpx 0.28.1; pydantic 2.13.4.
- Kilo CLI 7.8.40, Ollama 0.40.21 reachable; installed models per prior audit
  (`qwen2.5-coder:{1.5b,3b,7b}`, `qwen3:4b`, `granite4.1:3b`, `nomic-embed-text`).
- `scripts/dev.py` puts `src` on `PYTHONPATH` so the MCP subprocess (`sys.executable -m
  aura.integrations.ide_context_server`) resolves; installed package path also works.
- No missing declared dependency was found.

## 7. Tests executed in this pass

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit -q` (before repair) | 769 passed, 3 skipped |
| `python -m pytest tests/unit/test_ollama_tool_bridge.py -q` (after repair) | 12 passed |
| `python -m pytest tests/unit/test_kilo_acp.py tests/unit/test_acp_transport.py tests/unit/test_kilo_config.py tests/unit/test_ide_context_server.py tests/unit/test_mcp_client.py -q` | 49 passed |
| `python -m ruff check src scripts tests` | All checks passed |
| `python -m compileall` on edited files | OK |
| `python -m pytest tests/unit -q` (after repair) | exit 0, all passed, 3 skipped |
| Full offscreen UI suite / live model certification | not run in this pass (concurrent edits + time) |

## 8. Prioritised next steps

1. Re-run the opt-in live certification (`KALI_STAGE06_8_LIVE=1`) against a native-tool-calling
   model now that the stream bridge passes structured tool calls through.
2. Wrap the `on_permission` callback in `KiloACPClient._on_server_request` in try/except so a
   callback error cannot tear down the ACP reader.
3. Treat `cancelled` tool updates as terminal in the chat tool card.
4. Verify the plan → proposal → review → apply path live with `qwen2.5-coder:7b` (bridge
   enabled) on a disposable workspace.
5. Re-enable the hidden model-parameter controls in Kilo mode (prior audit feature #22).

## 9. Status update — Stage 06.9.1 (see `docs/stage-06-9-1-native-tool-call-certification.md`)

This report's DEF numbering predates the Stage 06.9.1 brief, which names the findings
DEF-02 (brace-leading text buffered), DEF-03 (permission/event callback exception),
DEF-04 (cancelled tool update) and DEF-05 (`qwen3:4b` timeout). Use the Stage 06.9.1 numbering
for those four; this report's DEF-02/DEF-03 are DEF-03/DEF-04 there.

- **DEF-01 verified live.** The production chain (model native tool call → OSR bridge → Kilo ACP →
  read-only `kali-ide-context` MCP tool → tool result → model continuation → final answer) passed
  for `granite4.1:3b` and `qwen2.5-coder:3b`; the 3B certification was confirmed in a repeat run.
- Follow-up bridge repairs made during that certification: tri-state tool-call prefix detector
  (whitespace-only first chunk no longer locks the stream into passthrough), fenced text tool-call
  detection, and a bind-time port probe in `OllamaToolBridge.start()` so a stale bridge process
  cannot keep serving.
- **Plan parser:** `coding_plans._extract_payload` now accepts a whole-response bare JSON plan
  envelope (same as the proposal parser); schema/scope/evidence validation unchanged.
- **Live plan → proposal path still not certified:** no installed local model satisfies the plan
  contract's "call a read tool first" rule on this CPU (granite/qwen2.5-coder 3B-7B emit plans
  with zero tool calls; `qwen3:4b` hits its first-event timeout). Deterministic ChangeSet tests
  remain the proof for the approval/apply boundary. The chat panel now offers one bounded plan
  retry after a rejected plan (concurrent work), and the hidden model-parameter controls were
  re-enabled in Kilo mode (concurrent work).
- Regression: `tests/unit` all passed (789 collected), `tests/ui` passed except one transient
  `test_kali_palette_matches_the_design_tokens` failure caused by a concurrent palette edit landing
  mid-run (passes on re-run), `ruff check src scripts tests` clean.
