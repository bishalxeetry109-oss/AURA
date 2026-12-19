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

Recommended tiers below are sized from measurements on the dev machine
(Windows ARM64, Snapdragon iGPU — Ollama runs 100% CPU, 16 GB RAM;
`python scripts/bench_ollama.py` to re-measure). Keep model + `small_model`
+ subagents on the **same resident Ollama tag** (model swaps cost tens of
seconds on CPU). Aura-managed `ollama serve` sets flash-attention, q8_0 KV
cache, 1h keep-alive and 2 loaded models automatically; a tray-started
Ollama needs the same env vars plus a restart.

| Tier | Model | num_ctx | Role |
|---|---|---|---|
| A (default) | `qwen2.5-coder:3b` | 16384 | coding agent + all subagents (~23 tok/s decode measured) |
| B (optional) | `qwen2.5-coder:7b` | 16384 | manual opt-in for hard single-shot tasks (~8 tok/s decode measured; 2026-12-16 probe: tool-calling no better than 3B, so Tier A stays default) |
| C (small) | `qwen2.5-coder:1.5b` | 4096 (FIM) | editor ghost-text completion (Tab accept / Esc dismiss) |

Projects get repo rules (`AGENTS.md`, `.kilocode/rules/` — regenerate with
`python scripts/gen_repo_rules.py`), Kilo-native subagents
(`.kilo/agent/{explorer,tester,reviewer}.md`), Context7 MCP (Playwright
disabled by default), and per-task git worktrees from the Git panel.
See `docs/LOCAL_AGENT_PLAN.md` for the full local-agent design.

---

## Documentation

- `docs/PREMIUM_AI_CODING_IDE_ROADMAP.md` — architecture roadmap and feature priorities.
- `docs/LOCAL_DEVELOPMENT_GUIDE.md` — local run, reload, and troubleshooting.
- `docs/design/KALI_UI_IMPLEMENTATION_REPORT.md` — desktop UI audit and design system tokens.
- `docs/audit/WORKBUDDY_LOCAL_ONLY_AUDIT.md` — local-only architecture audit.
