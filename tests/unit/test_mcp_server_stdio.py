"""Live stdio checks for the two KALI MCP servers (real subprocesses)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _start(module: str, *args: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", module, *args],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _rpc(process: subprocess.Popen, request: dict) -> dict:
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(json.dumps(request) + "\n")
    process.stdin.flush()
    line = process.stdout.readline()
    assert line, process.stderr.read() if process.stderr else ""
    return json.loads(line)


def _stop(process: subprocess.Popen) -> None:
    try:
        if process.stdin:
            process.stdin.close()
        process.wait(timeout=10)
    except Exception:
        process.kill()


def test_proposal_server_stdio_round_trip(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "app.py").write_bytes(b"x = 1\n")
    store = tmp_path / "drafts.json"
    process = _start(
        "aura.integrations.proposal_tool_server",
        "--root",
        str(root),
        "--drafts",
        str(store),
    )
    try:
        init = _rpc(process, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init["result"]["serverInfo"]["name"] == "kali-ide-proposals"
        listed = _rpc(process, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert {t["name"] for t in listed["result"]["tools"]} == {
            "ide_propose_edit",
            "ide_propose_file",
            "ide_propose_delete",
            "ide_list_proposals",
        }
        result = _rpc(
            process,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "ide_propose_edit",
                    "arguments": {
                        "path": "app.py",
                        "edits": [{"search": "x = 1", "replace": "x = 10"}],
                    },
                },
            },
        )
        assert result["result"]["isError"] is False
        assert (root / "app.py").read_bytes() == b"x = 1\n"
        payload = json.loads(store.read_text(encoding="utf-8"))
        assert payload["drafts"][0]["proposed_content"] == "x = 10\n"
    finally:
        _stop(process)


def test_context_server_stdio_runs_checks(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8"
    )
    results = tmp_path / "check_results.json"
    process = _start(
        "aura.integrations.ide_context_server",
        "--root",
        str(root),
        "--results",
        str(results),
    )
    try:
        init = _rpc(process, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init["result"]["serverInfo"]["name"] == "kali-ide-context"
        listed = _rpc(process, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert "ide_run_checks" in {t["name"] for t in listed["result"]["tools"]}
        result = _rpc(
            process,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "ide_run_checks", "arguments": {}},
            },
        )
        text = result["result"]["content"][0]["text"]
        assert result["result"]["isError"] is False
        assert "passed (exit 0)" in text, text
        snapshot = json.loads(results.read_text(encoding="utf-8"))
        assert snapshot["ok"] is True
    finally:
        _stop(process)
