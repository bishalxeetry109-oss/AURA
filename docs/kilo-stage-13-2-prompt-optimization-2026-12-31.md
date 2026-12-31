# Stage 13.2 — Prompt and Context Optimization

_Date: 2026-12-31 · Host: Windows 11 ARM64, 8 logical CPUs, 16 GB RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40_
_Scope: reduce the Kilo `code` prompt token count through Kilo-native configuration without losing essential guidance or coding quality._

---

## 1. Basis (from Stage 13.1 audit)

- Built-in `code` mode prompt: **5,882 exact prompt tokens**, of which 11,623 chars are the built-in
  system prompt and ~54% of the request body is the six tool schemas (`bash, edit, glob, grep, read, write`).
- `agent.code.prompt` **replaces** the built-in instruction block (environment/rules appendix stays).
- Permission denies remove tool schemas; the current project config already leaves only the six tools above.
- `agent.code.steps` has no prompt effect (runtime loop cap only).

## 2. Change applied

Added a compact `agent.code.prompt` (670 chars) to `.kilocode/kilo.json`:

```
You are Kilo, a coding agent. Work directly and concisely; no filler, no closing questions.

- Inspect before editing: use read/grep/glob; batch independent reads in one round.
- Make the smallest correct change; follow existing conventions and libraries; never assume a library is available.
- Never add comments unless asked. Never print or commit secrets. Never commit unless asked.
- Use tools for actions; do not ask for information you can find in the workspace.
- Verify with the project's tests or checks when available; on failure read the traceback and fix the root cause.
- Code references: path:line.
- Final reply: short - what changed and the check result.
```

Also updated `scripts/bench_agent_grade.py` so its throwaway workspaces copy the project
config's `agent` block (previously it copied only `permission` and `tool_output`, so grading
would not have exercised the new prompt).

## 3. Measurements

| Metric | Built-in `code` prompt | Compact `agent.code.prompt` | Change |
|---|---:|---:|---:|
| System prompt chars | 11,623 | 3,789 | −67% |
| Request body chars | 26,525 | 18,592 | −30% |
| **Exact Ollama `prompt_tokens`** | **5,882** | **4,248** | **−1,634 (−27.8%)** |
| Tools sent | 6 | 6 | unchanged |
| `max_tokens` | 1024 | 1024 | unchanged |
| Graded tasks (`granite4.1:3b`, 4 tasks, code mode) | 2/4 | **3/4** | +1 |

- Exact tokens measured by replaying the captured `/v1/chat/completions` body with
  `max_tokens: 1` to Ollama and reading `usage.prompt_tokens`.
- Grading: `scripts/bench_agent_grade.py --model ollama/granite4.1:3b`
  (`~/.capy/work/stage13_2_grade.json`); tasks `fix_dedupe`, `parse_semver`, `is_balanced`
  passed, `fix_binary_search` failed the check.
- The baseline grading run (same harness, same model, built-in prompt) was 2/4
  (`~/.capy/work/phase_d_grade.json`).

## 4. Relationship to the remaining levers

- **Done:** `code` prompt reduction; the compact prompt is now the project default for Kilo.
- **Left for 13.3+:** `plan` mode is still the heaviest (7,001 tokens, 7 tools); `ask` is the
  lightest (4 tools, ~3,548 tokens); the 6 tool schemas (~14 k chars) remain the largest
  single block after the system prompt; `limit.output = 1024` still allows a long decode tail.
- Trimming `.kilocode/rules` text would also reduce tokens to the same degree, but the rule
  files are shared across modes and carry the workflow/safety instructions the compact
  prompt relies on — leave them as is.

## 5. Risks / rollback

- The compact prompt removes Kilo's built-in verbosity/examples; the graded harness passed
  more tasks than baseline, but the sample is four tasks. If a real session shows a
  regression, remove the `agent` block from `.kilocode/kilo.json` to restore the built-in
  prompt (backup: revert the config change only — no code depends on it).
- `_strip_legacy_custom_agent` in `kilo_config.py` removes only `kali-local`; the `code`
  override survives config sync.
