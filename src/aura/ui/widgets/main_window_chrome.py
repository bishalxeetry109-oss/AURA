"""Window chrome behavior for the main window: frameless drag, title controls."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QColor,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QPointF,
    QRectF,
    Qt,
)

try:
    from PySide6.QtSvg import QSvgRenderer  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    try:
        from PyQt6.QtSvg import QSvgRenderer  # type: ignore
    except Exception:
        QSvgRenderer = None  # type: ignore

_WINDOW_CONTROL_ICONS: dict[tuple[str, str], QIcon] = {}


class MainWindowChromeMixin:
    def _sync_titlebar_compact(self) -> None:
        """Drop secondary title-bar controls on narrow windows so the chrome stays clean."""
        width = self.width()
        for attr, visible in (
            ("title_model_chip", width >= 1720),
            ("title_status_chip", width >= 1560),
            ("title_settings_btn", width >= 1340),
            ("_title_layout_menu_btn", width >= 1340),
        ):
            control = getattr(self, attr, None)
            if control is not None:
                control.setVisible(visible)


    def _apply_native_corner_preference(self) -> None:
        """Ask Windows 11 to round the frameless window corners (no-op elsewhere)."""
        try:
            import ctypes
            import sys

            if sys.platform != "win32":
                return
            hwnd = int(self.winId())
            preference = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd,
                33,  # DWMWA_WINDOW_CORNER_PREFERENCE
                ctypes.byref(preference),
                ctypes.sizeof(preference),
            )
        except Exception:
            pass


    def _window_control_icon(self, kind: str, color: str) -> QIcon:
        """Crisp vector glyphs for minimize / maximize / restore / close."""
        key = (kind, color)
        cached = _WINDOW_CONTROL_ICONS.get(key)
        if cached is not None:
            return cached
        scale = 2
        size = 16
        image = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(color), 1.35 * scale)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        c = float(scale)
        if kind == "min":
            painter.drawLine(QPointF(4.0 * c, 10.5 * c), QPointF(12.0 * c, 10.5 * c))
        elif kind == "max":
            painter.drawRoundedRect(QRectF(4.2 * c, 4.2 * c, 7.6 * c, 7.6 * c), 1.2 * c, 1.2 * c)
        elif kind == "restore":
            painter.drawRoundedRect(QRectF(3.4 * c, 6.2 * c, 6.4 * c, 6.4 * c), 1.1 * c, 1.1 * c)
            painter.drawRoundedRect(QRectF(6.2 * c, 3.4 * c, 6.4 * c, 6.4 * c), 1.1 * c, 1.1 * c)
        else:
            painter.drawLine(QPointF(4.4 * c, 4.4 * c), QPointF(11.6 * c, 11.6 * c))
            painter.drawLine(QPointF(11.6 * c, 4.4 * c), QPointF(4.4 * c, 11.6 * c))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(c)
        icon = QIcon(pixmap)
        _WINDOW_CONTROL_ICONS[key] = icon
        return icon

    def _refresh_window_control_icons(self) -> None:
        tokens = getattr(self, "_tokens", None) or {}
        color = str(tokens.get("text_muted") or "#989aa3")
        try:
            self.btn_min.setIcon(self._window_control_icon("min", color))
            maximized = self.isMaximized()
            self.btn_max.setIcon(self._window_control_icon("restore" if maximized else "max", color))
            self.btn_max.setToolTip("Restore" if maximized else "Maximize")
            self.btn_max.setAccessibleName("Restore window" if maximized else "Maximize window")
            self.btn_close.setIcon(self._window_control_icon("close", color))
        except Exception:
            pass

    def _set_title_project(self, name: str) -> None:
        chip = getattr(self, "title_project_chip", None)
        if chip is None:
            return
        label = str(name or "").strip()
        chip.setText(label or "No folder")
        chip.setToolTip(label or "No folder open")

    def _rebuild_title_project_menu(self) -> None:
        menu = getattr(self, "_title_project_menu", None)
        if menu is None:
            return
        menu.clear()
        open_action = menu.addAction("Open Folder…")
        open_action.triggered.connect(self.open_folder_dialog)
        recents = [
            path
            for path in getattr(self.state.config_service.config, "recent_workspaces", []) or []
            if path and Path(path).is_dir()
        ]
        if recents:
            menu.addSeparator()
            for path in recents[:8]:
                action = menu.addAction(f"{Path(path).name}  —  {Path(path).parent}")
                action.setToolTip(path)
                action.triggered.connect(lambda _checked=False, p=path: self.open_workspace(p))
        menu.addSeparator()
        close_action = menu.addAction("Close Folder")
        root = getattr(self.state.workspace, "root", None)
        close_action.setEnabled(bool(root))
        close_action.triggered.connect(self._close_workspace)


    def _brand_logo_pixmap(self, size: int = 22) -> QPixmap:
        """Render the bundled Kali logo SVG to a crisp pixmap for the header."""
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "kali.svg"
        if not icon_path.exists() or QSvgRenderer is None:
            return QPixmap()
        renderer = QSvgRenderer(str(icon_path))
        if not renderer.isValid():
            return QPixmap()
        scale = 2
        image = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(float(scale))
        return pixmap

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._refresh_window_control_icons()

    # -- frameless drag support -------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._titlebar_hit(event.pos()):
            global_pos = event.globalPosition().toPoint()
            if self.isMaximized():
                # Restore first, keeping the cursor over the same relative spot
                # so the window continues under the pointer while dragging.
                ratio = event.pos().x() / max(1, self.width())
                self.showNormal()
                self.move(
                    int(global_pos.x() - ratio * self.width()),
                    max(0, global_pos.y() - 16),
                )
            self._drag_pos = global_pos - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._titlebar_hit(event.pos()):
            self._toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _titlebar_hit(self, pos) -> bool:
        """True when ``pos`` is on draggable window chrome (title strip / bar)."""
        if hasattr(self, "titlebar"):
            tb = self.titlebar
            if tb.isVisible() and tb.rect().contains(tb.mapFrom(self, pos)):
                return True
        bar = self.menuBar() if hasattr(self, "menuBar") else None
        if bar is not None and bar.isVisible() and 0 <= pos.y() <= bar.height() + 1:
            child = self.childAt(pos)
            if child is None or child is bar:
                return True
        return False
