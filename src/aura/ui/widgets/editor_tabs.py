"""Multi-tab editor container."""
from __future__ import annotations

import math
from pathlib import Path

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QApplication,
    QBrush,
    QColor,
    QConicalGradient,
    QEasingCurve,
    QEvent,
    QFileDialog,
    QFont,
    QFontMetrics,
    QHBoxLayout,
    QLinearGradient,
    QMenu,
    QMessageBox,
    QPainter,
    QPainterPath,
    QPen,
    QPlainTextEdit,
    QPoint,
    QPointF,
    QRectF,
    QRegion,
    QSize,
    QStackedWidget,
    Qt,
    QTabBar,
    QTabWidget,
    QTextBrowser,
    QTimer,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.materials import foreground_for
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.diff_view import SideBySideDiffView, UnifiedDiffHighlighter
from aura.ui.widgets.file_icons import file_icon
from aura.ui.widgets.living_chrome import ChromePointerLight
from aura.ui.widgets.primitives import sheen_animation, sheen_duration_for
from aura.ui.widgets.welcome_hero import WelcomeHero


class _DiffTabView(QWidget):
    """Diff tab with unified/side-by-side toggle; opens the source file."""

    open_file_requested = Signal(str)

    def __init__(self, tokens: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.file_path = ""
        self._diff_text = ""
        self._tokens: dict = tokens or {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 0)
        bar.addStretch(1)
        self._view_toggle = QToolButton()
        self._view_toggle.setObjectName("diffViewToggle")
        self._view_toggle.setAutoRaise(True)
        self._view_toggle.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._view_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        menu = QMenu(self._view_toggle)
        self._unified_action = menu.addAction("Unified")
        self._split_action = menu.addAction("Side by Side")
        self._view_toggle.setMenu(menu)
        bar.addWidget(self._view_toggle)
        layout.addLayout(bar)

        self._stack = QStackedWidget()
        self._unified = QPlainTextEdit()
        self._unified.setReadOnly(True)
        self._unified.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self._unified.setFont(font)
        self._unified._diff_highlighter = UnifiedDiffHighlighter(self._unified.document(), self._tokens)  # noqa: SLF001
        self._split = SideBySideDiffView()
        self._stack.addWidget(self._unified)
        self._stack.addWidget(self._split)
        layout.addWidget(self._stack, 1)

        self._unified_action.triggered.connect(lambda: self._set_mode(0))
        self._split_action.triggered.connect(lambda: self._set_mode(1))
        self._set_mode(0)

        for child in (self._unified, self._split, *self._split.findChildren(QWidget)):
            child.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        etype = event.type()
        if etype == event.Type.MouseButtonDblClick and self.file_path:
            self.open_file_requested.emit(self.file_path)
            return True
        if etype == event.Type.ContextMenu:
            self._show_context_menu(event.globalPos())
            return True
        return super().eventFilter(obj, event)

    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        if self.file_path:
            menu.addAction("Open File", lambda: self.open_file_requested.emit(self.file_path))
            menu.addSeparator()
        menu.addAction("Copy", self._copy_current)
        menu.exec(pos)

    def _copy_current(self) -> None:
        if self._stack.currentWidget() is self._split:
            QApplication.clipboard().setText(self._diff_text)
        else:
            self._unified.selectAll()
            self._unified.copy()
            cursor = self._unified.textCursor()
            cursor.clearSelection()
            self._unified.setTextCursor(cursor)

    def _set_mode(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self._unified_action.setCheckable(True)
        self._split_action.setCheckable(True)
        self._unified_action.setChecked(index == 0)
        self._split_action.setChecked(index == 1)
        self._view_toggle.setText("Side by Side" if index == 1 else "Unified")

    def setPlainText(self, text: str) -> None:
        self._diff_text = text
        self._unified.setPlainText(text)
        self._unified._diff_highlighter.rehighlight()  # noqa: SLF001
        self._split.set_diff_text(text)

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self._unified.setStyleSheet(self._diff_stylesheet(tokens))
        self._unified._diff_highlighter.set_tokens(tokens)  # noqa: SLF001
        self._split.set_tokens(tokens)

    @staticmethod
    def _diff_stylesheet(tokens: dict) -> str:
        return (
            f"QPlainTextEdit {{ background:{tokens.get('editor_bg', '#1e1e1e')}; "
            f"color:{tokens.get('text', '#ddd')}; border:none; padding:8px 10px; }}"
        )


class _TabLiftGhost(QWidget):
    """Brief snapshot that lifts a closing tab up and fades it away."""

    def __init__(self, host: QWidget, pixmap, rect) -> None:
        super().__init__(host)
        self._pixmap = pixmap
        self._base = QRectF(0.0, 0.0, float(rect.width()), float(rect.height()))
        self._t = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(rect.adjusted(-8, -18, 8, 6))
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self.deleteLater)

    def _on_progress(self, value) -> None:
        self._t = float(value)
        self.update()

    def start(self) -> None:
        self.show()
        self.raise_()
        self._anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._pixmap.isNull():
            return
        t = max(0.0, min(1.0, self._t))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = self._base.width(), self._base.height()
        scale = 1.0 - 0.12 * t
        target_w, target_h = w * scale, h * scale
        cx = 8.0 + w / 2.0
        cy = 18.0 + h / 2.0 - 9.0 * t
        target = QRectF(cx - target_w / 2.0, cy - target_h / 2.0, target_w, target_h)
        painter.setOpacity(max(0.0, 1.0 - t))
        painter.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))
        painter.end()


class _DepthTabBar(QTabBar):
    """Standard tab bar plus a one-shot lift echo on the active tab.

    Keeping the native paint path preserves every theme's tab geometry, elide
    and close button. The overlay simply adds a short accent echo that settles
    into the newly selected tab.
    """

    drag_started = Signal(int, str)
    drag_moved = Signal(int, int)
    drag_ended = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._motion_enabled = True
        self._lift = 1.0
        self._lift_anim = QVariantAnimation(self)
        self._lift_anim.setDuration(230)
        self._lift_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._lift_anim.setStartValue(0.0)
        self._lift_anim.setEndValue(1.0)
        self._lift_anim.valueChanged.connect(self._on_lift_value)
        self._drag_pending = False
        self._drag_active = False
        self._drag_start = None
        self._drag_pos = None
        self._drag_index = -1
        self._hover_index = -1
        self._preview_indices: set[int] = set()
        self._theme_name = "dark"
        self._sheen = 0.0
        self._sheen_anim = sheen_animation(self)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self.setMouseTracking(True)

    def set_theme_name(self, theme: str | None) -> None:
        self._theme_name = str(theme or "dark")

    def _start_hover_sheen(self) -> None:
        rate = float(foreground_for(self._theme_name).get("glint_rate", 1.0))
        self._sheen_anim.stop()
        self._sheen_anim.setDuration(sheen_duration_for(rate))
        self._sheen = 0.0
        self._sheen_anim.start()

    def preview_indices(self) -> set[int]:
        return set(self._preview_indices)

    def set_preview_indices(self, indices) -> None:
        new = {int(index) for index in indices if int(index) >= 0}
        if new != self._preview_indices:
            self._preview_indices = new
            self.update()

    def play_tab_close(self, rect) -> None:
        """Lift a snapshot of a closing tab out of the strip."""
        if not self._motion_enabled or rect.isNull():
            return
        if rect.width() < 12 or rect.height() < 12:
            return
        try:
            pixmap = self.grab(rect)
        except Exception:
            return
        if pixmap.isNull():
            return
        ghost = _TabLiftGhost(self, pixmap, rect)
        self._tab_ghost = ghost
        ghost.start()

    def _name_close_buttons(self) -> None:
        """Give each native tab close button an accessible name and tooltip."""
        for index in range(self.count()):
            button = self.tabButton(index, QTabBar.ButtonPosition.RightSide)
            if button is None:
                continue
            label = self.tabText(index) or "tab"
            wanted = f"Close {label}"
            if button.accessibleName() != wanted:
                button.setAccessibleName(wanted)
                button.setToolTip(wanted)

    def event(self, event) -> bool:  # noqa: N802 (Qt API)
        result = super().event(event)
        if event.type() in (
            QEvent.Type.ChildAdded,
            QEvent.Type.LayoutRequest,
            QEvent.Type.Show,
        ):
            self._name_close_buttons()
        return result

    def _on_lift_value(self, value) -> None:
        self._lift = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def sheen_level(self) -> float:
        return float(self._sheen)

    def set_motion_enabled(self, enabled: bool) -> None:
        self._motion_enabled = bool(enabled)
        if not self._motion_enabled:
            self._lift_anim.stop()
            self._lift = 1.0
            self._drag_active = False
            self._drag_pending = False
            self._drag_pos = None
            self._sheen_anim.stop()
            self._sheen = 0.0
        self.update()

    def trigger_lift(self) -> None:
        if not self._motion_enabled:
            return
        self._lift_anim.stop()
        self._lift = 0.0
        self._lift_anim.start()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.count() > 1 and self.isMovable():
            pos = event.position().toPoint()
            self._drag_index = self.tabAt(pos)
            self._drag_pending = self._drag_index >= 0
            self._drag_start = pos
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._hover_index != -1:
            self._hover_index = -1
            self._sheen_anim.stop()
            self._sheen = 0.0
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        pos = event.position().toPoint()
        hover = self.tabAt(pos)
        if hover != self._hover_index:
            self._hover_index = hover
            self._sheen_anim.stop()
            self._sheen = 0.0
            if hover >= 0 and self._motion_enabled:
                self._start_hover_sheen()
            self.update()
        if self._drag_pending and event.buttons() & Qt.MouseButton.LeftButton and self.isMovable():
            if not self._drag_active and self._drag_start is not None:
                moved = (pos - self._drag_start).manhattanLength()
                self._drag_active = moved >= QApplication.startDragDistance()
                if self._drag_active:
                    self.drag_started.emit(self._drag_index, self.tabText(self._drag_index))
            if self._drag_active:
                self._drag_pos = pos
                self.drag_moved.emit(pos.x(), pos.y())
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        dropped = self._drag_active
        self._drag_pending = False
        self._drag_active = False
        self._drag_pos = None
        self._drag_index = -1
        self.update()
        super().mouseReleaseEvent(event)
        if dropped:
            self.drag_ended.emit()
            self.trigger_lift()

    def _paint_drop_rail(self, painter: QPainter, accent: QColor) -> None:
        if not self._drag_active or self._drag_pos is None:
            return
        x = max(5.0, min(float(self.width()) - 5.0, float(self._drag_pos.x())))
        y_top = 6.0
        y_bottom = max(y_top + 12.0, float(self.height()) - 6.0)
        halo = QColor(accent)
        halo.setAlphaF(0.18)
        painter.setPen(QPen(halo, 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x, y_top), QPointF(x, y_bottom))
        rail = QColor(accent)
        rail.setAlphaF(0.92)
        painter.setPen(QPen(rail, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x, y_top), QPointF(x, y_bottom))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 190))
        painter.drawEllipse(QPointF(x, y_top), 2.6, 2.6)
        painter.drawEllipse(QPointF(x, y_bottom), 2.6, 2.6)

    def _paint_tab_slabs(self, painter: QPainter, accent: QColor, tokens: dict) -> None:
        """Give inactive tabs a recessed slab silhouette, like lifted keys.

        The native paint path still owns geometry, label eliding and close
        buttons. This overlay only adds a contact shadow, a top-lit shaded
        face, a specular lip and an accent lift on the hovered tab.
        """
        current = self.currentIndex()
        light = QColor(str(tokens.get("bg") or "#121316")).lightness() > 128
        painter.save()
        for index in range(self.count()):
            preview = index in self._preview_indices
            if index == current and not preview:
                continue
            rect = self.tabRect(index)
            if rect.width() < 16 or rect.height() < 14:
                continue
            hovered = index == self._hover_index and self.isEnabled()
            lift = 1.0 if hovered else (0.55 if preview else 0.0)
            body = QRectF(rect).adjusted(1.5, 4.5 - 0.8 * lift, -1.5, -1.6)
            radius = max(3.0, min(9.0, body.height() / 3.4))
            path = QPainterPath()
            path.addRoundedRect(body, radius, radius)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, int((26 if light else 56) + 20 * lift)))
            painter.drawRoundedRect(body.translated(0.0, 2.0 + 1.4 * lift), radius, radius)
            if hovered:
                halo = QColor(accent)
                halo.setAlpha(34 if light else 48)
                painter.setBrush(halo)
                painter.drawRoundedRect(body, radius, radius)

            painter.save()
            painter.setClipPath(path)
            face = QLinearGradient(body.topLeft(), body.bottomLeft())
            face.setColorAt(0.0, QColor(255, 255, 255, int((20 if light else 18) + 12 * lift)))
            face.setColorAt(0.46, QColor(255, 255, 255, 0))
            face.setColorAt(0.72, QColor(0, 0, 0, 0))
            face.setColorAt(1.0, QColor(0, 0, 0, int((20 if light else 42) + 8 * lift)))
            painter.setBrush(face)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(body, radius, radius)
            painter.restore()

            lip = QColor(255, 255, 255, int((105 if light else 44) * (1.0 if hovered else 0.66)))
            painter.setPen(QPen(lip, 1.0))
            y_top = body.top() + 0.5
            painter.drawLine(QPointF(body.left() + radius + 1.0, y_top), QPointF(body.right() - radius - 1.0, y_top))
            if hovered:
                edge = QColor(accent)
                edge.setAlpha(170)
                painter.setPen(QPen(edge, 1.4))
                painter.drawLine(
                    QPointF(body.left() + radius + 1.0, body.bottom() - 0.5),
                    QPointF(body.right() - radius - 1.0, body.bottom() - 0.5),
                )
            else:
                painter.setPen(QPen(QColor(0, 0, 0, 46 if light else 78), 1.0))
                painter.drawLine(
                    QPointF(body.left() + radius + 2.0, body.bottom() - 0.5),
                    QPointF(body.right() - radius - 2.0, body.bottom() - 0.5),
                )
            if preview:
                rim = QColor(accent)
                rim.setAlpha(160 if hovered else 120)
                pen = QPen(rim, 1.2)
                pen.setStyle(Qt.PenStyle.DashLine)
                pen.setDashPattern([2.6, 2.0])
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        painter.restore()

    def _paint_hover_sheen(self, painter: QPainter) -> None:
        t = self._sheen
        if self._hover_index < 0 or t <= 0.0 or t >= 0.999:
            return
        rect = self.tabRect(self._hover_index)
        if rect.width() < 16 or rect.height() < 14:
            return
        fade = math.sin(math.pi * t)
        if fade <= 0.01:
            return
        body = QRectF(rect).adjusted(1.5, 4.0, -1.5, -1.6)
        radius = max(3.0, min(9.0, body.height() / 3.4))
        path = QPainterPath()
        path.addRoundedRect(body, radius, radius)
        band = max(12.0, body.width() * 0.26)
        x = body.left() - band + (body.width() + band * 2.0) * t
        grad = QLinearGradient(x - band, body.top(), x + band, body.bottom())
        grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        grad.setColorAt(0.5, QColor(255, 255, 255, int(56 * fade)))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.save()
        painter.setClipPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(body)
        painter.restore()

    def _paint_active_glow(self, painter: QPainter, accent: QColor, rect) -> None:
        """Rest-state accent underglow for the selected tab."""
        body = QRectF(rect).adjusted(1.5, 1.5, -1.5, -2.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((7.0, 10), (3.5, 22), (1.2, 58)):
            halo = QColor(accent)
            halo.setAlpha(alpha)
            painter.setPen(QPen(halo, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawRoundedRect(body, 10.0, 10.0)

        left = float(rect.left()) + 10.0
        right = float(rect.right()) - 10.0
        if right <= left:
            return
        grad = QLinearGradient(left, 0.0, right, 0.0)
        clear = QColor(accent)
        clear.setAlpha(0)
        mid = QColor(accent)
        mid.setAlpha(220)
        grad.setColorAt(0.0, clear)
        grad.setColorAt(0.5, mid)
        grad.setColorAt(1.0, clear)
        painter.setPen(QPen(QBrush(grad), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        y = float(rect.bottom()) - 1.0
        painter.drawLine(QPointF(left, y), QPointF(right, y))

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        tokens = active_tokens()
        accent = QColor(str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9"))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._paint_tab_slabs(painter, accent, tokens)
        self._paint_hover_sheen(painter)
        if self._drag_active:
            self._paint_drop_rail(painter, accent)
        index = self.currentIndex()
        if index < 0:
            painter.end()
            return
        rect = self.tabRect(index)
        if rect.isEmpty():
            painter.end()
            return
        self._paint_active_glow(painter, accent, rect)
        if not self._motion_enabled or self._lift >= 0.999:
            painter.end()
            return
        progress = max(0.0, min(1.0, self._lift))
        ease = 1.0 - (1.0 - progress) ** 2
        settle = 1.0 - ease

        body = QRectF(rect).adjusted(1.0, 1.0, -1.0, -1.0)
        echo = body.translated(0.0, 5.0 * settle)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), int(34 * settle)))
        painter.drawRoundedRect(echo, 10.0, 10.0)

        rim = QColor(accent)
        rim.setAlphaF(0.85 * settle)
        painter.setPen(QPen(rim, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        rail_y = body.top() - 2.0 * settle
        painter.drawLine(QPointF(body.left() + 10.0, rail_y), QPointF(body.right() - 10.0, rail_y))
        painter.end()


class _DragGhost(QWidget):
    """Floating extruded proxy of the tab currently being dragged."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(178, 44)
        self._text = ""
        self._opacity = 1.0
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(140)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.valueChanged.connect(self._on_fade)
        self._fade.finished.connect(self._finish)
        self.hide()

    def set_text(self, text: str) -> None:
        self._text = str(text or "tab")
        self.update()

    def _on_fade(self, value) -> None:
        self._opacity = max(0.0, min(1.0, float(value)))
        self.update()

    def _finish(self) -> None:
        self._opacity = 1.0
        self.hide()

    def wake(self) -> None:
        self._fade.stop()
        self._opacity = 1.0
        self.show()
        self.raise_()
        self.update()

    def dissolve(self) -> None:
        if not self.isVisible():
            return
        self._fade.stop()
        self._fade.start()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(self._opacity)
        tokens = active_tokens()
        light = QColor(str(tokens.get("bg") or "#121316")).lightness() > 128
        accent = QColor(str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9"))
        text = QColor(str(tokens.get("text") or "#e8e9ee"))
        body = QRectF(4.0, 2.0, float(self.width()) - 8.0, float(self.height()) - 9.0)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 30 if light else 80))
        painter.drawRoundedRect(body.translated(0.0, 4.5), 11.0, 11.0)
        painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 46 if light else 58))
        painter.drawRoundedRect(body.translated(0.0, 2.5), 11.0, 11.0)

        top = QColor(255, 255, 255, 246) if light else QColor(str(tokens.get("surface") or "#191a1f")).lighter(142)
        bottom = QColor(231, 237, 249, 240) if light else QColor(str(tokens.get("surface") or "#191a1f")).darker(118)
        if not light:
            bottom.setAlpha(242)
        fill = QLinearGradient(body.topLeft(), body.bottomLeft())
        fill.setColorAt(0.0, top)
        fill.setColorAt(1.0, bottom)
        painter.setBrush(fill)
        painter.drawRoundedRect(body, 11.0, 11.0)
        border = QColor(accent)
        border.setAlphaF(0.52 if light else 0.38)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), 10.5, 10.5)
        painter.setPen(QPen(QColor(255, 255, 255, 110 if not light else 220), 1.0))
        painter.drawLine(
            QPointF(body.left() + 10.0, body.top() + 1.0),
            QPointF(body.right() - 10.0, body.top() + 1.0),
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(body.left() + 9.0, body.center().y() - 8.0, 2.4, 16.0), 1.2, 1.2)
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(text)
        metrics = QFontMetrics(font)
        label = metrics.elidedText(self._text, Qt.TextElideMode.ElideMiddle, int(body.width() - 36.0))
        painter.drawText(
            QRectF(body.left() + 20.0, body.top(), body.width() - 28.0, body.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            label,
        )
        painter.end()


class _FocusScrim(QWidget):
    """Quiet veil over non-focused editor groups while Zen Mode is active."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._dim = 0.0
        self.hide()

    def set_dim(self, dim: float) -> None:
        self._dim = max(0.0, min(0.5, float(dim)))
        if self._dim > 0.0:
            self.show()
            self.raise_()
        else:
            self.hide()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._dim <= 0.0:
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(4, 7, 18, int(255 * self._dim)))
        painter.end()


class _DepthRim(QWidget):
    """Accent rim around an editor group: pulses on handoff, breathes on focus."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._level = 0.0
        self._rest_level = 0.0
        self._pulsing = False
        self._breath = False
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.valueChanged.connect(self._on_level)
        self._anim.finished.connect(self._on_finished)
        self._timer = QTimer(self)
        self._timer.setInterval(90)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _breath_level(self) -> float:
        if not self._breath:
            return 0.0
        return 0.18 + 0.13 * (0.5 + 0.5 * math.sin(self._phase))

    def _apply_level(self) -> None:
        self._level = max(self._rest_level, self._breath_level())
        if self._level > 0.0:
            self.show()
            self.raise_()
            self.update()
        else:
            self.hide()

    def _tick(self) -> None:
        if self._pulsing:
            return
        self._phase += 0.17
        if decorative_update(self):
            self._apply_level()

    def _on_level(self, value) -> None:
        self._level = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_finished(self) -> None:
        self._pulsing = False
        self._apply_level()

    def set_rest_level(self, level: float) -> None:
        """Hold a steady rim (used for the active Zen plane) or return to rest."""
        self._anim.stop()
        self._pulsing = False
        self._rest_level = max(0.0, min(1.0, float(level)))
        self._apply_level()

    def set_active_breath(self, on: bool) -> None:
        """Slowly breathe the rim while this group owns keyboard focus."""
        on = bool(on)
        if on == self._breath:
            return
        self._breath = on
        if on:
            self._timer.start()
            if not self._pulsing:
                self._apply_level()
        else:
            self._timer.stop()
            if not self._pulsing:
                self._apply_level()

    def pulse(self) -> None:
        self._anim.stop()
        self._pulsing = True
        self._level = 1.0
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(self._rest_level)
        self.show()
        self.raise_()
        self._anim.start()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        if self.width() > 10 and self.height() > 10:
            ring = QRegion(self.rect()) - QRegion(self.rect().adjusted(5, 5, -5, -5))
            self.setMask(ring)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._level <= 0.0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = active_tokens()
        accent = QColor(str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9"))
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((4.0, 0.10), (2.0, 0.32), (1.0, 0.88)):
            color = QColor(accent)
            color.setAlphaF(alpha * self._level)
            painter.setPen(QPen(color, width))
            painter.drawRoundedRect(rect, 12.0, 12.0)
        if self._breath:
            sweep = QConicalGradient(rect.center(), -math.degrees(self._phase * 0.9) % 360.0)
            head = QColor(255, 255, 255)
            head.setAlphaF(min(1.0, 0.62 * self._level))
            glow = QColor(accent)
            glow.setAlphaF(min(1.0, 0.24 * self._level))
            clear = QColor(accent)
            clear.setAlphaF(0.0)
            sweep.setColorAt(0.0, head)
            sweep.setColorAt(0.10, glow)
            sweep.setColorAt(0.26, clear)
            sweep.setColorAt(1.0, clear)
            painter.setPen(QPen(QBrush(sweep), 2.4))
            painter.drawRoundedRect(rect, 12.0, 12.0)
        painter.end()


class EditorTabs(QTabWidget):
    current_file_changed = Signal(str)
    file_opened = Signal(str)
    cursor_position_changed = Signal(int, int)
    file_saved = Signal(str)
    file_closed = Signal(str)
    ai_action_requested = Signal(str, str, str)  # action, file_path, code
    inline_edit_requested = Signal(str, str)  # instruction, selected code
    diff_file_open_requested = Signal(str)
    split_requested = Signal(str)
    editor_fallback = Signal(str)
    breakpoint_toggled = Signal(str, int, bool)
    tabs_changed = Signal()
    editor_text_changed = Signal()
    new_file_requested = Signal()
    open_file_requested = Signal()
    open_folder_requested = Signal()
    command_palette_requested = Signal()
    reveal_requested = Signal(str)
    terminal_requested = Signal()
    agent_requested = Signal()
    session_requested = Signal(str)
    definition_side_requested = Signal(str, int)  # target path, line for "open to the side"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTabBar(_DepthTabBar(self))
        self._depth_rim = _DepthRim(self)
        self._drag_ghost = _DragGhost(self)
        self._focus_scrim = _FocusScrim(self)
        self._zen_veil = 0.0
        self._group_veil = 0.0
        self._veil_anim: QVariantAnimation | None = None
        bar = self.tabBar()
        if isinstance(bar, _DepthTabBar):
            bar.drag_started.connect(self._show_drag_ghost)
            bar.drag_moved.connect(self._move_drag_ghost)
            bar.drag_ended.connect(self._dissolve_drag_ghost)
        self.setObjectName("editorTabs")
        self._tokens = DEFAULT_TOKENS
        self._theme_name = "dark"
        self._editor_preferences = ("JetBrains Mono", 11, 4, False)
        self._sticky_scroll = True
        self._format_on_save = False
        self._trim_whitespace_on_save = False
        self._insert_final_newline_on_save = False
        self._render_whitespace = False
        self._rulers = False
        self._indent_guides = True
        self._auto_closing_brackets = True
        self._bracket_colorization = True
        self._minimap_visible = True
        self._line_numbers_visible = True
        self._completion_settings: tuple[bool, str, str] | None = None
        self._completion_suppressed = None
        self._completion_coordinator = None
        self._diff_tabs: dict[str, QPlainTextEdit] = {}
        self._markdown_previews: dict[str, QTextBrowser] = {}
        self.workspace_root = ""
        self._engine_mode = "auto"
        self._lsp_supervisor = None
        self._pinned: set[CodeEditor] = set()
        self._preview_editor: CodeEditor | None = None
        self._closed_stack: list[dict] = []
        self._nav_history: list[tuple[str, int, int]] = []
        self._edit_history: list[tuple[str, int, int]] = []
        self._nav_index = -1
        self._nav_suppress = False
        self._definition_to_side = False
        self._breadcrumbs_visible = True
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabBar().setIconSize(QSize(16, 16))
        self.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabBar().customContextMenuRequested.connect(self._show_tab_context_menu)
        self.tabBar().tabBarDoubleClicked.connect(self._on_tab_double_clicked)
        self.tabBar().installEventFilter(self)
        self.tabCloseRequested.connect(self.close_tab)
        self.currentChanged.connect(self._on_current_changed)
        self.currentChanged.connect(lambda _i: self._update_welcome())
        self._build_welcome_overlay()
        self._tab_pointer_light = ChromePointerLight(self.tabBar())

    def _build_welcome_overlay(self) -> None:
        """3D glass start pane shown when no tabs are open."""
        self._motion_enabled = True
        self._welcome = WelcomeHero(self._tokens, self)
        self._welcome.new_file_requested.connect(self.new_file_requested.emit)
        self._welcome.open_file_requested.connect(self.open_file_requested.emit)
        self._welcome.open_folder_requested.connect(self.open_folder_requested.emit)
        self._welcome.command_palette_requested.connect(self.command_palette_requested.emit)
        self._welcome.terminal_requested.connect(self.terminal_requested.emit)
        self._welcome.agent_requested.connect(self.agent_requested.emit)
        self._welcome.file_requested.connect(self.open_file)
        self._welcome.session_requested.connect(self.session_requested.emit)
        self._welcome.hide()
        self._update_welcome()

    def set_recent_files(self, paths: list[str]) -> None:
        """Feed the hero's recent-file chips from the app's recent files list."""
        self._recent_files = list(paths or [])
        welcome = getattr(self, "_welcome", None)
        if welcome is not None and welcome.isVisible():
            welcome.set_recents(self._recent_files)

    def set_recent_sessions(self, sessions: list[tuple[str, str]]) -> None:
        """Feed the hero's recent-session chips from the session store."""
        self._recent_sessions = list(sessions or [])
        welcome = getattr(self, "_welcome", None)
        if welcome is not None and welcome.isVisible():
            welcome.set_recent_sessions(self._recent_sessions)

    def set_motion_enabled(self, enabled: bool) -> None:
        """Start or stop the hero orb and tab-lift animations."""
        self._motion_enabled = bool(enabled)
        bar = self.tabBar()
        if isinstance(bar, _DepthTabBar):
            bar.set_motion_enabled(self._motion_enabled)
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.set_animated(self._motion_enabled)
        rim = getattr(self, "_depth_rim", None)
        if rim is not None:
            rim.set_active_breath(self._motion_enabled and bool(getattr(self, "_active_focus", False)))

    def set_active_focus(self, focused: bool) -> None:
        """Breathe the focus rim gently while this group owns keyboard focus."""
        self._active_focus = bool(focused)
        rim = getattr(self, "_depth_rim", None)
        if rim is not None:
            rim.set_active_breath(self._motion_enabled and self._active_focus)

    def set_ambient_enabled(self, enabled: bool) -> None:
        """Mirror the ambient-background setting on the hero stage."""
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.set_ambient_enabled(enabled)

    def set_depth_scale(self, scale: float) -> None:
        """Forward the Depth Level to the welcome hero's ambient stage."""
        welcome = getattr(self, "_welcome", None)
        if welcome is not None and hasattr(welcome, "set_depth_scale"):
            welcome.set_depth_scale(scale)

    def replay_tab_lift(self) -> None:
        """Replay the active-tab settle and rim pulse after a group transfer."""
        bar = self.tabBar()
        if isinstance(bar, _DepthTabBar):
            bar.trigger_lift()
        if self._motion_enabled and hasattr(self, "_depth_rim"):
            self._depth_rim.pulse()

    def set_zen_focus(self, focused: bool, dim: bool = False) -> None:
        """Hold a steady rim on the active plane and veil non-focused groups."""
        rim = getattr(self, "_depth_rim", None)
        if rim is not None:
            rim.set_rest_level(0.46 if focused else 0.0)
            if focused:
                rim.raise_()
        self._zen_veil = 0.24 if dim and not focused else 0.0
        self._apply_scrim()

    def group_veil(self) -> float:
        return float(self._group_veil)

    def set_group_veil(self, veiled: bool) -> None:
        """Gently veil an unfocused split group so the active pane reads louder."""
        target = 0.06 if veiled else 0.0
        anim = getattr(self, "_veil_anim", None)
        if anim is not None:
            try:
                anim.stop()
            except RuntimeError:
                anim = None
        if not getattr(self, "_motion_enabled", True) or abs(target - self._group_veil) < 0.005:
            self._group_veil = target
            self._apply_scrim()
            return
        anim = QVariantAnimation(self)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(self._group_veil)
        anim.setEndValue(target)
        anim.valueChanged.connect(self._on_group_veil)
        self._veil_anim = anim
        anim.start()

    def _on_group_veil(self, value) -> None:
        self._group_veil = max(0.0, min(0.12, float(value)))
        self._apply_scrim()

    def _apply_scrim(self) -> None:
        scrim = getattr(self, "_focus_scrim", None)
        if scrim is not None:
            scrim.set_dim(min(0.32, self._zen_veil + self._group_veil))

    def _show_drag_ghost(self, index: int, text: str) -> None:
        ghost = getattr(self, "_drag_ghost", None)
        if ghost is None or index < 0:
            return
        ghost.set_text(text)
        rect = self.tabBar().tabRect(index)
        ghost.move(max(4, rect.left()), self.tabBar().height() + 4)
        ghost.wake()

    def _move_drag_ghost(self, x: int, y: int) -> None:
        ghost = getattr(self, "_drag_ghost", None)
        if ghost is None or not ghost.isVisible():
            return
        point = self.tabBar().mapTo(self, QPoint(int(x), int(y)))
        gx = max(4, min(self.width() - ghost.width() - 4, point.x() - ghost.width() // 2 + 12))
        gy = max(self.tabBar().height() + 2, min(self.height() - ghost.height() - 4, point.y() + 18))
        ghost.move(gx, gy)

    def _dissolve_drag_ghost(self) -> None:
        ghost = getattr(self, "_drag_ghost", None)
        if ghost is not None:
            ghost.dissolve()

    def _update_welcome(self) -> None:
        """Show the welcome pane only when the last tab is closed."""
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            was_visible = welcome.isVisible()
            visible = self.count() == 0
            if visible and not was_visible:
                welcome.set_recents(getattr(self, "_recent_files", []))
                welcome.set_recent_sessions(getattr(self, "_recent_sessions", []))
            welcome.setVisible(visible)
            welcome.set_animated(self._motion_enabled and visible)
            welcome.raise_()
            if visible and not was_visible and self._motion_enabled:
                try:
                    from aura.ui.motion import fade_in

                    fade_in(welcome, 220)
                except Exception:
                    pass

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.setGeometry(self.rect())
        rim = getattr(self, "_depth_rim", None)
        if rim is not None:
            rim.setGeometry(self.rect())
        scrim = getattr(self, "_focus_scrim", None)
        if scrim is not None:
            scrim.setGeometry(self.rect())

    def relative_path_for(self, path: str) -> str:
        if self.workspace_root:
            try:
                return Path(path).resolve().relative_to(Path(self.workspace_root).resolve()).as_posix()
            except ValueError:
                pass
        return str(path)

    def set_workspace_root(self, root: str) -> None:
        """Update the breadcrumb base for all open editors."""
        self.workspace_root = root or ""
        for editor in self._editors():
            editor.set_workspace_root(self.workspace_root)
            editor.set_lsp_supervisor(self._lsp_supervisor)

    def set_lsp_supervisor(self, supervisor) -> None:
        self._lsp_supervisor = supervisor
        for editor in self._editors():
            editor.set_lsp_supervisor(supervisor)

    def set_engine_mode(self, mode: str) -> None:
        """Switch new/existing editors between auto, monaco and native."""
        self._engine_mode = (mode or "auto").lower()
        for editor in self._editors():
            editor.set_engine_mode(self._engine_mode)

    def engine_mode(self) -> str:
        return self._engine_mode

    def set_theme(self, tokens: dict, theme_name: str = "") -> None:
        """Apply a theme to all open editors and to editors opened later."""
        self._tokens = tokens
        if theme_name:
            self._theme_name = theme_name
        bar = self.tabBar()
        if hasattr(bar, "set_theme_name"):
            bar.set_theme_name(self._theme_name)
        for editor in self._editors():
            editor.apply_theme(tokens)
        for view in self._diff_tabs.values():
            view.apply_theme(tokens)
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome.apply_theme(tokens, self._theme_name)

    def set_preferences(self, font_family: str, font_size: int, tab_width: int, word_wrap: bool) -> None:
        self._editor_preferences = (font_family, font_size, tab_width, word_wrap)
        for editor in self._editors():
            self._apply_preferences(editor)

    def set_breadcrumbs_visible(self, visible: bool) -> None:
        self._breadcrumbs_visible = bool(visible)
        for editor in self._editors():
            editor.set_breadcrumbs_visible(self._breadcrumbs_visible)

    def set_sticky_scroll(self, enabled: bool) -> None:
        self._sticky_scroll = bool(enabled)
        for editor in self._editors():
            editor.set_sticky_scroll(self._sticky_scroll)

    def set_format_on_save(self, enabled: bool) -> None:
        self._format_on_save = bool(enabled)

    def set_trim_whitespace_on_save(self, enabled: bool) -> None:
        self._trim_whitespace_on_save = bool(enabled)

    def set_insert_final_newline_on_save(self, enabled: bool) -> None:
        self._insert_final_newline_on_save = bool(enabled)

    def set_render_whitespace(self, enabled: bool) -> None:
        self._render_whitespace = bool(enabled)
        for editor in self._editors():
            editor.set_render_whitespace(self._render_whitespace)

    def set_indent_guides(self, enabled: bool) -> None:
        self._indent_guides = bool(enabled)
        for editor in self._editors():
            editor.set_indent_guides(self._indent_guides)

    def set_auto_closing_brackets(self, enabled: bool) -> None:
        self._auto_closing_brackets = bool(enabled)
        for editor in self._editors():
            editor.set_auto_closing_brackets(self._auto_closing_brackets)

    def set_bracket_colorization(self, enabled: bool) -> None:
        self._bracket_colorization = bool(enabled)
        for editor in self._editors():
            editor.set_bracket_colorization(self._bracket_colorization)

    def set_minimap_visible(self, visible: bool) -> None:
        self._minimap_visible = bool(visible)
        for editor in self._editors():
            editor.set_minimap_visible(self._minimap_visible)

    def set_line_numbers_visible(self, visible: bool) -> None:
        self._line_numbers_visible = bool(visible)
        for editor in self._editors():
            editor.set_line_numbers_visible(self._line_numbers_visible)

    def set_rulers(self, enabled: bool) -> None:
        self._rulers = bool(enabled)
        for editor in self._editors():
            editor.set_rulers(self._rulers)

    def rename_in_open_editors(
        self, old_name: str, new_name: str, exclude: CodeEditor | None = None
    ) -> int:
        total = 0
        for editor in self._editors():
            if editor is exclude or old_name not in editor.text():
                continue
            total += editor.rename_symbol_to(old_name, new_name)
        return total

    def set_completion_settings(
        self,
        enabled: bool,
        model: str,
        base_url: str,
        suppressed=None,
        coordinator=None,
    ) -> None:
        """Ghost-text settings for current and future editors (Phase 5)."""
        self._completion_settings = (bool(enabled), model, base_url)
        self._completion_suppressed = suppressed
        self._completion_coordinator = coordinator
        for editor in self._editors():
            editor.configure_completion(
                enabled, model, base_url, suppressed, coordinator=coordinator
            )

    # -- open / create -------------------------------------------------
    def open_file(self, path: str, line: int | None = None, preview: bool = False) -> CodeEditor:
        normalized = str(Path(path).resolve())
        for i in range(self.count()):
            editor = self.widget(i)
            if isinstance(editor, CodeEditor) and editor.path and str(Path(editor.path).resolve()) == normalized:
                self.setCurrentIndex(i)
                if not preview:
                    self.promote_preview(editor)
                if line:
                    editor.goto_line(line)
                self.file_opened.emit(normalized)
                return editor
        replace_index = -1
        replaced = self._preview_editor if preview else None
        if replaced is not None and replaced in self._editors() and not replaced.is_dirty():
            replace_index = self.indexOf(replaced)
        editor = CodeEditor(
            normalized,
            self,
            tokens=self._tokens,
            workspace_root=self.workspace_root,
            engine=self._engine_mode,
        )
        editor.set_lsp_supervisor(self._lsp_supervisor)
        self._apply_preferences(editor)
        self._wire_editor(editor)
        if replace_index >= 0 and replaced is not None:
            self._pinned.discard(replaced)
            replaced._stop_lsp()
            self.removeTab(replace_index)
            replaced.deleteLater()
            index = self.insertTab(replace_index, editor, Path(normalized).name)
        else:
            index = self.addTab(editor, Path(normalized).name)
        if preview:
            self._preview_editor = editor
        self.setTabIcon(index, file_icon(normalized, 16))
        self._update_tab_title(editor)
        self.setCurrentIndex(index)
        self.setTabToolTip(index, normalized)
        self.current_file_changed.emit(normalized)
        self.file_opened.emit(normalized)
        if line:
            editor.goto_line(line)
        self.tabs_changed.emit()
        return editor

    def new_untitled(self) -> CodeEditor:
        editor = CodeEditor(
            None,
            self,
            tokens=self._tokens,
            workspace_root=self.workspace_root,
            engine=self._engine_mode,
        )
        editor.set_lsp_supervisor(self._lsp_supervisor)
        self._apply_preferences(editor)
        self._wire_editor(editor)
        index = self.addTab(editor, "Untitled")
        self.setTabIcon(index, file_icon("Untitled", 16))
        self.setCurrentIndex(index)
        self.tabs_changed.emit()
        return editor

    # -- markdown preview ---------------------------------------------
    def open_markdown_preview(
        self, path: str | None = None, text: str | None = None
    ) -> QTextBrowser | None:
        editor = self.current_editor()
        target = path or (editor.path if editor is not None else None)
        if not target:
            current = self.currentWidget()
            for preview_path, view in self._markdown_previews.items():
                if view is current:
                    target = preview_path
                    editor = self.editor_for_path(preview_path)
                    break
        if not target:
            return None
        normalized = str(Path(target).resolve())
        if text is not None:
            source = text
        elif editor is not None and editor.path and str(Path(editor.path).resolve()) == normalized:
            source = editor.text()
        else:
            try:
                source = Path(normalized).read_text(encoding="utf-8", errors="replace")
            except OSError:
                source = ""
        existing = self._markdown_previews.get(normalized)
        if existing is not None and self.indexOf(existing) >= 0:
            existing.setMarkdown(source)
            self.setCurrentIndex(self.indexOf(existing))
            return existing
        view = QTextBrowser(self)
        view.setObjectName("markdownPreview")
        view.setOpenExternalLinks(True)
        view.setMarkdown(source)
        index = self.addTab(view, f"Preview {Path(normalized).name}")
        self.setTabIcon(index, file_icon(normalized, 16))
        self.setTabToolTip(index, f"Markdown Preview: {normalized}")
        self._markdown_previews[normalized] = view
        self.setCurrentIndex(index)
        self.tabs_changed.emit()
        return view

    def _refresh_markdown_preview(self, editor: CodeEditor) -> None:
        if not editor.path:
            return
        normalized = str(Path(editor.path).resolve())
        view = self._markdown_previews.get(normalized)
        if view is not None and self.indexOf(view) >= 0:
            view.setMarkdown(editor.text())

    # -- diff tabs -----------------------------------------------------
    def open_diff(self, key: str, title: str, diff_text: str, icon_path: str = "") -> QPlainTextEdit:
        """Open (or focus) a read-only unified-diff tab, e.g. from the Git panel."""
        for existing_key, view in list(self._diff_tabs.items()):
            if self.indexOf(view) < 0:
                del self._diff_tabs[existing_key]
            elif existing_key == key:
                view.setPlainText(diff_text)
                self.setCurrentIndex(self.indexOf(view))
                return view
        view = _DiffTabView(self._tokens)
        view.file_path = icon_path
        view.setObjectName("editorDiffView")
        view.apply_theme(self._tokens)
        view.setPlainText(diff_text)
        view.open_file_requested.connect(self.diff_file_open_requested.emit)
        index = self.addTab(view, title)
        icon = file_icon(icon_path or title)
        if not icon.isNull():
            self.setTabIcon(index, icon)
        self.setTabToolTip(index, title)
        self._diff_tabs[key] = view
        self.setCurrentIndex(index)
        self.tabs_changed.emit()
        return view

    @staticmethod
    def _diff_stylesheet(tokens: dict) -> str:
        return (
            f"QPlainTextEdit {{ background:{tokens.get('editor_bg', '#1e1e1e')}; "
            f"color:{tokens.get('text', '#ddd')}; border:none; padding:8px 10px; }}"
        )

    def _wire_editor(self, editor: CodeEditor) -> None:
        editor.text_changed.connect(lambda e=editor: self._update_tab_title(e))
        editor.text_changed.connect(lambda _e=None: self.editor_text_changed.emit())
        editor.cursor_position_changed.connect(self.cursor_position_changed.emit)
        editor.ai_action_requested.connect(self.ai_action_requested.emit)
        editor.inline_edit_requested.connect(self.inline_edit_requested.emit)
        editor.definition_reached.connect(self._on_definition_reached)
        editor.save_requested.connect(lambda e=editor: self.save_editor(e))
        editor.save_as_requested.connect(lambda e=editor: self.save_editor_as(e))
        editor.engine_fallback.connect(self.editor_fallback.emit)
        editor.breakpoint_toggled.connect(self.breakpoint_toggled.emit)
        editor.file_activated.connect(self.open_file)
        editor.files_dropped.connect(self._open_dropped_files)
        editor.text_changed.connect(lambda e=editor: self._promote_dirty_preview(e))
        editor.text_changed.connect(lambda e=editor: self._refresh_markdown_preview(e))
        editor.text_changed.connect(lambda e=editor: self._record_edit_location(e))

    def _open_dropped_files(self, paths: list) -> None:
        for path in paths or []:
            if path and Path(path).is_file():
                self.open_file(str(path))

    def is_preview(self, editor: CodeEditor | None) -> bool:
        return editor is not None and editor is self._preview_editor

    def promote_preview(self, editor: CodeEditor | None = None) -> None:
        """Turn a preview tab into a regular (permanent) tab."""
        target = editor if editor is not None else self._preview_editor
        if target is not None and target is self._preview_editor:
            self._preview_editor = None
            self._update_tab_title(target)

    def _promote_dirty_preview(self, editor: CodeEditor) -> None:
        if editor is self._preview_editor and editor.is_dirty():
            self.promote_preview(editor)

    def _on_tab_double_clicked(self, index: int) -> None:
        widget = self.widget(index)
        if isinstance(widget, CodeEditor):
            self.promote_preview(widget)

    def set_tab_pinned(self, editor: CodeEditor, pinned: bool = True) -> None:
        if pinned:
            self.promote_preview(editor)
            self._pinned.add(editor)
        else:
            self._pinned.discard(editor)
        self._update_tab_title(editor)

    def pinned_paths(self) -> list[str]:
        return [e.path for e in self._pinned if e.path]

    def _show_tab_context_menu(self, pos) -> None:
        index = self.tabBar().tabAt(pos)
        menu = QMenu(self)
        if index >= 0:
            widget = self.widget(index)
            editor = widget if isinstance(widget, CodeEditor) else None
            if editor is not None:
                pinned = editor in self._pinned
                menu.addAction(
                    "Unpin Tab" if pinned else "Pin Tab",
                    lambda e=editor: self.set_tab_pinned(e, not pinned),
                )
                menu.addSeparator()
                menu.addAction("Save", lambda e=editor: self.save_editor(e))
                menu.addAction("Save As…", lambda e=editor: self.save_editor_as(e))
                menu.addAction("Open to Side", lambda e=editor: self.split_requested.emit(e.path or ""))
                if editor.path:
                    menu.addAction(
                        "Copy Path",
                        lambda p=editor.path: QApplication.clipboard().setText(str(p)),
                    )
                    menu.addAction(
                        "Copy Relative Path",
                        lambda p=editor.path: QApplication.clipboard().setText(self.relative_path_for(str(p))),
                    )
                    menu.addAction(
                        "Reveal in Explorer",
                        lambda p=editor.path: self.reveal_requested.emit(str(p)),
                    )
                menu.addSeparator()
                menu.addAction("Close", lambda i=index: self.close_tab(i))
                menu.addAction("Close Others", lambda e=editor: self.close_others(e))
                menu.addAction("Close Tabs to the Left", lambda i=index: self.close_to_left(i))
                menu.addAction("Close Tabs to the Right", lambda i=index: self.close_to_right(i))
                menu.addAction("Close Saved", self.close_saved)
                menu.addAction("Close All", lambda: self.close_all(force=True))
                if editor.path:
                    menu.addSeparator()
                    menu.addAction(
                        "Compare with Saved",
                        lambda e=editor: self.compare_with_saved(e),
                    )
                    menu.addAction("Revert File", lambda e=editor: self.revert_editor(e))
            else:
                menu.addAction("Close", lambda i=index: self.close_tab(i))
                menu.addSeparator()
                menu.addAction("Close All", lambda: self.close_all(force=True))
        if self._closed_stack:
            menu.addSeparator()
            menu.addAction("Reopen Closed Tab", self.reopen_closed_tab)
        if menu.actions():
            menu.exec(self.tabBar().mapToGlobal(pos))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if (
            obj is self.tabBar()
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.MiddleButton
        ):
            point = event.position().toPoint() if hasattr(event, "position") else event.pos()
            index = self.tabBar().tabAt(point)
            if index >= 0:
                self.close_tab(index)
                return True
        return super().eventFilter(obj, event)

    def close_to_right(self, index: int) -> int:
        """Close clean tabs to the right of ``index`` (pinned tabs stay)."""
        before = self.count()
        for i in range(self.count() - 1, index, -1):
            widget = self.widget(i)
            if isinstance(widget, CodeEditor) and widget in self._pinned:
                continue
            self.close_tab(i)
        return before - self.count()

    def close_to_left(self, index: int) -> int:
        """Close clean tabs to the left of ``index`` (pinned tabs stay)."""
        before = self.count()
        for i in range(min(index, self.count()) - 1, -1, -1):
            widget = self.widget(i)
            if isinstance(widget, CodeEditor) and widget in self._pinned:
                continue
            self.close_tab(i)
        return before - self.count()

    def close_saved(self) -> int:
        """Close every clean, unpinned editor tab (VS Code Close Saved)."""
        closed = 0
        for i in reversed(range(self.count())):
            widget = self.widget(i)
            if not isinstance(widget, CodeEditor):
                continue
            if widget.is_dirty() or widget in self._pinned:
                continue
            before = self.count()
            self.close_tab(i, force=True)
            if self.count() < before:
                closed += 1
        return closed

    def compare_with_saved(self, editor: CodeEditor | None = None) -> bool:
        """Open a diff tab between the editor buffer and the file on disk."""
        import difflib

        editor = editor or self.current_editor()
        if editor is None or not editor.path:
            return False
        try:
            disk = Path(editor.path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        name = Path(editor.path).name
        diff = "".join(
            difflib.unified_diff(
                disk.splitlines(keepends=True),
                editor.text().splitlines(keepends=True),
                fromfile=f"Saved/{name}",
                tofile=f"Working Copy/{name}",
            )
        )
        if not diff:
            diff = f"No differences between {name} and the saved file.\n"
        dirty = "dirty" if editor.is_dirty() else "clean"
        self.open_diff(
            f"compare:{editor.path}:{dirty}",
            f"{name} (Compare)",
            diff,
            icon_path=editor.path,
        )
        return True

    def revert_editor(self, editor: CodeEditor | None = None) -> bool:
        """Reload an editor from disk, discarding unsaved changes."""
        editor = editor or self.current_editor()
        if editor is None or not editor.path:
            return False
        if editor.is_dirty():
            res = QMessageBox.question(
                self,
                "Revert File",
                f"Discard unsaved changes to {Path(editor.path).name}?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if res != QMessageBox.StandardButton.Discard:
                return False
        try:
            text = Path(editor.path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        editor.set_text(text)
        self._update_tab_title(editor)
        return True

    def close_others(self, keep: CodeEditor) -> None:
        for i in reversed(range(self.count())):
            if self.widget(i) is not keep:
                self.close_tab(i, force=True)


    def reopen_closed_tab(self) -> CodeEditor | None:
        while self._closed_stack:
            record = self._closed_stack.pop()
            path = str(record.get("path") or "")
            if path:
                if not Path(path).is_file():
                    continue
                editor = self.open_file(path)
                if record.get("dirty") and record.get("text"):
                    editor.set_text(str(record["text"]))
                    editor._dirty = True  # noqa: SLF001
                    self._update_tab_title(editor)
                cursor = record.get("cursor") or {}
                if cursor:
                    editor.goto_line(int(cursor.get("line", 1)), int(cursor.get("column", 1)))
            else:
                editor = self.new_untitled()
                if record.get("text"):
                    editor.set_text(str(record["text"]))
            if record.get("pinned"):
                self._pinned.add(editor)
                self._update_tab_title(editor)
            return editor
        return None

    # -- controlled cross-file edits (Monaco rename/code actions) --------
    def apply_edits_to_path(self, path: str, edits: list[dict]) -> bool:
        """Apply edits to an open document or a file inside the workspace."""
        from aura.core.editor_ai_api import apply_edits_to_text

        if not path or not edits:
            return False
        target = str(Path(path).resolve())
        editor = self.editor_for_path(target)
        if editor is not None:
            return editor.apply_edits(edits) > 0
        if self.workspace_root:
            try:
                Path(target).resolve().relative_to(Path(self.workspace_root).resolve())
            except ValueError:
                return False
        try:
            text = Path(target).read_text(encoding="utf-8", errors="replace")
            new_text = apply_edits_to_text(text, edits)
            Path(target).write_text(new_text, encoding="utf-8")
            self.file_saved.emit(target)
            return True
        except OSError:
            return False

    # -- session restoration ---------------------------------------------
    @staticmethod
    def _session_file():
        try:
            from aura.core.config import data_dir

            return data_dir() / "editor_session.json"
        except Exception:
            return None

    def session_snapshot(self) -> dict:
        active = self.current_editor()
        return {
            "paths": [e.path for e in self._editors() if e.path],
            "active": str(active.path) if active is not None and active.path else "",
            "pinned": self.pinned_paths(),
            "cursors": {
                str(e.path): e.get_cursor_position()
                for e in self._editors()
                if e.path
            },
            "untitled": [
                {"text": e.text()}
                for e in self._editors()
                if not e.path and e.text()
            ],
            "split_paths": [
                e.path for e in self._editors() if e.path and e in self._pinned
            ],
        }

    def save_session(self) -> None:
        self.save_group_sessions([self])

    @classmethod
    def save_group_sessions(cls, groups, *, active_group=None) -> None:
        path = cls._session_file()
        if path is None:
            return
        import json

        groups = [group for group in groups if group is not None]
        if not groups:
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not isinstance(data, dict):
                data = {}
            key = next(
                (str(group.workspace_root) for group in groups if group.workspace_root),
                "",
            )
            snapshot = {
                "paths": [],
                "active": "",
                "pinned": [],
                "cursors": {},
                "untitled": [],
                "split_paths": [],
            }
            seen_paths: set[str] = set()
            seen_pinned: set[str] = set()
            for group in groups:
                part = group.session_snapshot()
                for item in part.get("paths") or []:
                    if item and item not in seen_paths:
                        seen_paths.add(item)
                        snapshot["paths"].append(item)
                for item in part.get("pinned") or []:
                    if item and item not in seen_pinned:
                        seen_pinned.add(item)
                        snapshot["pinned"].append(item)
                snapshot["cursors"].update(part.get("cursors") or {})
                snapshot["untitled"].extend(part.get("untitled") or [])
                if not snapshot["active"] and part.get("active"):
                    snapshot["active"] = str(part["active"])
            if active_group is not None and active_group in groups:
                current = active_group.current_editor()
                if current is not None and current.path:
                    snapshot["active"] = str(current.path)
            snapshot["split_paths"] = list(snapshot["pinned"])
            if not snapshot["paths"] and not snapshot["untitled"]:
                data.pop(key, None)
            else:
                data[key] = snapshot
            data = dict(list(data.items())[-20:])
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            tmp.replace(path)
        except Exception:
            pass

    def restore_session(self, workspace_root: str = "", *, max_files: int = 24) -> int:
        """Restore the saved tabs for ``workspace_root`` into an empty group."""
        if self.count() > 0:
            return 0
        root = str(workspace_root or self.workspace_root or "")
        if root:
            self.workspace_root = root
        path = self._session_file()
        if path is None or not path.exists():
            return 0
        import json

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return 0
        snapshot = data.get(self.workspace_root) if isinstance(data, dict) else None
        if not isinstance(snapshot, dict):
            return 0
        restored = 0
        pinned = {str(p) for p in snapshot.get("pinned") or []}
        cursors = snapshot.get("cursors") if isinstance(snapshot.get("cursors"), dict) else {}
        for raw in list(snapshot.get("paths") or [])[:max_files]:
            target = Path(str(raw))
            if not target.is_file():
                continue
            try:
                editor = self.open_file(str(target))
            except Exception:
                continue
            if str(target) in pinned:
                self._pinned.add(editor)
                self._update_tab_title(editor)
            cursor = cursors.get(str(raw)) if isinstance(cursors, dict) else None
            if isinstance(cursor, dict):
                editor.goto_line(int(cursor.get("line", 1)), int(cursor.get("column", 1)))
            restored += 1
        for item in list(snapshot.get("untitled") or [])[:5]:
            if isinstance(item, dict) and item.get("text"):
                editor = self.new_untitled()
                editor.set_text(str(item["text"]))
                restored += 1
        active = str(snapshot.get("active") or "")
        if active:
            editor = self.editor_for_path(active)
            if editor is not None:
                self.setCurrentWidget(editor)
        return restored

    def restore_last_session(self, workspace_root: str = "") -> int:
        return self.restore_session(workspace_root)

    def _apply_preferences(self, editor: CodeEditor) -> None:
        editor.set_render_whitespace(self._render_whitespace)
        editor.set_rulers(self._rulers)
        editor.set_indent_guides(self._indent_guides)
        editor.set_auto_closing_brackets(self._auto_closing_brackets)
        editor.set_bracket_colorization(self._bracket_colorization, rehighlight=False)
        editor.set_minimap_visible(self._minimap_visible)
        editor.set_line_numbers_visible(self._line_numbers_visible)
        family, size, tab_width, word_wrap = self._editor_preferences
        editor.set_font(family, size, rehighlight=False)
        editor.refresh_highlight()
        editor.set_tab_width(tab_width)
        editor.set_word_wrap(word_wrap)
        editor.set_sticky_scroll(self._sticky_scroll)
        editor.set_breadcrumbs_visible(self._breadcrumbs_visible)
        if self._completion_settings is not None:
            enabled, model, base_url = self._completion_settings
            editor.configure_completion(
                enabled,
                model,
                base_url,
                self._completion_suppressed,
                coordinator=self._completion_coordinator,
            )

    # -- lookup --------------------------------------------------------
    def current_editor(self) -> CodeEditor | None:
        widget = self.currentWidget()
        return widget if isinstance(widget, CodeEditor) else None

    def editor_for_path(self, path: str) -> CodeEditor | None:
        target = str(Path(path).resolve())
        for i in range(self.count()):
            editor = self.widget(i)
            if isinstance(editor, CodeEditor) and editor.path and str(Path(editor.path).resolve()) == target:
                return editor
        return None

    def open_paths(self) -> list[str]:
        return [e.path for e in self._editors() if e.path]

    def _editors(self) -> list[CodeEditor]:
        return [self.widget(i) for i in range(self.count()) if isinstance(self.widget(i), CodeEditor)]

    def workspace_diagnostics(self, *, limit: int = 40) -> list[dict]:
        """Aggregate LSP diagnostics across all open editors.

        Returns dicts with ``path``, 1-based ``line``/``column``, ``severity``
        (LSP: 1=error, 2=warning, 3=info, 4=hint), ``message`` and ``source``.
        Errors sort before warnings/infos.
        """
        out: list[dict] = []
        for editor in self._editors():
            path = editor.path or ""
            for diag in editor.lsp_diagnostics():
                out.append({"path": path, **diag})
        out.sort(key=lambda d: (d["severity"] != 1, d["path"], d["line"]))
        return out[:limit]

    def workspace_diagnostics_text(self, *, limit: int = 40, max_chars: int = 4000) -> str:
        """Render aggregated LSP diagnostics as compact text for prompts."""
        rows = self.workspace_diagnostics(limit=limit)
        if not rows:
            return ""
        sev_names = {1: "error", 2: "warning", 3: "info", 4: "hint"}
        lines = [
            f"{r['path']}:{r['line']}:{r['column']} "
            f"{sev_names.get(r['severity'], 'info')}: {r['message']}"
            for r in rows
        ]
        text = "\n".join(lines)
        return text[:max_chars]

    # -- close / save --------------------------------------------------
    def _play_tab_close_ghost(self, index: int) -> None:
        bar = self.tabBar()
        if isinstance(bar, _DepthTabBar) and 0 <= index < bar.count():
            bar.play_tab_close(bar.tabRect(index))

    def close_tab(self, index: int, *, force: bool = False) -> None:
        widget = self.widget(index)
        if not isinstance(widget, CodeEditor):
            # Non-editor tabs (e.g. git diff views) close without prompts.
            for key, view in list(self._diff_tabs.items()):
                if view is widget:
                    del self._diff_tabs[key]
            self._play_tab_close_ghost(index)
            self.removeTab(index)
            widget.deleteLater()
            return
        editor = widget
        if editor in self._pinned and not force:
            self._update_tab_title(editor)
            return
        if editor.is_dirty() and not force:
            name = Path(editor.path).name if editor.path else "Untitled"
            res = QMessageBox.question(
                self,
                "Unsaved Changes",
                f"Save changes to {name}?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if res == QMessageBox.StandardButton.Cancel:
                return
            if res == QMessageBox.StandardButton.Save and not self.save_editor(editor):
                return
        path = editor.path
        self._closed_stack.append(
            {
                "path": path,
                "text": editor.text() if (path is None or editor.is_dirty()) else "",
                "dirty": editor.is_dirty(),
                "pinned": editor in self._pinned,
                "cursor": editor.get_cursor_position(),
            }
        )
        if len(self._closed_stack) > 24:
            self._closed_stack = self._closed_stack[-24:]
        self._pinned.discard(editor)
        if editor is self._preview_editor:
            self._preview_editor = None
        self._play_tab_close_ghost(index)
        self.removeTab(index)
        self._sync_preview_tabs()
        editor._stop_lsp()
        editor.deleteLater()
        if path:
            self.file_closed.emit(path)
        self.tabs_changed.emit()

    def close_all(self, force: bool = True) -> bool:
        for i in reversed(range(self.count())):
            before = self.count()
            self.close_tab(i, force=force)
            if self.count() == before:
                return False  # user cancelled
        return True

    def save_editor(self, editor: CodeEditor | None = None, *, format_code: bool = True) -> bool:
        editor = editor or self.current_editor()
        if editor is None:
            return False
        if not editor.path:
            return self.save_editor_as(editor)
        if self._trim_whitespace_on_save:
            try:
                editor.trim_trailing_whitespace()
            except Exception:
                pass
        if self._format_on_save and format_code:
            try:
                editor.format_document()
            except Exception:
                pass
        if self._insert_final_newline_on_save:
            try:
                editor.ensure_final_newline()
            except Exception:
                pass
        try:
            path = editor.save()
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return False
        self._update_tab_title(editor)
        self.replay_save_pulse()
        self.file_saved.emit(path)
        return True

    def replay_save_pulse(self) -> None:
        """One-shot rim pulse confirming a successful save."""
        rim = getattr(self, "_depth_rim", None)
        if rim is not None and getattr(self, "_motion_enabled", True):
            rim.pulse()

    def save_editor_as(self, editor: CodeEditor | None = None) -> bool:
        editor = editor or self.current_editor()
        if editor is None:
            return False
        start = editor.path or str(Path.home())
        path, _ = QFileDialog.getSaveFileName(self, "Save File As", start)
        if not path:
            return False
        if self._trim_whitespace_on_save:
            try:
                editor.trim_trailing_whitespace()
            except Exception:
                pass
        if self._format_on_save:
            try:
                editor.format_document()
            except Exception:
                pass
        if self._insert_final_newline_on_save:
            try:
                editor.ensure_final_newline()
            except Exception:
                pass
        try:
            saved = editor.save(path)
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return False
        self._update_tab_title(editor)
        self.replay_save_pulse()
        self.file_saved.emit(saved)
        return True

    def save_all(self) -> None:
        for editor in self._editors():
            if editor.is_dirty():
                self.save_editor(editor)

    def _on_definition_reached(self, path: str, line: int, column: int) -> None:
        """Jump to a definition: open the target file at the given location."""
        if self._definition_to_side:
            self._definition_to_side = False
            self.definition_side_requested.emit(path, line)
            return
        self.open_file(path, line)

    def goto_definition_side(self) -> bool:
        """Resolve the definition under the caret and ask for a side-by-side open."""
        editor = self.current_editor()
        if editor is None or not editor.path:
            return False
        cursor = editor.get_cursor_position()
        self._definition_to_side = True
        try:
            editor.goto_definition(int(cursor.get("line", 1)), int(cursor.get("column", 1)))
        finally:
            self._definition_to_side = False
        return True

    # -- external changes ----------------------------------------------
    def handle_external_change(self, path: str) -> None:
        """Reload a tab if the file changed on disk and the buffer is clean."""
        editor = self.editor_for_path(path)
        if editor is not None:
            editor.reload_from_disk()

    def handle_external_delete(self, path: str) -> None:
        editor = self.editor_for_path(path)
        if editor is None:
            return
        if editor.is_dirty():
            res = QMessageBox.question(
                self,
                "File Deleted",
                f"{Path(path).name} was deleted outside the editor. Close its unsaved tab?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        index = self.indexOf(editor)
        self.removeTab(index)
        editor.deleteLater()
        self.tabs_changed.emit()

    # -- internals -----------------------------------------------------
    def _update_tab_title(self, editor: CodeEditor) -> None:
        index = self.indexOf(editor)
        if index < 0:
            return
        name = Path(editor.path).name if editor.path else "Untitled"
        if editor.is_dirty():
            name = f"● {name}"
        if editor in self._pinned:
            name = f"📌 {name}"
        self.setTabText(index, name)
        self._sync_preview_tabs()
        text_key = "text_muted" if editor is self._preview_editor else "text"
        color = self._tokens.get(text_key)
        if color:
            self.tabBar().setTabTextColor(index, QColor(str(color)))
        if editor.path:
            tooltip = editor.path
            if editor in self._pinned:
                tooltip += "\nPinned tab"
            if editor is self._preview_editor:
                tooltip += "\nPreview tab"
            self.setTabToolTip(index, tooltip)

    def _sync_preview_tabs(self) -> None:
        """Mirror the preview tab index onto the depth tab bar."""
        bar = self.tabBar()
        if not isinstance(bar, _DepthTabBar):
            return
        indices: set[int] = set()
        if self._preview_editor is not None:
            preview_index = self.indexOf(self._preview_editor)
            if preview_index >= 0:
                indices.add(preview_index)
        bar.set_preview_indices(indices)

    def _on_current_changed(self, index: int) -> None:
        bar = self.tabBar()
        if isinstance(bar, _DepthTabBar):
            self._sync_preview_tabs()
        if index >= 0 and isinstance(bar, _DepthTabBar):
            bar.trigger_lift()
        editor = self.widget(index)
        if isinstance(editor, CodeEditor):
            if editor.path:
                self.current_file_changed.emit(editor.path)
            cursor = editor.get_cursor_position()
            self.cursor_position_changed.emit(int(cursor.get("line", 1)), int(cursor.get("column", 1)))
            self._record_navigation(editor)
        self.tabs_changed.emit()

    # -- navigation history (VS Code Go > Back / Forward) ----------------
    def _record_navigation(self, editor: CodeEditor) -> None:
        if self._nav_suppress or not editor or not editor.path:
            return
        cursor = editor.get_cursor_position()
        entry = (
            str(Path(editor.path).resolve()),
            int(cursor.get("line", 1)),
            int(cursor.get("column", 1)),
        )
        if 0 <= self._nav_index < len(self._nav_history):
            if self._nav_history[self._nav_index][0] == entry[0]:
                self._nav_history[self._nav_index] = entry
                return
        del self._nav_history[self._nav_index + 1 :]
        self._nav_history.append(entry)
        if len(self._nav_history) > 50:
            self._nav_history = self._nav_history[-50:]
        self._nav_index = len(self._nav_history) - 1

    def _record_edit_location(self, editor: CodeEditor) -> None:
        if not editor or not editor.path:
            return
        cursor = editor.get_cursor_position()
        entry = (
            str(Path(editor.path).resolve()),
            int(cursor.get("line", 1)),
            int(cursor.get("column", 1)),
        )
        if self._edit_history:
            last = self._edit_history[-1]
            if last[0] == entry[0] and last[1] == entry[1]:
                self._edit_history[-1] = entry
                return
        self._edit_history.append(entry)
        if len(self._edit_history) > 50:
            self._edit_history = self._edit_history[-50:]

    def go_to_last_edit_location(self) -> bool:
        """Jump back to the most recent edit that is not under the cursor."""
        current = self.current_editor()
        here: tuple[str, int] | None = None
        if current is not None and current.path:
            cursor = current.get_cursor_position()
            here = (str(Path(current.path).resolve()), int(cursor.get("line", 1)))
        while self._edit_history:
            path, line, column = self._edit_history.pop()
            if here is not None and (path, line) == here:
                continue
            if self.editor_for_path(path) is None and not Path(path).is_file():
                continue
            self._nav_suppress = True
            try:
                editor = self.open_file(path, line)
                editor.goto_line(line, column)
            finally:
                self._nav_suppress = False
            return True
        return False

    def go_back(self) -> bool:
        return self._navigate(-1)

    def go_forward(self) -> bool:
        return self._navigate(1)

    def _navigate(self, step: int) -> bool:
        target = self._nav_index + step
        while 0 <= target < len(self._nav_history):
            path, line, column = self._nav_history[target]
            if self.editor_for_path(path) is not None or Path(path).is_file():
                self._nav_index = target
                self._nav_suppress = True
                try:
                    editor = self.open_file(path, line)
                    editor.goto_line(line, column)
                finally:
                    self._nav_suppress = False
                self._nav_history[target] = (path, line, column)
                return True
            target += step
        return False

    def go_to_line(self, line: int | None = None) -> bool:
        editor = self.current_editor()
        if editor is None:
            return False
        if line is None:
            from aura.ui.qt import QInputDialog

            total = max(1, editor.editor.blockCount())
            line, ok = QInputDialog.getInt(
                self, "Go to Line", f"Line number (1 - {total}):", 1, 1, total, 1
            )
            if not ok:
                return False
        editor.goto_line(int(line))
        return True
