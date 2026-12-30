# AGENTS.md

Project facts (auto-detected):

Languages: Python (222), JavaScript (96), JSON (3), CSS (2), TOML (1), HTML (1)
- src/: 234 files
- tests/: 86 files
- scripts/: 6 files
- Python package: kali-ide
- Tests: python -m pytest
- Lint: python -m ruff check .

## Rules

- `.kilocode/rules/workflow.md` — fast edit/test loop
- `.kilocode/rules/autonomous-loop.md` — autonomy and safety
- Security: Kilo ACP is the only agent runtime; edits are reviewable drafts
  applied only after explicit user approval. Never request or use direct
  file-write, shell, or Git-mutating tools.
