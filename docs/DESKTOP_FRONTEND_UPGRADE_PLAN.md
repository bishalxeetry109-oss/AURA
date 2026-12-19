# Desktop Frontend Upgrade Plan — AURA IDE (PySide6 Shell)

> Status: forward-looking. `docs/DESKTOP_UI_REDESIGN_PLAN.md` (phases D1–D8) and
> `docs/design/KALI_DESIGN_FOUNDATION.md` describe what is already landed. This
> document is the next wave: the gaps that remain vs. modern desktop IDE shells
> (Cursor, VS Code, Devin, Windsurf), plus a phased upgrade roadmap.

## 1. Current state (what exists)

| Area | Implementation | State |
|---|---|---|
| Shell | `QMainWindow` + docks + left nav rail `QToolBar` + `QStackedWidget` workspaces | Landed (Qoder-style) |
| Workspaces | Agent chat (full page), Editor tabs, Models, History, Settings | Landed |
| Rail | Icon-only left rail (`K` logo + glyph buttons, `D7`) | Landed |
| Themes | `tokens.py` palettes: dark, light, cyber, cursor, system; `build_qss()` | Landed |
| Tokens | Palette + space/radius/motion/z/panel/layout/breakpoint/type scales | Landed |
| Primitives | `SectionHeader`, `StatusBadge`, `EmptyState` in `primitives.py` | Landed |
| Editor | `QPlainTextEdit` + Pygments highlighter + line numbers + inline completion | Landed |
| Explorer | Unified `ExplorerPanel` with Files/Search/Git tabs + git status letters (`D1`) | Landed |
| Chat | Message bubbles, execution traces, plan/tool/thought cards, composer | Landed (`D5`) |
| Sessions | Sidebar with new session, rename/pin/fork/delete | Landed (`D6`) |
| Status bar | Project, model, usage, cost, budget, health chip, branch, privacy | Landed |
| Dialogs | Model, history, approval | Landed |
| Settings | Stacked pages: General/Editor/Terminal/AI & Usage/Agent Safety (+ MCP) | Landed |
| Tests | pytest + pytest-qt (~73 UI tests) | Green |

### What is missing vs. a modern desktop IDE

| Gap | Why it matters | Reference pattern |
|---|---|---|
| Custom titlebar / frameless chrome | Default OS titlebar wastes ~30px and breaks the dark theme on Windows | VS Code / Cursor frameless titlebar with window controls |
| Workspace welcome / onboarding screen | Empty first launch shows an empty editor, no "open folder" guidance | VS Code welcome page, Cursor onboarding |
| Icon library | Text glyphs (`◈`, `⌘`, `⑂`) render inconsistently and have no accessible icon semantics | Lucide / Phosphor icons via SVG or icon font |
| Command palette UX | `QuickOpenDialog` exists but is basic; no fuzzy scoring preview, no recent commands, no keybinding hints | VS Code `Ctrl+P`, Cursor `Cmd+K` |
| Skeleton / loading states | Panels pop in with no skeleton or spinner | Modern dashboards |
| Micro-animations | No transitions for rail collapse, panel toggle, theme switch, message arrival | Framer Motion–style eased Qt `QPropertyAnimation` |
| Responsive / compact modes | Fixed rail width; no compact density for small windows or high-DPI scaling | Breakpoint-driven density (`BREAKPOINTS` exist but unused) |
| Keyboard navigation | No visible focus rings, no keyboard shortcuts cheat sheet, no mnemonics | Accessibility-first IDEs |
| Drag-and-drop file → editor | Composer accepts drops; editor tabs and explorer do not | VS Code file drop |
| Split editor layout | Single central `QStackedWidget`; no side-by-side editor splits | VS Code split editor, `Cmd+\` |
| Peek / quick-open file preview | No peek view; opening a file always creates a tab | VS Code peek mode |
| Breadcrumbs in editor | No navigation breadcrumb for the current file's symbol path | VS Code breadcrumbs |
| Mini-map | No editor overview/mini-map | VS Code minimap |
| Toast / notification center | Status bar `showMessage` only; no dismissible toasts, no notification history | macOS / VS Code toasts |
| Recent projects / quick switcher | No project recents or fast workspace switcher | Cursor workspace switcher |
| Inline diff / review UI | Diffs only in a dedicated panel; no inline accept/reject hunk review in chat | Cursor apply/commit flow |
| AI composer quick actions | No one-click "explain", "refactor", "test" chips beside selected code | Cursor `Cmd+K` inline actions |
| Multi-monitor / window management | Single window; no detachable panels or secondary editor windows | VS Code drag-out editor |
| High-DPI / font scaling awareness | Font sizes are fixed `pt`; no scaling factor for 125%/150%/200% displays | Windows high-DPI support |
| Accessibility (screen reader) | No ARIA-like roles, no live regions for streaming text, no focus-trapped modals | WCAG 2.1 AA |

---

## 2. Upgrade roadmap

### Phase U1 — Shell & chrome (foundation)

| Item | Description | Effort |
|---|---|---|
| U1.1 Custom frameless titlebar | Frameless `QMainWindow` with dark titlebar: app icon + title, window controls (min/max/close), drag-to-move, double-click maximize. Keeps OS shadow/snap behavior. | Medium |
| U1.2 Welcome screen | Full-page welcome on first launch / no workspace: recent projects list, "Open folder", "Clone repo", "New session", model setup shortcut. | Medium |
| U1.3 Window state persistence | Persist dock visibility, splitter positions, sidebar width, theme, geometry across restarts (already partially done — extend). | Small |
| U1.4 High-DPI scaling | Enable `Qt.AA_EnableHighDpiScaling` + scale factor from config; font `pt` values scale with `devicePixelRatio`. | Small |

### Phase U2 — Visual language & icons

| Item | Description | Effort |
|---|---|---|
| U2.1 Icon library | Add SVG icons (Lucide-style or bundled Phosphor) via `QIcon` / `QSvgRenderer`; replace text glyphs in rail, toolbar, buttons. Keep glyphs as accessible fallback. | Medium |
| U2.2 Density tokens | Add `DENSITY` scale (`compact`, `comfortable`, `spacious`) to `tokens.py`; rail/sidebar/padding scale with it. | Small |
| U2.3 Focus rings & keyboard nav | Explicit `:focus` rings via QSS, tab order across the shell, mnemonics for menu items, visible focus indicator. | Medium |
| U2.4 Empty/loading states | `EmptyState` primitive used everywhere; skeleton placeholders for panels loading data (models, sessions, index stats). | Small |
| U2.5 Toast system | `ToastManager` + toast widget (dismissible, auto-dismiss, success/error/info/warn), anchored bottom-right outside the status bar. | Medium |

### Phase U3 — Editor experience

| Item | Description | Effort |
|---|---|---|
| U3.1 Split editor | `QSplitter`-based editor area; "Split right / Split down" commands; editor tabs can be torn into new splits. | Large |
| U3.2 Breadcrumbs | Symbol-path breadcrumb above each editor tab using LSP document symbols / tree-sitter. | Large |
| U3.3 Mini-map | Editor overview ruler / mini-map on the right edge of the editor. | Medium |
| U3.4 Drag-and-drop | Accept files onto explorer tree and editor tabs; open on drop. | Small |
| U3.5 Peek mode | `Ctrl+Shift+O` quick-open with inline preview; pressing Enter opens tab, Escape closes preview. | Medium |

### Phase U4 — Chat & AI composer

| Item | Description | Effort |
|---|---|---|
| U4.1 Composer quick-actions | `@` file mentions, `/` slash commands, plus one-click chips: Explain, Refactor, Add tests, Commit, Review. | Medium |
| U4.2 Inline apply/reject | Diff hunks in chat render with inline "Apply / Reject" buttons wired to checkpoints (Phase 11 roadmap already plans this). | Medium |
| U4.3 Streaming skeleton | Skeleton shimmer while generating; streaming text with cursor caret; "Generating response…" replaced by animated typing indicator. | Small |
| U4.4 Composer toolbar pill row | Already done via `D3`/`D4`; extend with model/role/approval pills as toggle chips rather than combos. | Small |

### Phase U5 — Navigation & command palette

| Item | Description | Effort |
|---|---|---|
| U5.1 Fuzzy command palette | Rewrite `QuickOpenDialog` with fuzzy scoring (rapidfuzz or simple), recent/frecency ranking, keybinding column, category grouping. | Medium |
| U5.2 Workspace switcher | Recent projects list with fuzzy filter; pin/unpin workspaces; fast switch without restart. | Small |
| U5.3 Keyboard shortcuts overlay | `Ctrl+K Ctrl+S` (or `Ctrl+Shift+P`) shortcuts cheat sheet, searchable, grouped by category. | Small |
| U5.4 Quick file switcher | `Ctrl+P` file fuzzy finder with preview, integrated into command palette or standalone. | Medium |

### Phase U6 — Notifications & polish

| Item | Description | Effort |
|---|---|---|
| U6.1 Notification center | Bell icon in status bar; notification history; permission/approval requests surface as toasts + center entries. | Medium |
| U6.2 Micro-animations | `QPropertyAnimation` for rail collapse/expand, panel show/hide, theme transition, message slide-in; respect `QAbstractAnimation` reduced-motion. | Medium |
| U6.2 Sound cues (optional) | Subtle chime on stream complete / error (configurable, off by default). | Small |
| U6.3 Print/export | Export chat/session to Markdown/PDF; print editor. | Small |

---

## 3. Theme & token additions needed

Add to `src/aura/ui/theme/tokens.py`:

```python
DENSITY = {"compact": 0.85, "comfortable": 1.0, "spacious": 1.2}
ICON = {"size_sm": 16, "size_md": 20, "size_lg": 24}
ANIMATION_MS = {"micro": 120, "standard": 200, "slow": 350}
TOAST = {"position": "bottom-right", "max_visible": 5, "auto_dismiss_ms": 5000}
```

Extend QSS with:
- `QWidget#kali-toast` and per-state toast variants
- `QFrame#kali-titlebar` + window-control buttons
- `QWidget#kali-welcome` welcome surface
- `:focus` ring tokens (`ring`, `ring_offset`)
- Density-scaled padding/margin overrides
- Icon button base styles

---

## 4. Recommended implementation order

1. **U1.1–U1.4** (Shell & chrome) — frameless titlebar + welcome screen are the most visible uplift and unblock everything else.
2. **U2.1–U2.3** (Icons + focus) — replaces glyphs and lifts accessibility before adding more interactive surface.
3. **U4.1–U4.4** (Composer) — highest daily-usage surface; quick-actions and inline apply give the agent workflow a modern feel.
4. **U3.1–U3.5** (Editor) — split editor + breadcrumbs + minimap close the gap to VS Code-class editing.
5. **U5.1–U5.4** (Navigation) — command palette + shortcuts + file switcher are force multipliers for power users.
6. **U6.1–U6.3** (Notifications + polish) — finishing layer.

Each phase should end with `python scripts/check.py` green and a visual smoke run per theme (dark/light/cyber/cursor) at multiple density/scale settings.

---

## 5. Risks & constraints

- **Frameless titlebar on Windows** loses native snap/maximize drag behavior unless reimplemented (`win32` APIs for `WM_NCHITTEST`). Test on Windows ARM64.
- **No Qt WebEngine** — preview panels stay external-browser-only unless a lightweight HTML renderer is added (out of scope for this plan).
- **chat_panel.py is ~5,400 lines** — the largest collision hotspot. Composer/chat upgrades should be small, isolated commits touching one widget each.
- **Do not add pip dependencies without checking Windows ARM64 wheel availability** (per AGENTS.md invariant). Fuzzy matching can use stdlib `difflib` first; add `rapidfuzz` only if a wheel is available.
- **Keep backward-compatible tokens** — existing `kali-*-3d` QSS objectNames must keep working during the transition.

---

## 6. Success criteria

- App launches with frameless dark titlebar + welcome screen on empty state.
- All rail/toolbar buttons use SVG icons with accessible names.
- `Ctrl+P` fuzzy file switcher and `Ctrl+Shift+P` command palette work with preview.
- Editor supports split panes and symbol breadcrumbs.
- Chat composer shows quick-action chips and streaming skeleton.
- Dismissible toasts appear for provider health, automation results, and approval requests.
- `python scripts/check.py` (ruff + pytest + compileall) passes; UI tests green across all themes.
