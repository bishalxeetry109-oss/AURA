"""Density-map minimap widget for the code editor."""
from __future__ import annotations

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPlainTextEdit,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    QWidget,
)

_MINIMAP_DEBOUNCE_MS = 160


class CodeMinimap(QWidget):
    """VS Code-style minimap: a density map that always fits the dock height.

    The document is bucketed into one screen row per pixel (or 3 px rows for a
    short document), drawing each row's content width in a muted tone. A
    translucent viewport rectangle tracks the editor scroll position, and the
    widget supports click-to-jump, drag-to-scroll and wheel scrolling.
    """

    def __init__(self, editor: QPlainTextEdit, tokens: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("codeMinimap")
        self._editor = editor
        self._tokens = tokens
        self._pixmap: QPixmap | None = None
        self._cache_key: tuple | None = None
        self._markers: list[tuple[int, int]] = []
        self._hover = False
        self._dragging = False
        self._drag_start_y = 0.0
        self._drag_start_value = 0.0
        self._ripple_pos = QPointF()
        self._ripple_t = 1.0
        self._ripple_anim = QVariantAnimation(self)
        self._ripple_anim.setDuration(340)
        self._ripple_anim.setStartValue(0.0)
        self._ripple_anim.setEndValue(1.0)
        self._ripple_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._ripple_anim.valueChanged.connect(self._on_ripple_value)
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(_MINIMAP_DEBOUNCE_MS)
        self._render_timer.timeout.connect(self._flush_render)
        self.setFixedWidth(84)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        sb = editor.verticalScrollBar()
        sb.valueChanged.connect(lambda _v: self.update())
        editor.textChanged.connect(self._on_text_changed)
        self._invalidate()

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        self._invalidate()

    def set_markers(self, markers) -> None:
        """Problem markers as (line, severity) pairs, 1 = error … 4 = hint."""
        self._markers = []
        for marker in markers or []:
            try:
                line, severity = marker
                self._markers.append((int(line), int(severity)))
            except (TypeError, ValueError):
                continue
        self.update()

    def _invalidate(self) -> None:
        self._render_timer.stop()
        self._cache_key = None
        self.update()

    def _on_text_changed(self) -> None:
        """Coalesce per-keystroke edits into one density-map rebuild."""
        self._render_timer.start()

    def _flush_render(self) -> None:
        self._cache_key = None
        self.update()

    def _render(self, height: int) -> QPixmap:
        doc = self._editor.document()
        texts: list[str] = []
        block = doc.begin()
        while block.isValid():
            texts.append(block.text())
            block = block.next()
        lines = max(len(texts), 1)
        w = max(self.width() - 8, 10)
        # Short documents keep a readable 3 px rhythm; long documents are
        # bucketed into one row per pixel so the whole file always fits.
        if lines <= height // 3:
            row_h, bucket, rows = 3, 1.0, lines
        else:
            rows = max(height, 1)
            row_h = 1
            bucket = lines / rows
        pm = QPixmap(w, max(rows * row_h, 1))
        pm.fill(QColor(str(self._tokens.get("editor_bg", "#121316"))))
        painter = QPainter(pm)
        base = QColor(str(self._tokens.get("text_muted", "#989aa3")))
        base.setAlpha(96)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(base)
        char_w = max(w / 100.0, 0.5)
        if bucket <= 1.0:
            for row, raw in enumerate(texts):
                text = raw.rstrip()
                if not text:
                    continue
                indent = len(text) - len(text.lstrip())
                left = min(indent * char_w, w - 2)
                width = max(min((len(text) - indent) * char_w, w - left), 1.5)
                painter.drawRect(QRectF(left, row * row_h + 1, width, max(row_h - 1, 1)))
        else:
            for row in range(rows):
                start = int(row * bucket)
                end = min(int((row + 1) * bucket) + 1, lines)
                left_sum = 0
                width_sum = 0
                count = 0
                for line_no in range(start, min(end, lines)):
                    text = texts[line_no].rstrip()
                    if text:
                        indent = len(text) - len(text.lstrip())
                        left_sum += indent
                        width_sum += max(len(text) - indent, 1)
                        count += 1
                if count:
                    left = min((left_sum / count) * char_w, w - 2)
                    width = max(min((width_sum / count) * char_w, w - left), 1.5)
                    painter.drawRect(QRectF(left, row, width, 1))
        painter.end()
        return pm

    def _viewport_rect(self) -> QRectF:
        sb = self._editor.verticalScrollBar()
        h = max(self.height(), 1)
        if sb.maximum() <= 0:
            return QRectF(2, 0, max(self.width() - 4, 1), h)
        total = sb.maximum() + sb.pageStep()
        top = sb.value() / total * h
        vp_h = max(sb.pageStep() / total * h, 6.0)
        top = min(top, max(h - vp_h, 0.0))
        return QRectF(2, top, max(self.width() - 4, 1), vp_h)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens
        bg = QColor(str(tokens.get("editor_bg", "#121316")))
        height = max(self.height(), 1)
        # Soft vertical glass wash instead of a flat fill.
        wash = QLinearGradient(0.0, 0.0, 0.0, float(height))
        wash.setColorAt(0.0, bg.lighter(116))
        wash.setColorAt(0.5, bg)
        wash.setColorAt(1.0, bg.darker(108))
        painter.fillRect(self.rect(), wash)
        # While typing, keep showing the cached map so keystrokes never pay for
        # a full document rebuild; the debounce timer refreshes it once idle.
        if self._render_timer.isActive():
            key = self._cache_key
        else:
            key = (self._editor.document().revision(), self.width(), height)
        if self._cache_key != key or self._pixmap is None or self._pixmap.isNull():
            try:
                self._pixmap = self._render(height)
                self._cache_key = key
            except Exception:
                self._pixmap = None
        if self._pixmap is not None:
            painter.drawPixmap(4, 0, self._pixmap)
        # Dissolve the density map into the chrome at both ends.
        band = min(22.0, float(height) * 0.14)
        if band > 1.0:
            top = QLinearGradient(0.0, 0.0, 0.0, band)
            top.setColorAt(0.0, QColor(bg.red(), bg.green(), bg.blue(), 210))
            top.setColorAt(1.0, QColor(bg.red(), bg.green(), bg.blue(), 0))
            painter.fillRect(QRectF(4.0, 0.0, self.width() - 8.0, band), top)
            low = QLinearGradient(0.0, float(height) - band, 0.0, float(height))
            low.setColorAt(0.0, QColor(bg.red(), bg.green(), bg.blue(), 0))
            low.setColorAt(1.0, QColor(bg.red(), bg.green(), bg.blue(), 210))
            painter.fillRect(QRectF(4.0, float(height) - band, self.width() - 8.0, band), low)
        self._paint_markers(painter)

        vp = self._viewport_rect()
        active = self._hover or self._dragging
        accent = QColor(str(tokens.get("accent", "#6c94f5")))
        if active:
            glow = QColor(accent)
            glow.setAlpha(48)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(glow, 3.0))
            painter.drawRoundedRect(vp.adjusted(-1.0, -1.0, 1.0, 1.0), 4.0, 4.0)
        thumb = QPainterPath()
        thumb.addRoundedRect(vp, 3.5, 3.5)
        fill = QLinearGradient(vp.topLeft(), vp.bottomLeft())
        top_c = QColor(accent)
        top_c.setAlpha(64 if active else 42)
        bottom_c = QColor(accent)
        bottom_c.setAlpha(24 if active else 14)
        fill.setColorAt(0.0, top_c)
        fill.setColorAt(1.0, bottom_c)
        painter.fillPath(thumb, fill)
        border = QColor(str(tokens.get("accent" if active else "border_strong", "#363a41")))
        border.setAlpha(196 if active else 140)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(thumb)
        lip = QColor(255, 255, 255, 76 if active else 44)
        painter.setPen(QPen(lip, 1.0))
        painter.drawLine(
            QPointF(vp.left() + 3.0, vp.top() + 1.0),
            QPointF(vp.right() - 3.0, vp.top() + 1.0),
        )

        if self._ripple_t < 1.0:
            radius = 4.0 + 16.0 * self._ripple_t
            ring = QColor(accent)
            ring.setAlpha(int(150 * (1.0 - self._ripple_t)))
            painter.setPen(QPen(ring, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self._ripple_pos, radius, radius)

        edge = QColor(str(tokens.get("border", "#26272d")))
        edge.setAlpha(110)
        painter.setPen(QPen(edge, 1.0))
        painter.drawLine(0, 0, 0, height)
        shade = QLinearGradient(0.0, 0.0, 8.0, 0.0)
        shade.setColorAt(0.0, QColor(0, 0, 0, 56))
        shade.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(1.0, 0.0, 7.0, float(height)), shade)
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def _paint_markers(self, painter: QPainter) -> None:
        if not self._markers:
            return
        lines = max(self._editor.document().blockCount(), 1)
        h = max(self.height(), 1)
        palette = {1: "error", 2: "warning", 3: "accent", 4: "text_muted"}
        painter.setPen(Qt.PenStyle.NoPen)
        for line, severity in self._markers:
            y = min(max((line - 1) / max(lines - 1, 1), 0.0), 1.0) * (h - 3)
            color = QColor(str(self._tokens.get(palette.get(severity, "text_muted"), "#6c94f5")))
            if severity in (1, 2):
                halo = QColor(color)
                halo.setAlpha(64)
                painter.setBrush(halo)
                painter.drawRoundedRect(QRectF(self.width() - 6.0, y - 1.0, 7.0, 5.0), 2.5, 2.5)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(self.width() - 4, y, 3, 3), 1.0, 1.0)

    def _jump_to(self, y: float) -> None:
        sb = self._editor.verticalScrollBar()
        h = max(self.height(), 1)
        frac = max(min((y - self._viewport_rect().height() / 2) / h, 1.0), 0.0)
        sb.setValue(int(frac * sb.maximum()))

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        pos = event.position() if hasattr(event, "position") else event.pos()
        y = float(pos.y())
        self._play_ripple(float(pos.x()), y)
        self._jump_to(y)
        self._dragging = True
        self._drag_start_y = y
        self._drag_start_value = float(self._editor.verticalScrollBar().value())
        event.accept()

    def _play_ripple(self, x: float, y: float) -> None:
        from aura.ui.motion import motion_allowed

        if not motion_allowed():
            return
        self._ripple_pos = QPointF(x, y)
        self._ripple_t = 0.0
        self._ripple_anim.stop()
        self._ripple_anim.start()
        self.update()

    def _on_ripple_value(self, value) -> None:
        self._ripple_t = float(value)
        self.update()

    def ripple_progress(self) -> float:
        return self._ripple_t

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not self._dragging:
            return
        y = event.position().y() if hasattr(event, "position") else float(event.pos().y())
        h = max(self.height(), 1)
        sb = self._editor.verticalScrollBar()
        delta = (y - self._drag_start_y) / h * sb.maximum()
        sb.setValue(int(max(min(self._drag_start_value + delta, sb.maximum()), 0)))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._dragging = False
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt API)
        sb = self._editor.verticalScrollBar()
        steps = event.angleDelta().y() // 120
        sb.setValue(sb.value() - steps * 40)
        event.accept()
