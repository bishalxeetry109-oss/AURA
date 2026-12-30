"""KALI design tokens and theme stylesheet builder (flat, Cursor-inspired chrome).

One source of truth for colours, spacing and chrome. Widgets that paint their
own surfaces (editor, terminal, chat, git) read tokens instead of hardcoding
hex values.

Themes: ``dark`` (near-black default palette), ``light``, ``cyber``, ``cursor``
and ``system`` (follows the OS).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from aura.ui.theme.materials import MOTION_MATERIALS
from aura.ui.theme.metrics import (
    BREAKPOINTS,
    FONT_STACK,
    LAYOUT,
    MONO_STACK,
    MOTION_MS,
    PANEL,
    RADIUS,
    SPACE,
    TYPE_SCALE,
    Z,
)
from aura.ui.theme.metrics import SHADOW as SHADOW
from aura.ui.theme.metrics import (
    TYPE_PT as TYPE_PT,
)
from aura.ui.theme.palettes import (  # noqa: F401
    ACCENT_PRESETS,
    AURORA,
    CURSOR,
    CYBER,
    DARK,
    KALI,
    LIGHT,
    PALETTES,
    THEMES,
    with_accent,
)
from aura.ui.theme.qss.base import build_qss as build_qss


def load_fonts() -> int:
    """Register bundled web fonts (Plus Jakarta Sans, JetBrains Mono).

    Mirrors the web client's typography (``index.css`` font stacks). Safe to
    call more than once and harmless when the asset files are missing.
    """
    fonts_dir = Path(__file__).absolute().parent.parent / "assets" / "fonts"
    if not fonts_dir.is_dir():
        return 0
    try:
        from aura.ui.qt import QFontDatabase
    except Exception:
        return 0
    loaded = 0
    for path in sorted(fonts_dir.glob("*.ttf")):
        try:
            if QFontDatabase.addApplicationFont(str(path)) >= 0:
                loaded += 1
        except Exception:
            continue
    return loaded


def apply_app_font(app: Any = None) -> bool:
    """Apply the bundled UI face (Plus Jakarta Sans) application-wide.

    Qt only propagates ``font-family`` from the QSS to widgets that match a
    selector; widgets created without one (labels inside the agent dock,
    layout containers) inherit the OS default instead. Setting the
    application font once gives the whole shell the intended typography.
    """
    try:
        from aura.ui.qt import QApplication, QFont
    except Exception:
        return False
    target = app or QApplication.instance()
    if target is None:
        return False
    font = QFont("Plus Jakarta Sans")
    font.setPointSize(10)
    target.setFont(font)
    return True


def theme_contract() -> dict[str, Any]:
    """Key design values other modules and tests can rely on."""
    return {
        "themes": THEMES,
        "space": SPACE,
        "radius": RADIUS,
        "motion": MOTION_MS,
        "z": Z,
        "panel": PANEL,
        "layout": LAYOUT,
        "breakpoints": BREAKPOINTS,
        "typography": TYPE_SCALE,
        "fonts": {"ui": FONT_STACK, "mono": MONO_STACK},
        "materials": MOTION_MATERIALS,
    }


def resolve_theme(theme: str) -> str:
    """Map a stored theme preference to a concrete palette name."""
    if theme == "light":
        return "light"
    if theme == "cyber":
        return "cyber"
    if theme == "cursor":
        return "cursor"
    if theme == "aurora":
        return "aurora"
    if theme == "kali":
        return "kali"
    if theme == "nord":
        return "nord"
    if theme == "solar":
        return "solar"
    if theme == "obsidian":
        return "obsidian"
    if theme == "sakura":
        return "sakura"
    if theme != "system":
        return "dark"
    # Follow the OS by reading the current Qt palette. Import Qt lazily so this
    # module stays importable without a display (tests, CLI helpers).
    try:
        from aura.ui.qt import QApplication

        app = QApplication.instance()
        if app is not None:
            window = app.palette().window().color()
            return "light" if window.lightness() > 128 else "dark"
    except Exception:
        pass
    return "dark"


def tokens_for(name: str) -> dict[str, Any]:
    return PALETTES.get(name, DARK)


_ACTIVE_PALETTE: dict[str, Any] | None = None


def set_active_palette(tokens: dict[str, Any] | None) -> None:
    """Record the palette applied to the app for widgets sized at build time."""
    global _ACTIVE_PALETTE
    _ACTIVE_PALETTE = tokens


def active_tokens() -> dict[str, Any]:
    """Return the palette currently applied to the app (dark before any theme)."""
    return _ACTIVE_PALETTE or DARK


def active_theme_name() -> str:
    """Name of the palette currently applied, falling back to the dark family."""
    tokens = active_tokens()
    for name, palette in PALETTES.items():
        if palette is tokens:
            return name
    return "dark"


def muted_color() -> str:
    """Icon tint for quiet glyphs in the active palette."""
    return str(active_tokens().get("text_muted") or "#989aa3")


def accent_color() -> str:
    """Accent tint for highlighted glyphs in the active palette."""
    return str(active_tokens().get("accent") or "#6c94f5")


def palette_for_tokens(tokens: dict[str, Any]) -> Any:
    """Return a QPalette matching a theme so unstyled widgets follow the theme.

    The stylesheet covers the shell, but widgets the stylesheet does not name
    (group boxes, viewports, editors, native popups) otherwise fall back to the
    OS light palette. The palette is the safety net for a complete dark/light
    surface, including on pages built from standard Qt widgets.
    """
    from aura.ui.qt import QColor, QPalette

    def color(key: str, fallback: str) -> Any:
        return QColor(str(tokens.get(key) or fallback))

    window = color("bg", "#121316")
    surface = color("surface", "#191a1f")
    base = color("surface_recessed", "#0e0f12")
    text = color("text", "#e8e9ee")
    accent = color("accent", "#6c94f5")
    border = color("border", "#26272d")

    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: window,
        QPalette.ColorRole.WindowText: text,
        QPalette.ColorRole.Base: base,
        QPalette.ColorRole.AlternateBase: color("surface_alt", "#1f2026"),
        QPalette.ColorRole.ToolTipBase: surface,
        QPalette.ColorRole.ToolTipText: text,
        QPalette.ColorRole.Text: text,
        QPalette.ColorRole.Button: surface,
        QPalette.ColorRole.ButtonText: text,
        QPalette.ColorRole.BrightText: color("error", "#df556b"),
        QPalette.ColorRole.Highlight: accent,
        QPalette.ColorRole.HighlightedText: QColor("#ffffff") if accent.lightness() < 170 else QColor("#0b0c10"),
        QPalette.ColorRole.Link: color("accent_soft", "#8aabf9"),
        QPalette.ColorRole.LinkVisited: color("accent_strong", "#527de6"),
        QPalette.ColorRole.PlaceholderText: color("text_faint", "#82848e"),
        QPalette.ColorRole.Light: color("surface_alt", "#1f2026"),
        QPalette.ColorRole.Midlight: border,
        QPalette.ColorRole.Mid: border,
        QPalette.ColorRole.Dark: base,
        QPalette.ColorRole.Shadow: QColor(0, 0, 0, 120),
    }
    for role, value in roles.items():
        palette.setColor(role, value)
    return palette
