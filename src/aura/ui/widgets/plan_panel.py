"""Agent plan sidebar page.

Shows the live plan steps streamed by the agent (Kilo ``PlanUpdate``
events): a numbered checklist with status glyphs, a completion counter and
a thin progress bar, plus an Execute Plan action that hands off to the
chat panel.
"""
from __future__ import annotations

from aura.ui.qt import (
    QEasingCurve,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QPainter,
    QProgressBar,
    QPushButton,
    QRectF,
    QScrollArea,
    QSize,
    Qt,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.chat_cards import _plan_step_icon
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import paint_glass_slab

_DONE_STATES = {"completed", "done"}
_ACTIVE_STATES = {"in_progress", "running"}
_ERROR_STATES = {"failed", "error"}


class _PlanStepCard(QFrame):
    """Raised 3D glass card for one plan step."""

    def __init__(self, status: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.status = status
        self._hover = 0.0
        self._sheen: float | None = None
        self.setObjectName("sidebarPlanStepRow")
        self.setProperty("state", status)
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(400)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        self._sheen = 0.0
        self._sheen_anim.stop()
        self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        tokens = active_tokens()
        accent = ""
        if self.status in _ACTIVE_STATES:
            accent = ""
        elif self.status in _DONE_STATES:
            accent = str(tokens.get("success") or "#36a37a")
        elif self.status in _ERROR_STATES:
            accent = str(tokens.get("error") or "#df556b")
        active = self.status in _DONE_STATES or self.status in _ACTIVE_STATES or self.status in _ERROR_STATES
        painter = QPainter(self)
        paint_glass_slab(
            painter,
            QRectF(self.rect()),
            tokens,
            radius=10.0,
            lift=self._hover,
            active=active,
            accent=accent,
            sheen=None if active else self._sheen,
        )


class PlanPanel(QWidget):
    """Sidebar page listing the current agent plan."""

    execute_requested = Signal()
    steps_edited = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebarPlanPanel")
        self._steps: list[dict[str, str]] = []
        self._rows: list[QWidget] = []
        self._build_ui()
        self.set_steps([])

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget(self)
        header.setObjectName("sidebarPlanHeader")
        head_lay = QHBoxLayout(header)
        head_lay.setContentsMargins(12, 8, 12, 6)
        head_lay.setSpacing(8)
        title = QLabel("Plan", header)
        title.setObjectName("sidebarPlanTitle")
        head_lay.addWidget(title)
        head_lay.addStretch(1)
        self.progress_label = QLabel("", header)
        self.progress_label.setObjectName("sidebarPlanProgress")
        head_lay.addWidget(self.progress_label)
        layout.addWidget(header)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("sidebarPlanBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        scroll = QScrollArea(self)
        scroll.setObjectName("sidebarPlanScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        host = QWidget()
        host.setObjectName("sidebarPlanSteps")
        self._steps_layout = QVBoxLayout(host)
        self._steps_layout.setContentsMargins(8, 6, 8, 8)
        self._steps_layout.setSpacing(4)

        self._empty_icon = QLabel(host)
        self._empty_icon.setObjectName("sidebarPlanEmptyIcon")
        self._empty_icon.setFixedSize(46, 46)
        self._empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon = ui_icon("plan", str(active_tokens().get("accent_soft") or "#8aabf9"), size=20)
        if not empty_icon.isNull():
            self._empty_icon.setPixmap(empty_icon.pixmap(20, 20))
        else:
            self._empty_icon.setText("\u25c6")
        self._steps_layout.addWidget(self._empty_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        self._empty_label = QLabel(
            "No plan yet.\nAsk the agent to plan a task and its steps appear here.",
            host,
        )
        self._empty_label.setObjectName("sidebarPlanEmpty")
        self._empty_label.setWordWrap(True)
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._steps_layout.addWidget(self._empty_label)
        self._steps_layout.addStretch(1)

        scroll.setWidget(host)
        layout.addWidget(scroll, 1)

        footer = QWidget(self)
        footer.setObjectName("sidebarPlanFooter")
        foot_lay = QHBoxLayout(footer)
        foot_lay.setContentsMargins(8, 4, 8, 8)
        self.add_step_button = QPushButton("+ Add step", footer)
        self.add_step_button.setObjectName("kali-btn-secondary-3d")
        self.add_step_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_step_button.setToolTip("Add a plan step")
        self.add_step_button.clicked.connect(self._add_step)
        foot_lay.addWidget(self.add_step_button)
        self.execute_button = QPushButton("Execute Plan", footer)
        self.execute_button.setObjectName("kali-btn-primary-3d")
        self.execute_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.execute_button.setToolTip("Switch to Code mode and execute this plan step by step")
        self.execute_button.clicked.connect(self.execute_requested.emit)
        self.execute_button.setVisible(False)
        foot_lay.addWidget(self.execute_button)
        layout.addWidget(footer)

    # -------------------------------------------------------------- public
    def steps(self) -> list[dict[str, str]]:
        return [dict(step) for step in self._steps]

    def set_steps(self, steps: list | tuple | None) -> None:
        """Render ``steps`` from a PlanUpdate event (or clear with empty)."""
        normalized: list[dict[str, str]] = []
        for step in steps or []:
            if not isinstance(step, dict):
                continue
            content = str(step.get("content") or step.get("title") or step.get("text") or "").strip()
            if not content:
                continue
            status = str(step.get("status", "pending")).lower()
            normalized.append({"content": content, "status": status})
        self._steps = normalized

        for row in self._rows:
            self._steps_layout.removeWidget(row)
            row.deleteLater()
        self._rows = []

        if not normalized:
            self._empty_icon.setVisible(True)
            self._empty_label.setVisible(True)
            self.progress_label.setText("")
            self.progress_label.setVisible(False)
            self.progress_bar.setVisible(False)
            self.execute_button.setVisible(False)
            return

        self._empty_icon.setVisible(False)
        self._empty_label.setVisible(False)
        for index, step in enumerate(normalized):
            row = self._make_row(index + 1, step["content"], step["status"], index)
            self._steps_layout.insertWidget(index, row)
            self._rows.append(row)

        done = sum(1 for step in normalized if step["status"] in _DONE_STATES)
        total = len(normalized)
        self.progress_label.setText(f"{done}/{total} done")
        self.progress_label.setVisible(True)
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(done)
        self.progress_bar.setVisible(True)
        self.execute_button.setVisible(True)

    # ------------------------------------------------------------ internal
    def _make_row(self, number: int, content: str, status: str, index: int = -1) -> QFrame:
        row = _PlanStepCard(status)
        row_lay = QHBoxLayout(row)
        row_lay.setContentsMargins(8, 6, 8, 6)
        row_lay.setSpacing(8)

        num_label = QLabel(f"{number}.")
        num_label.setObjectName("sidebarPlanStepNum")
        num_label.setFixedWidth(20)
        row_lay.addWidget(num_label)

        glyph = QToolButton()
        glyph.setObjectName("planStepToggle")
        glyph.setProperty("state", status)
        glyph.setFixedSize(20, 20)
        glyph.setCursor(Qt.CursorShape.PointingHandCursor)
        glyph.setToolTip("Mark step complete or pending")
        step_icon = _plan_step_icon(status)
        if not step_icon.isNull():
            glyph.setIcon(step_icon)
            glyph.setIconSize(QSize(14, 14))
        glyph.clicked.connect(lambda _=False, i=index: self._toggle_step(i))
        row_lay.addWidget(glyph)

        text = QLabel(content)
        text.setObjectName("sidebarPlanStepText")
        text.setWordWrap(True)
        row_lay.addWidget(text, 1)
        menu_btn = QToolButton(row)
        menu_btn.setObjectName("kali-strip-btn")
        menu_btn.setText("⋯")
        menu_btn.setToolTip("Edit this step")
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(menu_btn)
        menu.addAction("Edit step…", lambda _=False, i=index: self._edit_step(i))
        menu.addAction("Move up", lambda _=False, i=index: self._move_step(i, -1))
        menu.addAction("Move down", lambda _=False, i=index: self._move_step(i, 1))
        menu.addSeparator()
        menu.addAction("Remove step", lambda _=False, i=index: self._remove_step(i))
        menu_btn.setMenu(menu)
        row_lay.addWidget(menu_btn)
        return row

    def _emit_steps(self, steps: list[dict]) -> None:
        self.set_steps(steps)
        self.steps_edited.emit([dict(step) for step in steps])

    def _add_step(self) -> None:
        text, ok = QInputDialog.getText(self, "Add Plan Step", "Step description:")
        if not ok or not text.strip():
            return
        steps = [dict(step) for step in self._steps]
        steps.append({"content": text.strip(), "status": "pending"})
        self._emit_steps(steps)

    def _edit_step(self, index: int) -> None:
        steps = [dict(step) for step in self._steps]
        if not (0 <= index < len(steps)):
            return
        text, ok = QInputDialog.getText(
            self, "Edit Plan Step", "Step description:", text=steps[index]["content"]
        )
        if not ok or not text.strip():
            return
        steps[index]["content"] = text.strip()
        self._emit_steps(steps)

    def _move_step(self, index: int, delta: int) -> None:
        steps = [dict(step) for step in self._steps]
        target = index + delta
        if not (0 <= index < len(steps) and 0 <= target < len(steps)):
            return
        steps[index], steps[target] = steps[target], steps[index]
        self._emit_steps(steps)

    def _remove_step(self, index: int) -> None:
        steps = [dict(step) for step in self._steps]
        if not (0 <= index < len(steps)):
            return
        del steps[index]
        self._emit_steps(steps)

    def _toggle_step(self, index: int) -> None:
        steps = [dict(step) for step in self._steps]
        if not (0 <= index < len(steps)):
            return
        status = str(steps[index].get("status", "pending")).lower()
        steps[index]["status"] = "pending" if status in _DONE_STATES else "completed"
        self.set_steps(steps)
        self.steps_edited.emit(steps)
