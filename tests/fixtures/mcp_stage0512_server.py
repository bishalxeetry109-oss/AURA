"""Stage 05.12 test-only MCP server exposing two path-restricted read-only tools."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    root = Path(args.root).resolve()
    allowed = {
        "read_file_a": ("alpha.md", root / "alpha.md"),
        "read_file_b": ("beta.md", root / "beta.md"),
    }
    tools = [
        {
            "name": name,
            "description": f"Read only {filename} from the test workspace. Read-only.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "enum": [filename],
                        "description": f"Must be exactly {filename}",
                    }
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        }
        for name, (filename, _path) in allowed.items()
    ]
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        request_id = request.get("id")
        method = request.get("method")
        if request_id is None:
            continue
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "stage0512-readonly-tools", "version": "1.0"},
            }
            response = {"jsonrpc": "2.0", "id": request_id, "result": result}
        elif method == "tools/list":
            response = {"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}}
        elif method == "tools/call":
            params = request.get("params") or {}
            name = str(params.get("name") or "")
            arguments = params.get("arguments") or {}
            if name not in allowed:
                response = {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {name}"},
                }
            else:
                filename, file_path = allowed[name]
                requested_path = str(
                    arguments.get("path")
                    or arguments.get("filePath")
                    or arguments.get("file_path")
                    or ""
                )
                if requested_path != filename:
                    payload = {
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    f"Access denied: {name} may only read {filename}; "
                                    f"received {requested_path!r}"
                                ),
                            }
                        ],
                        "isError": True,
                    }
                else:
                    try:
                        content = file_path.read_text(encoding="utf-8")
                        payload = {
                            "content": [{"type": "text", "text": content}],
                            "isError": False,
                        }
                    except Exception as exc:
                        payload = {
                            "content": [
                                {"type": "text", "text": f"Read error: {type(exc).__name__}: {exc}"}
                            ],
                            "isError": True,
                        }
                response = {"jsonrpc": "2.0", "id": request_id, "result": payload}
        elif method == "ping":
            response = {"jsonrpc": "2.0", "id": request_id, "result": {}}
        else:
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Unsupported method: {method}"},
            }
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
