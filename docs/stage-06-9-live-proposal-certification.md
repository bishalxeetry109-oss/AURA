# Stage 06.9 — Live end-to-end proposal certification

_Date: 2026-12-26 · Scope: live plan → proposal → user-controlled application/rollback on a disposable workspace · Model: `qwen2.5-coder:7b`_

## Result

**VERIFIED for this model and disposable workspace.**

The opt-in live test exercised the production Kilo ACP client, the local read-only context MCP server, the real bridge, the plan/proposal contract parsers, and the user-controlled ChangeSet transaction boundary.

Command:

```bash
PYTHONPATH=src KALI_STAGE06_9_LIVE=1 \
  python -m pytest tests/integration/test_stage06_9_live_proposal_certification.py -s -q
```

Reported result:

- Protocol version: 1
- Kilo CLI runtime: `7.8.40`
- Model: `qwen2.5-coder:7b`
- Session created: yes
- Plan attempts: 1
- Plan read tool invoked: yes (`ide_read_file` via `kali-ide-context`)
- Proposal attempts: 1
- Proposal read tool invoked: no — the model reused the file already inspected in the same live session
- Plan generation: 81.69 seconds
- Proposal generation: 142.79 seconds
- ChangeSet applied through the user transaction boundary: yes
- Functional verification result: `add(2, 3) == 5`
- Explicit rollback restored the original file: yes
- Restart recovery classification: `rolled_back`
- Permission denials: none
- Total elapsed: 243.93 seconds

## Operations actually exercised

1. Created a disposable workspace containing a buggy `service.py`.
2. Wrote only a project-local Kilo configuration through `KiloConfigManager` with the ephemeral loopback Ollama tool bridge.
3. Connected the production `KiloACPClient`, initialized ACP v1, created a session with the existing read-only `kali-ide-context` MCP server, selected the local model, and linked the task session.
4. Asked the model for a structured implementation plan. The model invoked `ide_read_file` through the MCP path; the response parsed and validated against the inspected file.
5. Confirmed that a model actor cannot accept the plan; accepted the plan explicitly as the user.
6. Asked the model for a structured change proposal linked to the accepted plan. The model returned a valid complete replacement proposal.
7. Enforced response provenance, parsed the proposal, created a ChangeSet, and linked it to the task.
8. Confirmed that a model actor cannot review or approve the ChangeSet; reviewed and approved it as the user.
9. Applied the ChangeSet with the user actor, verified the resulting content, and executed the changed function to confirm `add(2, 3) == 5`.
10. Rolled back explicitly as the user and confirmed the original file bytes were restored.
11. Reopened the durable stores and reconciled restart metadata; the retained state was `rolled_back` and no executable ChangeSet remained in memory.
12. Shut down the ACP client and loopback bridge in cleanup.

## Limitations and backlog still open

- The test is explicitly opt-in and model-dependent; a valid run for one model is not certification for all installed models.
- The model did not make a second `ide_read_file` call during the proposal turn; it reused context from the plan turn. The test records that fact rather than claiming a second inspection.
- Plan and proposal generation took about 82 seconds and 143 seconds respectively on this Windows ARM64 CPU host. Prefill remains the dominant cost.
- The live test wrote only disposable files and temporary application data. No global Kilo/Ollama settings, repository files, or model defaults were changed.
- The existing model-runtime limitations from the Stage 06.8 coding-agent audit remain: Qwen3 4B is unsuitable for bounded ACP tool turns, and model choice must be preflighted.
