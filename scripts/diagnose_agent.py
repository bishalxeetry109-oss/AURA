"""Read-only diagnostic harness for the KALI agent runtime.

Offline checks (Ollama health, installed models/metadata, Kilo CLI and ACP
handshake) run by default. Live model prompts require ``--live``; tool probing
requires ``--tool-probe`` and only permits read-only tool calls that the agent
explicitly requests through ACP permission requests. The harness never edits
project files.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from aura.ai.agent_response import inspect_assistant_response  # noqa: E402
from aura.integrations.kilo_acp import (  # noqa: E402
    ACPEvent,
    ACPUnsupportedOperation,
    AgentMessageDelta,
    AgentThoughtDelta,
    KiloACPClient,
    KiloACPError,
    KiloACPPromptTimeout,
    PermissionRequest,
    PromptTimeoutPolicy,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    ToolFailure,
)
from aura.integrations.kilo_cli import KiloCLI  # noqa: E402
from aura.integrations.ollama_runtime import (  # noqa: E402
    DEFAULT_OLLAMA_BASE_URL,
    OllamaRuntimeManager,
)

_READ_ONLY_TOOL_HINTS = (
    "read",
    "list",
    "search",
    "grep",
    "glob",
    "find",
    "stat",
    "open",
    "view",
)


_SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|authorization)(\s*[:=]\s*|\s+bearer\s+)(\S+)"
)


def redact_text(text: Any, *, limit: int = 400) -> str:
    cleaned = _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", str(text or ""))
    return cleaned[:limit]


def _json_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _model_metadata(manager: OllamaRuntimeManager, name: str) -> dict[str, Any]:
    try:
        show = manager.show_model(name)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
    details = _json_dict(show.get("details"))
    model_info = _json_dict(show.get("model_info"))
    context_length = None
    for key, value in model_info.items():
        if key.endswith(".context_length") and isinstance(value, int):
            context_length = value
            break
    return {
        "family": details.get("family", ""),
        "parameter_size": details.get("parameter_size", ""),
        "quantization": details.get("quantization_level", ""),
        "context_length": context_length,
        "capabilities": list(show.get("capabilities") or []),
    }


def check_ollama(base_url: str = DEFAULT_OLLAMA_BASE_URL) -> dict[str, Any]:
    """Health, installed models and metadata without generating text."""
    manager = OllamaRuntimeManager(base_url)
    status = manager.status()
    models: list[dict[str, Any]] = []
    for entry in status.models:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("model") or "")
        if not name:
            continue
        row = {
            "name": name,
            "size_bytes": int(entry.get("size") or 0),
            "modified_at": entry.get("modified_at", ""),
            "metadata": _model_metadata(manager, name),
        }
        models.append(row)
    running = []
    for entry in status.running_models:
        if isinstance(entry, dict) and entry.get("name"):
            running.append(
                {
                    "name": entry.get("name"),
                    "size_vram": entry.get("size_vram"),
                    "context_length": entry.get("context_length"),
                    "expires_at": entry.get("expires_at"),
                }
            )
    return {
        "ok": status.api_reachable,
        "base_url": status.base_url,
        "installed": status.installed,
        "version": status.version,
        "api_reachable": status.api_reachable,
        "service_running": status.service_running,
        "models": models,
        "running_models": running,
        "error": status.error,
    }


def check_kilo(binary: str = "kilo") -> dict[str, Any]:
    status = KiloCLI(binary).status(timeout=8)
    return {
        "ok": bool(status.available),
        "available": bool(status.available),
        "version": status.version,
        "acp_supported": bool(getattr(status, "acp_supported", False)),
        "error": getattr(status, "error", ""),
    }


def check_runtime_budget(base_url: str, model: str) -> dict[str, Any]:
    """Resolve the effective runtime context and available input budget."""
    if not model:
        return {}
    manager = OllamaRuntimeManager(base_url)
    info = manager.effective_context(model, configured_context=16384)
    result = {
        "effective_context": info.get("effective_context"),
        "runtime_context": info.get("runtime_context"),
        "context_source": info.get("source"),
    }
    try:
        from aura.core.agent_budget import compute_prompt_budget
    except Exception:
        return result
    budget = compute_prompt_budget(
        model=model,
        model_context=info.get("model_max_context") or None,
        configured_context=16384,
        runtime_context=info.get("runtime_context") or None,
        runtime_source=str(info.get("source") or ""),
    )
    return {
        **result,
        "output_reserve": budget.output_reserve,
        "available_input": budget.available_input,
        "budget": budget.to_dict(),
    }


def _permission_decision(request: PermissionRequest, allow_tools: bool) -> tuple[str | None, str]:
    tool_call = _json_dict(getattr(request, "tool_call", {}))
    description = " ".join(
        str(tool_call.get(key, "")) for key in ("title", "name", "toolCallId")
    ).lower()
    raw = json.dumps(tool_call, ensure_ascii=False, default=str).lower()
    read_only = any(hint in description or hint in raw for hint in _READ_ONLY_TOOL_HINTS)
    allow = bool(allow_tools and read_only)
    preferred = ("allow_once", "allow_always") if allow else ("reject_once", "reject_always")
    option = next(
        (
            item
            for kind in preferred
            for item in getattr(request, "options", ())
            if str(getattr(item, "kind", "")) == kind
        ),
        None,
    )
    reason = "allow-read-only" if allow and option else "deny" if option else "no-matching-option"
    return (option.option_id if option is not None else None), reason


def run_live_prompt(
    client: KiloACPClient,
    session_id: str,
    prompt: str,
    *,
    policy: PromptTimeoutPolicy,
    allow_tools: bool = False,
) -> dict[str, Any]:
    """Run one prompt on an existing ACP session and collect event timings."""
    events: list[dict[str, Any]] = []
    text_parts: list[str] = []
    permission_log: list[dict[str, Any]] = []
    started = time.perf_counter()
    first_response: float | None = None
    first_reasoning: float | None = None
    first_assistant: float | None = None
    first_tool_call: float | None = None
    reasoning_events = 0
    assistant_events = 0
    tool_call_events = 0
    previous_event = client.on_event
    previous_permission = client.on_permission

    def on_event(event: ACPEvent) -> None:
        nonlocal first_response, first_reasoning, first_assistant
        nonlocal first_tool_call, reasoning_events, assistant_events, tool_call_events
        name = type(event).__name__
        elapsed = time.perf_counter() - started
        if isinstance(event, AgentThoughtDelta):
            reasoning_events += 1
            if first_reasoning is None:
                first_reasoning = elapsed
        elif isinstance(event, AgentMessageDelta):
            assistant_events += 1
            if first_assistant is None:
                first_assistant = elapsed
        if first_response is None and isinstance(
            event, (AgentMessageDelta, ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)
        ):
            first_response = elapsed
        if isinstance(event, ToolCallStart):
            tool_call_events += 1
            if first_tool_call is None:
                first_tool_call = elapsed
        if isinstance(event, AgentMessageDelta):
            text_parts.append(event.text)
        row: dict[str, Any] = {"type": name, "at": round(elapsed, 3)}
        if isinstance(event, ToolCallStart):
            row.update(
                {
                    "tool_call_id": event.tool_call_id,
                    "title": redact_text(str(event.title or ""), limit=120),
                }
            )
        elif isinstance(event, ToolCallUpdate):
            row.update({"tool_call_id": event.tool_call_id, "status": event.status})
        elif isinstance(event, ToolFailure):
            row.update({"tool_call_id": event.tool_call_id, "message": redact_text(event.message, limit=160)})
        elif isinstance(event, AgentMessageDelta) and first_response == round(row["at"], 3):
            row["first_text"] = redact_text(event.text, limit=80)
        events.append(row)

    def on_permission(request: PermissionRequest) -> None:
        option_id, reason = _permission_decision(request, allow_tools)
        permission_log.append(
            {
                "title": redact_text(str(getattr(request, "title", "") or ""), limit=120),
                "decision": reason,
                "option_kinds": [str(option.kind) for option in getattr(request, "options", ())],
            }
        )
        try:
            client.resolve_permission(request.request_id, option_id)
        except Exception:
            pass

    client.on_event = on_event
    client.on_permission = on_permission
    status = "ok"
    error = ""
    stop_reason = ""
    try:
        result = client.send_prompt(session_id, prompt, policy=policy)
        stop_reason = str(getattr(result, "stop_reason", ""))
        if stop_reason == "cancelled":
            status = "cancelled"
    except KiloACPPromptTimeout as exc:
        status = "timeout"
        error = str(exc)
        stop_reason = exc.stage
    except KiloACPError as exc:
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001 - diagnostic boundary
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
    finally:
        client.on_event = previous_event
        client.on_permission = previous_permission

    total = time.perf_counter() - started
    output = "".join(text_parts).strip()
    issues = [issue.kind for issue in inspect_assistant_response(output)] if output else []
    return {
        "status": status,
        "stop_reason": stop_reason,
        "error": redact_text(error, limit=400),
        "first_response_seconds": round(first_response, 3) if first_response is not None else None,
        "first_meaningful_progress_seconds": (
            round(first_response, 3) if first_response is not None else None
        ),
        "first_reasoning_seconds": round(first_reasoning, 3) if first_reasoning is not None else None,
        "reasoning_events": reasoning_events,
        "assistant_message_events": assistant_events,
        "first_assistant_seconds": round(first_assistant, 3) if first_assistant is not None else None,
        "tool_call_events": tool_call_events,
        "first_tool_call_seconds": round(first_tool_call, 3) if first_tool_call is not None else None,
        "total_seconds": round(total, 3),
        "output_preview": redact_text(output, limit=400),
        "response_issues": issues,
        "event_count": len(events),
        "events": events[:80],
        "permissions": permission_log,
        "tool_events": sum(
            1
            for event in events
            if event["type"] in {"ToolCallStart", "ToolCallUpdate", "ToolCallComplete", "ToolFailure"}
        ),
        "timeout_reason": (
            str(
                (client.diagnostics() if hasattr(client, "diagnostics") else {}).get(
                    "timeout_reason"
                )
                or ""
            )
            if status == "timeout"
            else ""
        ),
    }


def _policy_from_args(args: argparse.Namespace) -> PromptTimeoutPolicy:
    total = max(5.0, float(args.timeout))
    first = min(total, max(1.0, float(args.first_event_timeout))) if args.first_event_timeout else min(45.0, total)
    stall = min(total, max(1.0, float(args.stall_timeout))) if args.stall_timeout else min(90.0, total)
    return PromptTimeoutPolicy(
        name="diagnostic",
        first_event_timeout=first,
        stall_timeout=stall,
        prompt_timeout=total,
    )


def run_acp_diagnostic(
    *,
    binary: str,
    cwd: str,
    model: str,
    live: bool,
    prompt: str,
    policy: PromptTimeoutPolicy,
    tool_probe: bool,
    allow_tools: bool,
) -> dict[str, Any]:
    """Initialize ACP, create a session, optionally run prompts and close."""
    result: dict[str, Any] = {
        "ok": False,
        "initialized": False,
        "session_created": False,
        "session_id": "",
        "timings": {},
        "capabilities": {},
        "session": {},
        "prompt": None,
        "tool_probe": None,
        "error": "",
    }
    # Kilo's first session/new cold-starts project services and can take 20-40s
    # on a slow disk; a 30s request budget reported a false ACP failure.
    client = KiloACPClient(binary=binary, startup_timeout=30.0, request_timeout=120.0)
    session_id = ""
    connect_started = time.perf_counter()
    try:
        client.connect(cwd)
        result["timings"]["connect"] = round(time.perf_counter() - connect_started, 3)
        init_started = time.perf_counter()
        caps = client.initialize()
        result["timings"]["initialize"] = round(time.perf_counter() - init_started, 3)
        result["initialized"] = True
        result["capabilities"] = {
            "protocol_version": caps.protocol_version,
            "agent_name": caps.agent_name,
            "runtime_version": caps.runtime_version,
            "load_session": caps.load_session,
            "list_sessions": caps.list_sessions,
            "close_session": caps.close_session,
            "fork_session": caps.fork_session,
            "set_mode": caps.set_mode,
            "embedded_context": bool(
                (getattr(caps, "raw_agent", {}) or {}).get("promptCapabilities", {}).get("embeddedContext")
            ),
            "images": bool(
                (getattr(caps, "raw_agent", {}) or {}).get("promptCapabilities", {}).get("image")
            ),
            "mcp_http": bool(
                (getattr(caps, "raw_agent", {}) or {}).get("mcpCapabilities", {}).get("http")
            ),
            "mcp_sse": bool(
                (getattr(caps, "raw_agent", {}) or {}).get("mcpCapabilities", {}).get("sse")
            ),
            "auth_status": caps.auth_status,
            "auth_methods": [m.method_id for m in caps.auth_methods],
        }
        session_started = time.perf_counter()
        session = client.create_session(cwd)
        result["timings"]["session_new"] = round(time.perf_counter() - session_started, 3)
        session_id = str(session.get("sessionId") or "")
        result["session_created"] = bool(session_id)
        result["session_id"] = session_id
        modes, current_mode, models, current_model = client.extract_session_options(session)
        result["session"] = {
            "current_mode": current_mode,
            "mode_count": len(modes),
            "current_model": current_model,
            "model_count": len(models),
        }
        if model:
            set_started = time.perf_counter()
            try:
                client.set_model(session_id, model)
                result["session"]["selected_model"] = model
            except (ACPUnsupportedOperation, KiloACPError) as exc:
                result["session"]["model_selection_error"] = str(exc)
            result["timings"]["set_model"] = round(time.perf_counter() - set_started, 3)
        model_error = str(result["session"].get("model_selection_error") or "")
        if live and session_id and not (model and model_error):
            result["prompt"] = run_live_prompt(
                client, session_id, prompt, policy=policy, allow_tools=False
            )
            if tool_probe and result["prompt"] and result["prompt"]["status"] == "ok":
                before_tools = result["prompt"]["tool_events"]
                tool_prompt = (
                    "Use your read-only file listing or file read tool to inspect README.md "
                    "in this project, then report what it contains. Do not modify any files."
                )
                probe = run_live_prompt(
                    client, session_id, tool_prompt, policy=policy, allow_tools=allow_tools
                )
                result["tool_probe"] = {
                    "status": probe["status"],
                    "tool_events": probe["tool_events"],
                    "structured_tool_observed": probe["tool_events"] > 0,
                    "response_issues": probe["response_issues"],
                    "permissions": probe["permissions"],
                    "first_response_seconds": probe["first_response_seconds"],
                    "total_seconds": probe["total_seconds"],
                    "output_preview": probe["output_preview"],
                    "error": probe["error"],
                    "prior_tool_events": before_tools,
                }
        result["ok"] = result["initialized"] and result["session_created"]
        if model and model_error:
            result["ok"] = False
            result["error"] = f"Requested model is not available in ACP: {model}: {model_error}"
        if result["prompt"] is not None and result["prompt"]["status"] != "ok":
            result["ok"] = False
    except Exception as exc:  # noqa: BLE001 - diagnostic boundary
        result["error"] = redact_text(f"{type(exc).__name__}: {exc}", limit=400)
    finally:
        if session_id:
            try:
                caps = client.capabilities
                if caps is not None and caps.close_session:
                    client.close_session(session_id)
            except Exception:
                pass
        try:
            client.shutdown()
        except Exception:
            pass
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only KALI agent runtime diagnostic")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON")
    parser.add_argument("--cwd", default=str(ROOT), help="Working directory for ACP sessions")
    parser.add_argument("--binary", default="kilo", help="Kilo CLI binary")
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_BASE_URL, help="Ollama base URL")
    parser.add_argument("--model", default="", help="Kilo model id (for example ollama/qwen2.5-coder:7b)")
    parser.add_argument("--no-acp", action="store_true", help="Skip the ACP handshake/session check")
    parser.add_argument("--live", action="store_true", help="Opt in to a live model prompt")
    parser.add_argument("--prompt", default="Reply with exactly: OK", help="Plain-text live prompt")
    parser.add_argument("--timeout", type=float, default=120.0, help="Total prompt timeout in seconds")
    parser.add_argument("--first-event-timeout", type=float, default=0.0, help="Override first-event budget")
    parser.add_argument("--stall-timeout", type=float, default=0.0, help="Override stall budget")
    parser.add_argument(
        "--tool-probe",
        action="store_true",
        help="With --live, run a read-only structured tool probe after the plain prompt",
    )
    parser.add_argument(
        "--allow-tools",
        action="store_true",
        help="With --tool-probe, allow read-only tool permission requests (never writes/commands)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report: dict[str, Any] = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "cwd": str(Path(args.cwd).resolve()),
        "ollama": check_ollama(args.ollama_url),
        "kilo": check_kilo(args.binary),
        "runtime": check_runtime_budget(args.ollama_url, args.model),
        "acp": None,
    }
    if not args.no_acp and report["kilo"]["available"]:
        report["acp"] = run_acp_diagnostic(
            binary=args.binary,
            cwd=args.cwd,
            model=args.model,
            live=bool(args.live),
            prompt=args.prompt,
            policy=_policy_from_args(args),
            tool_probe=bool(args.tool_probe),
            allow_tools=bool(args.allow_tools),
        )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    else:
        ollama = report["ollama"]
        kilo = report["kilo"]
        print("KALI agent runtime diagnostic")
        print(f"Ollama: {'OK' if ollama['ok'] else 'unavailable'} at {ollama['base_url']}")
        if ollama.get("version"):
            print(f"  version: {ollama['version']}")
        for model in ollama.get("models", []):
            meta = model.get("metadata", {})
            print(
                f"  model: {model['name']} · {meta.get('parameter_size', '?')} "
                f"· {meta.get('quantization', '?')} · ctx {meta.get('context_length', '?')}"
            )
        for loaded in ollama.get("running_models", []):
            print(
                f"  loaded: {loaded['name']} · runtime ctx {loaded.get('context_length', '?')} "
                f"· vram {loaded.get('size_vram', 0)}"
            )
        runtime = report.get("runtime") or {}
        if runtime:
            print(
                f"  effective context: {runtime.get('effective_context')} "
                f"(source {runtime.get('context_source') or 'unknown'}) · "
                f"output reserve {runtime.get('output_reserve')} · "
                f"available input {runtime.get('available_input')}"
            )
        print(f"Kilo CLI: {'OK' if kilo['ok'] else 'unavailable'} · {kilo.get('version') or 'unknown'}")
        acp = report.get("acp")
        if acp is None:
            print("ACP: skipped")
        else:
            print(
                f"ACP: initialized={acp['initialized']} session={acp['session_created']} "
                f"ok={acp['ok']}"
            )
            if acp.get("session_id"):
                print(f"  session: {acp['session_id']}")
            if acp.get("capabilities"):
                caps = acp["capabilities"]
                print(
                    f"  agent: {caps.get('agent_name')} {caps.get('runtime_version')} "
                    f"(protocol {caps.get('protocol_version')})"
                )
            if acp.get("timings"):
                print(f"  timings: {acp['timings']}")
            prompt = acp.get("prompt")
            if prompt is not None:
                print(
                    f"Prompt: {prompt['status']} · first response {prompt['first_response_seconds']}s "
                    f"· total {prompt['total_seconds']}s · events {prompt['event_count']}"
                )
                if prompt.get("error"):
                    print(f"  error: {prompt['error']}")
                if prompt.get("response_issues"):
                    print(f"  response issues: {prompt['response_issues']}")
                if prompt.get("output_preview"):
                    print(f"  output: {prompt['output_preview']}")
                if prompt.get("permissions"):
                    print(f"  permissions: {prompt['permissions']}")
            probe = acp.get("tool_probe")
            if probe is not None:
                print(
                    f"Tool probe: {probe['status']} · structured tool observed="
                    f"{probe['structured_tool_observed']} · tool events {probe['tool_events']}"
                )
                if probe.get("response_issues"):
                    print(f"  response issues: {probe['response_issues']}")
            if acp.get("error"):
                print(f"ACP error: {acp['error']}")
    acp_ok = (report.get("acp") or {}).get("ok", True)
    return 0 if acp_ok and report["ollama"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
