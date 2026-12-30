# KALI coding agent — upgrade analysis (next stage)

_Date: 2026-12-29 · Branch `feat/agent-chat-3d` · Windows ARM64, Python 3.13.4_

Analysis only. No code changes were made in this pass. This builds on
`agent-performance-audit-2026-12-28.md`,
`docs/agent-response-latency-analysis-and-speed-plan-2026-12-29.md` and
`docs/agent-upgrade-summary-2026-12-29.md` (Stages 27–48).

## 1. Where the agent stands

The upgraded agent already covers the review pipeline end to end:

- **Runtime:** Kilo ACP is the sole execution runtime, with long-lived session
  reuse and prewarm (`chat_panel_ollama.py`, `chat_panel_kilo_session.py`).
- **Tools:** allowlisted MCP context server (`ide_context_server.py`, 27
  read-only tools + 2 task tools + 1 command tool) and draft-only proposal
  tools (`proposal_tool_server.py`, 5 tools). Lean profile exposes 13 tools
  (`read_only_tool_names(lean=True)` keeps 5 context tools).
- **Safety:** reviewed drafts, change sets, checkpoints/rollback, approval
  modes, protected secret paths, workspace containment, local-only network
  gate.
- **Autonomy:** ask-permission `ide_run_command`, bounded web search/fetch,
  `/fanout` background worktree agents, `/steer`, `/stop`, `/undo`, `/export`.
- **Context:** symbol/embedding indexes, project memory with keyword ranking,
  session digest, targeted tests and a bounded auto-verify retry loop.
- **Provider layer:** provider-agnostic Kilo sync, env-only keys, fallback
  chain, capability probe, deterministic 7-task benchmark in `scripts/check.py`.

Active local setup after the P0 speed pass: `ollama/qwen2.5-coder:1.5b`,
`lean_local_tools = true`, context 8192, output 2048, auto-verify retries 1.

## 2. Remaining ceilings (verified in code)

| Area | Evidence | Consequence |
|---|---|---|
| Local prompt cost | Trivial live turn still **40.19 s** after P0 (lean prompt ≈2k tokens at ~55 prefill tok/s) | Small models are usable but multi-step coding turns remain slow |
| Lean profile is manual | `lean_local_tools` defaults to `False` (`core/config.py:127`); lean is read from config only (`chat_panel_ollama.py:359`) | New users on local CPU pay full 35-tool schema cost until they discover the toggle |
| Lean loses capability | `read_only_tool_names(lean=True)` keeps only read/list/search/git-diff/git-status — drops symbol search, semantic search, diagnostics, test results, LSP | Lean is fast but under-informed; agent must brute-read files |
| Tool schema shape | 5 separate proposal tools and 27 context tools with per-tool schemas | Each added capability grows every prompt; local models choose poorly from many tools |
| Benchmark is pipeline-only | `scripts/benchmark_agent.py` runs seeded plan/proposal/apply/rollback tasks with no model | It cannot catch model quality regressions or tool-use failures |
| Cold index build | `embedding_cache.py:279` hashes every file with SHA-256; no mtime skip | ~2 min cold index on the 891-file workspace; competes with model CPU |
| Telemetry not persisted | `agent_diagnostics.py` builds a one-shot report; chat panel copies it | No history, no per-turn prefill/decode/tool-round trend to guide tuning |
| Plan/proposal streaming | Bridge buffers JSON-shaped responses until complete | Plan/proposal turns show no progress |
| Memory is shallow | Project facts + keyword overlap ranking only | No semantic recall, conflict handling, forgetting, or auto-capture after completed tasks |
| Fan-out is unmanaged | `/fanout` starts isolated worktree agents | No synthesis, conflict resolution, or review handoff of their results |
| Review UX | Approve/reject at change-set granularity | No per-hunk accept/reject or inline proposal Q&A |

## 3. Upgrade options, ranked

Scores: impact on everyday agent quality × effort. All are additive.

### P0 — cheap, high-leverage

1. **Auto-select the tool profile from provider/capability.**
   Default to lean for Ollama/local models (or when the capability probe finds
   no accelerator), full for remote models; keep the Settings override.
   *Files:* `core/config.py`, `chat_panel_ollama.py`, `ide_context_server.py`.
   *Effort:* ~0.5 day. *Risk:* low (fallback to full when uncertain).

2. **Persist per-turn latency telemetry.**
   Record `prompt_eval_count`, `prompt_eval_duration`, `eval_count`,
   `eval_duration`, ACP connect time and tool-round count per turn; store a
   rolling history and show it in Agent diagnostics. Add a token/time budget
   assertion to the benchmark script so regressions fail CI.
   *Files:* `core/agent_diagnostics.py`, `chat_panel_kilo_completion.py`,
   `scripts/diagnose_agent.py`, `scripts/check.py`.
   *Effort:* 1 day. *Risk:* low.

3. **Cold-index fast path.**
   Skip SHA-256 when `(path, size, mtime_ns)` matches the stored row; batch
   SQLite commits per directory; make semantic indexing lazy until an
   embedding tool is actually called.
   *Files:* `core/embedding_cache.py`, `integrations/ide_context_server.py`.
   *Effort:* 1 day. *Risk:* low/medium (stale hash if mtime is preserved).

4. **Wire tool-result truncation at the MCP boundary for every tool.**
   `core/output_truncate.py` already exists but only some paths use it. Enforce
   a compact cap (e.g. 4k chars) for `ide_search_code`, `ide_git_diff`,
   `ide_diagnostics`, `ide_read_file` tails so tool rounds do not balloon the
   next prefill.
   *Files:* `integrations/ide_context_server.py`.
   *Effort:* 0.5 day. *Risk:* low.

### P1 — capability upgrades with the largest quality return

5. **Dynamic / progressive tool catalog.**
   Instead of a fixed 13- or 35-tool list, expose 6–8 core tools plus one
   `ide_load_tools` (or grouped prefixes) that enables symbol search,
   diagnostics, test results and LSP on demand. This keeps lean prompts small
   without losing capability, and gives small models fewer choices.
   *Files:* `integrations/ide_context_server.py`, `proposal_tool_server.py`,
   `ui/widgets/chat_panel_ollama.py`.
   *Effort:* 2 days. *Risk:* medium (negotiate with Kilo ACP tool list refresh).

6. **Consolidate proposals into one multi-action tool.**
   Replace the 5 proposal schemas (`edit`/`file`/`delete`/`rename`/`list`)
   with one `ide_propose` taking an `operation` enum and an `entries` array.
   Saves schema tokens and lets the model draft multi-file changes atomically.
   *Files:* `integrations/proposal_tool_server.py`, config writer, tests.
   *Effort:* 1–2 days. *Risk:* medium (contract + benchmark updates).

7. **Model-driven evaluation harness.**
   Add `scripts/eval_agent_models.py` with 12–20 seed repositories and
   assertion-based outcomes (edit applied, tests pass, no forbidden writes,
   tool calls ≤ N). Run it manually/live against 1.5B / 3B / 7B and remote
   providers; keep the deterministic benchmark as the CI gate.
   *Effort:* 2 days. *Risk:* low (opt-in live, not CI).

8. **Memory upgrade.**
   Semantic retrieval over project facts, de-duplication/conflict resolution,
   `/forget <id>`, a read/write memory panel, and automatic capture of verified
   decisions after a change set is applied.
   *Files:* `core/storage/*`, `chat_panel_kilo_memory.py`,
   `ide_context_server.py`.
   *Effort:* 2–3 days. *Risk:* medium (privacy, stale facts).

9. **Fan-out synthesis and review handoff.**
   Collect agent results, show a per-branch summary, detect overlapping paths
   before merge, and allow "open as change proposals" so the same review
   boundary applies. Today fan-out only *starts* agents.
   *Files:* `chat_panel_kilo_background.py`, `core/coordination.py`, git layer.
   *Effort:* 2 days. *Risk:* medium.

10. **Plan/proposal streaming progress.**
    Emit a lightweight progress line ("plan: 2/5 sections", tool name +
    status) while JSON is buffering, or incrementally parse the envelope on
    the bridge. Never expose raw JSON tool calls as text.
    *Files:* `integrations/ollama_tool_bridge.py`, chat widgets.
    *Effort:* 2 days. *Risk:* medium (must preserve tool-call correctness).

11. **Per-hunk review and proposal Q&A.**
    Add hunk-level accept/reject on change sets and a "why this edit?" action
    that sends the proposal + file context back to the agent.
    *Files:* `core/change_sets.py`, `diff_review.py`, `chat_panel_proposals.py`.
    *Effort:* 2 days. *Risk:* medium.

### P2 — architecture

12. **Role routing.** Configurable planner / coder / verifier roles (e.g.
    3B plans, 7B or remote writes, 1.5B quick checks) using the existing
    `role_planner` key; auto mode picks a role bundle.
13. **Fast path for pure Q&A.** In-process streaming chat for explanation-only
    requests, keeping Kilo ACP for tool-using work; avoids MCP/session overhead
    on trivial questions.
14. **Verification intelligence.** Feed failing-test signatures into a
    per-model repair strategy; auto-select targeted tests; show a verification
    summary card after apply.
15. **Hardware.** Enable Ollama ARM64 GPU/NPU backend if/when available; this
    dwarfs app-level tuning for local inference.

## 4. Recommended sequence

1. Auto tool profile + truncation enforcement + persisted latency telemetry
   (immediate session speed and observability).
2. Dynamic tool catalog + consolidated proposal tool (the real quality step
   for local models).
3. Model-driven eval harness, then use it to measure 1, 2 and choose default
   model/profile settings with evidence.
4. Memory retrieval/forget and fan-out synthesis.
5. Review UX and streaming progress.

## 5. What "done" looks like

- A fresh local install gets lean/efficient tooling automatically and shows
  per-turn prompt/decode timings.
- Local tool-use quality is measured by a model-driven eval, not only by
  deterministic parser tests.
- The agent can keep a useful project memory it can also revise.
- Multi-agent results flow back through the same reviewed change-set boundary.
