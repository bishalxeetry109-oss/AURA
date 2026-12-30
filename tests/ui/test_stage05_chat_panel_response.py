
from aura.ui.widgets.chat_panel import ChatPanel


class _FakeBubble:
    kind = "assistant"

    def __init__(self, text: str) -> None:
        self.raw_text = text

    def set_text(self, text: str, final: bool = False) -> None:
        self.raw_text = text

    def append_text(self, text: str) -> None:
        self.raw_text += text


def _ready_panel(qapp, app_state) -> ChatPanel:
    panel = ChatPanel(app_state)
    panel._maybe_title_session = lambda *a, **k: None
    panel._create_turn_checkpoint = lambda *a, **k: None
    return panel


def test_empty_kilo_turn_cannot_look_successful(qapp, app_state) -> None:
    panel = _ready_panel(qapp, app_state)
    activities: list[tuple] = []
    panel.activity.connect(lambda *a: activities.append(a))
    panel._active_assistant = None

    panel._on_kilo_done(0, "session-1", "end_turn")

    assert any(a[0] == "fail" for a in activities)
    assert "without producing any assistant text" in panel.transcript.toPlainText()
    assert panel.task_state.text() == "Failed"


def test_raw_tool_call_text_is_reported_not_presented_as_answer(qapp, app_state) -> None:
    panel = _ready_panel(qapp, app_state)
    activities: list[tuple] = []
    panel.activity.connect(lambda *a: activities.append(a))
    panel._active_assistant = _FakeBubble(
        '{"name": "Create", "arguments": {"todos": [{"content": "x"}]}}'
    )

    panel._on_kilo_done(0, "session-1", "end_turn")

    transcript = panel.transcript.toPlainText()
    assert "[agent response]" in transcript
    assert "not executed" in transcript
    assert any(a[0] == "warn" for a in activities)
    assert panel.task_state.text() == "Failed"


def test_normal_assistant_text_completes(qapp, app_state) -> None:
    panel = _ready_panel(qapp, app_state)
    panel._active_assistant = _FakeBubble("OK")

    panel._on_kilo_done(0, "session-1", "end_turn")

    assert panel.task_state.text() == "Completed"
