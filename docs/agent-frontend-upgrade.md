# Agent panel frontend upgrade

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/chat_panel*.py`, `chat_cards.py`, `chat_composer.py`, `sessions_sidebar.py`, theme tokens_

## What was wrong

- The agent dock (default 440 px) embedded its own sessions/plan rail
  (minimum 240 px) which was visible by default. The chat body was squeezed
  into ~150 px and the empty-state hero, starter buttons and header strip
  were clipped horizontally.
- The starter grid used two fixed rows of four buttons, forcing a ~700 px
  minimum width.
- The composer input carried its own bordered style inside a second bordered
  composer frame, so the focus ring looked doubled and the text box grew to
  144 px, leaving little room for the conversation.
- Header title, context count, `/help` link and status text competed for the
  same 36 px row at every width.

## What changed

### Layout
- The nested agent rail now starts **collapsed**; the shell owns the left
  Explorer sidebar. The header sidebar toggle opens the **Sessions** list and
  the plan toggle opens the **Plan** rail on demand (toggles are mutually
  exclusive and collapse cleanly).
- Added a compact **New chat** action in the header (icon button, tooltip).
- The header title now shrinks with the dock (Ignored horizontal size policy)
  instead of pushing controls off-screen.

### Responsive behaviour
`ChatPanel.resizeEvent` / `showEvent` call `_apply_responsive_layout()`:

| Width | Behaviour |
| --- | --- |
| < 520 px | Hide status text, Context counter and budget chip from the header/composer; hide plan toggle |
| < 460 px | Hide keyboard hint chips under the starter grid |

### Empty state
- Replaced the fixed 4+4 button rows with a responsive 2-column grid of six
  quick-start cards (Explain active file, Review Git diff, Fix this error,
  Generate tests, Refactor selection, Add documentation), each with hover and
  pressed states.
- Hero wraps and scales down to 15 pt; subtitle wraps; hint chips collapse
  on narrow docks.

### Composer
- The composer frame is now the single rounded surface; the text input is
  borderless and transparent inside it (no double border, single focus ring).
- Text input height capped at 96 px so the conversation keeps more vertical
  space.
- Context, approval and agent pills use quiet transparent pills inside the
  composer with hover backgrounds.

### Theme
- New rules for `chatHeaderBar`, `chatComposer`, `starterCard`, `kali-empty-card`
  and the composer pill buttons in `src/aura/ui/theme/tokens.py`.

## Verification

- Agent regression tests: `test_chat_footer.py`, `test_chat_panel_kilo_wiring.py`,
  `test_sessions_sidebar.py`, `test_history.py`, `test_stage05_chat_panel_response.py`,
  `test_stage05_2_reliability.py` — 37 passed.
- Visual check via offscreen/real-window captures of the agent panel at 440 px.
