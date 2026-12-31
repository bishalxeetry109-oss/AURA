# Preflight: optional dev-tool warnings and a corrected bridge probe (Stage 29)

_Date: 2026-12-28 (18:45–19:05 NST) · branch `feat/agent-chat-3d` (concurrent session)_

## Why

Stage 28 showed that this host has no `rg`, which silently degrades `ide_search_code` to a
bounded Python walk — exactly the sort of environment fact the first-run preflight should
surface. Re-running `python scripts/preflight.py --model granite4.1:3b` also exposed a bug in
the bridge check itself: it reported `HTTP 404` although Ollama was up.

## Root causes

1. **Wrong bridge probe path.** `check_bridge` requested `{bridge.v1_base_url}/api/tags`,
   i.e. `/v1/api/tags`, which the bridge passes through verbatim to Ollama. Ollama serves
   model tags at `/api/tags` only, so a healthy bridge always answered 404. Verified
   directly: `/api/tags` → 200, `/v1/api/tags` → 404.
2. **No signal for missing optional tools.** `rg`, `mypy` and `ruff` each change agent
   behaviour (whole-repo search, the `typecheck`/`lint` check kinds) but were not checked.

## Changes

`scripts/preflight.py`
- `check_bridge` now probes `http://127.0.0.1:<bridge.port>/api/tags` (the proxied origin,
  not the `/v1` prefix). Live result: `[ok  ] bridge: loopback bridge relayed Ollama (6 model(s))`.
- `Check` gains `optional: bool = False`; new `check_dev_tools()` reports `rg`, `mypy`,
  `ruff` presence as one optional row.
- `render` marks a missing optional row `[warn]` (with the remedy line) instead of `[FAIL]`.
- New `passed(results)` helper ignores optional rows; `main` uses it for both the JSON `ok`
  flag and the exit code.
- Module docstring notes the optional rows never fail the run.

## Tests

`tests/unit/test_preflight.py` — 9 tests passing:
- `test_run_checks_covers_every_section` updated for the sixth row.
- `test_optional_dev_tool_warning_never_fails_the_run` — `[warn]` rendered, no `[FAIL]`,
  exit 0, `passed()` True.
- `test_dev_tools_check_lists_missing_and_found` — lists `missing: rg, mypy` with `found: ruff`.
- `test_bridge_check_probes_the_native_tags_endpoint` — asserts the probe URL is
  `http://127.0.0.1:<port>/api/tags`, catching the `/v1` regression.

## Live output

```
[ok  ] python: 3.13.4
[ok  ] kilo: 7.8.40 (C:\Users\Bishal\AppData\Roaming\npm\kilo.CMD)
[ok  ] ollama: http://127.0.0.1:11434 · ollama version is 0.40.21 · 6 model(s)
[ok  ] model: granite4.1:3b
[ok  ] bridge: loopback bridge relayed Ollama (6 model(s))
[warn] dev-tools: missing: rg · found: mypy, ruff
       fix: Install ripgrep for whole-repo search and mypy/ruff for the typecheck and lint check kinds; …
SCRIPT_EXIT:0
```

Unit suite result is in `C:\Users\Bishal\.capy\work\unit_stage29.log`.

## Remaining limitation

`rg` is still not installed on this machine, so `ide_search_code` keeps using the bounded
fallback (1,500 text files) until the user installs ripgrep; the warning now says so.
