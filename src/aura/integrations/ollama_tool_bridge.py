"""OpenAI-compatible tool-call normalizer between Kilo ACP and Ollama.

Some local coding models (notably Qwen2.5-Coder) answer a ``tools`` request
with a bare JSON object in ordinary assistant text instead of Ollama's
``<tool_call>...</tool_call>`` form. Ollama therefore exposes no structured
``tool_calls`` and Kilo ACP never executes the tool. This localhost bridge
sits in front of Ollama's ``/v1/chat/completions`` endpoint, forwards every
request unchanged, and only rewrites assistant responses whose whole text is
a JSON tool call for a tool declared in that request.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

DEFAULT_OLLAMA_ORIGIN = "http://127.0.0.1:11434"
DEFAULT_BRIDGE_PORT = 11455
MAX_REQUEST_BYTES = 16 * 1024 * 1024


class _BodyTooLargeError(Exception):
    pass

_TOOL_NAME_KEYS = ("name", "tool", "tool_name", "function")
_ARGUMENT_KEYS = ("arguments", "parameters", "input", "args", "arguments_json")
_TOOL_TAG_RE = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)
_FENCED_BLOCK_RE = re.compile(r"```[^\n`]*\n?(.*?)```", re.DOTALL)


def normalize_ollama_origin(base_url: str) -> str:
    """Return just ``scheme://host:port`` for an Ollama URL that may end in /v1."""
    raw = str(base_url or "").strip() or DEFAULT_OLLAMA_ORIGIN
    parts = urlsplit(raw)
    path = parts.path.rstrip("/")
    if path.lower().endswith("/v1"):
        path = path[:-3].rstrip("/")
    return urlunsplit((parts.scheme or "http", parts.netloc, path, "", "")).rstrip("/")


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    match = _FENCE_RE.match(stripped)
    return match.group(1).strip() if match else stripped


def _declared_tool_names(request: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    tools = request.get("tools")
    if not isinstance(tools, list):
        return names
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function") if isinstance(tool.get("function"), dict) else tool
        name = function.get("name") if isinstance(function, dict) else None
        if isinstance(name, str) and name.strip():
            names.add(name.strip())
    return names


def _name_tokens(name: str) -> list[str]:
    return [part for part in re.split(r"[^a-zA-Z0-9]+", str(name or "").lower()) if part]


def resolve_declared_tool_name(name: str, allowed: set[str]) -> str | None:
    """Return the declared tool name for an exact or near-miss model name.

    Some local models mangle MCP tool names, e.g. ``kali-ide-read_file`` for
    ``kali-ide-context_ide_read_file``. A near-miss is accepted only when its
    parts are an ordered subsequence of exactly one declared tool name.
    """
    if not allowed:
        return name
    if name in allowed:
        return name
    wanted = _name_tokens(name)
    if not wanted:
        return None
    matches: list[str] = []
    for candidate in sorted(allowed):
        parts = iter(_name_tokens(candidate))
        if all(token in parts for token in wanted):
            matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def _candidate_call(payload: Any, allowed: set[str]) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    name_key = next((key for key in _TOOL_NAME_KEYS if key in payload), None)
    if name_key is None:
        return None
    name = payload.get(name_key)
    arguments: Any = None
    if name_key == "function" and isinstance(name, dict):
        arguments = name.get("arguments", name.get("parameters"))
        name = name.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    name = name.strip()
    if allowed:
        resolved = resolve_declared_tool_name(name, allowed)
        if resolved is None:
            return None
        name = resolved
    if arguments is None:
        arg_key = next((key for key in _ARGUMENT_KEYS if key in payload), None)
        arguments = payload.get(arg_key) if arg_key is not None else None
    if arguments is None:
        arguments = {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except Exception:
            return None
    if not isinstance(arguments, dict):
        return None
    return {
        "id": f"call_{uuid.uuid4().hex[:24]}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
    }


def _expand_payloads(parsed: Any) -> list[Any]:
    if isinstance(parsed, list):
        return list(parsed)
    if isinstance(parsed, dict):
        nested = parsed.get("tool_calls")
        if isinstance(nested, list):
            return list(nested)
        if isinstance(parsed.get("function_call"), dict):
            return [parsed["function_call"]]
        return [parsed]
    return []


def _load_json_object(text: str) -> Any:
    """Parse JSON, tolerating a small model's trailing stray closing bracket."""
    try:
        return json.loads(text)
    except Exception:
        pass
    candidate = text.rstrip()
    for _ in range(3):
        if not candidate or candidate[-1] not in "}]":
            break
        candidate = candidate[:-1].rstrip()
        try:
            return json.loads(candidate)
        except Exception:
            continue
    return None


def parse_plain_text_tool_calls(text: str, allowed_tools: set[str]) -> list[dict[str, Any]]:
    """Extract OpenAI-shaped tool calls from assistant plain text.

    Returns an empty list unless the text is entirely a tool-call payload for
    a tool declared in the originating request.
    """
    if not allowed_tools or not isinstance(text, str):
        return []
    raw = text.strip()
    if not raw:
        return []
    blocks = _TOOL_TAG_RE.findall(raw)
    payloads: list[Any] = []
    if blocks:
        for block in blocks:
            payload = _load_json_object(_strip_fences(block))
            if payload is not None:
                payloads.extend(_expand_payloads(payload))
    else:
        cleaned = _strip_fences(raw)
        if cleaned and cleaned[0] in "{[":
            payload = _load_json_object(cleaned)
            if payload is not None:
                payloads = _expand_payloads(payload)
        if not payloads:
            # Models often emit several fenced JSON blocks back to back (one
            # tool call per file). Accept that only when the whole response is
            # fenced blocks; mixed prose is left as plain text.
            fences = [
                match.group(1).strip()
                for match in _FENCED_BLOCK_RE.finditer(raw)
            ]
            if fences and not _FENCED_BLOCK_RE.sub("", raw).strip():
                for block in fences:
                    payload = _load_json_object(block)
                    if payload is not None:
                        payloads.extend(_expand_payloads(payload))
        if not payloads:
            return []
    calls: list[dict[str, Any]] = []
    for payload in payloads:
        call = _candidate_call(payload, allowed_tools)
        if call is not None:
            calls.append(call)
    return calls


def _looks_like_tool_call_prefix(text: str) -> bool | None:
    """Return True/False once a decision is possible, None for leading whitespace."""
    stripped = text.lstrip()
    if not stripped:
        return None
    # A fence may wrap the JSON tool call (models often emit ```json ... ```),
    # and the opening backticks can be split across stream chunks.
    return stripped[0] in "{[`" or stripped.lower().startswith("<tool_call>")


def _sse_event(payload: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


def _openai_messages_to_ollama(messages: Any) -> list[dict[str, Any]]:
    """Translate OpenAI chat messages into Ollama's native ``/api/chat`` shape."""
    converted: list[dict[str, Any]] = []
    if not isinstance(messages, list):
        return converted
    tool_names_by_id: dict[str, str] = {}
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "user")
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict)
                and part.get("type") in (None, "text", "input_text")
            )
        if content is None:
            content = ""
        out: dict[str, Any] = {"role": role, "content": content}
        if role == "assistant" and isinstance(message.get("tool_calls"), list):
            calls: list[dict[str, Any]] = []
            for call in message["tool_calls"]:
                if not isinstance(call, dict):
                    continue
                fn = call.get("function") if isinstance(call.get("function"), dict) else {}
                name = str(fn.get("name") or "")
                arguments = fn.get("arguments")
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except Exception:
                        arguments = {}
                if not isinstance(arguments, dict):
                    arguments = {}
                call_id = str(call.get("id") or f"call_{uuid.uuid4().hex[:24]}")
                if name:
                    tool_names_by_id[call_id] = name
                calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": arguments},
                    }
                )
            if calls:
                out["tool_calls"] = calls
        elif role == "tool":
            call_id = str(message.get("tool_call_id") or "")
            name = str(message.get("name") or "") or tool_names_by_id.get(call_id, "")
            if name:
                out["tool_name"] = name
        converted.append(out)
    return converted


def _to_ollama_chat_payload(
    payload: dict[str, Any], *, num_ctx: int | None = None
) -> dict[str, Any]:
    """Build the native ``/api/chat`` body, preserving context length and tools."""
    native: dict[str, Any] = {
        "model": str(payload.get("model") or ""),
        "messages": _openai_messages_to_ollama(payload.get("messages")),
        "stream": bool(payload.get("stream")),
    }
    tools = payload.get("tools")
    if isinstance(tools, list) and tools:
        native["tools"] = tools
    options: dict[str, Any] = {}
    if num_ctx and int(num_ctx) > 0:
        options["num_ctx"] = int(num_ctx)
    for source, target in (
        ("temperature", "temperature"),
        ("top_p", "top_p"),
        ("max_tokens", "num_predict"),
        ("num_predict", "num_predict"),
        ("seed", "seed"),
        ("stop", "stop"),
    ):
        value = payload.get(source)
        if value is not None:
            options[target] = value
    if options:
        native["options"] = options
    return native


def _native_tool_call_to_openai(call: Any) -> dict[str, Any] | None:
    if not isinstance(call, dict):
        return None
    fn = call.get("function") if isinstance(call.get("function"), dict) else {}
    name = str(fn.get("name") or "")
    if not name:
        return None
    arguments = fn.get("arguments")
    if isinstance(arguments, dict):
        arguments = json.dumps(arguments, ensure_ascii=False)
    elif not isinstance(arguments, str):
        arguments = "{}"
    return {
        "id": str(call.get("id") or f"call_{uuid.uuid4().hex[:24]}"),
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def _ollama_message_to_openai(message: Any, allowed_tools: set[str]) -> dict[str, Any]:
    """Convert one native Ollama assistant message into an OpenAI message."""
    if not isinstance(message, dict):
        message = {}
    content = message.get("content")
    if not isinstance(content, str):
        content = ""
    tool_calls: list[dict[str, Any]] = []
    raw_calls = message.get("tool_calls")
    if isinstance(raw_calls, list):
        for call in raw_calls:
            converted = _native_tool_call_to_openai(call)
            if converted is not None:
                tool_calls.append(converted)
    if not tool_calls and content:
        parsed = parse_plain_text_tool_calls(content, allowed_tools)
        if parsed:
            tool_calls = parsed
            content = ""
    out: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        out["tool_calls"] = tool_calls
    return out


class _BridgeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream: str = DEFAULT_OLLAMA_ORIGIN
    native_chat: bool = False
    allowed_tools: frozenset[str] | None = None
    num_ctx: int | None = None

    def log_message(self, fmt: str, *args: Any) -> None:  # keep stderr quiet
        return

    def _read_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length") or "0"
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            raise _BodyTooLargeError("invalid Content-Length") from None
        if length < 0:
            raise _BodyTooLargeError("invalid Content-Length")
        if length > MAX_REQUEST_BYTES:
            raise _BodyTooLargeError(
                f"request body exceeds {MAX_REQUEST_BYTES} bytes"
            )
        if length:
            return self.rfile.read(length)
        encoding = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in encoding:
            chunks = bytearray()
            while True:
                line = self.rfile.readline().strip()
                if not line:
                    break
                try:
                    size = int(line.split(b";")[0], 16)
                except ValueError:
                    raise _BodyTooLargeError("invalid chunked request body") from None
                if size == 0:
                    self.rfile.readline()
                    break
                if len(chunks) + size > MAX_REQUEST_BYTES:
                    raise _BodyTooLargeError(
                        f"request body exceeds {MAX_REQUEST_BYTES} bytes"
                    )
                chunks += self.rfile.read(size)
                self.rfile.read(2)
            return bytes(chunks)
        return b""

    def _drain_oversized_body(self) -> None:
        """Discard a bounded remainder so the 413 response is not lost to a reset."""
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except (TypeError, ValueError):
            return
        remaining = min(max(length, 0), 1024 * 1024)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)

    def _send_error(self, status: int, message: str) -> None:
        self._send_bytes(
            status,
            "application/json",
            json.dumps({"error": {"message": message}}).encode("utf-8"),
        )

    def _open_upstream(self, body: bytes) -> tuple[httpx.Client, httpx.Response]:
        url = f"{self.upstream}{self.path}"
        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in {"host", "content-length", "connection", "accept-encoding"}
        }
        client = httpx.Client(timeout=httpx.Timeout(1800.0, connect=10.0))
        request = client.build_request(
            self.command, url, headers=headers, content=body if body else None
        )
        response = client.send(request, stream=True)
        return client, response

    def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _passthrough(self, body: bytes) -> None:
        try:
            client, response = self._open_upstream(body)
        except Exception as exc:
            self._send_error(502, f"Ollama bridge upstream error: {type(exc).__name__}")
            return
        try:
            data = response.read()
            self._send_bytes(
                response.status_code,
                response.headers.get("content-type", "application/json"),
                data,
            )
        finally:
            response.close()
            client.close()

    def do_GET(self) -> None:  # noqa: N802
        self._passthrough(b"")

    def do_POST(self) -> None:  # noqa: N802
        try:
            body = self._read_body()
        except _BodyTooLargeError as exc:
            self._drain_oversized_body()
            self._send_error(413, str(exc))
            return
        request_payload: dict[str, Any] = {}
        try:
            parsed_request = json.loads(body.decode("utf-8"))
            if isinstance(parsed_request, dict):
                request_payload = parsed_request
        except Exception:
            request_payload = {}
        path = self.path.split("?", 1)[0].rstrip("/")
        if not path.endswith("/chat/completions") or not request_payload:
            self._passthrough(body)
            return
        if self.native_chat:
            filtered = dict(request_payload)
            self._filter_declared_tools(filtered)
            allowed_tools = _declared_tool_names(filtered)
            self._proxy_native_chat(filtered, allowed_tools)
            return
        allowed_tools = _declared_tool_names(request_payload)
        stream = bool(request_payload.get("stream"))
        try:
            client, response = self._open_upstream(body)
        except Exception as exc:
            self._send_error(502, f"Ollama bridge upstream error: {type(exc).__name__}")
            return
        try:
            if response.status_code != 200:
                self._send_bytes(
                    response.status_code,
                    response.headers.get("content-type", "application/json"),
                    response.read(),
                )
                return
            if stream:
                self._relay_stream(response, request_payload, allowed_tools)
            else:
                self._relay_json(response, allowed_tools)
        finally:
            response.close()
            client.close()

    def _filter_declared_tools(self, payload: dict[str, Any]) -> None:
        """Keep only the deployment's allowlisted tools in the model request.

        Kilo advertises its full built-in catalogue alongside the MCP tools,
        which bloats the prompt for small local models and invites calls to
        edit/shell tools the compact agent cannot execute. When the deployment
        supplies an allowlist, strip everything else before it reaches Ollama.
        """
        allowlist = self.allowed_tools
        if allowlist is None:
            return
        tools = payload.get("tools")
        if not isinstance(tools, list):
            return
        kept: list[Any] = []
        for tool in tools:
            fn = tool.get("function") if isinstance(tool, dict) else None
            name = str(fn.get("name") or "") if isinstance(fn, dict) else ""
            if name in allowlist:
                kept.append(tool)
        if kept:
            payload["tools"] = kept
        else:
            payload.pop("tools", None)
            payload.pop("tool_choice", None)

    def _start_sse(self) -> bool:
        """Send SSE headers; return False when the client already disconnected."""
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
        except OSError:
            return False
        return True

    def _proxy_native_chat(
        self, payload: dict[str, Any], allowed_tools: set[str]
    ) -> None:
        """Forward an OpenAI chat request through Ollama's native ``/api/chat``.

        The OpenAI-compatible endpoint ignores ``num_ctx`` and silently resets
        the model slot to Ollama's 4096-token default. Native chat honours
        ``options.num_ctx``, which keeps the configured context (and therefore
        the prompt and tool schema) intact.
        """
        native_body = json.dumps(
            _to_ollama_chat_payload(payload, num_ctx=self.num_ctx),
            ensure_ascii=False,
        ).encode("utf-8")
        url = f"{self.upstream}/api/chat"
        client = httpx.Client(timeout=httpx.Timeout(1800.0, connect=10.0))
        try:
            request = client.build_request(
                "POST",
                url,
                headers={"Content-Type": "application/json"},
                content=native_body,
            )
            response = client.send(request, stream=True)
        except Exception as exc:
            client.close()
            self._send_error(502, f"Ollama bridge upstream error: {type(exc).__name__}")
            return
        try:
            if response.status_code != 200:
                self._send_bytes(
                    response.status_code,
                    response.headers.get("content-type", "application/json"),
                    response.read(),
                )
                return
            if bool(payload.get("stream")):
                self._relay_native_stream(response, payload, allowed_tools)
            else:
                self._relay_native_json(response, allowed_tools)
        finally:
            response.close()
            client.close()

    def _relay_native_json(self, response: httpx.Response, allowed_tools: set[str]) -> None:
        raw = response.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_bytes(200, "application/json", raw)
            return
        if not isinstance(payload, dict):
            self._send_bytes(200, "application/json", raw)
            return
        message = _ollama_message_to_openai(payload.get("message"), allowed_tools)
        finish_reason = "tool_calls" if message.get("tool_calls") else "stop"
        if not message.get("tool_calls") and payload.get("done_reason") == "length":
            finish_reason = "length"
        converted: dict[str, Any] = {
            "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": str(payload.get("model") or ""),
            "choices": [
                {"index": 0, "message": message, "finish_reason": finish_reason}
            ],
        }
        prompt_tokens = payload.get("prompt_eval_count")
        completion_tokens = payload.get("eval_count")
        if isinstance(prompt_tokens, int) or isinstance(completion_tokens, int):
            prompt_tokens = int(prompt_tokens or 0)
            completion_tokens = int(completion_tokens or 0)
            converted["usage"] = {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            }
        self._send_bytes(
            200,
            "application/json",
            json.dumps(converted, ensure_ascii=False).encode("utf-8"),
        )

    def _relay_native_stream(
        self,
        response: httpx.Response,
        request_payload: dict[str, Any],
        allowed_tools: set[str],
    ) -> None:
        if not self._start_sse():
            return

        meta = {
            "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": str(request_payload.get("model") or ""),
        }

        def write_chunk(chunk: dict[str, Any]) -> None:
            self.wfile.write(_sse_event(chunk))
            self.wfile.flush()

        buffering: bool | None = None
        buffered_content: list[str] = []
        finish_reason = ""
        tool_emitted = False
        try:
            for line in response.iter_lines():
                line = line.strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except Exception:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if chunk.get("error"):
                    text = str(chunk["error"])
                    write_chunk(
                        {
                            **meta,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"role": "assistant", "content": text},
                                    "finish_reason": None,
                                }
                            ],
                        }
                    )
                    finish_reason = "stop"
                    continue
                message = chunk.get("message")
                if isinstance(message, dict):
                    native_calls = message.get("tool_calls")
                    if isinstance(native_calls, list) and native_calls:
                        deltas = []
                        for index, call in enumerate(native_calls):
                            converted = _native_tool_call_to_openai(call)
                            if converted is None:
                                continue
                            deltas.append(
                                {
                                    "index": index,
                                    "id": converted["id"],
                                    "type": "function",
                                    "function": converted["function"],
                                }
                            )
                        if deltas:
                            write_chunk(
                                {
                                    **meta,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {"tool_calls": deltas},
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                            )
                            tool_emitted = True
                            finish_reason = "tool_calls"
                        continue
                    content = message.get("content")
                    if isinstance(content, str) and content:
                        if buffering is None:
                            stripped = content.lstrip()
                            if stripped:
                                buffering = stripped[0] in "{[`"
                        if buffering:
                            buffered_content.append(content)
                        else:
                            write_chunk(
                                {
                                    **meta,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {"role": "assistant", "content": content},
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                            )
                if chunk.get("done"):
                    if not tool_emitted and chunk.get("done_reason") == "length":
                        finish_reason = "length"
        except (httpx.HTTPError, OSError):
            pass

        if buffering:
            full_text = "".join(buffered_content)
            calls = parse_plain_text_tool_calls(full_text, allowed_tools)
            if calls:
                write_chunk(
                    {
                        **meta,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "index": index,
                                            "id": call["id"],
                                            "type": "function",
                                            "function": call["function"],
                                        }
                                        for index, call in enumerate(calls)
                                    ],
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                )
                tool_emitted = True
                finish_reason = "tool_calls"
            elif full_text:
                write_chunk(
                    {
                        **meta,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "content": full_text},
                                "finish_reason": None,
                            }
                        ],
                    }
                )
        write_chunk(
            {
                **meta,
                "choices": [
                    {
                        "index": 0,
                        "delta": {},
                        "finish_reason": finish_reason
                        or ("tool_calls" if tool_emitted else "stop"),
                    }
                ],
            }
        )
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def _relay_json(self, response: httpx.Response, allowed_tools: set[str]) -> None:
        raw = response.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_bytes(200, "application/json", raw)
            return
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            message = choices[0].get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and not message.get("tool_calls"):
                    calls = parse_plain_text_tool_calls(content, allowed_tools)
                    if calls:
                        message["content"] = ""
                        message["tool_calls"] = calls
                        choices[0]["finish_reason"] = "tool_calls"
        self._send_bytes(
            200, "application/json", json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )

    def _relay_stream(
        self,
        response: httpx.Response,
        request_payload: dict[str, Any],
        allowed_tools: set[str],
    ) -> None:
        if not self._start_sse():
            return

        meta = {
            "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": str(request_payload.get("model") or ""),
        }
        buffered_content: list[str] = []
        buffering: bool | None = None
        relayed = False
        finish_reason = ""

        def write_chunk(chunk: dict[str, Any]) -> None:
            self.wfile.write(_sse_event(chunk))
            self.wfile.flush()

        try:
            for line in response.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except Exception:
                    continue
                if not isinstance(chunk, dict):
                    continue
                for key in ("id", "model", "created"):
                    if chunk.get(key):
                        meta[key] = chunk[key]
                choices = chunk.get("choices") or []
                if not choices or not isinstance(choices[0], dict):
                    # Upstream error or informational chunks carry no choices;
                    # pass them through instead of silently dropping them.
                    write_chunk(chunk)
                    continue
                choice = choices[0]
                if choice.get("finish_reason"):
                    finish_reason = str(choice["finish_reason"])
                delta = choice.get("delta")
                if not isinstance(delta, dict):
                    delta = {}
                content = delta.get("content")
                has_tool_calls = bool(delta.get("tool_calls"))
                if isinstance(content, str) and content:
                    if buffering is None:
                        decision = _looks_like_tool_call_prefix(content)
                        if decision is None:
                            # Leading whitespace only: stay undecided and hold it
                            # so a following fence/JSON prefix is still detected.
                            if not has_tool_calls:
                                buffered_content.append(content)
                                continue
                            decision = True
                        buffering = decision
                        relayed = not buffering
                        if not buffering and buffered_content:
                            held_text = "".join(buffered_content)
                            buffered_content.clear()
                            if held_text:
                                write_chunk(
                                    {
                                        **meta,
                                        "choices": [
                                            {
                                                "index": 0,
                                                "delta": {
                                                    "role": "assistant",
                                                    "content": held_text,
                                                },
                                                "finish_reason": None,
                                            }
                                        ],
                                    }
                                )
                    if buffering:
                        buffered_content.append(content)
                        if not has_tool_calls:
                            continue
                elif has_tool_calls and buffering is None:
                    buffering = False
                    relayed = True
                if has_tool_calls:
                    # Native structured tool calls are already in OpenAI shape:
                    # relay them unchanged instead of dropping them while
                    # waiting for assistant text. A brace-leading text prefix
                    # that was held back is flushed first so nothing is lost.
                    if buffering:
                        buffered_text = "".join(buffered_content)
                        buffered_content.clear()
                        buffering = False
                        if buffered_text:
                            write_chunk(
                                {
                                    **meta,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {
                                                "role": "assistant",
                                                "content": buffered_text,
                                            },
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                            )
                    else:
                        buffering = False
                    relayed = True
                if relayed:
                    write_chunk(chunk)
        except (httpx.HTTPError, OSError):
            # Upstream stream failed mid-response; fall through so the client
            # still receives whatever was already produced and a closing event.
            pass

        if buffering:
            full_text = "".join(buffered_content)
            calls = parse_plain_text_tool_calls(full_text, allowed_tools)
            if calls:
                write_chunk(
                    {
                        **meta,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "index": index,
                                            "id": call["id"],
                                            "type": "function",
                                            "function": call["function"],
                                        }
                                        for index, call in enumerate(calls)
                                    ],
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                )
                write_chunk(
                    {
                        **meta,
                        "choices": [
                            {"index": 0, "delta": {}, "finish_reason": "tool_calls"}
                        ],
                    }
                )
            else:
                if full_text:
                    write_chunk(
                        {
                            **meta,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"role": "assistant", "content": full_text},
                                    "finish_reason": None,
                                }
                            ],
                        }
                    )
                write_chunk(
                    {
                        **meta,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {},
                                "finish_reason": finish_reason or "stop",
                            }
                        ],
                    }
                )
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        else:
            if not relayed:
                write_chunk(
                    {
                        **meta,
                        "choices": [
                            {"index": 0, "delta": {}, "finish_reason": finish_reason or "stop"}
                        ],
                    }
                )
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()


class OllamaToolBridge:
    """Runs the normalizing proxy on a background thread."""

    def __init__(
        self,
        upstream_base_url: str = DEFAULT_OLLAMA_ORIGIN,
        port: int = 0,
        *,
        native_chat: bool = False,
        allowed_tools: frozenset[str] | None = None,
        num_ctx: int | None = None,
    ) -> None:
        self.upstream = normalize_ollama_origin(upstream_base_url)
        self._requested_port = int(port)
        self.native_chat = bool(native_chat)
        self.allowed_tools = allowed_tools
        self.num_ctx = int(num_ctx) if num_ctx and int(num_ctx) > 0 else None
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return int(self._server.server_address[1]) if self._server is not None else 0

    @property
    def v1_base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    @property
    def alive(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    @staticmethod
    def _port_in_use(port: int) -> bool:
        if port <= 0:
            return False
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.25)
            return probe.connect_ex(("127.0.0.1", port)) == 0

    def start(self) -> None:
        if self.alive:
            return
        if self._port_in_use(self._requested_port):
            # On Windows SO_REUSEADDR lets a second server bind an occupied
            # port, which would leave stale bridge code answering requests.
            raise OSError(
                f"Ollama tool bridge port {self._requested_port} is already in use"
            )
        handler = type(
            "BridgeHandler",
            (_BridgeHandler,),
            {
                "upstream": self.upstream,
                "native_chat": self.native_chat,
                "allowed_tools": self.allowed_tools,
                "num_ctx": self.num_ctx,
            },
        )
        self._server = ThreadingHTTPServer(("127.0.0.1", self._requested_port), handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="ollama-tool-bridge",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)


_bridge_lock = threading.Lock()
_bridge: OllamaToolBridge | None = None


def ensure_tool_bridge(
    upstream_base_url: str = DEFAULT_OLLAMA_ORIGIN,
    *,
    port: int | None = None,
    native_chat: bool = False,
    allowed_tools: list[str] | tuple[str, ...] | frozenset[str] | None = None,
    num_ctx: int | None = None,
) -> str:
    """Return the ``/v1`` base URL of a running bridge for this Ollama origin.

    ``native_chat`` swaps the OpenAI-compatible upstream call for Ollama's
    native ``/api/chat`` (needed to honour ``num_ctx``); ``allowed_tools``
    limits the declared tools sent to the model.
    """
    upstream = normalize_ollama_origin(upstream_base_url)
    requested_port = DEFAULT_BRIDGE_PORT if port is None else int(port)
    allowlist = (
        None
        if allowed_tools is None
        else frozenset(str(name) for name in allowed_tools if str(name).strip())
    )
    ctx = int(num_ctx) if num_ctx and int(num_ctx) > 0 else None
    global _bridge
    with _bridge_lock:
        if (
            _bridge is not None
            and _bridge.alive
            and _bridge.upstream == upstream
            and _bridge.native_chat == bool(native_chat)
            and _bridge.allowed_tools == allowlist
            and _bridge.num_ctx == ctx
        ):
            return _bridge.v1_base_url
        if _bridge is not None:
            _bridge.stop()
        bridge = OllamaToolBridge(
            upstream,
            port=requested_port,
            native_chat=native_chat,
            allowed_tools=allowlist,
            num_ctx=ctx,
        )
        try:
            bridge.start()
        except OSError:
            if requested_port == 0:
                raise
            bridge = OllamaToolBridge(
                upstream,
                port=0,
                native_chat=native_chat,
                allowed_tools=allowlist,
                num_ctx=ctx,
            )
            bridge.start()
        _bridge = bridge
        return bridge.v1_base_url


def stop_tool_bridge() -> None:
    global _bridge
    with _bridge_lock:
        if _bridge is not None:
            _bridge.stop()
            _bridge = None
