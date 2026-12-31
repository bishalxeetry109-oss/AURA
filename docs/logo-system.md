# KALI logo system

The logo is one mark with one geometry, rendered from the same source on every
surface the product ships.

## The mark

An extruded **prism K** on an aurora tile.

- **Letterform** — a single cut silhouette: a square shoulder stem, an upper
  arm leaving the stem at mid-height and a lower arm returning to the base,
  built from one closed outline so the K never shows seams at any size.
- **Extrusion** — the silhouette drops a dark indigo copy (`+2.4, +2.8` on
  the 64-unit grid) behind the face, so the letter reads as a slab of glass
  rather than a glyph.
- **Face** — an ice gradient from `#ffffff` at the top-left through
  `#e8f5ff` to `#a5d8ff` at the foot, with an inner rim light that runs white
  at the top-left and cools to indigo at the bottom-right.
- **Orbit** — a tilted aurora ellipse (`-22°`) passes behind the arms with a
  cyan → white → violet gradient and ends in a white node with a soft halo,
  the "AI" signature of the brand.
- **Tile** — a rounded square (`r = 15` on the 64 grid) with a four-stop
  gradient `#2b1b6b → #4d3cf0 → #7f5cff → #12c4e2`, a top-left radial
  highlight, a bottom shade and a rim stroke that goes from white to cyan.

### Palette

| Token | Hex | Use |
| --- | --- | --- |
| Tile deep | `#2b1b6b` | tile top-left |
| Aurora blue | `#4d3cf0` | tile mid |
| Aurora violet | `#7f5cff` | tile lower-right |
| Accent cyan | `#12c4e2` | tile bottom-right and orbit |
| Ice face | `#e8f5ff` | K face mid-tone |
| Extrusion | `#0a0e3c` | dropped copy behind the K |

### Clear space and sizes

The K lives inside an 11/64 margin on every side of the tile. The smallest
legible size is **16 px**; the ladder is 16 / 24 / 32 / 48 / 64 px and the app
icon ships at 16 through 256 px.

Below 22 px the mark switches to an **optical-size variant**: the orbit ring
and node drop out and the K thickens into a heavier silhouette so the
monogram stays sharp in the 16 px title-strip slot and the 16 px taskbar
entry. The app icon's 16 px layer is rendered from that variant too.

![Optical sizes: compact 16 and 20 px, full mark at 24 px](docs/screenshots/premium-logo-optical-sizes.png)

## Where it renders

| Surface | Implementation | Source |
| --- | --- | --- |
| App icon | `assets/images/kali-icon.png` + `kali-icon.ico` (7 sizes) | `paint_kali_mark` |
| Menu-bar mark | `_brand_logo_pixmap` → `mark_pixmap` in `GlowLogo` | `paint_kali_mark` |
| Splash emblem | `CrystalMark` draws the mark inside its halo and orbit | `paint_kali_mark` |
| Welcome badge | `HoloMark` (agent empty state) and the welcome hero orb | `paint_kali_mark` |
| About KALI | `AboutDialog` glass card: emblem, name, version chip, tagline; opened from Help, the command palette ("Help: About KALI") or a click on the menu-bar mark | `CrystalMark` |
| Docs and packaging | `assets/kali.svg` | hand-matched to the painter |

`paint_kali_mark` (`widgets/kali_mark.py`) renders from the bundled SVG at
exact device-pixel ratios and layers the animated diagonal glint on top when
a `phase` is passed. Motion stays in the orbit and the glint; the letterform
itself never moves.

## Motion

- Orbit ring and node drift slowly inside the splash and welcome badges.
- A soft diagonal glint crosses the tile on a 0.35/s sweep when `phase` is
  supplied.
- `GlowLogo` lifts a keycap backplate behind the mark on hover and brightens
  its halo and orbit arcs.
- **Splash handoff** — when the splash dismisses, the orbit ring blooms
  outward from the emblem in two tilted ellipses while the window fades in
  underneath (`SplashScreen.dismiss`, 360 ms, OutCubic). Reduced motion
  closes the splash instantly with no bloom.
- Reduced motion stops the timers and holds the rest frame of the mark.

The window and taskbar icon are the same `kali-icon.ico` / `kali-icon.png`
rendered from the mark: `app.py` installs it on the `QApplication` and the
main window mirrors it, so the dock, task switcher and title bar all show the
prism K.

## Wordmark lockup

`docs/assets/kali-wordmark-light.png` (ice ink on dark grounds) and
`docs/assets/kali-wordmark-dark.png` (deep indigo ink on light grounds) pair
the tile mark with **KALI** in Plus Jakarta Sans ExtraBold, a letter-spaced
accent **IDE** and the tagline "Your AI. Your Code. Your Control." Both are
rendered at 3x (2160×540) with a transparent ground. The README header serves
the right variant through a `<picture>` element that follows the viewer's
colour scheme.

## Asset generation

The app icon is rebuilt by the repository's own art generator, which renders
the mark through offscreen Qt and packs each ICO layer at its exact pixel
size (the 16 and 20 px layers use the optical variant):

```bash
python scripts/generate_art_assets.py
```

`render_app_icon()` in `scripts/generate_art_assets.py` is the single entry
point; `kali-icon.png` is the 256 px render and `kali-icon.ico` carries
16 / 24 / 32 / 48 / 64 / 128 / 256 px layers. The docs wordmarks in
`docs/assets/` are rendered from the same mark at 3x.

Brand sheet: `docs/logo-system.html` — one self-contained page with the live
vector mark, palette, optical sizes, animated mark, wordmark, splash handoff
and in-shell proofs.

Animated asset: `docs/assets/kali-mark-animated.svg` — the same geometry as a
pure SVG + CSS loop (glint sweep across the K, breathing node halo). It carries
a `prefers-reduced-motion` guard and no script, for README and marketing use.

Board and proofs: `docs/screenshots/premium-logo-system.png`,
`docs/screenshots/premium-brand-hover.png`,
`docs/screenshots/premium-title-strip-keys.png`,
`docs/screenshots/premium-logo-optical-sizes.png`,
`docs/screenshots/premium-splash-handoff.png`,
`docs/screenshots/premium-about-dialog.png`.

Tests: `tests/ui/test_kali_logo.py`, `tests/ui/test_branding_logo.py`,
`tests/ui/test_splash_handoff.py`.
