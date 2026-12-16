# KALI IDE

**Your AI. Your Code. Your Control.**

A local-first autonomous AI coding environment with **Ollama** and **Kilo Code CLI / ACP** integration, pairing a **Python (PySide6) Desktop IDE**.

---

## Highlights

- **KALI Desktop IDE (`src/aura/`)**: PySide6 workspace with Dark / Light / Cyber / System themes, beveled 3D surface chrome, Pygments code highlighting, syntax-colored Git unified diff view, KALI Code Agent & Kilo ACP streaming, local Ollama runtime management, and a native **3D Isometric Spatial Architecture Map** inside the Preview panel.

---

## Quick start — Python Desktop IDE

```bash
python -m pip install -e .[dev]
python scripts/dev.py
```

Or launch directly:

```bash
python -m aura
```

| Task | Command |
|---|---|
| Run desktop IDE (auto-restart) | `python scripts/dev.py` |
| Run desktop IDE (plain) | `python -m aura` |
| Lint + tests + compile check | `python scripts/check.py` |
| Run pytest suite | `python -m pytest` |
| Lint Python sources | `python -m ruff check .` |
| Clean generated artifacts | `python scripts/clean.py` |

Shortcuts: `Ctrl+Shift+A` agent, `Ctrl+E` editor, `Ctrl+Shift+E` repository, ``Ctrl+` `` terminal, `Ctrl+Shift+P` command palette, `Ctrl+P` quick open.

---

## Local Models (Ollama & Kilo Code)

No paid API key is required. The default local inference endpoint is Ollama on loopback (`http://127.0.0.1:11434`). Install Ollama, pull a coding model, and pick it in **Local Models** or **Tools → AI Model**. Copy `.env.example` to `.env` if you need custom environment overrides.

---

## Documentation

- `docs/PREMIUM_AI_CODING_IDE_ROADMAP.md` — architecture roadmap and feature priorities.
- `docs/LOCAL_DEVELOPMENT_GUIDE.md` — local run, reload, and troubleshooting.
- `docs/design/KALI_UI_IMPLEMENTATION_REPORT.md` — desktop UI audit and design system tokens.
- `docs/audit/WORKBUDDY_LOCAL_ONLY_AUDIT.md` — local-only architecture audit.
