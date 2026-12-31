"""Layout, typography, motion and elevation tokens."""
from __future__ import annotations

# -- token scales -------------------------------------------------------
SPACE: dict[str, int] = {"xxs": 2, "xs": 3, "sm": 5, "md": 8, "lg": 12, "xl": 16, "xxl": 24}
RADIUS: dict[str, int] = {"xs": 3, "sm": 5, "md": 6, "lg": 8, "xl": 10, "pill": 9999}
MOTION_MS: dict[str, int] = {"fast": 80, "normal": 140, "slow": 220}
Z: dict[str, int] = {"base": 0, "panel": 10, "sticky": 20, "overlay": 100, "dialog": 200, "toast": 300}
PANEL = {
    "rail": 44,
    "sidebar": 280,
    "agent": 560,
    "timeline": 320,
    "preview": 360,
    "explorer": 240,
    "toolbar": 48,
    "statusbar": 26,
    "rail_button": 34,
}
LAYOUT = {"min_window_width": 1000, "min_window_height": 640}
BREAKPOINTS = {
    "compact": 680,
    "tablet": 900,
    "laptop": 1280,
    "desktop": 1600,
    "dock_compact": 520,
    "dock_hint": 460,
    # Responsive workbench: secondary docks auto-collapse below these widths.
    "narrow_explorer": 1040,
    "narrow_agent": 1120,
}
FONT_STACK = '"Plus Jakarta Sans", "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, sans-serif'
MONO_STACK = '"JetBrains Mono", "Cascadia Code", "Fira Code", "Consolas", monospace'

TYPE_SCALE: dict[str, dict[str, int | str]] = {
    "display": {"size": 28, "weight": 700},
    "heading": {"size": 20, "weight": 600},
    "title": {"size": 15, "weight": 600},
    "body": {"size": 13, "weight": 400},
    "label": {"size": 12, "weight": 500},
    "caption": {"size": 11, "weight": 500},
}
# Point sizes used by the Qt stylesheet (96 dpi logical pixels).
TYPE_PT: dict[str, float] = {
    "display": 21.0,
    "heading": 15.0,
    "title": 11.25,
    "body": 9.75,
    "label": 9.0,
    "caption": 8.25,
}

SHADOW = {
    "none": "none",
    "xs": "0 1px 2px rgba(0, 0, 0, 0.25)",
    "sm": "0 2px 4px rgba(0, 0, 0, 0.3), 0 8px 16px rgba(0, 0, 0, 0.2)",
    "md": "0 4px 12px rgba(0, 0, 0, 0.35), 0 16px 32px rgba(0, 0, 0, 0.25)",
    "lg": "0 8px 24px rgba(0, 0, 0, 0.4), 0 32px 64px rgba(0, 0, 0, 0.3)",
    "glow": "0 4px 16px rgba(76, 141, 255, 0.25)",
    "glow_strong": "0 8px 32px rgba(76, 141, 255, 0.35)",
}
