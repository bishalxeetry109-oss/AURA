"""Monaco integration, editor AI API, and upgraded tab behavior tests."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.monaco_bridge import MonacoBridge
from aura.ui.widgets.monaco_editor import (
    ASSETS_DIR,
    INDEX_HTML,
    MONACO_VERSION,
    MonacoEditorWidget,
    apply_monaco_changes,
    monaco_available,
    monaco_status,
)


def test_monaco_assets_are_bundled_locally() -> None:
    assert INDEX_HTML.is_file()
    assert (ASSETS_DIR / "vs" / "loader.js").is_file()
    assert (ASSETS_DIR / "vs" / "editor" / "editor.main.js").is_file()
    assert (ASSETS_DIR / "monaco.js").is_file()
    assert (ASSETS_DIR / "monaco.css").is_file()
    js = (ASSETS_DIR / "monaco.js").read_text(encoding="utf-8")
    for feature in (
        "registerCompletionItemProvider",
        "registerHoverProvider",
        "registerDefinitionProvider",
        "registerReferenceProvider",
        "registerRenameProvider",
        "registerDocumentSymbolProvider",
        "registerDocumentFormattingEditProvider",
        "registerCodeActionProvider",
        "previewEdits",
        "setGhostText",
        "monaco.editor.create",
    ):
        assert feature in js
    assert MONACO_VERSION == "0.52.2"
    assert "Monaco" in monaco_status() or "WebEngine" in monaco_status()


def test_incremental_monaco_changes_rebuild_the_document(qapp) -> None:
    base = "alpha\nbeta\ngamma\n"
    assert apply_monaco_changes(
        base,
        [{"startLine": 2, "startColumn": 1, "endLine": 2, "endColumn": 1, "text": "X"}],
    ) == "alpha\nXbeta\ngamma\n"
    assert apply_monaco_changes(
        base,
        [{"startLine": 1, "startColumn": 1, "endLine": 3, "endColumn": 6, "text": "one"}],
    ) == "one\n"
    # Monaco emits multi-cursor changes from the end of the document backwards.
    combined = apply_monaco_changes(
        base,
        [
            {"startLine": 3, "startColumn": 1, "endLine": 3, "endColumn": 1, "text": "T"},
            {"startLine": 1, "startColumn": 1, "endLine": 1, "endColumn": 1, "text": "O"},
        ],
    )
    assert combined == "Oalpha\nbeta\nTgamma\n"
    # Columns are UTF-16 code units, so a leading emoji counts as two.
    assert apply_monaco_changes(
        "😀x\n",
        [{"startLine": 1, "startColumn": 3, "endLine": 1, "endColumn": 3, "text": "!"}],
    ) == "😀!x\n"


def test_monaco_widget_applies_incremental_text_payloads(qapp) -> None:
    widget = MonacoEditorWidget(path="a.py", text="a\nb\n", language="python")
    seen: list[str] = []
    widget.text_changed.connect(seen.append)
    widget._on_text_changed(  # noqa: SLF001
        {
            "path": "a.py",
            "changes": [
                {"startLine": 2, "startColumn": 1, "endLine": 2, "endColumn": 2, "text": "B"}
            ],
        }
    )
    assert widget.text() == "a\nB\n"
    assert seen == ["a\nB\n"]
    widget.shutdown()


def test_monaco_bridge_round_trips_callbacks_and_signals(qapp) -> None:
    bridge = MonacoBridge()
    seen: dict[str, object] = {}
    bridge.set_callbacks(
        on_ready=lambda: seen.setdefault("ready", True),
        on_text_changed=lambda data: seen.setdefault("text", data),
        on_cursor_changed=lambda data: seen.setdefault("cursor", data),
        on_content_action=lambda data: seen.setdefault("action", data),
        on_lsp_request=lambda rid, data: seen.setdefault("lsp", (rid, data)),
        on_apply_edits=lambda data: seen.setdefault("edits", data),
        on_editor_failed=lambda msg: seen.setdefault("failed", msg),
    )
    bridge.ready()
    assert bridge.ready_count == 1 and seen["ready"] is True
    bridge.textChanged(json.dumps({"path": "a.py", "text": "x = 1"}))
    assert seen["text"]["text"] == "x = 1"
    bridge.cursorChanged(json.dumps({"line": 3, "column": 2}))
    assert seen["cursor"]["line"] == 3
    bridge.contentAction(json.dumps({"action": "save", "text": "y"}))
    assert seen["action"]["action"] == "save"
    bridge.lspRequest("7", json.dumps({"method": "hover", "path": "a.py", "params": {}}))
    assert seen["lsp"][0] == "7" and seen["lsp"][1]["method"] == "hover"
    bridge.applyEditsRequested(json.dumps({"path": "a.py", "edits": [{"text": "z"}]}))
    assert seen["edits"]["edits"][0]["text"] == "z"
    bridge.editorFailed(json.dumps({"message": "renderer crashed"}))
    assert seen["failed"] == "renderer crashed"
    assert bridge.last_error == "renderer crashed"

    responses: list[tuple[str, str]] = []
    diagnostics: list[tuple[str, str]] = []
    bridge.lspResponse.connect(lambda rid, payload: responses.append((rid, payload)))
    bridge.diagnosticsUpdated.connect(lambda path, payload: diagnostics.append((path, payload)))
    bridge.respond_lsp("7", {"ok": True, "result": [1]})
    bridge.push_diagnostics("a.py", [{"line": 1, "message": "bad"}])
    assert json.loads(responses[0][1])["result"] == [1]
    assert json.loads(diagnostics[0][1])[0]["message"] == "bad"


def test_monaco_widget_falls_back_cleanly_without_webengine(qapp) -> None:
    widget = MonacoEditorWidget(path="a.py", text="x = 1\n", language="python")
    if monaco_available():
        pytest.skip("WebEngine is available in this environment")
    assert widget.is_ready() is False
    assert "WebEngine" in monaco_status()
    widget.shutdown()


def test_editor_ai_api_native_editing_preview_and_ghost(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.code_editor import CodeEditor

    target = tmp_path / "demo.py"
    target.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    editor = CodeEditor(str(target))
    assert editor.engine_name() == "native"
    assert editor.get_current_file().endswith("demo.py")
    assert editor.get_cursor_position() == {"line": 1, "column": 1}
    context = editor.get_surrounding_context(before=1, after=1)
    assert "alpha" in context["text"] and context["startLine"] == 1

    assert editor.apply_multiple_edits(
        [{"startLine": 2, "startColumn": 1, "endLine": 2, "endColumn": 5, "text": "BETA"}]
    ) == 1
    assert "BETA" in editor.text()
    assert editor.is_dirty()

    preview_edits = [
        {"startLine": 3, "startColumn": 1, "endLine": 3, "endColumn": 6, "text": "GAMMA"}
    ]
    assert editor.preview_edits(preview_edits) is True
    editor.reject_preview()
    assert "gamma" in editor.text()
    assert editor.preview_edits(preview_edits) is True
    assert editor.accept_preview() is True
    assert "GAMMA" in editor.text()

    editor.set_ghost_text("suggestion")
    assert editor.editor.ghost_text == "suggestion"
    assert editor.accept_ghost_text() == "suggestion"
    assert editor.editor.ghost_text == ""
    editor._stop_lsp()  # noqa: SLF001
    editor.deleteLater()


def test_webengine_failure_recovers_to_native(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.code_editor import CodeEditor

    target = tmp_path / "recover.py"
    target.write_text("before = 1\n", encoding="utf-8")
    editor = CodeEditor(str(target))
    events: list[str] = []
    editor.engine_fallback.connect(events.append)

    class FakeMonaco:
        def text(self):
            return "recovered = 2\n"

        def hide(self):
            pass

        def shutdown(self):
            pass

        def deleteLater(self):
            pass

    editor._monaco_failed = False
    editor._monaco = FakeMonaco()  # type: ignore[assignment]
    editor._text_cache = "recovered = 2\n"
    editor._on_monaco_failed("renderer crashed")  # noqa: SLF001
    assert editor.engine_name() == "native"
    assert editor.text() == "recovered = 2\n"
    assert events and "renderer crashed" in events[0]
    editor._stop_lsp()  # noqa: SLF001
    editor.deleteLater()


def test_monaco_diagnostics_conversion(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.code_editor import CodeEditor

    editor = CodeEditor()
    pushed: list[tuple[str, list]] = []

    class FakeMonaco:
        def set_diagnostics(self, path, diagnostics):
            pushed.append((path, diagnostics))

    editor._monaco = FakeMonaco()  # type: ignore[assignment]
    editor._push_monaco_diagnostics(  # noqa: SLF001
        str(tmp_path / "a.py"),
        [
            {
                "range": {"start": {"line": 4, "character": 2}, "end": {"line": 4, "character": 5}},
                "severity": 2,
                "message": "unused variable",
                "source": "pylsp",
            }
        ],
    )
    assert pushed
    diag = pushed[0][1][0]
    assert diag["line"] == 5 and diag["column"] == 3 and diag["severity"] == 2
    editor._monaco = None
    editor.deleteLater()


def test_tabs_pin_reopen_save_as_and_session_restore(qapp, tmp_path: Path, monkeypatch) -> None:
    from aura.ui.qt import QFileDialog

    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    ws = tmp_path / "ws"
    ws.mkdir()
    a = ws / "a.py"
    b = ws / "b.py"
    a.write_text("a = 1\n", encoding="utf-8")
    b.write_text("b = 2\n", encoding="utf-8")

    tabs = EditorTabs()
    tabs.set_workspace_root(str(ws))
    assert tabs.isMovable()
    ed_a = tabs.open_file(str(a))
    ed_b = tabs.open_file(str(b))
    assert tabs.count() == 2
    assert tabs.open_paths() == [str(a), str(b)]

    ed_a.apply_edits([{"startLine": 1, "startColumn": 1, "endLine": 1, "endColumn": 2, "text": "A"}])
    assert tabs.tabText(0).startswith("●")
    assert tabs.save_editor(ed_a)
    assert a.read_text(encoding="utf-8").startswith("A = 1")
    assert not tabs.tabText(0).startswith("●")

    tabs.set_tab_pinned(ed_a, True)
    assert ed_a in tabs._pinned  # noqa: SLF001
    assert "📌" in tabs.tabText(0)
    tabs.close_tab(0)
    assert tabs.count() == 2
    tabs.set_tab_pinned(ed_a, False)
    tabs.setCurrentWidget(ed_a)
    tabs.close_tab(0)
    assert tabs.count() == 1
    restored = tabs.reopen_closed_tab()
    assert restored is not None and restored.path == str(a)

    target_as = ws / "renamed.py"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target_as), ""),
    )
    assert tabs.save_editor_as(ed_b)
    assert ed_b.path == str(target_as)
    assert target_as.is_file()

    tabs.save_session()
    tabs2 = EditorTabs()
    tabs2.set_workspace_root(str(ws))
    count = tabs2.restore_last_session(str(ws))
    assert count >= 1
    assert str(a) in tabs2.open_paths()
    assert tabs2.close_all()
    tabs.close()


def test_main_window_uses_editor_tabs_upgrade(qapp, tmp_path: Path) -> None:
    from aura.core.state import AppState
    from aura.storage.db import Storage
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.storage = Storage(tmp_path / "state.db")
    state.initialize()
    state.config_service.config.editor.restore_session = False
    win = MainWindow(state)
    try:
        assert win.editor_tabs.engine_mode() in {"auto", "monaco", "native"}
        assert hasattr(win.editor_tabs, "reopen_closed_tab")
        assert hasattr(win.editor_tabs, "split_requested")
    finally:
        win.close()

def test_monaco_theme_uses_shared_palette_contract() -> None:
    js = (ASSETS_DIR / "monaco.js").read_text(encoding="utf-8")
    css = (ASSETS_DIR / "monaco.css").read_text(encoding="utf-8")
    assert 'base: light ? "vs" : "vs-dark"' in js
    assert 'syntaxKeys' in js and 'Comment' in js
    assert 't.gutter_fg' in js
    assert 'rgba(accent' in js
    assert 'applyCssTokens' in js
    assert 'var(--kali-gutter-active)' in css
    assert 'var(--kali-selection)' in css
    assert 'border-left-color: var(--kali-cursor)' in css


def test_native_find_bar_controls_are_accessible(qapp) -> None:
    from aura.ui.widgets.code_editor import CodeEditor

    editor = CodeEditor()
    editor.toggle_find()
    assert editor.find_edit.accessibleName()
    assert editor.replace_edit.accessibleName()
    assert editor.find_case_button.accessibleName()
    editor.deleteLater()
