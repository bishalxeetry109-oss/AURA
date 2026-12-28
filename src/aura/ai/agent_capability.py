"""Verified local-agent capability checks over Kilo ACP.

Classification is based on real prompt observations only: structured tool
events, argument contents, tool results, and the final assistant response.
Raw assistant text is never treated as a tool invocation.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.ai.model_capabilities import (
    CAP_TEXT_VERIFIED,
    CAP_TOOL_CALL_UNSUPPORTED,
    CAP_TOOL_CALL_VERIFIED,
    CAP_TOOL_SELECTION_UNRELIABLE,
    CAP_UNKNOWN,
    CAP_VERIFICATION_FAILED,
)

CAPABILITY_TOOL_NAME = "kali-ide-context_ide_read_file"
CAPABILITY_TOOL_SHORT = "ide_read_file"
CAPABILITY_MARKER = "KALI_CAPABILITY_CHECK_7F3A"
CAPABILITY_FILE = "README.md"
CAPABILITY_TOOL_PROMPT = (
    f"Use the tool {CAPABILITY_TOOL_NAME} to read {CAPABILITY_FILE}, then reply "
    "with the exact marker text from the file and nothing else."
)
CAPABILITY_TEXT_PROMPT = "Reply with the single word OK and nothing else."

_TOOL_EVENT_NAMES = {"ToolCallStart", "ToolCallUpdate", "ToolCallComplete", "ToolFailure"}


@dataclass
class PromptObservation:
    events: list[Any] = field(default_factory=list)
    assistant_text: str = ""
    stop_reason: str = ""
    error: str = ""


@dataclass
class AgentCapabilityResult:
    model: str
    provider: str = "ollama"
    model_digest: str = ""
    capability_state: str = CAP_UNKNOWN
    text_generation_ok: bool | None = None
    structured_tool_call_ok: bool | None = None
    correct_tool_ok: bool | None = None
    arguments_valid: bool | None = None
    tool_executed_ok: bool | None = None
    tool_result_ok: bool | None = None
    final_response_ok: bool | None = None
    repeated_tool_ok: bool | None = None
    mcp_compatible: bool | None = None
    raw_text_tool_call_detected: bool = False
    failure_reason: str = ""
    details: dict[str, str] = field(default_factory=dict)
    attempts: int = 0
    duration_seconds: float = 0.0
    environment: dict[str, Any] = field(default_factory=dict)

    def record_fields(self) -> dict[str, Any]:
        tool_call_ok: bool | None = None
        if self.structured_tool_call_ok is True:
            tool_call_ok = True
        elif self.raw_text_tool_call_detected or self.structured_tool_call_ok is False:
            tool_call_ok = False
        return {
            "model_digest": self.model_digest,
            "text_generation_ok": self.text_generation_ok,
            "smoke_ok": self.text_generation_ok,
            "tool_call_ok": tool_call_ok,
            "tool_call_detail": self.failure_reason
            or str(self.details.get("tool", ""))[:200],
            "tool_selection_ok": self.correct_tool_ok if self.correct_tool_ok is not None else None,
            "tool_selection_detail": json.dumps(self.details, ensure_ascii=False)[:240],
            "tool_execution_ok": self.tool_executed_ok,
            "tool_result_ok": self.tool_result_ok,
            "final_response_ok": self.final_response_ok,
            "repeated_tool_ok": self.repeated_tool_ok,
            "mcp_compatible": self.mcp_compatible,
            "acp_plain_text_ok": self.text_generation_ok,
            "acp_tool_event_ok": self.structured_tool_call_ok,
            "acp_readonly_tool_ok": (
                bool(self.tool_executed_ok and self.tool_result_ok)
                if self.tool_executed_ok is not None
                else None
            ),
            "acp_repeated_single_ok": self.repeated_tool_ok,
            "failure_reason": self.failure_reason,
            "last_verified_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "runtime_info": dict(self.environment),
            "notes": str(self.details.get("summary", ""))[:400],
        }


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        return str(value)


def _event_type(event: Any) -> str:
    return type(event).__name__


def _json_dict(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except Exception:
            return None
        if isinstance(parsed, dict):
            return parsed
    return None


def _find_arguments(events: list[Any]) -> dict[str, Any]:
    # Kilo often emits ToolCallStart with an empty rawInput and delivers the
    # real arguments in a later ToolCallUpdate, so inspect newest events first
    # and ignore empty payloads.
    for event in reversed(events):
        candidates = [getattr(event, "raw_input", None), getattr(event, "data", None)]
        for candidate in candidates:
            parsed = _json_dict(candidate)
            if not parsed:
                continue
            for key in ("rawInput", "input", "arguments", "params"):
                inner = _json_dict(parsed.get(key))
                if inner:
                    return inner
            if any(key in parsed for key in ("path", "filePath", "file_path")):
                return parsed
    return {}


def _args_valid(arguments: dict[str, Any], expected_path: str) -> bool:
    if not isinstance(arguments, dict) or not arguments:
        return False
    for key in ("path", "filePath", "file_path"):
        value = arguments.get(key)
        if isinstance(value, str) and value.replace("\\", "/").lower().endswith(
            expected_path.lower()
        ):
            return True
    return False


def analyze_tool_observation(
    observation: PromptObservation,
    *,
    expected_tool: str = CAPABILITY_TOOL_NAME,
    expected_marker: str = CAPABILITY_MARKER,
    expected_file: str = CAPABILITY_FILE,
) -> dict[str, Any]:
    """Extract verified facts from one tool-prompt observation."""
    events = list(observation.events)
    tool_events = [event for event in events if _event_type(event) in _TOOL_EVENT_NAMES]
    structured = bool(tool_events)
    expected = expected_tool.lower()
    correct_tool = any(
        expected in _as_text(
            [
                getattr(event, "title", ""),
                getattr(event, "raw_input", None),
                getattr(event, "data", None),
            ]
        ).lower()
        for event in tool_events
    )
    arguments = _find_arguments(tool_events)
    args_valid = _args_valid(arguments, expected_file)
    failures = [event for event in events if _event_type(event) == "ToolFailure"]
    completed = [event for event in events if _event_type(event) == "ToolCallComplete"]
    executed = bool(completed) and not failures
    result_blob = _as_text(
        [
            getattr(event, "raw_output", None)
            for event in tool_events
        ]
        + [getattr(event, "data", None) for event in tool_events]
    )
    result_ok = bool(expected_marker) and expected_marker in result_blob
    final_ok = bool(observation.assistant_text.strip()) and expected_marker in observation.assistant_text
    raw_json_text = False
    if not structured:
        text = observation.assistant_text.strip()
        if text and '"arguments"' in text and ('"name"' in text or expected_tool in text):
            raw_json_text = True
    return {
        "structured_tool_call_ok": structured,
        "correct_tool_ok": correct_tool if structured else False,
        "arguments_valid": args_valid if structured else False,
        "tool_executed_ok": executed,
        "tool_result_ok": result_ok,
        "final_response_ok": final_ok,
        "raw_text_tool_call_detected": raw_json_text,
        "failure": (getattr(failures[-1], "message", "") if failures else ""),
    }


def classify_agent_result(result: AgentCapabilityResult) -> str:
    if result.text_generation_ok is not True:
        return CAP_VERIFICATION_FAILED
    if result.raw_text_tool_call_detected and not result.structured_tool_call_ok:
        return CAP_TOOL_CALL_UNSUPPORTED
    if result.structured_tool_call_ok:
        if not result.correct_tool_ok or not result.arguments_valid:
            return CAP_TOOL_SELECTION_UNRELIABLE
        if not result.tool_executed_ok:
            return CAP_TOOL_SELECTION_UNRELIABLE
        if not result.tool_result_ok:
            return CAP_VERIFICATION_FAILED
        if result.repeated_tool_ok is False:
            return CAP_TOOL_SELECTION_UNRELIABLE
        if result.final_response_ok is not True:
            return CAP_VERIFICATION_FAILED
        return CAP_TOOL_CALL_VERIFIED
    if result.structured_tool_call_ok is None:
        return CAP_TEXT_VERIFIED
    return CAP_VERIFICATION_FAILED


def run_agent_capability_verification(
    model: str,
    send: Callable[[str], PromptObservation],
    *,
    provider: str = "ollama",
    repeats: int = 2,
    model_digest: str = "",
    environment: dict[str, Any] | None = None,
    progress: Callable[[str], None] | None = None,
) -> AgentCapabilityResult:
    """Run the controlled text + tool verification against an injected sender."""
    started = time.monotonic()
    result = AgentCapabilityResult(
        model=model,
        provider=provider,
        model_digest=model_digest,
        environment=dict(environment or {}),
    )

    def _note(message: str) -> None:
        if progress is not None:
            try:
                progress(message)
            except Exception:
                pass

    _note("plain-text prompt")
    plain = send(CAPABILITY_TEXT_PROMPT)
    text = str(plain.assistant_text or "").strip()
    result.text_generation_ok = bool(text) and not plain.error
    result.details["plain"] = text[:80] if text else str(plain.error or "")[:80]
    if not result.text_generation_ok:
        result.failure_reason = str(plain.error or "No plain-text response").strip()[:300]
        result.capability_state = CAP_VERIFICATION_FAILED
        result.duration_seconds = time.monotonic() - started
        return result

    runs: list[dict[str, Any]] = []
    last_error = ""
    for index in range(max(1, int(repeats))):
        _note(f"tool-call prompt {index + 1}/{max(1, int(repeats))}")
        observation = send(CAPABILITY_TOOL_PROMPT)
        analysis = analyze_tool_observation(observation)
        analysis["error"] = str(observation.error or "")
        if analysis["error"]:
            last_error = analysis["error"]
        if analysis["failure"]:
            last_error = str(analysis["failure"])
        runs.append(analysis)
        result.attempts += 1

    first = runs[0]
    if first["structured_tool_call_ok"]:
        result.structured_tool_call_ok = True
    elif first["raw_text_tool_call_detected"] or first.get("error"):
        result.structured_tool_call_ok = False
    else:
        result.structured_tool_call_ok = None
    result.correct_tool_ok = bool(first["correct_tool_ok"])
    result.arguments_valid = bool(first["arguments_valid"])
    result.tool_executed_ok = bool(first["tool_executed_ok"])
    result.tool_result_ok = bool(first["tool_result_ok"])
    result.final_response_ok = bool(first["final_response_ok"])
    result.raw_text_tool_call_detected = any(
        bool(run["raw_text_tool_call_detected"]) for run in runs
    )
    result.mcp_compatible = bool(
        result.structured_tool_call_ok
        and result.correct_tool_ok
        and result.arguments_valid
        and result.tool_executed_ok
        and result.tool_result_ok
    )
    if len(runs) > 1:
        result.repeated_tool_ok = all(
            bool(
                run["structured_tool_call_ok"]
                and run["correct_tool_ok"]
                and run["arguments_valid"]
                and run["tool_executed_ok"]
                and run["tool_result_ok"]
                and run["final_response_ok"]
            )
            for run in runs
        )
    result.capability_state = classify_agent_result(result)
    if not result.failure_reason:
        if result.capability_state == CAP_TOOL_CALL_VERIFIED:
            result.failure_reason = ""
        elif result.capability_state == CAP_TOOL_CALL_UNSUPPORTED:
            result.failure_reason = (
                "Model emitted a tool call as plain text instead of a structured tool invocation."
            )
        elif result.capability_state == CAP_TOOL_SELECTION_UNRELIABLE:
            if not result.correct_tool_ok:
                result.failure_reason = "Structured tool call used the wrong tool."
            elif not result.arguments_valid:
                result.failure_reason = "Structured tool call had invalid arguments."
            elif result.repeated_tool_ok is False:
                result.failure_reason = "Repeated tool-call verification was not reliable."
            else:
                result.failure_reason = "Tool execution was not completed."
        elif result.capability_state == CAP_VERIFICATION_FAILED:
            result.failure_reason = last_error or (
                "Tool call did not return a verified final response."
                if result.structured_tool_call_ok
                else "No structured tool call was observed."
            )
        else:
            result.failure_reason = "Model produced only plain text; no tool call was attempted."
    result.details["summary"] = (
        f"text={'ok' if result.text_generation_ok else 'fail'}"
        f" structured={'yes' if result.structured_tool_call_ok else 'no'}"
        f" tool={'ok' if result.correct_tool_ok else 'no'}"
        f" args={'ok' if result.arguments_valid else 'no'}"
        f" executed={'yes' if result.tool_executed_ok else 'no'}"
        f" result={'ok' if result.tool_result_ok else 'no'}"
        f" final={'ok' if result.final_response_ok else 'no'}"
        f" repeated={'ok' if result.repeated_tool_ok else 'n/a'}"
    )
    result.duration_seconds = time.monotonic() - started
    return result


def _model_digest(model: str) -> str:
    try:
        from aura.integrations.ollama_runtime import OllamaRuntimeManager

        for item in OllamaRuntimeManager().list_models():
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("model") or "")
            if name == model:
                return str(item.get("digest") or "")
    except Exception:
        return ""
    return ""


def _kilocode_environment() -> dict[str, Any]:
    import platform

    return {
        "provider": "ollama",
        "runtime": "kilo-acp",
        "platform": platform.platform(),
        "python": platform.python_version(),
    }


def verify_model_with_kilo_acp(
    model: str,
    *,
    repeats: int = 2,
    timeout_seconds: float = 900.0,
    base_url: str = "",
    progress: Callable[[str], None] | None = None,
) -> AgentCapabilityResult:
    """Live verification through Kilo ACP against a throwaway workspace.

    Uses only the read-only IDE context MCP tool and never changes global Kilo
    or Ollama configuration.
    """
    from aura.integrations.kilo_acp import KiloACPClient, PromptTimeoutPolicy
    from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path

    def _note(message: str) -> None:
        if progress is not None:
            try:
                progress(message)
            except Exception:
                pass

    started = time.monotonic()
    import dataclasses

    client: KiloACPClient | None = None
    session_id = ""
    marker = CAPABILITY_MARKER
    environment = _kilocode_environment()
    digest = _model_digest(model)

    def _failed(reason: str) -> AgentCapabilityResult:
        result = AgentCapabilityResult(
            model=model,
            model_digest=digest,
            environment=environment,
            failure_reason=reason[:400],
            capability_state=CAP_VERIFICATION_FAILED,
            duration_seconds=time.monotonic() - started,
        )
        result.details["summary"] = reason[:300]
        return result

    with tempfile.TemporaryDirectory(prefix="kali-capability-", ignore_cleanup_errors=True) as temp:
        workspace = Path(temp)
        (workspace / CAPABILITY_FILE).write_text(
            f"# Capability check\n\n{marker}\n", encoding="utf-8"
        )
        try:
            resolved_base = (base_url or "http://127.0.0.1:11434").rstrip("/")
            v1_base = resolved_base if resolved_base.endswith("/v1") else resolved_base + "/v1"
            try:
                from aura.integrations.ollama_tool_bridge import ensure_tool_bridge

                v1_base = ensure_tool_bridge(
                    v1_base,
                    native_chat=True,
                    allowed_tools=(CAPABILITY_TOOL_NAME,),
                    num_ctx=16384,
                )
            except Exception:
                pass
            config_path = default_project_config_path(workspace)
            mgr = KiloConfigManager(config_path)
            try:
                from aura.ai.thinking_control import agent_thinking_option

                thinking = agent_thinking_option(resolved_base, model)
            except Exception:
                thinking = None
            mgr.ensure_local_ollama(
                model=model,
                small_model=model,
                base_url=v1_base,
                context=16384,
                output=8192,
                tool_call=True,
                thinking=thinking,
                allow_sidecar_for_jsonc=config_path.suffix.lower() == ".jsonc",
            )
            mgr.ensure_local_agent(
                output=8192,
                mcp_read_only_tools=[f"kali-ide-context_{CAPABILITY_TOOL_SHORT}"],
                allow_sidecar_for_jsonc=config_path.suffix.lower() == ".jsonc",
            )
        except Exception as exc:
            return _failed(f"Could not prepare verification config: {type(exc).__name__}: {exc}")

        collector: dict[str, Any] = {"events": [], "text": ""}
        client = KiloACPClient()

        def _on_event(event: Any) -> None:
            collector["events"].append(event)
            if type(event).__name__ == "AgentMessageDelta":
                collector["text"] += str(getattr(event, "text", "") or "")

        def _on_permission(request: Any) -> None:
            if client is None:
                return
            context = (
                _as_text(getattr(request, "title", ""))
                + " "
                + _as_text(getattr(request, "tool_call", {}))
            ).lower()
            allowed = CAPABILITY_TOOL_SHORT in context or CAPABILITY_TOOL_NAME in context
            kinds = (
                {"allow_once", "allow_always"}
                if allowed
                else {"reject_once", "reject_always"}
            )
            option = next(
                (item for item in request.options if item.kind in kinds),
                None,
            )
            client.resolve_permission(request.request_id, option.option_id if option else None)

        client.on_event = _on_event
        client.on_permission = _on_permission
        try:
            _note("connecting to Kilo ACP")
            client.connect(str(workspace))
            client.initialize()
            mcp_spec = {
                "name": "kali-ide-context",
                "command": sys.executable,
                "args": [
                    "-m",
                    "aura.integrations.ide_context_server",
                    "--root",
                    str(workspace),
                ],
                "env": [],
            }
            session = client.create_session(str(workspace), mcp_servers=[mcp_spec])
            session_id = str(session.get("sessionId") or "")
            if not session_id:
                return _failed("Kilo ACP did not return a session id.")
            client.set_model(session_id, f"ollama/{model}")
            policy = dataclasses.replace(
                PromptTimeoutPolicy.agent(),
                first_event_timeout=min(600.0, float(timeout_seconds)),
                stall_timeout=min(600.0, float(timeout_seconds)),
                prompt_timeout=float(timeout_seconds),
            )

            call_count = 0

            def _send(prompt: str) -> PromptObservation:
                nonlocal session_id, call_count
                if call_count > 0:
                    # A repeat on the same session can answer from the earlier
                    # tool result instead of calling the tool again, which is not
                    # a reliability failure. Use a fresh session per repeat.
                    try:
                        client.close_session(session_id)
                    except Exception:
                        pass
                    try:
                        fresh = client.create_session(
                            str(workspace), mcp_servers=[mcp_spec]
                        )
                        fresh_id = str(fresh.get("sessionId") or "")
                        if not fresh_id:
                            return PromptObservation(
                                error="Kilo ACP did not return a session id."
                            )
                        client.set_model(fresh_id, f"ollama/{model}")
                        session_id = fresh_id
                    except Exception as exc:
                        return PromptObservation(
                            error=f"{type(exc).__name__}: {exc}"
                        )
                call_count += 1
                collector["events"] = []
                collector["text"] = ""
                try:
                    response = client.send_prompt(session_id, prompt, policy=policy)
                    return PromptObservation(
                        events=list(collector["events"]),
                        assistant_text=str(collector["text"]),
                        stop_reason=str(getattr(response, "stop_reason", "") or ""),
                    )
                except Exception as exc:
                    return PromptObservation(
                        events=list(collector["events"]),
                        assistant_text=str(collector["text"]),
                        error=f"{type(exc).__name__}: {exc}",
                    )

            result = run_agent_capability_verification(
                model,
                _send,
                repeats=max(1, int(repeats)),
                model_digest=digest,
                environment=environment,
                progress=progress,
            )
            return result
        except Exception as exc:
            return _failed(f"Verification failed: {type(exc).__name__}: {exc}")
        finally:
            if client is not None:
                try:
                    client.shutdown()
                except Exception:
                    pass
