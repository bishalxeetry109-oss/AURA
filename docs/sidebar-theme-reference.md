# Sidebar 3D — theme reference

_Date: 2026-12-25 · Reference sheet for the painted sidebar components and QSS
layer shipped in `docs/sidebar-premium-3d-upgrade.md`._

![Sidebar 3D across all themes](screenshots/sidebar-themes-reference.png)

The sheet shows, per palette: the activity rail tiles (idle / active / hover)
above a sessions rail sample with the primary New chat CTA, search well,
collapsible group header, active session card, footer and minimap.

## How the paint derives each theme

| Layer | Theme source | Notes |
| --- | --- | --- |
| Slab shadow | fixed black, lower alpha in light | 5 stacked soft rectangles below the tile |
| Glass body (idle) | `surface`, `sidebar` + white lift | light: white → `border`; dark: lifted surface → shadowed sidebar |
| Active body | `accent`, `surface`, `sidebar` | light: accent mixed with white; dark: accent mixed into surface |
| Accent halo / bar | `accent` | active tiles and cards get a left indicator bar + outer glow |
| Specular lip | fixed white | centered top edge line, stronger on light surfaces |
| Bottom bevel | fixed black, lower alpha in light | centered bottom edge line |
| Icon tint | `accent_soft` (active), `text` (hover), `text_muted` (idle) | rendered from `assets/icons/nav_*.svg` |
| QSS layer | `glass` tokens derived from palette | raised pills, recessed wells, accent checked states |

## Palette snapshots

| Theme | Notes |
| --- | --- |
| Dark | charcoal rail, blue active card, soft white bevels |
| Light | porcelain-white tiles with a deep blue active card and crisp top lips |
| Aurora | deep indigo canvas with violet active glow |
| Cyber | near-black with electric cyan active glow |
| Cursor | neutral graphite with muted blue active states |
| Kali | near-black with indigo-violet accent |

Individual full-resolution renders live next to the sheet:
`docs/screenshots/sidebar-theme-<name>.png`.

## Verification

`tests/ui/test_sidebar_premium_3d.py::test_sidebar_3d_qss_layer_present_and_balanced_for_every_theme`
builds the stylesheet for dark, light, cursor, cyber and aurora and asserts the
sidebar 3D layer is present and brace-balanced.
