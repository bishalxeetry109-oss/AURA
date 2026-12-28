# Agent chat — 3D surface upgrade

_Scope: `src/aura/ui/widgets/chat_3d.py` (new), `chat_cards.py`, `chat_panel_ui.py`, `src/aura/ui/theme/chat_qss.py`_

## Frontend analysis — how the agent chat is built

The agent dock is a PySide6 widget tree assembled by `ChatPanel` (`chat_panel.py` +
`ChatPanelUIMixin` in `chat_panel_ui.py`), styled by one token-driven QSS layer:

| Layer | Owner | Role |
| --- | --- | --- |
| Shell | `main_window.py` | Hosts the `dock_agent`, paints the ambient canvas (`ambient_backdrop.py`) behind every transparent surface, applies the theme via `build_qss()` + `set_active_palette()`. |
| Header | `chat_panel_ui._build_ui` | 44 px transparent bar: title, `AGENT` mode chip, model / sessions / fullscreen actions. |
| Left rail | `sessions_sidebar.py`, `plan_sidebar` | Stacked session/plan views driven by the shell activity bar. |
| Feed | `QScrollArea#kali-well-3d` → `QWidget#kali-chat-canvas` | Transparent scroll surface; conversation laid out in one centred `CHAT_COLUMN_MAX` (780 px) column. |
| Turns | `chat_cards._MessageBubble` | Row: optional avatar, author, time, routing badge, copy, and a right-aligned inner `QFrame#kali-message-bubble-inner` for user/tool/error turns; assistant prose renders through `chat_markdown.py`. |
| Tool / trace | `chat_cards._ToolCard`, `_ExecutionTrace`, `_PlanCard`, `_SubagentFanOutCard`, … | Collapsible glass cards inside the feed; state `run` / `done` / `fail`. |
| Composer | `chat_panel_ui._build_ui` | `QFrame#chatComposer` card: `_TaskInput` (slash + @mention popups), approval/model/budget row, send/stop. |
| Footer | `chatWorkspaceFooter` | Project pill, git branch pill, token budget chip. |
| Empty state | `_build_empty_state_card` | `HoloMark` hero + six painted `StarterTile`s. |
| Theme | `chat_qss.py` (agent layer), `qss/*.py` (shell layers), `materials.py` | Colours, radii and glass grammar; `depth.py` adds slab rims. |

### What was flat (before)

- Conversation **turns, tool cards and the composer were pure QSS fills**: a translucent
  `rgba` background plus a 1 px hairline border. There was no ground shadow, no gloss,
  no specular lip, no bevel and no hover lift — so every agent surface read as a sticker
  on the canvas even though the sidebar rail (`sidebar_3d.py`) and starter tiles already
  used a sculpted 3D material.
- `chat_qss` was also **not the final layer** in `build_qss()`: `glass`, `depth`,
  `main_section` and `chat_v2` are appended after it, so a `QFrame`-typed selector could
  be overridden by a later layer (`chat_v2_qss`) that painted its own gradient and border.
  The ID-only selectors in the agent layer now outrank those legacy rules.

## The 3D upgrade

### New material — `src/aura/ui/widgets/chat_3d.py`

`ChatSlab(QFrame)` is a QFrame that paints its own body with the same painter the
sidebar rail uses (`sidebar_3d.paint_glass_slab`): stacked ambient shadow layers, a
top-lit glass gradient, a gloss lobe, a moving sheen, an accent halo, a bevel border and
a specular top lip over a shaded bottom edge, with a 160 ms hover lift + 460 ms light
sweep. Per-kind material packs:

| kind | radius | accent | halo | resting lift | used by |
| --- | --- | --- | --- | --- | --- |
| `user` | 16 px | accent | 0.42 | 0.16 | user turns |
| `tool` | 12 px | accent / error on `fail` | 0.14 | 0 | tool cards (`run` uses the active accent body) |
| `error` | 13 px | error | 0.44 | 0.08 | error turns |
| `composer` | 18 px | accent | 0.10 (0.52 on `focus`) | 0 | the composer card |
| `assistant` | — | — | — | — | paints nothing: prose stays on the canvas |

`SLAB_PAD` (7 px) reserves room for the shadow/lift, so layout margins grow by that pad.

### Wired into the dock

- **`_MessageBubble`**: the inner frame is now a `ChatSlab`. User, tool and error turns get
  a raised glass body; assistant turns keep their clean canvas look.
- **`_ToolCard`**: subclasses `ChatSlab`; `apply_state()` repoints the slab state so
  `run` (accent body), `done` (success rim) and `fail` (error rim) update in place.
- **Remaining agent cards share the slab**: `_PlanCard`, `_SubagentFanOutCard`,
  `_FilesInspectedCard`, `_CodeBlock` and `_ThoughtCard` (kind `card`), along with
  `_VerificationGateCard` and `_BackgroundAgentCard` (kind `tool`, with `run` →
  `done` / `fail` state). The two cards that reuse the `kali-tool-card-3d` object
  name now paint their own body too, so the transparent QSS hand-off stays consistent.
- **Composer**: built as `ChatSlab(kind="composer")`; the old `QGraphicsDropShadowEffect`
  is gone (the slab paints its own shadow) and focus toggles the `focus` state, lifting
  the accent halo.
- **`apply_theme()`**: re-points tokens on every `ChatSlab`, keeps the `chat_cards` /
  `tokens` palettes in sync and honours the motion preference (`set_animated`).
- **`chat_qss.py`**: the painted surfaces are now transparent (bubble kinds, tool card,
  composer) and the composer/tool-card selectors are ID-based (`#chatComposer`,
  `#kali-tool-card-3d`) so they are not shadowed by the later `chat_v2_qss` layer.

### Tests

`tests/ui/test_agent_chat_3d.py` (13 tests) covers: solid painted body, depth gradient,
assistant paints nothing, `fail` takes the error accent, slab state/token updates, bubble
and tool-card wiring, the plan / fan-out / verification / files-inspected / background-agent /
code-block / thought cards, their state transitions, composer focus state, theme propagation
into live slabs and the transparent QSS contract.

- `pytest tests/ui/test_agent_chat_3d.py` — 13 passed
- Agent/chat UI suites together — all passed
- `ruff check` — clean on every touched file

### Screenshots (offscreen, 560 px dock)

- `docs/screenshots/agent-chat-3d-dark.png`
- `docs/screenshots/agent-chat-3d-light.png`
- `docs/screenshots/agent-chat-3d-cyber.png`
