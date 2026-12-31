"""Grade local models through the real Kilo ACP coding-agent pipeline.

Usage:
    python scripts/bench_agent_grade.py --model ollama/qwen2.5-coder:1.5b
    python scripts/bench_agent_grade.py --model ollama/granite4.1:3b \
        --model ollama/qwen2.5-coder:3b --model ollama/qwen2.5-coder:1.5b \
        --json-out ~/.capy/work/grade.json

Opt-in (never part of the unit suite). For each model it creates a throwaway
workspace per task, runs the real `KiloACPClient` -> Kilo -> Ollama path with
write/edit permissions auto-approved inside that throwaway workspace, and
grades the resulting Python against hidden tests in a subprocess.
"""
# ruff: noqa: E402, I001
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for path in (str(ROOT / "src"), str(ROOT / "scripts")):
    if path not in sys.path:
        sys.path.insert(0, path)

from aura.integrations.kilo_acp import (  # noqa: E402
    AgentMessageDelta,
    KiloACPClient,
    PermissionRequest,
    PromptTimeoutPolicy,
    ToolCallComplete,
    ToolCallStart,
    ToolFailure,
    UsageUpdate,
    send_prompt_with_policy,
)
from bench_agent_latency import _model_config  # noqa: E402

DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"

TASKS: list[dict[str, Any]] = [
    {
        "name": "fix_dedupe",
        "files": {
            "dedupe.py": (
                "def dedupe(items):\n"
                "    seen = set()\n"
                "    result = []\n"
                "    for item in items:\n"
                "        if item not in seen:\n"
                "            continue\n"
                "        seen.add(item)\n"
                "        result.append(item)\n"
                "    return result\n"
            )
        },
        "prompt": (
            "Use your file tools to fix a bug in this workspace. dedupe.py contains "
            "a buggy dedupe() function; it must return a list containing each item "
            "once, preserving first-occurrence order. Read dedupe.py, edit the file "
            "to fix the bug (do not change the function name or signature),"
            "Stop once the file is saved; do not write any extra text."
        ),
        "check": (
            "from dedupe import dedupe\n"
            "assert dedupe([3, 1, 3, 2, 1]) == [3, 1, 2]\n"
            "assert dedupe([]) == []\n"
            "assert dedupe(['a', 'a', 'b']) == ['a', 'b']\n"
            "print('OK')\n"
        ),
    },
    {
        "name": "parse_semver",
        "files": {"semver.py": "# Implement parse_semver(text) here.\n"},
        "prompt": (
            "Use your file tools to write semver.py. Create the file with a "
            "function parse_semver(text). It accepts a string "
            "of the form MAJOR.MINOR.PATCH where each part is a non-negative "
            "integer, and returns a tuple (major, minor, patch). Raise ValueError "
            "for anything else (wrong number of parts, non-numeric parts, negative "
            "numbers, extra characters, or empty strings). Use only the standard "
            "library. Stop once the file is saved and do not write any extra text."
        ),
        "check": (
            "from semver import parse_semver\n"
            "assert parse_semver('1.2.3') == (1, 2, 3)\n"
            "assert parse_semver('10.0.1') == (10, 0, 1)\n"
            "assert parse_semver('0.0.0') == (0, 0, 0)\n"
            "bad = ['1.2', '1.2.x', '1.2.3.4', '-1.2.3', '1.2.3-beta', '', '1..2']\n"
            "for value in bad:\n"
            "    try:\n"
            "        parse_semver(value)\n"
            "    except ValueError:\n"
            "        continue\n"
            "    raise AssertionError(f'expected ValueError for {value!r}')\n"
            "print('OK')\n"
        ),
    },
    {
        "name": "is_balanced",
        "files": {"balanced.py": "# Implement is_balanced(text) here.\n"},
        "prompt": (
            "Use your file tools to write balanced.py. Create the file with a "
            "function is_balanced(text) that returns True "
            "when the brackets (), [], {} in text are correctly balanced and nested, "
            "and False otherwise. Ignore all other characters. Use only the standard "
            "library. Stop once the file is saved and do not write any extra text."
        ),
        "check": (
            "from balanced import is_balanced\n"
            "assert is_balanced('()[]{}') is True\n"
            "assert is_balanced('([{}])') is True\n"
            "assert is_balanced('(a + [b * c])') is True\n"
            "assert is_balanced('') is True\n"
            "assert is_balanced('([)]') is False\n"
            "assert is_balanced('((') is False\n"
            "assert is_balanced(']') is False\n"
            "assert is_balanced('{a: (b}]') is False\n"
            "print('OK')\n"
        ),
    },
    {
        "name": "fix_binary_search",
        "files": {
            "search.py": (
                "def binary_search(items, target):\n"
                "    lo, hi = 0, len(items)\n"
                "    while lo < hi:\n"
                "        mid = (lo + hi) // 2\n"
                "        if items[mid] == target:\n"
                "            return mid\n"
                "        elif items[mid] < target:\n"
                "            lo = mid\n"
                "        else:\n"
                "            hi = mid\n"
                "    return -1\n"
            )
        },
        "prompt": (
            "Use your file tools to fix a bug in this workspace. The function "
            "binary_search() in search.py is buggy and can loop forever. It should "
            "return the index of target in a sorted list items, or -1 when target "
            "is absent. Read search.py, edit the file to fix the bug (do not change "
            "the function name or signature). Stop once the file is saved and do "
            "not write any extra text."
        ),
        "check": (
            "from search import binary_search\n"
            "assert binary_search([1, 3, 5, 7, 9], 7) == 3\n"
            "assert binary_search([1, 3, 5, 7, 9], 1) == 0\n"
            "assert binary_search([1, 3, 5, 7, 9], 9) == 4\n"
            "assert binary_search([1, 3, 5, 7, 9], 4) == -1\n"
            "assert binary_search([], 1) == -1\n"
            "print('OK')\n"
        ),
    },
]


def _active_project_config() -> dict[str, Any]:
    """Read the app's active project Kilo config for permissions and caps."""
    source = ROOT / ".kilocode" / "kilo.json"
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _copy_project_rules(config_dir: Path) -> None:
    """Mirror the app's project rules so the harness sees the same prompt context."""
    import shutil

    source = ROOT / ".kilocode" / "rules"
    if not source.is_dir():
        return
    target = config_dir / "rules"
    target.mkdir(parents=True, exist_ok=True)
    for path in source.glob("*.md"):
        try:
            shutil.copy2(path, target / path.name)
        except OSError:
            pass


def _make_workspace(model: str, base_url: str, task: dict[str, Any]) -> Path:
    ws = Path(tempfile.mkdtemp(prefix="kali-grade-"))
    _reset_workspace(ws, task)
    config_dir = ws / ".kilocode"
    config_dir.mkdir(parents=True, exist_ok=True)
    config = _model_config(model, base_url)
    template = _active_project_config()
    for key in ("permission", "tool_output", "agent"):
        if isinstance(template.get(key), dict):
            config[key] = template[key]
    (config_dir / "kilo.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    _copy_project_rules(config_dir)
    return ws


def _reset_workspace(ws: Path, task: dict[str, Any]) -> None:
    """Restore the task's starting files; drop files earlier tasks created."""
    for path in ws.glob("*.py"):
        try:
            path.unlink()
        except OSError:
            pass
    for name, content in task["files"].items():
        (ws / name).write_text(content, encoding="utf-8")


def _extract_python(text: str) -> str:
    """Return the last fenced Python block from an assistant reply, else the text."""
    import re

    blocks = re.findall(r"```(?:python|py)?[ \t]*\r?\n(.*?)```", text, flags=re.S)
    python_blocks = [b for b in blocks if "def " in b or "class " in b]
    if python_blocks:
        return python_blocks[-1].strip() + "\n"
    return text.strip() + "\n"


def _grade(ws: Path, check: str) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [sys.executable, "-c", check],
            cwd=str(ws),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, "timeout"
    if proc.returncode == 0 and "OK" in (proc.stdout or ""):
        return True, ""
    detail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
    return False, detail[-400:]


def _warm_prefix(client: KiloACPClient, ws: Path, model: str, mode: str) -> None:
    """Populate Ollama's KV prefix cache with Kilo's system prompt and tools.

    Mirrors the app's warm path: a throwaway ACP session (permissions denied,
    events muted) sends a one-word prompt through the same model/mode so the
    following graded turn reuses the cached prefix instead of paying the full
    multi-thousand-token prefill.
    """
    previous_event = client.on_event
    previous_permission = client.on_permission

    def deny(request: PermissionRequest) -> None:
        try:
            client.resolve_permission(request.request_id, None)
        except Exception:
            pass

    session_id = ""
    client.on_event = None
    client.on_permission = deny
    try:
        session = client.create_session(str(ws))
        if not isinstance(session, dict):
            return
        session_id = str(session.get("sessionId") or session.get("id") or "")
        if not session_id:
            return
        client.set_model(session_id, model)
        if mode:
            try:
                client.set_mode(session_id, mode)
            except Exception:
                pass
        send_prompt_with_policy(
            client,
            session_id,
            "Reply with exactly: OK",
            policy=PromptTimeoutPolicy.local_agent(),
        )
    except Exception:
        pass
    finally:
        client.on_event = previous_event
        client.on_permission = previous_permission
        if session_id:
            try:
                client.close_session(session_id)
            except Exception:
                pass


def _run_task(
    client: KiloACPClient,
    ws: Path,
    model: str,
    task: dict[str, Any],
    mode: str = "code",
    warm: bool = True,
) -> dict[str, Any]:
    if warm:
        _warm_prefix(client, ws, model, mode)
    session = client.create_session(str(ws))
    session_id = str(session.get("sessionId") or session.get("id") or "")
    if not session_id:
        raise RuntimeError("create_session returned no session id")
    client.set_model(session_id, model)
    try:
        client.set_mode(session_id, mode)
    except Exception:
        pass

    started = time.perf_counter()
    first_text: float | None = None
    tool_events = 0
    used_tokens: int | None = None
    text_chars = 0
    text_parts: list[str] = []

    verbose = bool(__import__("os").environ.get("KALI_GRADE_VERBOSE"))

    def on_event(event: Any) -> None:
        nonlocal first_text, tool_events, used_tokens, text_chars
        if verbose and isinstance(event, (ToolCallStart, ToolCallComplete, ToolFailure)):
            title = getattr(event, "title", "")
            raw = str(getattr(event, "raw_input", ""))[:120]
            print(f"    event {type(event).__name__}: {title!r} {raw!r}", flush=True)
        if isinstance(event, AgentMessageDelta):
            if not getattr(event, "replayed", False) and first_text is None:
                first_text = time.perf_counter() - started
            text_chars += len(event.text)
            text_parts.append(event.text)
        elif isinstance(event, ToolCallStart):
            tool_events += 1
        elif isinstance(event, UsageUpdate):
            used_tokens = int(event.used)

    def on_permission(request: PermissionRequest) -> None:
        options = list(getattr(request, "options", ()) or ())
        if verbose:
            kinds = [str(getattr(o, "kind", "")) for o in options]
            print(f"    permission {request.title!r} options={kinds}", flush=True)
        allow = next(
            (
                option
                for option in options
                if "allow" in str(getattr(option, "kind", "")).lower()
            ),
            None,
        )
        client.resolve_permission(request.request_id, allow.option_id if allow else None)

    client.on_event = on_event
    client.on_permission = on_permission
    status = "ok"
    error = ""
    try:
        client.send_prompt(
            session_id,
            str(task["prompt"]),
            policy=PromptTimeoutPolicy(
                name="grade",
                first_event_timeout=600.0,
                stall_timeout=600.0,
                prompt_timeout=1200.0,
            ),
        )
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
    finally:
        client.on_event = None
        client.on_permission = None
        try:
            client.close_session(session_id)
        except Exception:
            pass

    passed, detail = _grade(ws, task["check"])
    answer_mode = "tool" if passed else ("tool_failed" if tool_events else "none")
    answer = "".join(text_parts)
    if not passed and not tool_events and answer.strip():
        target = next(iter(task["files"].keys()))
        try:
            (ws / target).write_text(_extract_python(answer), encoding="utf-8")
            passed, detail = _grade(ws, task["check"])
            answer_mode = "text" if passed else "text_failed"
        except OSError:
            pass
    return {
        "task": task["name"],
        "passed": passed,
        "detail": detail,
        "status": status,
        "error": error,
        "first_text_s": round(first_text, 3) if first_text is not None else None,
        "total_s": round(time.perf_counter() - started, 3),
        "tool_events": tool_events,
        "context_tokens": used_tokens,
        "output_chars": text_chars,
        "answer_mode": answer_mode,
        "output_tail": answer[-500:],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grade local models on the Kilo ACP pipeline")
    parser.add_argument(
        "--model",
        action="append",
        dest="models",
        default=None,
        help="Model id (repeatable; default: ollama/granite4.1:3b)",
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Ollama OpenAI-compatible base URL")
    parser.add_argument("--task", action="append", dest="tasks", help="Run only this graded task")
    parser.add_argument("--mode", default="code", help="Kilo mode: code (tool edits) or ask (text answers)")
    parser.add_argument(
        "--no-warm",
        action="store_true",
        help="Skip the prefix-cache warm (measures the cold prefill instead of the app path)",
    )
    parser.add_argument("--json-out", default="", help="Write the full JSON report to this file")
    args = parser.parse_args(argv)

    models = args.models or ["ollama/granite4.1:3b"]
    tasks = [t for t in TASKS if not args.tasks or t["name"] in args.tasks]
    report: dict[str, Any] = {"base_url": args.base_url, "models": {}}

    for model in models:
        results: list[dict[str, Any]] = []
        print(f"== {model}", flush=True)
        ws = _make_workspace(model, args.base_url, tasks[0])
        for task in tasks:
            _reset_workspace(ws, task)
            client = KiloACPClient(
                binary="kilo",
                startup_timeout=180.0,
                request_timeout=180.0,
                prompt_timeout=1200.0,
            )
            try:
                client.connect(str(ws))
                client.initialize()
                entry = _run_task(client, ws, model, task, mode=args.mode, warm=not args.no_warm)
            except Exception as exc:  # noqa: BLE001
                entry = {
                    "task": task["name"],
                    "passed": False,
                    "detail": f"{type(exc).__name__}: {exc}",
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "first_text_s": None,
                    "total_s": 0.0,
                    "tool_events": 0,
                    "context_tokens": None,
                    "output_chars": 0,
                    "answer_mode": "none",
                    "output_tail": "",
                }
            finally:
                try:
                    client.shutdown()
                except Exception:
                    pass
            results.append(entry)
            print(
                f"  {task['name']:<20} {'PASS' if entry['passed'] else 'FAIL'} "
                f"ttft={entry['first_text_s']}s total={entry['total_s']}s "
                f"tools={entry['tool_events']} mode={entry.get('answer_mode', '')}",
                flush=True,
            )
        passed = sum(1 for item in results if item["passed"])
        report["models"][model] = {
            "score": f"{passed}/{len(results)}",
            "tasks": results,
            "mean_total_s": round(
                sum(item["total_s"] for item in results) / max(1, len(results)), 2
            ),
        }
        print(f"  SCORE {passed}/{len(results)}", flush=True)

    if args.json_out:
        out = Path(args.json_out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
