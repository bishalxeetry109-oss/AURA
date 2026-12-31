# Live certification — ask-permission task tool boundary (Stage 24, PASS)

_Date: 2026-12-28 (16:30–16:50 NST) · Branch `main`, HEAD `0f84f8d8` · Kilo CLI 7.8.40, Ollama 0.40.21, `granite4.1:3b`_

## What this proves

Stage 22 added optional task tools (`ide_list_tasks`, `ide_run_task`) wired with Kilo
`permission = "ask"` so every call goes through a user approval. The deterministic tests
covered the config write and the tool behaviour; this run certifies the **live approval
boundary** through Kilo ACP.

## Harness

`tests/integration/test_stage13_live_task_approval_certification.py` (opt-in,
`KALI_STAGE13_TASK_LIVE=1`, optional `KALI_STAGE13_MODEL`, `KALI_STAGE13_ATTEMPTS`):

- Disposable workspace with `.kali/tasks.json` defining a task `say hi` that writes
  `task_ran.txt` and prints `hi`.
- Kilo config: local Ollama provider plus the compact agent with all context tools allowed
  and `kali-ide-context_ide_run_task` in `mcp_ask_tools` (`permission: "ask"`).
- ACP session with the `kali-ide-context` MCP server; the model is asked to call
  `kali-ide-context_ide_run_task` with `name: 'say hi'`.
- Phase 1: permission requests are answered with **reject** → the task must not run.
- Phase 2: the same call is answered with **allow** → the task runs and writes its marker.

## Result — PASS

```
[stage13] attempt 1: no permission request
STAGE13_TASK_APPROVAL_LIVE {"protocol_version": 1, "kilo_version": "7.8.40",
 "model": "granite4.1:3b", "declined_workspace_untouched": true,
 "approved_task_ran": true, "elapsed_seconds": 54.18}
```

- The model's first attempt answered without calling the tool (3B stochasticity); attempt 2
  triggered the permission request for `kali-ide-context_ide_run_task`.
- Declining it left the workspace without `task_ran.txt`.
- With the user approving, the same call ran `say hi`, produced `hi`, and wrote the marker.

## Notes

- Ollama was not running when this stage started; it was started with `ollama serve`
  (`~/.capy/work/ollama_serve.log`) for the live run and left running.
- No production code changed for this stage: one new opt-in integration test and this report.
