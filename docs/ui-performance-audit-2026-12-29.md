# KALI IDE — UI & Startup Performance Audit (2026-12-29)

Analysis and fixes for why the KALI desktop workbench felt slow compared with
other IDEs. Measurements were taken on the user's Windows 11 ARM64 laptop
(8 logical cores, 16.8 GB RAM) with offscreen Qt profiling, then validated in
the full `MainWindow` with the real workspace. The machine was under real load
throughout (Windows Defender, Ollama, browser, Capy workers), so absolute
numbers vary; the same conditions were used before and after each change.

## Summary

| Area | Before | After |
|---|---|---|
| Startup to window shown | 10.4 s | 2.4–5 s (depends on machine load) |
| Idle CPU, main UI thread | ~80% of one core | ~12% |
| Warm symbol index refresh (904 files) | 2.83 s | 0.70 s |
| Kilo CLI discovery per launch | 1–4 s (Node spawn) | cached across launches (TTL 5 min) |
| Open large Python file | 7.1 s | 0.8–1.1 s |
| Typing latency (median / p90) | 79 ms / 118 ms | 15–23 ms / ~30 ms |
| Tab switch | 66 ms | profiler hotspots removed |
| Active model | `qwen2.5-coder:7b` | benchmarked: `qwen2.5-coder:1.5b` (~3.9× prefill, ~4.3× decode) |

## Root causes found

### 1. Idle CPU burn from the animated shell

The window repainted far more often than its 15 fps ambient timer suggested:

- `MainWindow._tick_aurora()` called `self.update()` on the whole window. Since
  the glass panels are translucent, every tick cascaded into repaints of the
  welcome hero, the volumetric stage, the depth lattice, sidebars and the
  spatial map.
- ~20 decorative widgets each ran their own 40–90 ms timer (aurora emblem,
  holo mark, glow logos, beacon, chrome sweep, status aurora line, command
  capsule, send orb, depth rim, chat header, …) and repainted up to 25 fps.
- The live ambient frame (glows, floor lattice, extruded glass panes, ribbons)
  was recomputed on every paint (~20 ms per frame).

Result: ~80% of one CPU core at idle, which starved keystrokes and file opens
behind queued paint events.

### 2. Startup rebuilt the stylesheet

`aura.app` applies the 300 KB QSS before widgets exist (instant). `_apply_theme`
then applied the *identical* sheet again after the full widget tree was built,
forcing Qt to re-polish thousands of widgets — 4–5.5 s of the startup time.

### 3. Re-indexing re-read every file

`EmbeddingCache.index_file` / `SymbolIndex.index_file` read and SHA-256 hashed
every project file on each refresh, and `index_project` committed once per
changed file. Warm refreshes took ~10 s every TTL in the MCP server.

### 4. Kilo discovery spawned the Node CLI on every launch

`KiloCLI.status()` / `available_models()` cached results only in memory, so
each app launch paid 1–4 s of Node startup (and 2 retry attempts on slow
machines).

### 5. Editor hot paths

- Breadcrumb symbol lookup called `outline_symbols()` on every cursor move;
  the cache key was `hash(full document text)`, copying and hashing the whole
  file on every keystroke, and re-parsing the file on every edit.
- Opening a file re-highlighted the whole document four times (attach,
  bracket colors, font, size).
- The gutter recalculated `setViewportMargins()` inside `_on_update_request`
  (called thousands of times during a file open).
- The per-line Pygments lexer ran for blank lines and re-lexed repeated lines.
- The scrollbar pulse repolished the QSS on every keystroke.

### 6. Tab switching

- `OpenEditorsView.set_editors` destroyed and rebuilt every row widget whenever
  only the active row changed.
- The welcome hero's recent-file/session chips were rebuilt for all editor
  groups on every switch (even though the hero is hidden).
- `_record_recent_file` was triggered by `current_file_changed`, so every tab
  switch rewrote `config.json`.

## Optimizations implemented

| File | Change |
|---|---|
| `src/aura/ui/widgets/main_window_theme.py` | Skip `setStyleSheet` when the computed QSS equals the current app sheet; aurora timer 66 ms → 400 ms; pause the aurora clock while the window is inactive or minimized; restart it on activation/state change |
| `src/aura/ui/widgets/main_window_shell.py` | `_sync_aurora` requires the window to be active |
| `src/aura/ui/widgets/ambient_backdrop.py` | Full live-ambient frame cached per surface and time bucket (0.40 s) and blitted on subsequent paints |
| `src/aura/ui/motion.py` | New `decorative_update()` gate: shared app-wide frame budget + pause when the window loses focus |
| `src/aura/ui/widgets/premium_pages.py`, `brand_mark.py`, `living_chrome.py`, `editor_toolbar.py`, `command_capsule.py`, `send_orb.py`, `chat_3d.py`, `depth_empty.py`, `editor_tabs.py`, `welcome_hero.py` | Decorative tick handlers use `decorative_update()` |
| `src/aura/ui/widgets/welcome_hero.py` | Shards/crystal rendered into a cached bitmap refreshed ~2.5×/s; wash timer 50 → 400 ms; recents/session lists skip identical rebuilds |
| `src/aura/ui/widgets/chat_panel.py` | Global app event filter short-circuits non-key/mouse events immediately |
| `src/aura/core/embedding_cache.py`, `core/symbol_index.py` | `mtime_ns` + `size` fast path (migration via `ALTER TABLE`); batched commits in `index_project` |
| `src/aura/integrations/kilo_cli.py` | Discovery cache persisted to `kilo_discovery.json` (per-binary mtime + 5 min TTL, skipped under pytest) |
| `src/aura/ui/widgets/code_editor.py` | Outline cache keyed by `QTextDocument.revision()` + path; stale-tolerant breadcrumb reads; batched preference highlight; cached gutter width; removed per-update gutter recalculation |
| `src/aura/ui/widgets/highlighter.py` | Optional `rehighlight=` on font/color/bracket setters, no-op when unchanged; blank-line fast path; regex bracket scan; bounded per-line token cache |
| `src/aura/ui/widgets/scroll_focus.py` | Pulse repolish only when pulse state changes |
| `src/aura/ui/widgets/open_editors.py` | In-place active-row updates instead of rebuilding the list |
| `src/aura/ui/widgets/editor_tabs.py` | Single `refresh_highlight()` after preference batch; `file_opened` signal emitted only from `open_file` |
| `src/aura/ui/widgets/main_window_events.py` | Recent-file tracking listens to `file_opened` (not tab switches) |

## Model benchmark (Ollama, `num_ctx=16384`, 64 output tokens)

| Model | Prefill tok/s | Decode tok/s | Wall time |
|---|---|---|---|
| `qwen2.5-coder:7b` | 14.4 | 7.9 | 34.0 s |
| `qwen2.5-coder:3b` | 31.4 | 14.1 | 10.8 s |
| `qwen2.5-coder:1.5b` | 56.5 | 33.6 | 6.1 s |
| `qwen3:4b` | 23.7 | 15.8 | 15.1 s |
| `granite4.1:3b` | 22.4 | 11.8 | 13.6 s |

The user's config already points at `qwen2.5-coder:1.5b` (context 8192).

## Verification

- `python -m ruff check .` — clean.
- Targeted UI suites pass: aurora motion, ambient backdrop, reduce motion,
  chat Ctrl+A, depth follow-up, living chrome, hero title motion, premium
  pages, breadcrumb directories/symbols, bracket colors/colorization,
  editor fold/auto-indent, recent files, open recent, quick open recents.
- Unit suites pass: performance audit, embedding cache speed, speed features,
  IDE context server, core, Kilo CLI, Kilo ACP, Ollama/Kilo upgrades.
- Index functional check: warm pass returns 0 changes; editing one file
  re-indexes only that file.
- Full 16-file UI run had 3 order-dependent failures (global reduce-motion
  state leaked from earlier tests); all pass in isolation and are unrelated.

## Remaining limitations

- Ambient animation still costs ~5–8% of a core while the window is focused;
  "Reduce motion" (`AURA_REDUCED_MOTION=1` or Settings) disables it entirely.
- Warm embedding refresh still re-embeds genuinely changed files (hash
  embedder ~20 ms/chunk).
- The biggest remaining latency is model-side (CPU inference); see the model
  benchmark above.
- External factors: Windows Defender scanning the OneDrive-synced project
  folder and background processes dominate on a loaded machine.
