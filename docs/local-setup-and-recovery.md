# KALI IDE local setup and recovery

This guide describes the local-only development setup and the recovery behavior implemented by KALI. It does not cover packaging or deployment; none is provided by this repository.

## Prerequisites

- Python 3.11 or newer.
- The Python dependencies declared in `pyproject.toml`: PySide6, pydantic, platformdirs, httpx, and keyring.
- Optional live model runtime: the Kilo CLI with ACP support and a local Ollama server. KALI can start and open without either, but live Kilo prompts and the opt-in certification test require both.
- Development checks use the `dev` extra: pytest, pytest-qt, ruff, and watchfiles.

## Local installation

From the repository root:

```bash
python -m pip install -e ".[dev]"
```

Launch the desktop application with either command:

```bash
python scripts/dev.py --no-reload
# or
PYTHONPATH=src python -m aura
```

Pass a folder to open it as the workspace at startup:

```bash
PYTHONPATH=src python -m aura C:\path\to\project
```

`scripts/dev.py` passes the repository root automatically, so the coding agent always has a working directory. The same applies when a prompt is sent with no project open: KALI asks for a project folder and continues the prompt after you pick one.

`scripts/dev.py` also supports automatic restarts when `watchfiles` is installed. It is a local helper, not a release launcher.

### Application data and configuration

KALI uses the platform user configuration and data directories by default. The `.env` file is optional; `AURA_*` values act as defaults and values saved in `config.json` take precedence. Local endpoint examples are in `.env.example`:

- `AURA_PROVIDER` — provider id, for example `ollama`.
- `AURA_BASE_URL` — provider endpoint, for example `http://127.0.0.1:11434`.
- `AURA_MODEL_NAME` — local model id, for example `qwen2.5-coder:3b`.
- `AURA_CONFIG_DIR` and `AURA_DATA_DIR` — optional overrides for where KALI stores configuration and data.
- `AURA_API_KEY` — empty for local Ollama; never commit real credentials.

Unhandled UI exceptions are recorded in `crash.log` inside the application data directory.

## Kilo CLI and Ollama

Check the installed tools before opening a live coding task:

```bash
kilo --version
kilo acp --help
ollama list
```

KALI discovers Kilo on `PATH`, verifies that it reports ACP support, and launches it through `aura.integrations.kilo_process`. On Windows, the npm `.cmd` shim is resolved to Node and the CLI entry point instead of being executed through a shell.

Ollama must be reachable at the configured base URL and the selected model must already be installed. KALI does not download models as part of setup or live verification. Install a model explicitly if needed, for example:

```bash
ollama pull qwen2.5-coder:3b
```

KALI reads and updates only the local Ollama provider fields and compact local agent in the relevant Kilo configuration. It preserves unrelated keys and keeps a timestamped backup when writing a configuration file. Project configuration is resolved from the open workspace before the user's global Kilo configuration. The compact agent exposes an explicit read-only MCP allowlist and denies wildcard/read built-in tools; it has no write, delete, shell, terminal, or Git-mutation permission.

Live Kilo output is stochastic and local models differ in tool-calling reliability. A successful ACP handshake alone is not evidence that a model can inspect files or produce a useful proposal. Use the opt-in live test below only against a disposable test workspace and an explicitly selected model.

## Recovery behavior

KALI keeps durable coding-workflow metadata and a transaction journal in its application data directory. The controlled write path remains:

1. Create a task and a validated implementation plan.
2. Accept the plan explicitly as the user.
3. Bind a live ACP session to the task and inspect the workspace read-only.
4. Produce a grounded proposal.
5. Review and approve explicitly as the user.
6. Apply through the ChangeSet transaction boundary and verify the resulting files.
7. Roll back explicitly if the applied change must be reverted.

On startup, `ApplicationController` runs recovery for proposal applications, ChangeSet transactions, and the coding workflow. Recovery is reconciliation only: it never approves, applies, resumes, or replays a prompt on the user's behalf. A live ACP session is not assumed to survive a restart.

The coding recovery service classifies each task and change set, including:

- `recovered` — completed or safely reconciled state.
- `waiting_for_user` — user review or a fresh explicit action is required.
- `resumable` — state is valid, but continuation still requires an explicit user action.
- `stale_workspace`, `stale_plan`, and `stale_evidence` — the referenced workspace, plan revision, or source evidence no longer matches.
- `transaction_incomplete` or `manual_recovery_required` — the transaction cannot be completed automatically.
- `corrupt_record` and `recovery_failed` — metadata or a recovery stage failed and needs inspection.

Durable change-set metadata is bounded and omits source and proposed file contents. After a restart, an executable ChangeSet with prior approval returns to review and requires fresh review and approval; old approval never grants write access. Recovery does not overwrite unrelated user edits. If source evidence or workspace content changed, regenerate or re-review instead of forcing application.

If startup recovery itself fails, KALI records the failed stage in the startup recovery failures surfaced by the controller and records a `recovery_failed` workflow classification. Check the application data directory and crash log, fix the availability or corruption problem, and restart before continuing. Do not delete transaction journals or durable workflow files while an incomplete transaction or rollback is unresolved.

## Verification

Run the Stage 06.8 entry point:

```bash
python scripts/verify_stage06_8.py
```

It runs byte-compilation, Ruff on application/test sources, focused controlled-workflow tests, the full unit suite, and the full offscreen Qt UI suite. Use `--quick` to skip the long UI suite. Failures are never suppressed and the process exits non-zero when a selected step fails.

Opt-in live Kilo certification is separate:

```bash
KALI_STAGE06_8_LIVE=1 python -m pytest \
  tests/integration/test_stage06_8_live_kilo_certification.py -s
```

PowerShell equivalent:

```powershell
$env:KALI_STAGE06_8_LIVE = "1"
python -m pytest tests/integration/test_stage06_8_live_kilo_certification.py -s
```

The live test creates a disposable workspace, writes only a project-local Kilo configuration, uses the existing read-only context MCP server, rejects any permission prompt, and shuts down the ACP process in cleanup. It prints the operations actually exercised and skips with a reason when the opt-in flag, Kilo CLI, Ollama endpoint, or selected model is unavailable. Set `KALI_STAGE06_8_MODEL` to choose an installed model; it defaults to `granite4.1:3b`, which was verified to invoke the read-only MCP file-reading tool under Kilo. Some models recognized by Ollama for tool calls, including the locally installed Qwen 2.5 Coder variants tried in this repository, emitted a raw tool-call string instead of an ACP tool event through this path; that is a model/runtime limitation, not a successful certification.

`python scripts/check.py` remains the existing lightweight lint/test/compile gate. Note that a full-repository `ruff check .` reports the pre-existing untracked root file `.capy_accent_patch.py`; the Stage 06.8 entry point scopes Ruff to `src`, `scripts`, and `tests` so it checks maintained project sources.
