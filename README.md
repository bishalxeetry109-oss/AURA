<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/kali-wordmark-light.png">
    <img alt="KALI IDE — Your AI. Your Code. Your Control." src="docs/assets/kali-wordmark-dark.png" width="520">
  </picture>
</p>

# KALI IDE

KALI is a local-first desktop IDE with an integrated coding agent. It combines a PySide6 workbench with a Kilo ACP agent runtime, read-only workspace tools, model-editable proposals, user-reviewed change sets, transactional apply/rollback, and project verification.

## Requirements

- Python 3.11 or newer (3.13 is the primary development version)
- [Kilo CLI](https://kilo.ai) with ACP support (`kilo acp`)
- Optional: [Ollama](https://ollama.com) for local models
- Git on `PATH` for source-control features

KALI does not install Kilo or Ollama automatically. The Local Models panel checks the installed tools and can write project Kilo configuration for an installed Ollama model.

## Install and run

From the repository root:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m aura .
```

The installed console entry points are `kali` and `aura-ide`. During development, `python scripts/dev.py` starts the app with optional auto-restart.

A wheel can be built with `python -m pip wheel . --no-deps`. The build includes the vendored Monaco bundle and UI assets under `aura/ui/assets`.

## First run

0. Run the environment preflight — it checks Python, the Kilo CLI, Ollama, the selected model and the tool bridge, and prints a copyable fix for anything missing:

   ```bash
   python scripts/preflight.py --model granite4.1:3b
   ```
1. Start Kilo ACP from the environment where Kilo is installed.
2. Start Ollama if you want to use local models (`ollama serve`) and pull a model supported by your hardware.
3. Open a project folder in KALI.
4. Open **Local Models**, select a model, and use **Apply to Kilo config** when needed.
5. Open the agent dock and send a request.

The compact local agent is configured for reviewed work: it inspects through read-only tools, proposes edits through the proposal tools, and requires user review before a change set is applied. Changes are tracked in **Changes**, can be reviewed in the diff dialog, and can be rolled back through the transaction/checkpoint flow.

## Project checks

- `python -m ruff check .`
- `python -m pytest tests/unit -q`
- `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q -n auto`
- `python scripts/check.py`
- `python scripts/check_wheel.py` verifies that a built wheel contains the runtime assets.

Live tests against a real Kilo/Ollama setup are opt-in and excluded by default:

```bash
python -m pytest -m live
```

## Documentation

- [Local setup and recovery](docs/local-setup-and-recovery.md)
- [Coding-agent audit and completion plan](docs/coding-agent-full-audit-and-completion-plan-2026-12-27.md)
- [Agent integration audit](docs/coding-agent-integration-audit-2026-12-27.md)
- [Model routing, provider sync and benchmark](docs/model-routing-and-benchmark-2026-12-28.md)
- [Design system quick reference](docs/design-system.md)

## Design system

![KALI IDE in the Aurora theme with the Luminous Depth shell](docs/screenshots/depth-audit-shell-aurora.png)

The workbench uses a premium 3D visual language — **Luminous Depth**: an
animated aurora room with floating extruded glass panes, breathing focus rims,
tilt-reactive quick-start tiles, glass CTAs and a launch splash, all keeping
the code plane flat and readable.

- [Premium 3D design playbook (interactive HTML)](docs/premium-3d-playbook.html) — live room, components, motion budget and the eight rules.
- [Volumetric 3D pass — analysis and implementation notes](docs/frontend-volumetric-3d-pass.md) — every depth layer, theme material pack and verification.
- Themes: Dark, Light, Cyber, Cursor, Aurora, KALI Glass, Nord, Solar, **Sakura** (blush daylight + rose) and **Obsidian** (onyx + champagne gold).
- Tune the room from **View → Appearance → Depth Level** (`Subtle` · `Balanced` · `Cinematic`) or **Settings → General → Look → 3D depth**, with a live preview.

## Repository layout

- `src/aura/core/` — agent workflow, change sets, context, recovery, and IDE domain logic
- `src/aura/integrations/` — Kilo ACP, MCP servers, Ollama bridge, git, and runtime adapters
- `src/aura/services/` — workspace, indexing, coordination, and assisted-AI services
- `src/aura/ui/` — PySide6 workbench, agent dock, editor, panels, and themes
- `tests/unit/`, `tests/ui/`, `tests/integration/` — deterministic tests plus opt-in live harnesses

## Design system and generated artwork

The shell is a token-driven 3D glass system: theme palettes and depth materials under
`src/aura/ui/theme/`, an animated ambient room (`ambient_backdrop.py`), volumetric glass panes
(`volumetric_stage.py`) and generated artwork under `src/aura/ui/assets/images/`.

Regenerate every artwork asset (seven theme room plates, crystal orb, crystal prism, app icon)
with `python scripts/generate_art_assets.py`. The full design analysis, layer map and
verification log live in `docs/3d-premium-design-upgrade.md` and the self-contained report
`docs/3d-premium-design-upgrade.html`.
