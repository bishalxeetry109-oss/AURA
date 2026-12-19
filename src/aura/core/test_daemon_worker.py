"""Warm test daemon worker process (long-lived, NDJSON stdin/stdout).

Each request runs a fresh pytest session **in-process** so the interpreter,
pytest plugins, and import caches stay warm across verifications — that is the
whole point of the daemon. Output is captured by redirecting sys.stdout/stderr
around ``pytest.main``.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import traceback
from typing import Any


def _run_request(req: dict[str, Any]) -> dict[str, Any]:
    targets = [str(t) for t in (req.get("targets") or [])]
    cwd = str(req.get("cwd") or os.getcwd())
    args = [str(a) for a in (req.get("args") or [])]
    req_id = req.get("id")
    if not targets:
        return {"id": req_id, "ok": True, "exit_code": 0, "output": ""}
    try:
        import pytest  # noqa: F401  (warms pytest in-process)
    except Exception as exc:  # pragma: no cover - env without pytest
        return {"id": req_id, "ok": False, "exit_code": 127, "output": f"pytest unavailable: {exc}"}

    argv = ["-q", "-p", "no:cacheprovider", *args, *targets]
    old_cwd = os.getcwd()
    buf = io.StringIO()
    try:
        os.chdir(cwd or None)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = int(pytest.main(argv))
        return {"id": req_id, "ok": True, "exit_code": rc, "output": buf.getvalue()}
    except Exception:
        return {"id": req_id, "ok": False, "exit_code": 1, "output": traceback.format_exc(limit=3)}
    finally:
        os.chdir(old_cwd)


def main() -> int:
    sys.stdout.write("READY\n")
    sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        resp = _run_request(req)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
