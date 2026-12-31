# Stage 07 — Live multi-file certification (passes with granite4.1:3b)

_Date: 2026-12-27 (15:40–17:20 NST) · Branch `main`, HEAD `2cf13abe` · Windows ARM64, Kilo CLI 7.8.40, Ollama 0.40.21_

## Goal

Certify the production path on a disposable **two-file** workspace:
plan → user accept → proposal (both files) → ChangeSet → user approve → apply →
verify (`add(2,3)==5`, `summarize(2,3)=='sum=5'`) → rollback → restart recovery.

## Harness added

`tests/integration/test_stage07_live_multifile_certification.py` (opt-in, skipped by default):

- Disposable workspace with `mathkit.py` (buggy `add`) and `report.py` (buggy `summarize`).
- Production `KiloACPClient`, project-local Kilo config via `KiloConfigManager`, the
  read-only `kali-ide-context` MCP server, and the `OllamaToolBridge`.
- Plan then proposal via the production contracts; model actors are asserted to be rejected
  for accept/review/approve; user actor applies/verifies/rolls back; restart reconciliation.
- Inspection evidence accumulates across task attempts, matching production
  (`ChatPanel._kilo_files_inspected`), not just the last turn.
- Enable with:
  `KALI_STAGE07_MULTIFILE_LIVE=1 KALI_STAGE07_MODEL=<model> KALI_STAGE07_ATTEMPTS=<n>`
  `pytest tests/integration/test_stage07_live_multifile_certification.py -s -q`

## Live attempts 1–5 (before the tool-name fix; none reached the proposal stage)

| # | Model | Attempts | Time | Failure |
| --- | --- | --- | --- | --- |
| 1 | `granite4.1:3b` | 3 | 586 s | Plan JSON returned unfenced (raw `{...}`) — rejected by the envelope parser |
| 2 | `qwen2.5-coder:7b` | 2 | 686 s | Prompt stalled > 300 s (local-agent policy) after 647 s — CPU prefill too slow |
| 3 | `granite4.1:3b` (fence-strengthened retry prompt) | 3 | 467 s | Fenced plan, but steps cited uninspected evidence + a bad step dependency — rejected by the plan validator |
| 4 | `qwen2.5-coder:3b` | 2 | 352 s | Fenced plan but no read-tool call in any attempt → evidence rejected |
| 5 | `qwen2.5-coder:3b` (cumulative evidence + stronger retry) | 3 | 883 s | `tool_events=0` in all 3 attempts; final plan JSON malformed — rejected |

All failures occurred inside the mandated validation gates (envelope format, read-before-plan
evidence, plan scope). No validator, approval or application gate was bypassed or weakened.
No files were written to the repository workspace; each run used a temp directory.

## Deterministic coverage (still green)

- `python -m pytest tests/unit/test_stage06_3_change_sets.py tests/unit/test_stage06_5_8_e2e_workflow.py -q`
  → **24 passed** (multi-file ChangeSet creation, transaction verify, rollback, e2e workflow).
- `tests/unit/test_stage07...` / non-live collection: the live test is skipped by default.
- `python -m ruff check tests/integration/test_stage07_live_multifile_certification.py` →
  All checks passed.

## Follow-up: staged read step + qualified tool name — **PASS** (attempt 6)

The blocked runs above shared one cause: the prompts named the read tool as `ide_read_file`,
which is not the name the model sees. Kilo exposes the MCP tool as
`kali-ide-context_ide_read_file` (the same name the Stage 06.9 scripts used). After the
prompts were corrected and an explicit read turn was added ahead of the plan loop, the full
production path passed end to end on this host.

Harness changes (`tests/integration/test_stage07_live_multifile_certification.py`):

- Read step before the plan loop: a dedicated turn that instructs
  `kali-ide-context_ide_read_file` with `{"filePath": "<file>"}` for both files. Files
  inspected in that turn seed the accumulated evidence set, exactly as production
  (`ChatPanel._kilo_files_inspected`) carries evidence across turns.
- Plan, retry and read prompts now name the fully-qualified MCP tool and its argument shape.
- `KiloACPClient(startup_timeout=90.0, request_timeout=180.0)`: on this host a cold Kilo ACP
  `initialize` handshake takes ~24 s, which exceeded the previous 30 s startup timeout
  (two runs failed with `ACPRequestTimeout: ACP request 1 timed out` before any prompt was
  sent).

Result — `granite4.1:3b`, 1 attempt, 549.6 s (`KALI_STAGE07_MULTIFILE_LIVE=1`):

```
STAGE07_MULTIFILE_LIVE {"protocol_version": 1, "kilo_version": "7.8.40", "model": "granite4.1:3b",
 "plan_attempts": 1, "plan_read_tool_invoked": true, "proposal_attempts": 1,
 "proposal_read_tool_invoked": true, "plan_seconds": 170.93, "proposal_seconds": 161.51,
 "files_applied": ["mathkit.py", "report.py"], "change_set_applied": true,
 "verification": {"add": 5, "summarize": "sum=5"}, "rolled_back": true,
 "restart_record_state": "rolled_back", "permission_denials": [], "elapsed_seconds": 549.59}
```

What this proves on the production path with **two files**:

- The model reads both files through the read-only MCP tool (9 tool events in the plan turn)
  before returning a valid `kali-implementation-plan` accepted by the plan validator.
- A two-file `kali_change_proposal` is accepted, converted into a ChangeSet, applied only
  after the user actor approves, and verified by importing the modified modules:
  `add(2, 3) == 5` and `summarize(2, 3) == "sum=5"`.
- Rollback restores the original two files, and the persisted workflow record reconciles to
  `rolled_back` on restart. Model actors are still refused for acceptance/approval;
  `permission_denials` is empty (every call the model made was already allowlisted).

`qwen2.5-coder:3b` still produced zero tool events on the read turn (same 3B compliance
limit recorded earlier); `granite4.1:3b` skips the standalone read turn but does call the tool
in the plan turn. Failure remains a model-quality boundary, not a gate defect.

## Conclusion

- **Multi-file live certification PASSES** with `granite4.1:3b` (549.6 s) on the production
  plan → proposal → ChangeSet → approve → apply → verify → rollback → restart path.
- Single-file live certification (Stage 06.9, `qwen2.5-coder:7b` and `granite4.1:3b`) still
  stands for the single-file workflow.
- Deterministic multi-file coverage: 24 passed
  (`tests/unit/test_stage06_3_change_sets.py`, `tests/unit/test_stage06_5_8_e2e_workflow.py`);
  the live test is opt-in and skipped by default; ruff clean.
- The concurrent agent also added local-agent timeout policy usage and attempt logging to the
  harness; those edits were kept.
