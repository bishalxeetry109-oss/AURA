# Desktop UI Redesign Plan — Kilo-Style Shell for the PySide6 App

Design donor: the Kilo desktop IDE screenshot (sessions sidebar + chat with
execution traces + composer pills + tabbed Explorer). Target: the PySide6
desktop app in `src/aura/`. This plan covers UI restructuring only — agent
behavior work lives in the separate agent upgrade plan.

## 0. Progress

| Phase | Scope | Status |
|---|---|---|
| D1 | Unified Explorer panel (Files / Search / Git tabs, git status letters) | Done, tests pass |
| D2 | Slim top status strip (`/help`, `Context (n)`) | Done, tests pass |
| D3 | Bottom pill selector row + spatial map / export / Params buttons | Done, tests pass |
| D4 | Composer restyle (dynamic placeholder, drag-drop, Enhance Prompt, approval chip, compact token chip, red Stop) | Done, tests pass |
| D5 | Message feed overhaul (bubbles, badge headers, execution traces) | Done, committed (`46f26de`) |
| D6 | Sessions sidebar polish | Done, committed (`3a122f7`) |
| D7 | Icon-only rail | Done, committed (`9930c68`) |
| D8 | Theme pass + remove dead header widgets | Done: `header_bar.py` deleted, all four themes build QSS, `tests/ui` green (73 passed) |

## 1. Design analysis (screenshot inventory)

The screenshot shell has five columns/zones:

| Zone | Elements |
|---|---|
| **Icon rail** (~56px) | Avatar "K" on top; icon-only buttons: chat (active state), models, engine, history, automations, shield/privacy; panel-collapse at the bottom. No text labels. |
| **Sessions sidebar** (~400px) | Header "Sessions" + import/export icons; large "+ New session" button; "Recent" label; session cards (title, "just now · 8 msg") with active highlight; footer "1 session · stored locally". |
| **Chat column** | (a) Slim one-line status strip: `Hybrid Auto · Ollama 1 local · Kilo CLI missing` on the left, `/help` and `Context (0)` on the right. (b) Feed: user messages as compact right-aligned bubbles with timestamp; assistant turns full-width with a badge header `ASSISTANT · Hybrid → Ollama · Local · qwen2.5-coder:3b · 01:47 AM` followed by a collapsible **"Execution trace (4 events)"** that groups all tool activity for that turn; italic "Generating response…" while streaming. (c) Composer: big rounded input whose placeholder reads `Ask qwen2.5-coder:3b (HYBRID · CODE) — '/' commands, '@' files, drop files, Enter to send`; toolbar inside the composer: `@Context`, `Enhance Prompt`, approval chip (`Standard` + lock), right side `~20 tok (0%)` and a **red Stop** square button. (d) Bottom selector row of pills under the composer: `● Hybrid Auto ▾ · qwen2.5-coder:3b ▾ · Code ▾ · Coding Agent ▾ · Supervised ▾`, right side: graph icon, export icon, `⚙ Params`. |
| **Explorer panel** (~270px) | Header "Explorer" + collapse; **segmented tabs `Files | Search | Git (58)`**; toolbar row (new file, new folder, delete, refresh, collapse); filter box "Filter workspace files..."; tree with git status letters (A, ??, AM, M) right-aligned and colored. |

Key design ideas to port:

1. **Selectors live below the composer, not above the chat.** The top of the
   chat is a single muted status line, not a toolbar full of combo boxes.
2. **One collapsible execution trace per assistant turn** instead of a stream
   of individual tool cards.
3. **User messages are compact and right-aligned**; assistant messages carry
   routing/model badges in the header.
4. **Explorer = one panel with Files/Search/Git tabs** and git status
   decorations in the file tree, replacing separate tabified docks.
5. **The composer is the control center**: dynamic placeholder, approval chip,
   live token estimate, and Stop all live inside it.

## 2. Current state of the PySide6 app

What already exists (no work needed):

- Left nav rail (`main_window.py:_build_rail`) — has all destinations, but
  uses wide glyph+text buttons.
- Sessions sidebar (`widgets/sessions_sidebar.py`) — header, "+ New session",
  Recent list with `time · N messages` rows, rename/pin/fork/delete context
  menu. Missing: import/export icons, footer counter.
- Slash commands + `@`-file mentions in the input (`_TaskInput`).
- Context attach menu, Enhance button, budget chip (`~tok / ctx (pct)`),
  Stop, Params bar, role/mode/permission combos — all present but scattered
  between the 44px top bar and the composer bottom row.
- Tool cards (`_ToolCard`), thought cards, plan card, task card.
- Explorer/Git as separate tabified right docks + floating Search dock
  (`main_window.py:_build_docks`).
- Status bar with branch/privacy/model/usage/cost/health chips.

`widgets/header_bar.py` is dead code (unused since the Qoder shell rework) —
delete it in the cleanup phase.

## 3. Gap table

| # | Screenshot element | Current app | Gap | Phase |
|---|---|---|---|---|
| G1 | One Explorer panel with Files/Search/Git(N) segmented tabs + git status letters in tree | Explorer + Git tabified docks, Search as floating dock, no status letters | Restructure into a single `ExplorerPanel` with 3 tabs; add git status decorations to the tree | **D1** |
| G2 | Slim status strip `Hybrid Auto · Ollama N local · Kilo CLI missing` + `/help` + `Context (n)` | 44px top bar packed with agent menu, model combos, ctx chip, role/mode/permission combos, status chip | Replace top bar with a one-line muted strip; move selectors to the bottom pill row | **D2** |
| G3 | Bottom pill row under composer: Hybrid Auto / model / mode / role / approval / Params | Selectors in top bar as combos | New pill row widget under the composer; reuse existing signals | **D3** |
| G4 | Dynamic composer placeholder `Ask <model> (<agent> · <mode>) — ...` | Static "Message KALI…" | Update placeholder on model/mode/agent change; add drag-drop of files onto composer | **D4** |
| G5 | Composer toolbar: @Context, Enhance Prompt, approval chip (Standard + lock), `~20 tok (0%)`, red Stop square | @Context + Enhance on left; budget chip + New chat + Stop + Send on right | Restyle into screenshot layout; approval chip moves into composer; Stop becomes red square; Send stays via Enter + keep button | **D4** |
| G6 | User messages compact, right-aligned, timestamp inside bubble | Full-width avatar rows for both kinds | Restyle `_MessageBubble` user layout | **D5** |
| G7 | Assistant header badges: `ASSISTANT · Hybrid → Ollama · Local · model · time` | "KALI" + time + usage label | Add routing/model badges fed from runtime state | **D5** |
| G8 | Collapsible "Execution trace (N events)" per assistant turn | Tool cards appended individually into the feed | Group each turn's tool calls/results/thoughts under one trace section that opens/closes | **D5** |
| G9 | "Generating response…" streaming indicator | Bubble starts as "Thinking…" and sits in the feed | Muted italic status line below the last message while streaming | **D5** |
| G10 | Sessions header import/export icons + footer "N sessions · stored locally" | Header + button + list only | Add icons wired to existing JSON export/import, add footer label | **D6** |
| G11 | Icon-only nav rail with active highlight | Wide glyph+text rail | Icon-only buttons with tooltips + accessible names; keep same slots | **D7** |
| G12 | Cohesive dark palette (near-black panels, blue accent, red Stop) | 3D-bevel token style (`kali-*-3d` objectNames) | Token + QSS pass so the new widgets match; keep light/cyber themes working | **D8** |

## 4. Implementation phases

Each phase ends with `python scripts/check.py` green and a visual smoke run
(`python scripts/dev.py`). Phases are ordered so each one ships a usable UI.

### D1 — Unified Explorer panel (G1)

- New `widgets/explorer_panel.py`: a `QWidget` with a segmented tab bar
  (`Files | Search | Git (N)`) hosting the existing `ProjectExplorer`,
  `SearchPanel`, and `GitPanel` instances (reuse, don't rewrite).
- Tab label shows the git change count: refresh it from
  `GitAdapter.status()` on `run_finished` and on panel show.
- `project_explorer.py`: add a `QFileSystemModel` decoration pass that
  overlays git status letters (M/A/U/??) using a `GitStatusProvider`
  (small helper in `integrations/git.py`, cached with a 5s TTL); color via
  `Qt.ForegroundRole` on the proxy model.
- `main_window.py`: replace `explorer_dock` + `git_dock` + floating
  `search_dock` with a single right dock hosting `ExplorerPanel`; update the
  dock rail buttons (Files/Git become tab switches, not dock toggles);
  update `_select_workspace`, `_sync_dock_rail`, and menu actions.
- Accept: one dock, three tabs, status letters visible for dirty repos,
  Ctrl+Shift+E / Ctrl+Shift+G select the right tab.

### D2 — Slim chat status strip (G2)

- `chat_panel.py`: shrink the current 44px top bar to a ~26px muted strip.
  Left: one `QLabel` composed from live state —
  `Hybrid Auto · Ollama (N local) · Kilo CLI missing/ready` (build from
  `agent_combo`, `runtime_model_combo`, and Kilo discovery results).
  Right: `/help` (opens the slash-command reference) and `Context (n)`
  (opens the context menu; n = attached context count).
- Move these out of the strip: agent menu button, model combos, role/mode/
  permission combos, params button, setup/test buttons. The setup/test
  buttons move into the status strip's context menu (right-click) so they
  stay reachable; the agent menu contents merge into the bottom pill row.
- Keep all existing Qt signals; only the containers move. The hidden
  compatibility widgets (`agent_combo`, `kilo_session_combo`,
  `kilo_auto_approve`) stay as the source of truth.
- Accept: strip is one line, nothing truncated at 1024px width, all previous
  functions reachable.

### D3 — Bottom selector pill row (G3)

- New widget section in `chat_panel.py` (or `widgets/composer_pills.py`):
  a horizontal row under the composer with pill-styled `QToolButton`s:
  - `● Hybrid Auto ▾` — green/red state dot + menu (Hybrid on/off, agent
    Kilo CLI vs KALI Runtime, auto-approve toggle).
  - model pill: current model name + menu (runtime models; Kilo models when
    the Kilo agent is active).
  - `Code ▾` — mode (Code/Plan/Ask/Debug).
  - `Coding Agent ▾` — role preset.
  - `Supervised ▾` — permission mode.
  - right: graph icon (opens spatial map), export icon (export markdown),
    `⚙ Params` (existing params bar toggle).
- Pills rebind the existing combos' signals (use the hidden combos as the
  model, pills are views).
- Accept: all selectors under the composer; top strip from D2 shows no
  combos; saving a selection still persists via the existing handlers.

### D4 — Composer restyle (G4, G5)

- Placeholder: on agent/model/mode change set
  `Ask {model} ({AGENT} · {MODE}) — '/' commands, '@' files, drop files,
  Enter to send`.
- Toolbar inside the composer frame, one row:
  left `@Context` (existing menu), `Enhance Prompt` (renamed Enhance,
  disabled state while empty/running), approval chip `Standard/…` with lock
  glyph bound to the hidden permission combo.
  right: `~{draft_tokens} tok ({pct}%)` from the existing budget chip logic
  (compact form), red square `Stop` (objectName `kali-btn-stop`), and Send
  only when Shift+Enter users need it (keep the button; hide when empty per
  current behavior is fine to skip — keep it simple and always visible).
- Drag-and-drop: accept file URLs on the composer, call the existing
  `attach_context(label, content)` per dropped file.
- Accept: Stop is visually distinct while running; token estimate updates
  per keystroke (already wired via `_update_budget_chip`); dropping a file
  attaches it.

### D5 — Message feed overhaul (G6, G7, G8, G9)

- `_MessageBubble`:
  - user kind → right-aligned compact bubble, timestamp inside the bubble
    footer, no avatar column.
  - assistant kind → full-width; header badges built from a new
    `set_header(agent, routing, model, is_local, time)` API:
    `ASSISTANT · Hybrid → Ollama · Local · qwen2.5-coder:3b · 01:47 AM`.
- New `_ExecutionTrace(QFrame)`: collapsed by default, header
  `Execution trace (N events)`; `add_event(kind, title, detail_widget)`
  reuses `_ToolCard`/`_ThoughtCard` as event rows. `ChatPanel` creates one
  per assistant turn and routes `_on_tool`, `_on_tool_result`,
  `_on_thought` into it instead of appending loose cards. The count in the
  header updates as events land. Loading a stored session builds one trace
  per assistant message from its tool calls.
- Streaming indicator: while `is_running()` and the active assistant bubble
  has no text yet, show a muted italic `Generating response…` label under
  the bubble; remove on first delta (replaces the "Thinking…" placeholder
  text).
- Accept: a run with 3 tool calls renders one collapsed trace row + prose;
  user turns right-aligned; header badges reflect the actual agent/model.

### D6 — Sessions sidebar polish (G10)

- Header: add export/import `QToolButton`s wired to the existing JSON
  export/import logic from `session_history.py` (extract the shared helpers
  or call the dialog directly).
- Footer: `N sessions · stored locally` label with a "clear all" trash
  button (confirm dialog) at the bottom of the sidebar.
- Accept: exporting from the sidebar produces the same JSON as the history
  page; footer count matches `storage.list_sessions`.

### D7 — Icon-only nav rail (G11)

- `main_window.py:_build_rail`: drop the text line, keep glyphs, fixed
  40x40 buttons, tooltips + accessible names unchanged. Active workspace
  keeps the checked state. Avatar stays on top; theme/privacy/settings move
  to the bottom group (already grouped).
- Accept: all workspaces still reachable; checked state follows
  `_select_workspace`; no truncation at minimum window width.

### D8 — Theme + cleanup (G12)

- `theme/tokens.py`: add tokens for the new pieces: `pill`, `pillActive`,
  `statusStrip`, `traceHeader`, `stopButton`, git status colors
  (modified/added/untracked), user-bubble background.
- QSS pass so `kali-*-3d` bevel styles and the new flat pill styles
  coexist; verify light and cyber themes with a screenshot run of each.
- Delete the dead `widgets/header_bar.py`.
- Accept: `python scripts/check.py` green; all three themes render without
  unreadable contrast (manual visual check).

## 5. Risks and notes

- `chat_panel.py` is 3,800 lines and is the collision hotspot (D2–D5 all
  touch it). Implement in the phase order above; each phase is a separate
  commit so a bad restyle can be reverted alone.
- Many hidden widgets exist purely for test compatibility — keep them and
  their signals; only the visible containers move.
- The Kilo ACP path (`_send_kilo`) emits its own feed events; D5's trace
  grouping must route Kilo tool events too, not just KALI Runtime ones.
- Git status decoration (D1) runs `git status` async on refresh only — never
  per tree row — to avoid UI stalls on big repos; cache with TTL.
- Windows ARM64 + OneDrive: file watcher load is already a known cost; the
  git provider must reuse the existing `GitAdapter` rather than spawning new
  processes per refresh.

## 6. Suggested commit sequence

1. `feat(ui): unified explorer panel with files/search/git tabs`
2. `feat(ui): slim chat status strip`
3. `feat(ui): composer pill selector row`
4. `feat(ui): composer restyle with dynamic placeholder and stop button`
5. `feat(ui): message feed overhaul with execution traces`
6. `feat(ui): sessions sidebar import/export and footer`
7. `feat(ui): icon-only navigation rail`
8. `chore(ui): theme tokens pass and remove dead header bar`
