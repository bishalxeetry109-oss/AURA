"""Procedural 3D art generator for the KALI shell.

Renders the premium artwork used by the ambient room, the welcome orb and the
splash emblem without shipping third-party images or needing an image service:

* ``aurora-room-dark.jpg``  — obsidian glass room with liquid aurora ribbons
* ``aurora-room-light.jpg`` — pearl frosted room with pastel caustic ribbons
* ``crystal-orb.png``       — transparent glass sphere with an aurora plasma core
* ``crystal-prism.png``     — transparent faceted crystal emblem
* ``kali-icon.png/.ico``    — the KALI prism-K mark, with an optical 16 px layer

Run ``python scripts/generate_art_assets.py`` to rebuild every asset in
``src/aura/ui/assets/images``. Output is deterministic (fixed seeds).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "src" / "aura" / "ui" / "assets" / "images"

_QT_APP = None

VIOLET = np.array([139.0, 92.0, 246.0])
BLUE = np.array([77.0, 107.0, 255.0])
CYAN = np.array([34.0, 211.0, 238.0])
MAGENTA = np.array([192.0, 107.0, 255.0])


def _grid(width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    u = xs / max(1, width - 1) * 2.0 - 1.0
    v = ys / max(1, height - 1) * 2.0 - 1.0
    return u, v


def _ribbon_field(u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Domain-warped sine field: the flowing aurora liquid."""
    wx = u * 1.25 + 0.44 * np.sin(2.0 * v + 0.7) + 0.20 * np.sin(4.3 * v - 1.1)
    wy = v * 1.15 + 0.48 * np.sin(1.7 * u + 0.4) + 0.16 * np.cos(3.1 * u + 0.9)
    flow = (
        np.sin(3.2 * wx + 1.25 * wy)
        + 0.62 * np.sin(5.1 * wx - 2.7 * wy + 1.3)
        + 0.34 * np.sin(8.3 * wx + 4.1 * wy - 0.8)
    ) / 1.96
    veins = np.cos(4.6 * wx - 1.9 * wy + 0.4) * 0.5 + 0.5
    return flow, veins


def _additive_blob(img: np.ndarray, cx: float, cy: float, radius: float, color: np.ndarray, strength: float) -> None:
    h, w = img.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xs / w - cx) * (w / max(w, h))
    dy = (ys / h - cy) * (h / max(w, h))
    falloff = np.exp(-(dx * dx + dy * dy) / max(1e-6, radius * radius))
    img += falloff[..., None] * color[None, None, :] * strength


def _vignette(u: np.ndarray, v: np.ndarray, strength: float) -> np.ndarray:
    r = np.sqrt((u * 0.92) ** 2 + (v * 0.98) ** 2)
    return np.clip(1.0 - strength * np.clip((r - 0.25) / 0.95, 0.0, 1.0) ** 1.6, 0.0, 1.0)


@dataclass(frozen=True)
class RoomPalette:
    """Colour recipe for one theme's aurora room plate."""

    light: bool
    base: tuple[int, int, int]
    primary: np.ndarray
    secondary: np.ndarray
    tertiary: np.ndarray
    accent: np.ndarray
    seed: int


def _rgb(r: int, g: int, b: int) -> np.ndarray:
    return np.array([float(r), float(g), float(b)], dtype=np.float32)


ROOM_PALETTES: dict[str, RoomPalette] = {
    "dark": RoomPalette(False, (7, 9, 20), VIOLET, CYAN, BLUE, MAGENTA, 3),
    "light": RoomPalette(True, (244, 243, 252), VIOLET, CYAN, BLUE, MAGENTA, 7),
    "cyber": RoomPalette(
        False,
        (4, 6, 15),
        _rgb(0, 240, 255),
        _rgb(255, 0, 200),
        _rgb(123, 47, 255),
        _rgb(77, 107, 255),
        13,
    ),
    "nord": RoomPalette(
        False,
        (11, 15, 23),
        _rgb(136, 192, 208),
        _rgb(180, 142, 173),
        _rgb(129, 161, 193),
        _rgb(163, 190, 140),
        17,
    ),
    "obsidian": RoomPalette(
        False,
        (6, 6, 10),
        _rgb(229, 181, 103),
        _rgb(34, 211, 238),
        _rgb(139, 92, 246),
        _rgb(255, 214, 140),
        19,
    ),
    "kali": RoomPalette(
        False,
        (5, 10, 16),
        _rgb(139, 124, 255),
        _rgb(38, 217, 200),
        _rgb(56, 189, 248),
        _rgb(192, 107, 255),
        23,
    ),
    "solar": RoomPalette(
        True,
        (252, 243, 232),
        _rgb(217, 119, 6),
        _rgb(225, 87, 76),
        _rgb(42, 157, 143),
        _rgb(244, 196, 120),
        29,
    ),
    "sakura": RoomPalette(
        True,
        (255, 246, 249),
        _rgb(224, 70, 122),
        _rgb(168, 85, 247),
        _rgb(99, 102, 241),
        _rgb(255, 190, 214),
        31,
    ),
}


def _glass_shards(
    width: int,
    height: int,
    seed: int,
    *,
    light: bool,
    palette: tuple[np.ndarray, ...] = (VIOLET, CYAN, BLUE),
) -> Image.Image:
    """Floating frosted panes with a lit edge, drawn on an RGBA layer."""
    rng = np.random.default_rng(seed)
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    colors = [tuple(int(c) for c in np.clip(vec, 0, 255)) for vec in palette]
    for index in range(7):
        cx = (0.06 + 0.88 * ((index * 0.37 + rng.random() * 0.2) % 1.0)) * width
        cy = (0.14 + 0.74 * rng.random()) * height
        w = (0.07 + 0.08 * rng.random()) * height
        h = w * (1.2 + 0.9 * rng.random())
        skew = (rng.random() - 0.5) * w * 0.8
        quad = [
            (cx - w / 2 + skew, cy - h / 2),
            (cx + w / 2 + skew, cy - h / 2),
            (cx + w / 2 - skew, cy + h / 2),
            (cx - w / 2 - skew, cy + h / 2),
        ]
        r, g, b = colors[index % len(colors)]
        if light:
            fill = (255, 255, 255, 40)
            edge = (255, 255, 255, 175)
        else:
            fill = (r, g, b, 22)
            edge = (min(255, r + 70), min(255, g + 70), min(255, b + 70), 112)
        draw.polygon(quad, fill=fill)
        draw.line(quad + [quad[0]], fill=edge, width=max(1, int(height * 0.002)))
        draw.line([quad[0], quad[2]], fill=(255, 255, 255, 36 if not light else 80), width=1)
    return layer.filter(ImageFilter.GaussianBlur(radius=max(0.4, height * 0.0012)))


def _floor_lattice(width: int, height: int, color: tuple[int, int, int], alpha: int) -> Image.Image:
    """Subtle perspective floor grid vanishing toward the horizon."""
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    horizon = height * 0.60
    vanish_x = width * 0.5
    for i in range(-9, 10):
        x_bottom = vanish_x + i * width * 0.16
        taper = 0.035
        x_top = vanish_x + (x_bottom - vanish_x) * taper
        draw.line([(x_top, horizon), (x_bottom, height)], fill=(*color, alpha), width=1)
    for row in range(1, 9):
        t = row / 9.0
        y = horizon + (height - horizon) * (t**1.9)
        draw.line([(0, y), (width, y)], fill=(*color, max(2, int(alpha * (1.0 - 0.55 * t)))), width=1)
    return layer


def render_room(width: int, height: int, theme: str = "dark") -> Image.Image:
    """Render one theme's aurora room plate."""
    palette = ROOM_PALETTES[theme]
    light = palette.light
    primary, secondary, tertiary, accent = palette.primary, palette.secondary, palette.tertiary, palette.accent
    u, v = _grid(width, height)
    flow, veins = _ribbon_field(u, v)
    rng = np.random.default_rng(palette.seed)

    if light:
        base = np.array(palette.base, dtype=np.float32)[None, None, :] * np.ones((height, width, 1), np.float32)
        base += np.array([12.0, 16.0, 28.0])[None, None, :] * (np.clip(v, -1, 1) * 0.5 + 0.5)[..., None]
        base -= (np.clip(-u, 0, 1) ** 2 * 14.0)[..., None] * np.array([0.6, 0.4, 1.0])[None, None, :]
    else:
        base = np.array(palette.base, dtype=np.float32)[None, None, :] * np.ones((height, width, 1), np.float32)
        base += np.array([10.0, 12.0, 26.0])[None, None, :] * (0.5 - np.clip(v, -1, 1) * 0.5)[..., None]

    img = base.copy()
    density = 0.55 if light else 1.0
    core_primary = np.exp(-((flow - 0.42) ** 2) / 0.030) * (0.45 + 0.55 * veins)
    core_secondary = np.exp(-((flow + 0.48) ** 2) / 0.024) * (0.35 + 0.65 * veins)
    core_tertiary = np.exp(-((flow - 0.02) ** 2) / 0.070) * (0.4 + 0.6 * veins)

    if light:
        img -= core_primary[..., None] * (primary * 0.30)[None, None, :] * density
        img -= core_secondary[..., None] * (secondary * 0.26)[None, None, :] * density
        img -= core_tertiary[..., None] * (tertiary * 0.22)[None, None, :] * density
        img += np.clip(veins - 0.72, 0, 1)[..., None] * np.array([255.0, 255.0, 255.0]) * 0.9
    else:
        img += core_primary[..., None] * primary[None, None, :] * 0.34 * density
        img += core_secondary[..., None] * secondary[None, None, :] * 0.24 * density
        img += core_tertiary[..., None] * tertiary[None, None, :] * 0.28 * density
        img += np.clip(veins - 0.78, 0, 1)[..., None] * np.array([236.0, 244.0, 255.0]) * 1.3

    _additive_blob(img, 0.18, 0.22, 0.34, (accent * (0.16 if light else 0.34)).astype(np.float32), 1.0)
    _additive_blob(img, 0.82, 0.74, 0.36, (secondary * (0.14 if light else 0.26)).astype(np.float32), 1.0)
    _additive_blob(img, 0.55, 0.06, 0.30, (tertiary * (0.10 if light else 0.22)).astype(np.float32), 1.0)

    count = 18 if not light else 12
    for _ in range(count):
        cx, cy = rng.random(), rng.random()
        radius = 0.012 + 0.045 * rng.random() ** 2
        color = (primary, secondary, tertiary, accent)[int(rng.integers(0, 4))]
        strength = (0.05 + 0.10 * rng.random()) * (0.55 if light else 1.0)
        _additive_blob(img, cx, cy, radius, color.astype(np.float32), strength * 0.5)
        dx = ((u * 0.5 + 0.5) - cx) * (width / max(width, height))
        dy = ((v * 0.5 + 0.5) - cy) * (height / max(width, height))
        ring = np.exp(-(((np.sqrt(dx * dx + dy * dy) - radius) ** 2) / (radius * radius * 0.06)))
        img += ring[..., None] * color.astype(np.float32) * (0.10 if light else 0.16)

    for _ in range(220 if not light else 90):
        x = int(rng.integers(0, width))
        y = int(rng.integers(0, height))
        gain = 70 + 150 * rng.random()
        tint = np.array([0.85, 0.92, 1.0]) if not light else np.array([1.0, 1.0, 1.0])
        img[y, x] += tint * gain * (0.35 if light else 0.8)

    img *= _vignette(u, v, 0.36 if light else 0.72)[..., None]
    img += rng.normal(0.0, 1.7 if light else 2.6, img.shape).astype(np.float32)
    img = np.clip(img, 0.0, 255.0).astype(np.uint8)
    plate = Image.fromarray(img, "RGB").convert("RGBA")

    shards = _glass_shards(width, height, 11 + palette.seed, light=light, palette=(primary, secondary, tertiary))
    plate = Image.alpha_composite(plate, shards)
    lattice = _floor_lattice(width, height, (255, 255, 255) if not light else (60, 70, 110), 16 if not light else 12)
    plate = Image.alpha_composite(plate, lattice)
    return plate.convert("RGB")


def render_crystal_orb(size: int = 512) -> Image.Image:
    """Transparent glass sphere with a swirling aurora plasma core."""
    ss = size * 2
    ys, xs = np.mgrid[0:ss, 0:ss].astype(np.float32)
    cx = cy = (ss - 1) / 2.0
    radius = ss * 0.435
    rx = (xs - cx) / radius
    ry = (ys - cy) / radius
    r2 = rx * rx + ry * ry
    inside = r2 <= 1.0
    r = np.sqrt(np.clip(r2, 0.0, 1.0))
    rz = np.sqrt(np.clip(1.0 - r2, 0.0, 1.0))

    theta = np.arctan2(rx, rz)
    phi = np.arcsin(np.clip(ry, -1.0, 1.0))
    swirl = theta * 2.6 + phi * 1.4 + 0.9 * np.sin(phi * 3.1 + theta * 1.7)
    plasma = (
        np.sin(swirl * 2.1 + 0.6 * np.sin(theta * 3.3))
        + 0.6 * np.sin(swirl * 3.6 - phi * 2.2 + 1.1)
        + 0.35 * np.cos(theta * 5.2 + phi * 3.9)
    ) / 1.95
    heat = np.clip(plasma * 0.5 + 0.5, 0.0, 1.0)

    violet, blue, cyan, magenta = (VIOLET, BLUE, CYAN, MAGENTA)
    col = (
        violet[None, None, :] * (1.0 - heat[..., None]) * 0.85
        + magenta[None, None, :] * (np.clip(heat - 0.35, 0, 1) * 0.55)[..., None]
        + cyan[None, None, :] * (heat[..., None] ** 2) * 0.95
        + blue[None, None, :] * 0.32
    )
    # Darker deep core near the lower-right, lit crown top-left.
    light_dir = np.array([-0.48, -0.56, 0.68], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)
    ndotl = np.clip(rx * light_dir[0] + ry * light_dir[1] + rz * light_dir[2], 0.0, 1.0)
    col *= (0.52 + 0.72 * ndotl)[..., None]
    col += np.array([255.0, 255.0, 255.0])[None, None, :] * (ndotl**9)[..., None] * 0.16

    fresnel = (1.0 - rz) ** 2.6
    rim_col = np.array([214.0, 228.0, 255.0])
    col = col * (1.0 - fresnel[..., None] * 0.45) + rim_col[None, None, :] * (fresnel[..., None] * 0.85)
    # Inner caustic crescent.
    caustic = np.exp(-((rx - 0.42) ** 2 + (ry - 0.50) ** 2) / 0.028)
    col += cyan[None, None, :] * caustic[..., None] * 0.55
    # Specular window highlight + tight spark.
    gloss = np.exp(-((rx + 0.38) ** 2 / 0.050 + (ry + 0.44) ** 2 / 0.030))
    col += np.array([255.0, 255.0, 255.0])[None, None, :] * gloss[..., None] * 0.78
    spark = np.exp(-((rx + 0.42) ** 2 + (ry + 0.47) ** 2) / 0.0028)
    col += np.array([255.0, 255.0, 255.0])[None, None, :] * spark[..., None] * 0.9

    alpha = np.clip((1.0 - r) / (2.0 / radius) * 0.5, 0.0, 1.0)
    alpha *= inside.astype(np.float32)
    out = np.zeros((ss, ss, 4), dtype=np.float32)
    out[..., :3] = np.clip(col, 0.0, 255.0)
    out[..., 3] = np.clip(alpha * 255.0, 0.0, 255.0)
    image = Image.fromarray(out.astype(np.uint8), "RGBA")
    return image.resize((size, size), Image.LANCZOS)


def _linear_gradient(
    size: int, start: tuple[int, int, int], end: tuple[int, int, int], angle_deg: float
) -> Image.Image:
    w = h = size
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = xs / max(1, w - 1)
    ny = ys / max(1, h - 1)
    rad = math.radians(angle_deg)
    t = np.clip(nx * math.cos(rad) + ny * math.sin(rad), 0.0, 1.0)
    a = np.array(start, dtype=np.float32)
    b = np.array(end, dtype=np.float32)
    arr = (a[None, None, :] * (1.0 - t[..., None]) + b[None, None, :] * t[..., None]).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def render_crystal_prism(size: int = 512) -> Image.Image:
    """Faceted crystal diamond emblem on a transparent canvas."""
    ss = size * 2
    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    s = ss
    top = (0.50 * s, 0.055 * s)
    upper_right = (0.80 * s, 0.285 * s)
    lower_right = (0.71 * s, 0.760 * s)
    bottom = (0.50 * s, 0.945 * s)
    lower_left = (0.29 * s, 0.760 * s)
    upper_left = (0.20 * s, 0.285 * s)
    center = (0.50 * s, 0.435 * s)
    outline = [top, upper_right, lower_right, bottom, lower_left, upper_left]

    # Soft aura behind the gem.
    aura = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    adraw = ImageDraw.Draw(aura)
    adraw.ellipse(
        [s * 0.16, s * 0.14, s * 0.84, s * 0.88],
        fill=(124, 108, 255, 80),
    )
    aura = aura.filter(ImageFilter.GaussianBlur(radius=s * 0.075))
    canvas = Image.alpha_composite(canvas, aura)
    draw = ImageDraw.Draw(canvas)

    facets = [
        ([top, upper_right, center], (238, 240, 255), (146, 118, 255), 40.0, 226),
        ([top, upper_left, center], (255, 255, 255), (160, 130, 255), 140.0, 214),
        ([upper_right, lower_right, center], (196, 160, 255), (78, 104, 255), 105.0, 190),
        ([upper_left, lower_left, center], (176, 205, 255), (34, 211, 238), 70.0, 176),
        ([lower_right, bottom, center], (84, 89, 220), (34, 211, 238), 25.0, 168),
        ([lower_left, bottom, center], (56, 66, 170), (140, 92, 246), 150.0, 158),
    ]
    for points, start, end, angle, alpha in facets:
        mask = Image.new("L", (ss, ss), 0)
        ImageDraw.Draw(mask).polygon(points, fill=alpha)
        grad = _linear_gradient(ss, start, end, angle).convert("RGBA")
        grad.putalpha(mask)
        canvas = Image.alpha_composite(canvas, grad)
        draw = ImageDraw.Draw(canvas)

    draw = ImageDraw.Draw(canvas)
    for facet_edge in (
        [top, center],
        [bottom, center],
        [upper_right, center],
        [lower_right, center],
        [lower_left, center],
        [upper_left, center],
    ):
        draw.line(facet_edge, fill=(255, 255, 255, 120), width=max(1, s // 512))
    draw.line(outline + [outline[0]], fill=(255, 255, 255, 210), width=max(2, s // 256))

    # Specular glints.
    glint = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glint)
    gdraw.ellipse(
        [s * 0.40, s * 0.16, s * 0.50, s * 0.30],
        fill=(255, 255, 255, 200),
    )
    gdraw.ellipse([s * 0.44, s * 0.19, s * 0.47, s * 0.24], fill=(255, 255, 255, 240))
    gdraw.ellipse([s * 0.62, s * 0.46, s * 0.65, s * 0.50], fill=(255, 255, 255, 170))
    glint = glint.filter(ImageFilter.GaussianBlur(radius=s * 0.016))
    canvas = Image.alpha_composite(canvas, glint)

    # Sparkle star at the upper-right facet edge.
    star = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(star)
    sx, sy, sr = s * 0.80, s * 0.285, s * 0.05
    sdraw.line([(sx - sr, sy), (sx + sr, sy)], fill=(255, 255, 255, 210), width=max(1, s // 512))
    sdraw.line([(sx, sy - sr), (sx, sy + sr)], fill=(255, 255, 255, 210), width=max(1, s // 512))
    star = star.filter(ImageFilter.GaussianBlur(radius=s * 0.004))
    canvas = Image.alpha_composite(canvas, star)
    return canvas.resize((size, size), Image.LANCZOS)


def render_app_icon(size: int = 256) -> Image.Image:
    """App icon rendered from the KALI prism-K mark at an exact pixel size.

    Sizes below the mark's compact limit (16 and 20 px) use the optical
    variant without the orbit ring, so the taskbar slot stays legible.
    """
    import os
    import sys
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from aura.ui.qt import QApplication, QImage, QPainter, QRectF, Qt
    from aura.ui.widgets.kali_mark import paint_kali_mark

    global _QT_APP
    if QApplication.instance() is None:
        _QT_APP = QApplication([])
    image = QImage(int(size), int(size), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    paint_kali_mark(painter, QRectF(0, 0, size, size))
    painter.end()
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
        temp_path = handle.name
    try:
        image.save(temp_path)
        with Image.open(temp_path) as opened:
            return opened.convert("RGBA").copy()
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for theme in ROOM_PALETTES:
        fname = f"aurora-room-{theme}.jpg"
        render_room(1600, 900, theme).save(OUT_DIR / fname, quality=88, optimize=True)
        names.append(fname)
    render_crystal_orb(512).save(OUT_DIR / "crystal-orb.png", optimize=True)
    render_crystal_prism(512).save(OUT_DIR / "crystal-prism.png", optimize=True)
    icon = render_app_icon(256)
    icon.save(OUT_DIR / "kali-icon.png", optimize=True)
    ico_sizes = (16, 24, 32, 48, 64, 128, 256)
    layers = [render_app_icon(mark_size) for mark_size in ico_sizes]
    icon.save(OUT_DIR / "kali-icon.ico", format="ICO", append_images=layers[:-1])
    names += ["crystal-orb.png", "crystal-prism.png", "kali-icon.png", "kali-icon.ico"]
    for name in names:
        path = OUT_DIR / name
        print(f"{name}: {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
