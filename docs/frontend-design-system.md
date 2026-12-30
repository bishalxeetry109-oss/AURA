# KALI IDE frontend design system — reference

How the Aurora Glass / Luminous Depth look is assembled, and where to put a new
surface so it lands in the same language.

## 1. Tokens

Everything visual starts from a palette in `src/aura/ui/theme/palettes.py`.

| Group | Keys (examples) | Used by |
| --- | --- | --- |
| Grounds | `bg`, `sidebar`, `surface`, `panel`, `surface_alt`, `surface_raised`, `surface_recessed` | Panels, cards, page shells |
| Ink | `text`, `text_muted`, `text_faint`, `editor_fg`, `gutter_fg` | Copy, labels, code |
| Lines | `border`, `border_strong`, `border_subtle`, `grid_color` | Hairlines, dividers |
| Accent | `accent`, `accent_soft`, `accent_strong`, `accent_border`, `selection` | Focus, selection, CTAs |
| Status | `success`, `warning`, `error` (+ `*_soft`, `*_border`) | Chips, inline states |
| Glass | `glass_highlight`, `glass_stroke`, `glass_fill`, `glass_shadow` | Frosted chrome |
| Depth | `bevel_top`, `bevel_bottom`, `bevel_top_strong`, `bevel_bottom_strong` | Extruded edges |
| Editor | `editor_bg`, `gutter_bg`, `current_line`, `terminal_bg` | Editor and terminal |
| Chat | `chat_user_bg`, `chat_assistant_bg`, `chat_tool_bg`, `chat_composer_bg` | Agent dock |

`LIGHT_THEMES` (`light`, `solar`, `sakura`) is the single test for "this palette
uses the frosted-white glass grammar". Every layer branches with
`theme in LIGHT_THEMES`, never `theme == "light"`.

### Theme data that is not a palette

| Pack | File | What it drives |
| --- | --- | --- |
| `DEPTH_MATERIALS` | `theme/materials.py` | Ambient room: lattice density, colour, shadow and specular weight |
| `MOTION_MATERIALS` | `theme/materials.py` | Living-chrome rhythm: sweep period/share, hairline, motion scale |
| `ambient_spec()` | `theme/chat_qss.py` | Ambient stage: glows, beams, grid, vignette, aurora ribbon |

## 2. Type and metrics

`theme/metrics.py` holds the type scale (`TYPE_SCALE`), radius steps
(`RADIUS`), panel metrics (`PANEL`) and the UI / mono font stacks.
`qss/typography.py` applies the scale to the finished stylesheet.

## 3. Stylesheet assembly

`build_qss(theme, glass=..., accent=..., density=...)` in `theme/qss/base.py`
concatenates the layers in a fixed order. Later layers refine earlier ones, so a
surface layer is always appended at the end of the chain.

```
base
 → clean / lightweight        (qss/clean.py)
 → chat                       (theme/chat_qss.py)
 → status buttons             (qss/status.py)
 → page shell                 (qss/pages.py)
 → glass                      (qss/glass.py)            [glass only]
 → components                 (qss/components.py)
 → sidebar                    (qss/sidebar3d.py)        [glass only]
 → depth                      (qss/depth.py)            [glass only]
 → main section               (qss/main_section.py)
 → compact density            (qss/density.py)          [compact only]
 → sidebar suite              (qss/sidebar_suite.py)
 → review surface             (qss/review_surface.py)
 → panel views                (qss/panel_views.py)
 → notifications              (qss/notifications.py)
 → auxiliary surfaces         (qss/auxiliary_surfaces.py)
 → settings pages             (qss/settings_pages.py)
 → agent cards                (qss/agent_cards.py)
 → chat v2                    (qss/chat_v2.py)
```

Every layer module exposes one function `…_qss(theme, t) -> str` and returns a
brace-balanced block with a banner comment naming the surface.

## 4. Adding a surface

1. Create `theme/qss/<surface>.py` with `<surface>_qss(theme, t)`.
2. Compute theme values through `glass_tokens(theme, t)` (frosted glass),
   `material_for(theme)` (shadow/specular weight) and `palettes.str_hex`/`_mix_hex`
   for blends — never hardcode a hex that already exists in the palette.
3. Branch light/dark with `theme in LIGHT_THEMES`.
4. Import the function in `qss/base.py` and append it to the end of the
   `build_qss` chain.
5. Only use Qt Style Sheets properties — `tests/ui/test_qss_properties.py` fails
   on anything outside the Qt reference (`letter-spacing`, `text-transform`,
   `line-height` and friends are *not* Qt properties).
6. Give the widgets stable object names in code, and prefer
   `QFrame#card QPushButton` descendant rules over per-button ids for groups of
   controls.
7. Add a test file under `tests/ui/` that asserts the layer ships, stays
   balanced, and iterates `sorted(PALETTES)` so future palettes are covered.
8. Capture dark and light screenshots into `docs/screenshots/` and add them to
   `docs/frontend-design-gallery.html`.

## 5. Guardrails

| Test | Contract |
| --- | --- |
| `tests/ui/test_theme_contrast.py` | Body, muted, accent and status text clear WCAG AA (4.5:1) in every palette |
| `tests/ui/test_qss_properties.py` | Only Qt-supported properties appear in the generated QSS |
| `tests/ui/test_*_upgrade.py` | Each surface layer ships, is brace-balanced and ordered correctly for every palette |
| `tests/ui/test_nord_theme.py`, `test_solar_theme.py` | New palettes are registered in `THEMES`, `PALETTES`, materials, ambient spec, picker and settings |
| `tests/ui/test_branding_logo.py`, `test_title_strip_polish.py` | One brand mark, and the menu bar clears it |
