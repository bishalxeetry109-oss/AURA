"""LSP publishDiagnostics capture and aggregation for agent prompts."""
import pytest

from aura.core.lsp_client import LSPClient, _path_to_uri

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def _publish(client: LSPClient, path, diagnostics: list[dict]) -> None:
    client._dispatch(
        {
            "jsonrpc": "2.0",
            "method": "textDocument/publishDiagnostics",
            "params": {"uri": _path_to_uri(path), "diagnostics": diagnostics},
        }
    )


def test_publish_diagnostics_stored_per_uri(tmp_path) -> None:
    client = LSPClient(["true"])
    target = tmp_path / "mod.py"
    diag = {
        "range": {"start": {"line": 4, "character": 2}},
        "severity": 1,
        "message": "undefined name 'x'",
        "source": "pylsp",
    }
    _publish(client, target, [diag])

    got = client.diagnostics_for(target)
    assert got == [diag]
    assert client.all_diagnostics()[_path_to_uri(target)] == [diag]

    # A later empty publish clears the file's diagnostics.
    _publish(client, target, [])
    assert client.diagnostics_for(target) == []


def test_on_notification_receives_publish_params(tmp_path) -> None:
    client = LSPClient(["true"])
    seen: list[dict] = []
    client.on_notification("textDocument/publishDiagnostics", seen.append)
    target = tmp_path / "a.py"
    _publish(client, target, [{"message": "m"}])
    assert seen and seen[0]["uri"] == _path_to_uri(target)


def test_workspace_diagnostics_text_aggregates_editors(qapp, tmp_path) -> None:
    from aura.ui.widgets.code_editor import CodeEditor
    from aura.ui.widgets.editor_tabs import EditorTabs

    tabs = EditorTabs()
    ed_a = CodeEditor(parent=tabs)
    ed_a.path = str(tmp_path / "a.py")
    ed_a.lsp_diagnostics = lambda: [  # type: ignore[method-assign]
        {"line": 3, "column": 1, "severity": 1, "message": "bad import", "source": "pylsp"}
    ]
    ed_b = CodeEditor(parent=tabs)
    ed_b.path = str(tmp_path / "b.py")
    ed_b.lsp_diagnostics = lambda: [  # type: ignore[method-assign]
        {"line": 9, "column": 5, "severity": 2, "message": "unused var", "source": "pylsp"}
    ]
    tabs.addTab(ed_a, "a.py")
    tabs.addTab(ed_b, "b.py")

    rows = tabs.workspace_diagnostics()
    assert len(rows) == 2
    # Errors sort before warnings.
    assert rows[0]["severity"] == 1 and rows[0]["path"].endswith("a.py")

    text = tabs.workspace_diagnostics_text()
    assert "a.py:3:1 error: bad import" in text
    assert "b.py:9:5 warning: unused var" in text

    tabs.close()
