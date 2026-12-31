# KALI Stage 06 — Native Kilo ACP certification and security audit

Date: 2026-12-29
Branch: `feat/agent-chat-3d` (working tree left uncommitted)
Scope: certify the Stage 05 slimmed architecture (Kilo ACP + Ollama) with live
Kilo 7.8.40 / Ollama checks, verify the write-permission boundary, remove dead
remnants, and document measurements and remaining limits.

## 1. Runtime architecture

```
KALI Chat UI (ChatPanel)
  -> KiloWorker (Qt thread)
  -> KiloACPClient (ACP stdio JSON-RPC)
  -> Kilo CLI native agent (kilo 7.8.40)
  -> Ollama (local; HTTP /v1 via the tool-call compatibility bridge)
  <- ACP events (AgentMessage*, ToolCall*, PermissionRequest, PlanUpdate)
  -> ChatPanel rendering / approval UI
```

- Only one agent runtime: Kilo ACP.
- No KALI MCP server is started (session created with `mcp_servers` omitted or
  only user-configured servers).
- No custom KALI agent tools are registered.
- No custom inference loop or assistant-JSON-as-tool-call execution path exists
  in source (the removed local agent worker / verify loop / background agent /
  eval harness are gone; see Stage 02 and Stage 04 reports).
- `ollama_tool_bridge.py` only normalizes a bare-JSON local-model tool call
  into structured `tool_calls` for Kilo; it does not execute tools or manage
  sessions.

## 2. Native Kilo tool verification (live)

Environment: installed Kilo CLI `7.8.40`, Ollama running locally, model
`qwen2.5-coder:1.5b` (CPU), throwaway temp workspace, no KALI MCP servers.

### Prompt lifecycle

| Step | Time |
| --- | ---: |
| `initialize()` | 6.7 s |
| `session/new` | 4.3 s (11.0 s cumulative) |
| Simple prompt → first event | 52.8 s |
| Simple prompt → `end_turn` | 65.1 s |

(The large first-token time is CPU-only Ollama prefill; it is model/hardware
time, not KALI overhead.)

### Native tool evidence (ACP events)

Reading `README.md` produced real ACP tool events and a tool result:

- `ToolCallStart  read`
- `ToolCallUpdate read`
- `ToolCallComplete read` with `raw_output` containing the file's content
  (`# Demo\nMARKER_LIVE_ABC`)

The assistant then streamed `AgentMessageDelta` and `AgentMessageComplete`.
This confirms native Kilo read tools execute and return through ACP without
any KALI MCP server.

The model's `write` calls also produced native ACP events (`ToolCallStart
write`, `ToolCallComplete write`, `"Wrote file successfully."`).

## 3. Permission flow

```mermaid
flowchart LR
    U[User prompt] --> CP[ChatPanel]
    CP --> W[KiloWorker]
    W --> ACP[KiloACPClient]
    ACP --> K[Kilo CLI native agent]
    K --> O[Ollama]
    K -- ToolCall events --> ACP
    ACP --> CP
    K -- PermissionRequest --> ACP
    ACP --> W
    W -- decision = ask --> UI[KALI approval UI]
    UI -- allow / reject option --> W
    W --> ACP
    ACP --> K
```

`KiloWorker._request_permission` applies `decide_kilo_permission` (approval
mode) or the auto-approve switch; otherwise it raises the request to KALI's
inline approval UI. The user's chosen option is sent back with
`resolve_permission`.

## 4. File-write and shell-access findings

### Finding A — native edit/write bypassed approval without native permission config

With the project Kilo config written by KALI after Stage 05 (provider/model
only, no `permission` block), a live prompt that asked to write a file produced
**no `PermissionRequest`** and Kilo wrote directly:

- `write` to workspace `README.md` → `Wrote file successfully.`
- `write` to `C:\Users\Bishal\calc.py` (model-hallucinated absolute path,
  **outside the active workspace**) → `Wrote file successfully.`
- `write` to `/path/to/...` paths (outside the workspace) → also wrote.

So after Stage 05 removed the restricted `kali-local` agent and its
permissions, Kilo's default native `edit`/`write` tools executed without an
ACP permission request, and Kilo did not enforce workspace path containment.

### Finding B — native permissions can restore the ACP approval gate

Setting Kilo's **native** top-level permission config in the project config:

```json
{ "permission": { "write": "ask", "edit": "ask", "bash": "ask" } }
```

produced a real `PermissionRequest` (`operation = edit`, title = target path)
before any write. Denying it prevented the file from being created
(`hello.txt` did not exist after `end_turn`).

### Fix applied

`KiloConfigManager.ensure_native_permissions()` writes those native
`ask` entries when missing (preserving any explicit user values), and
`ChatPanelOllamaMixin._write_kilo_ollama_config` calls it whenever it writes
the project Kilo model config. This uses Kilo's own permission mechanism — no
new KALI tool/server was introduced.

### Finding C — native shell/bash already asks

A shell-like request arrived as a `PermissionRequest` (`operation = other`)
even before the fix. KALI's blocked-command policy (`is_blocked`) still applies
to the text passed through `decide_kilo_permission`.

## 5. ChangeSet integration findings

Kilo's native tools write directly to the workspace when permitted. They do
**not** produce KALI proposal drafts or a ChangeSet at write time.

- After the turn completes, `_finalize_kilo_changes` uses `AgentChangeTracker`
  to detect files changed during the turn and records the list for review;
  `_create_turn_checkpoint` creates a checkpoint for rollback.
- The ChangeSet proposal/apply path remains for explicit
  `kali-change-proposal` envelopes (and remains exercised by its unit tests),
  but it is not the path native Kilo writes take.
- Therefore the safety boundary for native writes is:
  1. Kilo ACP permission request (requires the native `ask` config above), and
  2. KALI's post-turn change tracking + checkpoint/rollback.

Documented limitation: KALI's per-file ChangeSet review is not automatically
created for native Kilo writes; only the tracked-file review entry and
checkpoint apply. The new `ensure_native_permissions` closes the unapproved
write bypass; a future stage may add a pre-apply gate if per-file ChangeSet
review is required for native edits.

## 6. Tested security controls

- Controlled deny test: permission request denied → file not created.
- Existing unit tests cover: ChangeSet apply/rollback (atomic writes, backup,
  provenance), workspace isolation, cancellation and checkpoint recovery.
  All unit and UI tests pass (see §8).
- Live workspace-escape observation is recorded above: Kilo's native `write`
  accepted a path outside the workspace; KALI's approval gate (with the native
  `ask` permission config) prevents the write when the user rejects it.

## 7. Ollama bridge decision

**Retained.** Code inspection confirms `ollama_tool_bridge.py`:

- is an HTTP proxy in front of Ollama's OpenAI-compatible `/v1` endpoint;
- only rewrites assistant text that is wholly a declared tool call into
  structured `tool_calls` (no execution, no sessions, no reasoning);
- filters tool names against the tools declared in the originating request;
- passes streaming responses through and accumulates usage/timing totals.

Direct-vs-bridge comparison was not run because the direct path requires a
model that emits structured Ollama tool calls natively; the bridge stays as a
compact compatibility shim and is the only remaining custom adapter.

## 8. Dead code removed in Stage 06

- `scripts/benchmark_stage02.py` (referenced removed tool-profile API).
- `scripts/evaluate_model_compat.py` — removed the `ensure_local_agent` call.
- Verified there are no remaining live imports of `ide_context_server`,
  `proposal_tool_server`, `tool_profile`, `proposal_drafts` or
  `unsaved_overlay` in `src/` or `scripts/`.
- The remaining `kali-ide-context` mention is a docstring example in
  `ollama_tool_bridge.py`; the diagnostic `custom_tools_exposed` field now
  reports `[]`.

## 9. Files changed / added in Stage 06

- `src/aura/integrations/kilo_config.py` — added `ensure_native_permissions()`
  (native `permission` `ask` defaults for `edit`, `write`, `bash`).
- `src/aura/ui/widgets/chat_panel_ollama.py` — writes the native permissions
  with the project model config.
- `scripts/evaluate_model_compat.py` — removed removed-API call.
- `scripts/benchmark_stage02.py` — deleted.
- `docs/kali-stage-06-native-kilo-certification.md` — this report.

## 10. Verification

- `python -m ruff check .` — pass.
- `python -m compileall -q src scripts tests` — pass.
- `python -m pytest tests/unit -q` — pass (851 collected items, exit 0).
- `python -m pytest tests/ui -q -n 4 --dist loadfile` — pass (1364 collected items, exit 0).
- Live Kilo ACP and Ollama session as recorded in §2/§4.

## 11. Known limitations

- CPU-only Ollama prefill dominates first-response latency (tens of seconds
  for small local models); KALI overhead is sub-second.
- Kilo's native write does not enforce workspace path containment; the safety
  net is the ACP permission prompt (now configured to `ask`) plus KALI's
  post-turn change tracking and checkpoints.
- Auto-approve/approval modes can intentionally bypass per-call prompts; those
  are user-configured settings.
- Per-file ChangeSet review is not automatically populated for native edits.
