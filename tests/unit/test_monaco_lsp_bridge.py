"""Monaco bridge, LSP request mapping and editor AI helper tests."""
from __future__ import annotations

from pathlib import Path

from aura.core.editor_ai_api import (
    apply_edits_to_text,
    normalize_edits,
    surrounding_context,
    unified_diff_for_edits,
)
from aura.core.lsp_bridge import LSPBridge
from aura.core.lsp_client import LSPClient


class _FakeLSP:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def completion(self, path, line, col):
        self.calls.append(("completion", path, line, col))
        return {"items": [{"label": "print"}]}

    def hover(self, path, line, col):
        self.calls.append(("hover", path, line, col))
        return {"contents": {"value": "builtin"}}

    def definition(self, path, line, col):
        self.calls.append(("definition", path, line, col))
        return [{"uri": "file:///x.py", "range": {}}]

    def references(self, path, line, col):
        self.calls.append(("references", path, line, col))
        return [{"uri": "file:///x.py", "range": {}}]

    def rename(self, path, line, col, new_name):
        self.calls.append(("rename", path, line, col, new_name))
        return {"changes": {}}

    def document_symbols(self, path):
        self.calls.append(("documentSymbol", path))
        return [{"name": "foo", "kind": 12, "range": {}}]

    def formatting(self, path, *, tab_size=4, insert_spaces=True):
        self.calls.append(("formatting", path, tab_size, insert_spaces))
        return [{"range": {}, "newText": "ok"}]

    def code_actions(self, path, line, col, *, diagnostics=None):
        self.calls.append(("codeAction", path, line, col, len(diagnostics or [])))
        return [{"title": "Fix"}]

    def diagnostics_for(self, path):
        return [{"message": "bad"}]


def test_lsp_bridge_maps_all_monaco_requests() -> None:
    fake = _FakeLSP()
    bridge = LSPBridge(fake)  # type: ignore[arg-type]
    path = "/tmp/a.py"
    assert bridge.request("completion", path, {"position": {"line": 1, "character": 2}})["ok"]
    assert bridge.request("hover", path, {"position": {"line": 0, "character": 0}})["ok"]
    assert bridge.request("definition", path, {"position": {"line": 0, "character": 0}})["ok"]
    assert bridge.request("references", path, {"position": {"line": 0, "character": 0}})["ok"]
    assert bridge.request(
        "rename", path, {"position": {"line": 0, "character": 0}, "newName": "bar"}
    )["ok"]
    assert bridge.request("documentSymbol", path, {})["result"][0]["name"] == "foo"
    assert bridge.request("formatting", path, {"tabSize": 2, "insertSpaces": True})["ok"]
    assert bridge.request(
        "codeAction",
        path,
        {"position": {"line": 0, "character": 0}, "diagnostics": [{"message": "m"}]},
    )["result"][0]["title"] == "Fix"
    assert bridge.diagnostics(path) == [{"message": "bad"}]
    assert ("completion", path, 1, 2) in fake.calls
    assert ("rename", path, 0, 0, "bar") in fake.calls


def test_lsp_bridge_unsupported_is_graceful(tmp_path: Path) -> None:
    bridge = LSPBridge(None)
    result = bridge.request("completion", tmp_path / "notes.unknown", {})
    assert result["ok"] is False
    assert result["unsupported"] is True
    unknown = LSPBridge(_FakeLSP()).request("workspace/symbol", tmp_path / "a.py", {})
    assert unknown["ok"] is False and unknown["unsupported"] is True


def test_lsp_client_new_requests_build_correct_methods(monkeypatch) -> None:
    client = LSPClient(["fake"])
    calls: list[tuple[str, dict]] = []

    def fake_send(method, params, timeout=10.0):
        calls.append((method, params))
        return None

    monkeypatch.setattr(client, "_send_request", fake_send)
    client.completion("/tmp/a.py", 2, 3)
    client.document_symbols("/tmp/a.py")
    client.formatting("/tmp/a.py", tab_size=2, insert_spaces=False)
    client.rename("/tmp/a.py", 1, 1, "new_name")
    client.code_actions("/tmp/a.py", 1, 1, diagnostics=[{"message": "m"}])
    methods = [m for m, _ in calls]
    assert methods == [
        "textDocument/completion",
        "textDocument/documentSymbol",
        "textDocument/formatting",
        "textDocument/rename",
        "textDocument/codeAction",
    ]
    assert calls[0][1]["position"] == {"line": 2, "character": 3}
    assert calls[2][1]["options"]["tabSize"] == 2
    assert calls[3][1]["newName"] == "new_name"
    assert calls[4][1]["context"]["diagnostics"] == [{"message": "m"}]


def test_editor_ai_edit_normalization_and_application() -> None:
    text = "line1\nline2\nline3\n"
    edits = normalize_edits(
        [
            {"start_line": 2, "start_column": 1, "end_line": 2, "end_column": 6, "text": "LINE2"},
            {"range": {"startLine": 3, "startColumn": 1, "endLine": 3, "endColumn": 6}, "text": "LINE3"},
        ]
    )
    assert edits[0]["startLine"] == 2
    updated = apply_edits_to_text(text, edits)
    assert "LINE2" in updated and "LINE3" in updated
    diff = unified_diff_for_edits(text, edits, "a.py")
    assert "-line2" in diff and "+LINE2" in diff
    context = surrounding_context(text, 2, 3, before=1, after=1)
    assert context["startLine"] == 1 and context["endLine"] == 3
    assert "line2" in context["text"]
