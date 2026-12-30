# KALI Stage 11 — Remove the Ollama tool-call bridge

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–10 changes remain uncommitted)

Scope: finish the "Kilo ACP + Ollama only" architecture by deleting the last
custom adapter, `src/aura/integrations/ollama_tool_bridge.py`. Kilo now reads
Ollama's OpenAI-compatible `/v1` endpoint directly; nothing in KALI proxies,
rewrites, or inspects model traffic.

## Runtime chain

```
KALI chat UI → KiloWorker → Kilo ACP → Kilo native agent → Ollama /v1
                                          ↑ ACP events / permissions
```

## Removed / changed

- Deleted `src/aura/integrations/ollama_tool_bridge.py` (~1.3k lines: localhost
  HTTP proxy, JSON tool-call normalizer, native Ollama stats).
- `chat_panel_ollama._ollama_v1_base_url()` now returns
  `<ollama base>/v1` directly instead of starting the bridge on 11455.
- `app.py` no longer schedules bridge startup/teardown.
- `ai/agent_capability.py`, `ui/dialogs/model_dialog.py`,
  `ui/widgets/local_models_panel.py` stop importing the bridge.
- `scripts/preflight.py` drops `check_bridge` (and its run_checks entry).
- `chat_panel.py` removed the bridge stats telemetry reader (already dropped by
  the concurrent cleanup pass) — no bridge imports remain in the source.
- `.kilocode/kilo.json` `provider.ollama.options.baseURL` now points straight at
  `http://127.0.0.1:11434/v1` instead of the 11455 bridge port.

## Tests

- Deleted `tests/unit/test_ollama_tool_bridge.py` (785 lines, bridge internals).
- Deleted `tests/unit/test_agent_upgrade_p0.py` (native bridge stats).
- `tests/unit/test_stage06_9_1_security.py` keeps the permission-boundary test,
  drops the two bridge-normalizer tests.
- `tests/unit/test_preflight.py` drops the two bridge checks and the bridge
  entry in `run_checks`.

## Verification

- `python -m ruff check src tests scripts` — all checks passed.
- `python -m pytest tests/unit/test_preflight.py tests/unit/test_stage06_9_1_security.py -q`
  — passed.
- `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_chat_panel_kilo_wiring.py -q`
  — 4 passed.
- No `ollama_tool_bridge` / `ensure_tool_bridge` / `11455` references remain in
  `src/`, `scripts/`, or `tests/`.
