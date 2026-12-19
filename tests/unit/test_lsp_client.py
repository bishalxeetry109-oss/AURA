"""Unit tests for the LSP client (URI conversion, request construction, dispatch)."""
from __future__ import annotations

import json
import threading
from concurrent.futures import Future
from pathlib import Path

from aura.core.lsp_client import LSPClient, _path_to_uri, _uri_to_path


def test_uri_round_trip(tmp_path: Path) -> None:
    py = tmp_path / "src" / "main.py"
    py.parent.mkdir(parents=True)
    py.write_text("x = 1\n", encoding="utf-8")
    uri = _path_to_uri(py)
    assert uri.startswith("file://")
    assert _uri_to_path(uri) == str(py.resolve().as_posix().replace("\\", "/"))


def test_uri_round_trip_trailing_slash(tmp_path: Path) -> None:
    uri = _path_to_uri(tmp_path)
    assert _uri_to_path(uri) == str(tmp_path.resolve().as_posix().replace("\\", "/"))


def test_client_instantiation() -> None:
    client = LSPClient(["cat"], cwd="/tmp")
    assert client.command == ["cat"]
    assert client.cwd == "/tmp"
    assert not client.is_running()
    assert client._initialized is False


# -- mocked-transport tests ----------------------------------------------

class _FakeStdin:
    def __init__(self) -> None:
        self.writes: list[str] = []

    def write(self, data: str) -> None:
        self.writes.append(data)

    def flush(self) -> None:
        pass


class _FakeProc:
    def __init__(self) -> None:
        self.stdin = _FakeStdin()

    def poll(self) -> int | None:
        return None


def _make_client_with_fake_proc() -> tuple[LSPClient, _FakeProc]:
    client = LSPClient(["fake-server"], cwd="/tmp")
    proc = _FakeProc()
    client._proc = proc
    client._initialized = True
    client._server_capabilities = {}
    client._root_uri = "file:///tmp"
    return client, proc


def _capture_writes(proc: _FakeProc) -> list[dict]:
    out: list[dict] = []
    for w in proc.stdin.writes:
        # Strip the "Content-Length: N\r\n\r\n" LSP frame header.
        _, _, body = w.partition("\r\n\r\n")
        out.append(json.loads(body))
    return out


def test_definition_dispatch() -> None:
    client, proc = _make_client_with_fake_proc()
    future: Future = Future()
    client._pending[1] = future
    client._write(
        {"jsonrpc": "2.0", "id": 1, "method": "textDocument/definition",
         "params": {"textDocument": {"uri": "file:///tmp/def.py"},
                    "position": {"line": 0, "character": 0}}}
    )
    writes = _capture_writes(proc)
    assert writes[0]["method"] == "textDocument/definition"
    assert writes[0]["params"]["textDocument"]["uri"] == "file:///tmp/def.py"
    assert writes[0]["params"]["position"] == {"line": 0, "character": 0}

    client._dispatch(
        {"jsonrpc": "2.0", "id": 1,
         "result": [{"uri": "file:///tmp/def.py",
                     "range": {"start": {"line": 3, "character": 0},
                               "end": {"line": 3, "character": 5}}}]}
    )
    assert future.result() == [
        {"uri": "file:///tmp/def.py",
         "range": {"start": {"line": 3, "character": 0},
                   "end": {"line": 3, "character": 5}}}
    ]


def test_hover_dispatch() -> None:
    client, proc = _make_client_with_fake_proc()
    future: Future = Future()
    client._pending[2] = future
    client._write(
        {"jsonrpc": "2.0", "id": 2, "method": "textDocument/hover",
         "params": {"textDocument": {"uri": "file:///tmp/hover.py"},
                    "position": {"line": 5, "character": 10}}}
    )
    writes = _capture_writes(proc)
    assert writes[0]["method"] == "textDocument/hover"
    assert writes[0]["params"]["position"] == {"line": 5, "character": 10}

    client._dispatch(
        {"jsonrpc": "2.0", "id": 2, "result": {"contents": "hovered symbol"}}
    )
    assert future.result()["contents"] == "hovered symbol"


def test_references_dispatch() -> None:
    client, proc = _make_client_with_fake_proc()
    future: Future = Future()
    client._pending[3] = future
    client._write(
        {"jsonrpc": "2.0", "id": 3, "method": "textDocument/references",
         "params": {"textDocument": {"uri": "file:///tmp/ref.py"},
                    "position": {"line": 0, "character": 0},
                    "context": {"includeDeclaration": False}}}
    )
    writes = _capture_writes(proc)
    assert writes[0]["method"] == "textDocument/references"

    client._dispatch(
        {"jsonrpc": "2.0", "id": 3,
         "result": [{"uri": "file:///tmp/ref.py",
                     "range": {"start": {"line": 1, "character": 0},
                               "end": {"line": 1, "character": 4}}}]}
    )
    assert future.result()[0]["range"]["start"]["line"] == 1


def test_open_change_close_notifications() -> None:
    client, proc = _make_client_with_fake_proc()
    client.open_document("/tmp/a.py", "python", "x = 1\n")
    client.change_document("/tmp/a.py", "x = 2\n")
    client.close_document("/tmp/a.py")
    writes = _capture_writes(proc)
    methods = [w["method"] for w in writes]
    assert methods == [
        "textDocument/didOpen",
        "textDocument/didChange",
        "textDocument/didClose",
    ]
    open_params = writes[0]["params"]
    assert open_params["textDocument"]["languageId"] == "python"
    assert open_params["textDocument"]["version"] == 1
    assert open_params["textDocument"]["text"] == "x = 1\n"
    change_params = writes[1]["params"]
    assert change_params["textDocument"]["version"] == 2


def test_none_result_becomes_empty_list() -> None:
    client, proc = _make_client_with_fake_proc()
    future: Future = Future()
    client._pending[1] = future
    client._write(
        {"jsonrpc": "2.0", "id": 1, "method": "textDocument/definition", "params": {}}
    )
    client._dispatch({"jsonrpc": "2.0", "id": 1, "result": None})
    assert (future.result() or []) == []


# -- end-to-end through public methods (background thread + dispatch) -----

def _run_definition(client: LSPClient, path: str, line: int, col: int,
                    holder: dict, started: threading.Event) -> None:
    try:
        holder["result"] = client.definition(path, line, col, timeout=10.0)
    except Exception as exc:  # noqa: BLE001
        holder["error"] = exc
    finally:
        started.set()


def test_definition_end_to_end() -> None:
    client, proc = _make_client_with_fake_proc()
    holder: dict = {}
    started = threading.Event()
    t = threading.Thread(target=_run_definition, args=(client, "/tmp/def.py", 0, 0, holder, started))
    t.start()

    # Wait until the request has been written (id 1 assigned).
    for _ in range(100):
        if proc.stdin.writes:
            break
        threading.Event().wait(0.01)

    writes = _capture_writes(proc)
    assert writes[0]["method"] == "textDocument/definition"
    req_id = writes[0]["id"]

    # Dispatch the response to unblock the background thread.
    client._dispatch(
        {"jsonrpc": "2.0", "id": req_id,
         "result": [{"uri": "file:///tmp/def.py",
                     "range": {"start": {"line": 3, "character": 0},
                               "end": {"line": 3, "character": 5}}}]}
    )
    started.wait(timeout=5.0)
    t.join(timeout=5.0)
    assert "error" not in holder, f"definition raised: {holder.get('error')}"
    assert holder["result"][0]["range"]["start"]["line"] == 3


def test_shutdown_when_not_started() -> None:
    client = LSPClient(["cat"], cwd="/tmp")
    client.shutdown(timeout=2.0)  # should not raise
