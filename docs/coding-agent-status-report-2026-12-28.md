# KALI coding-agent — verification status and audit closeout (Stages 16 → 29)

_Date: 2026-12-28 (13:45–19:20 NST; Stage 16 first written 14:35, extended through Stage 29)
· Branch `feat/agent-chat-3d` (concurrent session), HEAD `0c4af672` · Windows ARM64, Python 3.13.4, PySide6 6.11.0, Kilo CLI 7.8.40, Ollama 0.40.21_

Fresh end-to-end verification after today's repairs, with the state of every finding in the
full audit ([`docs/coding-agent-full-audit-and-completion-plan-2026-12-27.md`](coding-agent-full-audit-and-completion-plan-2026-12-27.md)).

## Verification runs

| Check | Result |
| --- | --- |
| `python -m compileall -q src/aura` | clean, exit 0 |
| `python -m ruff check .` | **All checks passed** |
| `python -m pytest tests/unit -q` | **EXIT 0** |
| Offscreen UI suite, 4 chunks over 268 test files | **all four chunks EXIT 0** (chunk 01 needed a re-run after a concurrent fix — see note) |
| Agent-integration UI tests (Stage 29 recheck) | **19 passed** — `test_lean_local_tools`, `test_task_tools_wiring`, `test_proposal_tools_wiring`, `test_background_review_handoff`, `test_stage05_2_reliability` |
| Unit suites after Stages 27–29 | **EXIT 0** each time (`~/.capy/work/unit_stage27/28/29.log`) |

Chunk notes: the first pass had three failures — two in concurrent-agent files that were fixed
mid-run (`test_chat_section_upgrade.py::test_header_double_click_renames_saved_chat`,
`test_luminous_depth.py::test_theme_lattice_density_differs_between_themes`) and one timing
sensitive (`test_ui18_design_language.py::test_status_bar_reports_indexing_state`, caught while
indexing was still running under load). All three pass in isolation. Chunks 00, 01 and 03 were
re-run to completion and exit 0. Chunk logs: `~/.capy/work/ui_chunk3_*.log`.

**Transient kills during chunk 01:** three consecutive runs of chunk 01 died at
`tests/ui/test_go_to_last_edit_location.py` (`EXIT 127` after its first test, no traceback).
Each test in that file passed alone, and pairs passed too. After the concurrent change to
`src/aura/ui/main_window.py` at 09:11 the file passes end to end (3 tests) and a fresh
whole-chunk run of chunk 01 exited 0 (100%). Treated as a concurrent-fix artifact, not a
standing defect.

## Audit findings (F-series)

| Finding | Status | Evidence |
| --- | --- | --- |
| F-01 packaging / README | closed (concurrent) | `pyproject.toml` package-data, `README.md`, `scripts/check_wheel.py`, `tests/unit/test_packaging_manifest.py` |
| F-02 prompt vs proposal tools | closed | Stage 11 `tests/unit/test_prompt_tool_consistency.py` (prompts name only allowlisted tools; proposal contract prefers typed tools with an explicit fallback); later tool additions kept in sync |
| F-03 review boundary | **closed** | reviewed agent config applied for every main-chat model; background agents forced into isolated worktrees (`_run_prompt_in_background`); Stage 20 adds the `[review]` handoff line on completion (`tests/ui/test_background_review_handoff.py`) |
| F-04 cancellable verification | closed (concurrent) | task-scoped cancel flag watched by the MCP server, kills the check process tree |
| F-05 verification breadth | mostly closed (concurrent) | `ide_run_checks` kinds (test/lint/typecheck/build), language-neutral auto-verify |
| F-06 on-demand LSP tools | closed (concurrent) | `ide_lsp_diagnostics/definition/references/hover` |
| F-07 session isolation of stores | closed (concurrent) | task-scoped drafts and check-result snapshots |
| F-08 UI xdist crash | mitigated (concurrent) | serial Qt lane + xdist skip |
| F-09 context compaction / small-model budget | **closed** | Stage 14 token-measured structured digest (`tests/unit/test_session_compaction.py`); Stage 15 lean tool profile automatically chosen under budget pressure (`tests/ui/test_lean_local_tools.py`); Stage 17 mid-context prompt trim keeping the task start and latest context (`tests/ui/test_stage05_2_reliability.py`) |
| F-10 large modules / UI coverage | mostly closed | mixin decomposition under way; Stage 19 merged unit + UI coverage measured: **75.8 %** overall (`aura/ui` 75.6 %, `aura/core` 78.0 %, `aura/integrations` 75.8 %) — see `docs/merged-coverage-baseline-2026-12-28.md`; Stage 23 raised the CI merge gate to `--fail-under=70` |
| F-11 missing agent operations | **closed** | Stage 12 live proposal-tool certification PASS; Stage 13 `ide_propose_rename`; Stage 14 git history (`ide_git_log`, `ide_git_blame`); Stage 22 optional ask-permission task tools (`ide_list_tasks`, `ide_run_task`) |
| F-12 onboarding / diagnostics | **closed** (CLI) | Stage 18 `scripts/preflight.py` checks Python, Kilo CLI, Ollama, the selected model and the tool bridge with copyable remedies; `--json` output; README first-run step; `tests/unit/test_preflight.py` |
| F-13 IDE scope boundaries | unchanged (documented boundary) | — |

## This session's stages (2026-12-28)

1. Stage 11 — prompt/tool consistency: DEBUG contract used unqualified tool names; consistency
   test added.
2. Stage 12 — live certification of the model-driven proposal-tool path: **PASS** with
   `granite4.1:3b` in 241 s (`ide_propose_edit` → change set → apply → verify → rollback).
3. Stage 13 — `ide_propose_rename` tool (create + delete draft pair through the same gates).
4. Stage 14 — token-measured structured session compaction.
5. Stage 15 — lean tool profile automatically chosen when the context window is under
   pressure.
6. Stage 16 — this verification and closeout.
7. Stage 17 — prompt budget trimming keeps the task start and the latest context (F-09).
8. Stage 18 — `scripts/preflight.py` environment preflight with remedies and README step
   (F-12).
9. Stage 19 — merged unit + UI coverage baseline: 75.8 % over 261 files (F-10).
10. Stage 20 — background agents leave a visible `[review]` handoff line on completion
    (F-03).
11. Stage 21 — `ConfigService` retries transient Windows `PermissionError` on `os.replace`.
12. Stage 22 — optional ask-permission task tools (`ide_list_tasks`, `ide_run_task`) (F-11).
13. Stage 23 — CI coverage gate raised 30 → 70 and a final verification pass.
14. Stage 24 — live ask-permission task certification: **PASS** with `granite4.1:3b` in 54 s
    (declined run left the workspace untouched; approved task ran).
15. Stage 25 — `tests/ui/test_proposal_tools_wiring.py` covers the rename draft pair envelope
    (7 tests).
16. Stage 26 — `LOCAL_AGENT_PROMPT` names the task tools; prompt/tool consistency test allows
    `TASK_TOOL_NAMES`.
17. Stage 27 — `ide_run_checks(kind="typecheck")` always passes a mypy target (`.` when none
    given); regression test added.
18. Stage 28 — `ide_search_code` fallback counted non-text entries against its file budget and
    ignored `max_files`, so real matches in `src/` were reported as "No matches"; now filters
    before counting, honours `max_files`, and searches up to 1,500 text files.
19. Stage 29 — preflight marks missing optional tools (`rg`, `mypy`, `ruff`) as `[warn]` without
    failing, and its bridge probe uses `/api/tags` instead of `/v1/api/tags`.

Earlier stages (2026-12-27): FL-01 FlowLayout crash, G-05 editor context, G-06 unsaved overlay,
G-07 workspace-switch isolation, G-08 four IDE-state tools, G-12 mode contracts, G-13
attachment freshness, Stage 07 multi-file live certification, closure verification, coverage
baseline, `agent_budget` over-allocation fix (see the per-stage docs in `docs/`).

## What is still open

- **F-10**: merged coverage is measured (75.8 %) and CI enforces a 70 % floor; `main_window.py`
  and `chat_panel.py` remain large and their decomposition is ongoing in a parallel session.

- **Ripgrep not installed on this host**: `ide_search_code` uses the bounded Python fallback
  (1,500 text files, alphabetical order); the preflight now warns about it.

- **Model limits**: 3B-class local models remain slow/stochastic; the live certifications use
  `granite4.1:3b`.

- **Read-only tool sweep (Stage 28)**: all 19 context tools, the git tools, checkpoints, tasks
  and the LSP error paths were exercised against this repository and behaved; the only wrong
  answer found was the search false negative fixed in Stage 28.
