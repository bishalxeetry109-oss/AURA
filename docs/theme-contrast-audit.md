# Theme contrast audit — WCAG AA for every palette

Every palette in the design system now has a machine-checked contrast contract.
The audit is a test (`tests/ui/test_theme_contrast.py`) rather than a one-off
report, so a future palette tweak cannot silently dim body text.

## Contract

Parametrised over every palette in `THEMES`:

**Body and muted copy (≥ 4.5:1)**

| Pair | Purpose |
| --- | --- |
| `text` on `bg` | Primary copy on the canvas |
| `text` on `surface` | Primary copy on cards and panels |
| `text_muted` on `surface` | Secondary copy on cards |
| `text_muted` on `surface_alt` | Secondary copy on alternating rows |
| `text` on `surface_hover` | Hovered rows |
| `text` on `selection` | Selected lists and tabs |
| `editor_fg` on `editor_bg` | Editor text |
| `editor_fg` on `current_line` | Editor active line |

**Status and accent text (≥ 4.5:1)**

`accent`, `success`, `warning` and `error` on `bg` — each of these is used as
foreground text (links, chips, inline warnings), not just as a fill.

## What the audit fixed

Two palettes failed when the check was first run:

- **Solar** — accent `#b8560f` scored 4.34:1 on the parchment canvas. Darkened to
  `#a84b0a` (5.17:1), with `accent_soft` `#9d4608` and `accent_strong` `#863a05`
  following it.
- **Nord** — error `#bf616a` scored 3.85:1 on the polar-night ground. Lifted to
  `#cf7a83` (5.07:1), keeping the aurora-red hue.

Every other palette already passed: body copy sits between 13.6:1 (Nord, Solar)
and 17.7:1 (KALI), muted copy between 6.1:1 and 7.5:1.

## Known, deliberate exception

Editor gutter line numbers (`gutter_fg` on `gutter_bg`) sit between 2.0:1 and
3.0:1 across the palettes. That matches the convention in VS Code and other
editors: line numbers are auxiliary chrome, and the gutter keeps `gutter_current`
at full text contrast for the active line. They are excluded from the contract.
