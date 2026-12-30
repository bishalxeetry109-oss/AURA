# Merged unit + UI coverage baseline (Stage 19)

_Date: 2026-12-28 (14:40–15:20 NST) · Branch `main`, HEAD `2cf13abe`_

The last open measurement from audit F-10: unit coverage was known (33 % of the whole package,
73 % of the agent path) but the UI suite's contribution had never been combined into one
number.

## How it was measured

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q -n auto --cov=aura --cov-report=
PYTHONPATH=src python -m pytest tests/unit -q --cov=aura --cov-append --cov-report=
python -m coverage report --sort=cover
```

The UI suite ran under xdist (≈10.5 min for the whole suite with coverage enabled); the unit
suite appended to the same `.coverage` file, and the report was generated from the merge.

## Result — combined (UI + unit), 261 files / 69 246 statements

| Package | Files | Statements | Coverage |
| --- | --- | --- | --- |
| `aura/ui` | 144 | 45 703 | **75.6 %** |
| `aura/core` | 65 | 12 248 | **78.0 %** |
| `aura/integrations` | 12 | 5 796 | **75.8 %** |
| `aura/ai` | 22 | 2 582 | 74.9 % |
| `aura/services` | 8 | 1 762 | 68.4 % |
| `aura/storage` | 3 | 579 | 84.1 % |
| **all** | 261 | 69 246 | **75.8 %** |

(Unit-only baseline for comparison: 73 % on `aura/core` + `aura/integrations`, 33 % of the
whole package with `aura/ui` included.)

### Agent-path surfaces

| Module | Merged coverage |
| --- | --- |
| `integrations/kilo_acp.py` | 81 % |
| `integrations/ollama_tool_bridge.py` | 76 % |
| `integrations/ide_context_server.py` | 70 % |
| `integrations/proposal_tool_server.py` | 62 % |
| `ui/main_window.py` | 62 % |
| `ui/widgets/chat_panel.py` | 67 % |
| `ui/widgets/chat_panel_*` mixins | 34–94 % (context 94 %, ui 90 %, mcp 88 %, git 87 %, proposals 85 %, plans 82 %; lowest: kilo_task 34 %, kilo_verify 46 %, sessions 53 %, kilo 57 %) |
| `ui/widgets/diff_review.py` | 84 % |
| `ui/widgets/monaco_editor.py` | 45 % |
| `ui/theme/dark.py` | 0 % |
| `ui/widgets/main_window_titlebar.py` | 6 % |
| `ui/widgets/history_shelf.py` | 9 % |
| `ui/widgets/main_window_ai_actions.py` | 11 % |

## Observations

- The full combined number (75.8 %) is healthy for a desktop app; the biggest low-coverage
  chunks are small theme/decoration modules (`dark.py`, titlebar, history shelf) and
  `monaco_editor` (needs a real web engine in tests).
- No coverage gate was added in this pass; the measurement is the information the audit asked
  for first.

## Flake seen during the coverage run

The xdist UI run reported one teardown error in
`tests/ui/test_main_window.py::test_kilo_failed_changes_keep_failed_task_state`:

```
PermissionError: [WinError 5] Access is denied: '...\\config.json.<hex>.tmp' -> '...\\config.json'
  in MainWindow.closeEvent -> state.config_service.save() -> os.replace
```

The test passes 3/3 when run on its own. It is a Windows file-lock race under parallel
workers (a previous handle still open when `os.replace` runs), not a functional failure.
