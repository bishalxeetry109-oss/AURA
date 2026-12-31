# Detect Indentation from Content

The status-bar indentation menu now includes **Detect Indentation from
Content**, mirroring VS Code's indentation detection.

- Counts tab-indented lines versus space-indented lines; tabs win when they
  are at least as common.
- Otherwise uses the smallest positive space indent (capped at 8) as the width.
- Updates the active editor and the tab-width setting, then refreshes the
  status-bar indicator. Flat files report that detection was not possible.

Implementation: `CodeEditor.detect_indentation()` and
`MainWindow._detect_indentation()`. Tests:
`tests/ui/test_editor_detect_indentation.py`.
