"""Simple application event bus using Qt signals."""
from __future__ import annotations

try:
    from PySide6.QtCore import QObject, Signal
except Exception:
    from PyQt6.QtCore import QObject
    from PyQt6.QtCore import pyqtSignal as Signal


class EventBus(QObject):
    workspace_opened = Signal(str)
    file_open_requested = Signal(str)
    file_saved = Signal(str)
    output_message = Signal(str, str)  # channel, message
    status_message = Signal(str, int)

    def __init__(self) -> None:
        super().__init__()
