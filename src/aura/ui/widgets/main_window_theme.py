"""Theme application and paint feedback for the main window."""
from __future__ import annotations

import time

from aura.ui.motion import animate_property, motion_allowed, set_global_motion
from aura.ui.qt import (
    QApplication,
    QEasingCurve,
    QEvent,
    QPainter,
    QTimer,
    QVariantAnimation,
)
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import with_accent
from aura.ui.theme.tokens import (
    apply_app_font,
    build_qss,
    palette_for_tokens,
    resolve_theme,
    set_active_palette,
    tokens_for,
)
from aura.ui.widgets.ambient_backdrop import (
    paint_ambient,
    paint_ambient_rim,
    paint_cursor_light,
    paint_header_glow,
    paint_theme_wash,
)
from aura.ui.widgets.living_chrome import ChromePointerLight


class MainWindowThemeMixin:
    def set_theme(self, theme: str) -> None:
        """Persist and apply a theme preference (dark, light, cyber, system)."""
        self.state.config_service.config.theme = theme
        self.state.config_service.save()
        labels = {
            "Dark": "dark",
            "Light": "light",
            "Cyber": "cyber",
            "System": "system",
            "Cursor": "cursor",
            "Aurora": "aurora",
            "KALI": "kali",
            "Nord": "nord",
            "Solar": "solar",
            "Sakura": "sakura",
            "Obsidian": "obsidian",
        }
        for action in self.theme_group.actions():
            action.setChecked(labels.get(action.text()) == theme)
        self._apply_theme()
        self._pulse_theme_change()
        # The spatial map only needs its theme tokens refreshed (done inside
        # _apply_theme); rebuilding it here ran a synchronous `git status` and
        # re-read the workspace on every theme switch. It refreshes when the
        # map page is opened from the rail.
        try:
            self.statusBar().showMessage(self._theme_summary(theme), 2600)
        except Exception:
            pass

    def _theme_summary(self, theme: str) -> str:
        """One-line description of a theme's depth material and motion pack."""
        from aura.ui.theme.materials import foreground_for
        from aura.ui.theme.tokens import resolve_theme

        name = resolve_theme(theme)
        pack = foreground_for(name)
        level = str(
            getattr(self.state.config_service.config, "depth_level", "balanced") or "balanced"
        ).title()
        sheen = ""
        try:
            from aura.ui.widgets.primitives import sheen_duration_for

            sheen = f" · sheen {sheen_duration_for(pack['glint_rate'])} ms"
        except Exception:
            sheen = ""
        return (
            f"{name.title()} theme — glint {pack['glint_rate']:.2f}× · "
            f"shafts {pack['shaft_angle']:.2f}× · depth {level}{sheen}"
        )

    def _show_theme_summary(self) -> None:
        name = getattr(self, "_theme_name", "dark")
        self.statusBar().showMessage(self._theme_summary(name), 3200)

    def _switch_theme_from_palette(self, theme: str) -> None:
        """Theme pick from the palette: apply it and toast the depth summary."""
        self.set_theme(theme)
        try:
            self.notify("Theme switched", self._theme_summary(theme), "info", 2600)
        except Exception:
            pass

    def _pulse_theme_change(self, start: float = 0.84) -> None:
        """Ease the window back to full opacity after a theme or accent switch."""
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        animate_property(
            self,
            self,
            b"windowOpacity",
            start,
            1.0,
            180,
            key="_theme_fade",
        )
        sweep = QVariantAnimation(self)
        sweep.setDuration(380)
        sweep.setStartValue(0.0)
        sweep.setEndValue(1.0)
        sweep.setEasingCurve(QEasingCurve.Type.OutCubic)
        sweep.valueChanged.connect(self._on_theme_wash)
        sweep.finished.connect(self._clear_theme_wash)
        self._theme_wash_anim = sweep
        sweep.start()

    def _on_theme_wash(self, value) -> None:
        self._theme_wash = float(value)
        self.update()

    def _clear_theme_wash(self) -> None:
        self._theme_wash = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        # Small child repaints only need the ambient in their invalid region;
        # clipping avoids re-compositing the whole room for a 12 px highlight.
        painter.setClipRegion(event.region())
        phase = getattr(self, "_aurora_phase", None)
        if not getattr(self, "_motion_ok", True):
            phase = None
        theme = getattr(self, "_theme_name", "dark")
        ambient_on = bool(getattr(self, "_ambient_enabled", True))
        level = self._inactive_level()
        factor = 1.0 - 0.30 * level
        paint_ambient(
            painter,
            self.rect(),
            theme,
            enabled=ambient_on,
            phase=phase,
            parallax=getattr(self, "_ambient_parallax", (0.0, 0.0)) if phase is not None else (0.0, 0.0),
            intensity=getattr(self, "_ambient_intensity", 1.0) * self._depth_scale() * factor,
        )
        wash = getattr(self, "_theme_wash", None)
        if wash is not None and ambient_on:
            paint_theme_wash(painter, self.rect(), theme, wash)
        cursor = getattr(self, "_ambient_cursor", None)
        if cursor is not None and phase is not None and ambient_on:
            paint_cursor_light(
                painter,
                self.rect(),
                theme,
                cursor,
                intensity=getattr(self, "_ambient_intensity", 1.0) * self._depth_scale() * factor,
            )
        if level > 0.001:
            painter.setOpacity(max(0.35, 1.0 - 0.45 * level))
        paint_header_glow(painter, self.rect(), theme, enabled=ambient_on)
        paint_ambient_rim(painter, self.rect(), theme, enabled=ambient_on, phase=phase)
        if level > 0.001:
            painter.setOpacity(1.0)
        painter.end()
        super().paintEvent(event)

    def _inactive_level(self) -> float:
        return max(0.0, min(1.0, float(getattr(self, "_inactive_level_value", 0.0))))

    def _set_window_activity(self, active: bool) -> None:
        """Dim the room smoothly while the window is at rest (inactive)."""
        self._window_active = bool(active)
        self._sync_aurora()
        target = 0.0 if active else 1.0
        current = self._inactive_level()
        anim = getattr(self, "_inactive_anim", None)
        if anim is not None:
            try:
                anim.stop()
            except RuntimeError:
                pass
        if not getattr(self, "_motion_ok", True) or abs(target - current) < 0.01:
            self._inactive_level_value = target
            self.update()
            return
        from aura.ui.qt import QEasingCurve, QVariantAnimation

        anim = QVariantAnimation(self)
        anim.setDuration(240)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(current)
        anim.setEndValue(target)
        anim.valueChanged.connect(self._on_inactive_level)
        self._inactive_anim = anim
        anim.start()

    def _on_inactive_level(self, value) -> None:
        self._inactive_level_value = max(0.0, min(1.0, float(value)))
        self.update()

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            self._set_window_activity(bool(self.isActiveWindow()))
        elif event.type() == QEvent.Type.WindowStateChange:
            self._sync_aurora()

    def _apply_theme(self) -> None:
        raw_theme = self.state.config_service.config.theme
        name = resolve_theme(raw_theme)
        glass = bool(getattr(self.state.config_service.config, "glass_effects", True))
        accent = str(getattr(self.state.config_service.config, "accent_color", "") or "")
        density = str(getattr(self.state.config_service.config, "ui_density", "comfortable") or "comfortable")
        material = material_for(name)
        tokens = dict(with_accent(tokens_for(name), accent))
        tokens["shadow_weight"] = float(material.shadow)
        tokens["specular_weight"] = float(material.specular)
        app = QApplication.instance()
        if app is not None:
            apply_app_font(app)
            sheet = build_qss(name, glass=glass, accent=accent, density=density)
            # Style the window rather than the whole application: an
            # app-level setStyleSheet re-polishes every widget and costs
            # 3-4 s on this tree, while the window-scoped sheet takes ~1.4 s.
            # Child dialogs and menus inherit the window sheet from their
            # parent; the app-level startup sheet remains as a fallback for
            # top-level chrome created before the window.
            current_sheet = self.styleSheet() or (app.styleSheet() if app is not None else "")
            if current_sheet != sheet:
                self.setStyleSheet(sheet)
            try:
                app.setPalette(palette_for_tokens(tokens))
            except Exception:
                pass
        previous_theme = getattr(self, "_theme_name", None)
        previous_tokens = getattr(self, "_tokens", None)
        self._tokens = tokens
        self._theme_name = name
        self._ambient_enabled = bool(
            getattr(self.state.config_service.config, "ambient_background", True)
        )
        self._motion_ok = motion_allowed(self.state.config_service)
        set_global_motion(not self._motion_ok)
        if not hasattr(self, "_aurora_timer"):
            self._aurora_timer = QTimer(self)
            # ~4 fps: the ambient drift is slow enough that a low frame rate
            # looks identical while keeping the UI thread free for typing.
            self._aurora_timer.setInterval(400)
            self._aurora_timer.timeout.connect(self._tick_aurora)
            self._aurora_started = time.monotonic()
            self._aurora_phase = None
        self._sync_aurora()
        self.update()
        set_active_palette(tokens)
        self._refresh_rail_icons(tokens)
        self._refresh_status_icons()
        self._refresh_window_control_icons()
        toolbar = getattr(self, "editor_toolbar", None)
        if toolbar is not None:
            toolbar.refresh_icons()
            if hasattr(toolbar, "set_motion_enabled"):
                toolbar.set_motion_enabled(self._motion_ok)
        brand = getattr(self, "brand_logo", None)
        if brand is not None and hasattr(brand, "set_tokens"):
            brand.set_tokens(tokens)
            brand.set_animated(self._motion_ok)
        sweep = getattr(self, "chrome_sweep", None)
        if sweep is not None:
            sweep.set_tokens(tokens)
            sweep.set_theme(name)
            sweep.set_animated(self._motion_ok)
        capsule = getattr(self, "command_center", None)
        if capsule is not None and hasattr(capsule, "set_tokens"):
            capsule.set_tokens(tokens)
            capsule.set_theme(name)
            capsule.set_animated(self._motion_ok)
        beacon = getattr(self, "status_beacon", None)
        if beacon is not None:
            beacon.set_tokens(tokens)
            beacon.set_theme(name)
            beacon.set_animated(self._motion_ok)
        aurora_line = getattr(self, "status_aurora", None)
        if aurora_line is not None:
            aurora_line.set_tokens(tokens)
            aurora_line.set_animated(self._motion_ok)
        reveal = getattr(self, "_split_reveal", None)
        if reveal is not None:
            reveal.set_tokens(tokens)
        stage = getattr(self, "workspace_stack", None)
        if stage is not None and hasattr(stage, "set_tokens"):
            stage.set_tokens(tokens)
            stage.set_motion_enabled(self._motion_ok)
        for light in self.findChildren(ChromePointerLight):
            light.set_tokens(tokens)
            light.set_animated(self._motion_ok)
        for group in self._editor_groups():
            group.set_theme(tokens, name)
            group.set_motion_enabled(self._motion_ok)
            group.set_ambient_enabled(self._ambient_enabled)
            if hasattr(group, "set_depth_scale"):
                group.set_depth_scale(self._depth_scale())
        try:
            from aura.ui.widgets.primitives import set_sheen_depth_scale

            set_sheen_depth_scale(self._depth_scale())
        except Exception:
            pass
        panel_tabs = getattr(self, "_panel_tabs", None)
        if panel_tabs is not None:
            bar = panel_tabs.tabBar()
            if hasattr(bar, "set_theme_name"):
                bar.set_theme_name(name)
        self.terminal.apply_theme(tokens)
        if hasattr(self.terminal, "set_motion_enabled"):
            self.terminal.set_motion_enabled(self._motion_ok)
        self.chat_panel.apply_theme(tokens)
        self.git_panel.apply_theme(tokens)
        self.explorer.apply_theme(tokens)
        if hasattr(self.explorer, "set_motion_enabled"):
            self.explorer.set_motion_enabled(self._motion_ok)
        self.activity_panel.apply_theme(tokens)
        if hasattr(self.preview_panel, "apply_theme"):
            self.preview_panel.apply_theme(tokens)
        if hasattr(self.changes_panel, "apply_theme"):
            self.changes_panel.apply_theme(tokens)
        if hasattr(self.spatial_widget, "apply_theme"):
            self.spatial_widget.apply_theme(tokens)
        # Only restyle lazily-built pages once they actually exist.
        pages = (
            self.__dict__.get("settings_workspace"),
            self.__dict__.get("local_models_panel"),
            self.history_page,
        )
        for page in pages:
            if page is None:
                continue
            apply_tokens = getattr(page, "apply_tokens", None)
            if callable(apply_tokens):
                apply_tokens(tokens, self._motion_ok)
        try:
            from aura.ui.widgets.depth_empty import DepthEmblem
            from aura.ui.widgets.premium_pages import AuroraEmblem, PageHeader
        except Exception:
            pass
        else:
            for cls in (AuroraEmblem, DepthEmblem, PageHeader):
                for widget in self.findChildren(cls):
                    widget.set_animated(self._motion_ok)
        foreground = getattr(self, "foreground_atmosphere", None)
        if foreground is not None:
            foreground.set_tokens(tokens)
            foreground.set_theme(name)
            foreground.set_animated(self._motion_ok)
            foreground.set_enabled(self._ambient_enabled)
            foreground.set_depth_scale(self._depth_scale())
            foreground.set_zen(bool(getattr(self, "_zen_mode", False)))
            if previous_theme is not None and previous_theme != name:
                foreground.crossfade_from(previous_tokens, previous_theme)

    def _mount_foreground_atmosphere(self) -> None:
        """Mount the near-camera bokeh layer above the shell chrome."""
        if getattr(self, "foreground_atmosphere", None) is not None:
            return
        from aura.ui.widgets.foreground_atmosphere import ForegroundAtmosphere

        self.foreground_atmosphere = ForegroundAtmosphere(self, getattr(self, "_tokens", None))
        self.foreground_atmosphere.set_zen(bool(getattr(self, "_zen_mode", False)))
