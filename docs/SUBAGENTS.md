# Subagents (Kilo-native)

Aura does **not** implement subagents itself — the in-house runtime that had a
`spawn_subagents` tool was removed in `7437c28`. Subagents are Kilo's: the
parent agent (Code/Plan/Debug) delegates via its task tool, or you invoke one
explicitly with `@agent-name` in the prompt. Each subagent runs in an isolated
session with its own context and returns only a summary to the parent.

> Superseded: earlier versions of this file described `aura/agent/subagents.py`
> presets. That code no longer exists; see `.kilo/agent/*.md` instead.

## Built-in (Kilo 7.8.x)

`explore` (read-only research) and `general` (general worker) ship with Kilo
(`kilo agent list` shows them as subagents). Primary agents: ask, code, debug,
plan, orchestrator, compaction, summary, title.

## Project subagents (this repo)

Defined in `.kilo/agent/` (validated with `kilo agent list`). All three pin
`ollama/qwen2.5-coder:3b` — the **same resident Ollama model** as the parent.
Never point subagents at a different Ollama tag: on CPU the swap costs tens of
seconds per delegation and destroys loop speed. Change all of them together
when the default tier changes.

| Agent | Purpose | May edit | May run |
|---|---|---|---|
| `explorer` | Locate code, map call paths, report `file:line` facts | nothing (`edit: deny`) | nothing (`bash: deny`) |
| `tester` | Write + run targeted pytest (`tests/unit`, `tests/ui`) | `tests/**` only | `python -m pytest*`, `pytest*` |
| `reviewer` | Diff/code review by severity, missing-test callouts | nothing | nothing |

## Typical flows

- **Feature/bugfix**: parent (Code) delegates `@explorer` to map the area →
  parent edits → `@tester` writes/runs targeted tests in parallel with edits
  on disjoint files → `@reviewer` audits the diff.
- **Direct**: type `@reviewer <task>` or `@tester <module>` in the composer;
  the prompt is forwarded to Kilo, which spawns that subagent.
- **Parallel**: independent subagents on separate files may run concurrently
  (Ollama `OLLAMA_NUM_PARALLEL=2` in `MANAGED_OLLAMA_ENV`); two writers on the
  same worktree still risk conflicts — prefer read-only/test subagents in
  parallel, sequential writers.

## Permissions & safety

- Subagent tool access is enforced by Kilo from each file's `permission:`
  frontmatter — e.g. `tester` is denied edits outside `tests/**`.
- Destructive shell commands still route through the same approval policy as
  the parent; subagents here get no unapproved shell beyond pytest patterns.
- The shared agent board (when enabled in Kilo settings) lets parent and
  subagents exchange short notes without bloating the main prompt.

Implementation: `.kilo/agent/{explorer,tester,reviewer}.md`; engine:
`src/aura/integrations/kilo_acp.py` (ACP events surfaced in
`ui/widgets/chat_panel.py`).
