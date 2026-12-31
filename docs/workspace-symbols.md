# Go to Symbol in Workspace (Ctrl+T)

Adds VS Code's workspace-wide symbol search on top of the existing in-editor
Go to Symbol (`Ctrl+Shift+O`).

## Entry points

- Go → **Go to Symbol in Workspace...** (`Ctrl+T`)
- Command palette → **Go: Go to Symbol in Workspace**

## Palette (`src/aura/ui/widgets/workspace_symbols.py`)

- `WorkspaceSymbolDialog` reuses the floating palette chrome from
  `command_palette.py` (`#` prefix, fuzzy matching).
- Opening the dialog starts a capped background scan (`_SymbolScanWorker`,
  up to 4000 source files, 512 KB per file) over all workspace roots, skipping
  vendor/cache directories and secret files. It uses the core
  `extract_symbols()` parser (tree-sitter when available, Python AST fallback).
- Results show the symbol name with `kind · relative/path:line` detail and a
  file-type icon; typing fuzzy-filters by symbol name and file.
- Selecting a row opens that file in the editor at the symbol's line through
  `MainWindow._open_file_at_line`.

## Tests

`tests/ui/test_workspace_symbols.py` covers scanning a temp workspace (Python
classes/functions across subfolders), filtering, and activation emitting the
selected path and line.
