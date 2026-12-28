"""MCP (Model Context Protocol) client for external tool servers.

Connects to stdio MCP servers (newline-delimited JSON-RPC 2.0, the MCP stdio
transport), performs the initialize handshake, discovers tools and proxies
tool calls. Tools are exposed to the agent under qualified names
``mcp_<server>_<tool>`` so they can never collide with built-in tools.

Servers are configured in a JSON file (default: ``<data_dir>/mcp_servers.json``;
project-scoped settings live in ``<workspace>/.kilocode/mcp_servers.json``):

    {"servers": [{"name": "files", "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"],
      "env": {}, "enabled": true, "trusted": false}]}
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.core.config import data_dir
from aura.integrations.acp_transport import ACPTransport

MCP_PROTOCOL_VERSION = "2024-11-05"
_DEFAULT_TIMEOUT = 15.0
_CALL_TIMEOUT = 120.0
_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_KILO_TOOL_NAME_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_-]*_[A-Za-z0-9][A-Za-z0-9_-]*$"
)


def validate_kilo_tool_name(name: str) -> str:
    """Validate a namespaced Kilo tool name without wildcards or whitespace."""
    value = str(name or "").strip()
    if not value or not _KILO_TOOL_NAME_RE.fullmatch(value):
        raise ValueError(
            f"Invalid explicit MCP tool name: {name!r}; expected <server>_<tool>"
        )
    return value


class MCPError(RuntimeError):
    """Base error for MCP client failures."""


@dataclass
class MCPServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    trusted: bool = False  # trusted servers auto-approve tool calls
    read_only_tools: list[str] = field(default_factory=list)

    def kilo_read_only_tool_names(self) -> list[str]:
        """Namespaced Kilo ACP tool names explicitly allowed for this server."""
        names: list[str] = []
        for tool in self.read_only_tools:
            raw = str(tool).strip()
            if not raw:
                continue
            if not _TOOL_NAME_RE.fullmatch(raw):
                raise ValueError(
                    f"Invalid read-only tool name for '{self.name}': {tool!r}"
                )
            names.append(validate_kilo_tool_name(f"{_slug(self.name)}_{_slug(raw)}"))
        return names

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "command": self.command,
            "args": list(self.args),
            "env": dict(self.env),
            "enabled": self.enabled,
            "trusted": self.trusted,
            "read_only_tools": list(self.read_only_tools),
        }

    def to_acp_spec(self) -> dict[str, Any]:
        """ACP v1 stdio server entry for ``session/new``/``session/load``."""
        import shutil

        command = self.command
        if command and not Path(command).is_absolute():
            resolved = shutil.which(command)
            if resolved:
                command = str(Path(resolved).resolve())
        return {
            "name": _slug(self.name),
            "command": command,
            "args": list(self.args),
            "env": [{"name": k, "value": v} for k, v in self.env.items()],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> MCPServerConfig:
        return cls(
            name=str(raw.get("name", "")).strip(),
            command=str(raw.get("command", "")).strip(),
            args=[str(a) for a in raw.get("args", [])],
            env={str(k): str(v) for k, v in (raw.get("env") or {}).items()},
            enabled=bool(raw.get("enabled", True)),
            trusted=bool(raw.get("trusted", False)),
            read_only_tools=[
                str(item).strip()
                for item in (raw.get("read_only_tools") or [])
                if str(item).strip()
            ],
        )


@dataclass
class MCPToolInfo:
    server: str
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)

    @property
    def qualified_name(self) -> str:
        return f"mcp_{self.server}_{self.name}"

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.qualified_name,
                "description": (self.description or f"MCP tool {self.name} from server {self.server}")[:800],
                "parameters": self.input_schema or {"type": "object", "properties": {}},
            },
        }


def _slug(text: str) -> str:
    """Reduce a server/tool name to chars valid in OpenAI function names."""
    return re.sub(r"[^a-zA-Z0-9_-]", "_", text).strip("_") or "srv"


class MCPSession:
    """One connected MCP server over stdio."""

    def __init__(self, config: MCPServerConfig, startup_timeout: float = _DEFAULT_TIMEOUT) -> None:
        self.config = config
        self._timeout = startup_timeout
        self._transport: ACPTransport | None = None
        self._tools: list[MCPToolInfo] = []
        self._lock = threading.Lock()
        self.server_info: dict[str, Any] = {}

    @property
    def connected(self) -> bool:
        return self._transport is not None and self._transport.is_open

    def _slug_name(self) -> str:
        return _slug(self.config.name)

    def start(self) -> None:
        """Spawn the server process and run the MCP initialize handshake."""
        if not self.config.command:
            raise MCPError(f"MCP server '{self.config.name}' has no command")
        env = None
        if self.config.env:
            import os

            env = dict(os.environ)
            env.update(self.config.env)
        try:
            proc = subprocess.Popen(
                [self.config.command, *self.config.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=env,
            )
        except OSError as exc:
            raise MCPError(f"Failed to start MCP server '{self.config.name}': {exc}") from exc
        try:
            self._transport = ACPTransport(proc)
            result = self._transport.request(
                "initialize",
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "aura-ide", "version": "1.0"},
                },
                timeout=self._timeout,
            )
            self.server_info = result if isinstance(result, dict) else {}
            self._transport.notify("notifications/initialized", {})
        except Exception as exc:
            self.close()
            raise MCPError(
                f"MCP handshake failed for '{self.config.name}': "
                f"{getattr(self._transport, 'stderr_tail', '')[-400:]}{exc}"
            ) from exc

    def list_tools(self) -> list[MCPToolInfo]:
        if not self.connected:
            raise MCPError(f"MCP server '{self.config.name}' is not connected")
        with self._lock:
            try:
                result = self._transport.request("tools/list", {}, timeout=self._timeout)
            except Exception as exc:
                raise MCPError(
                    f"MCP server '{self.config.name}' tools/list failed: {exc}"
                ) from exc
        tools: list[MCPToolInfo] = []
        for raw in (result or {}).get("tools", []):
            tools.append(
                MCPToolInfo(
                    server=self._slug_name(),
                    name=_slug(str(raw.get("name", ""))),
                    description=str(raw.get("description", "")),
                    input_schema=raw.get("inputSchema") or {},
                )
            )
        self._tools = tools
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if not self.connected:
            raise MCPError(f"MCP server '{self.config.name}' is not connected")
        with self._lock:
            try:
                result = self._transport.request(
                    "tools/call", {"name": name, "arguments": arguments}, timeout=_CALL_TIMEOUT
                )
            except Exception as exc:
                raise MCPError(
                    f"MCP tool '{self.config.name}:{name}' failed: {exc}"
                ) from exc
        result = result or {}
        return {
            "content": result.get("content", []),
            "isError": bool(result.get("isError", False)),
        }

    def close(self) -> None:
        if self._transport is not None:
            try:
                self._transport.close()
            except Exception:
                pass
            self._transport = None


def project_mcp_config_path(root: Path | str) -> Path:
    """Project-local MCP settings, isolated from other workspaces."""
    return Path(root).expanduser().resolve() / ".kilocode" / "mcp_servers.json"


def mcp_manager_for_workspace(
    root: Path | str | None,
    fallback: MCPManager | None = None,
) -> MCPManager | None:
    """Return the settings manager scoped to ``root`` when one is open."""
    if root is None:
        return fallback
    return MCPManager(config_path=project_mcp_config_path(Path(root)))


_FAILED_SERVER_CACHE: dict[tuple[str, str], tuple[tuple[object, ...], str]] = {}
_FAILED_SERVER_LOCK = threading.Lock()


def _server_fingerprint(config: MCPServerConfig) -> tuple[object, ...]:
    return (
        config.command,
        tuple(config.args),
        tuple(sorted(config.env.items())),
        bool(config.enabled),
    )


class MCPManager:
    """Configures, connects to and aggregates tools from MCP servers."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = Path(config_path) if config_path else data_dir() / "mcp_servers.json"
        self._configs: list[MCPServerConfig] = []
        self._sessions: dict[str, MCPSession] = {}
        self._lock = threading.Lock()
        self.load()

    def _cache_key(self, name: str) -> tuple[str, str]:
        return (str(self.config_path.resolve()), name)

    def startup_failure(self, name: str) -> str:
        cfg = next((c for c in self._configs if c.name == name), None)
        if cfg is None:
            return ""
        with _FAILED_SERVER_LOCK:
            entry = _FAILED_SERVER_CACHE.get(self._cache_key(name))
        if entry is None:
            return ""
        fingerprint, error = entry
        if fingerprint != _server_fingerprint(cfg):
            with _FAILED_SERVER_LOCK:
                _FAILED_SERVER_CACHE.pop(self._cache_key(name), None)
            return ""
        return error

    def is_known_unavailable(self, name: str) -> bool:
        return bool(self.startup_failure(name))

    # -- configuration -----------------------------------------------------
    def load(self) -> None:
        self._configs = []
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            for entry in raw.get("servers", []):
                cfg = MCPServerConfig.from_dict(entry)
                if cfg.name and cfg.command:
                    self._configs.append(cfg)
        except FileNotFoundError:
            pass
        except Exception:
            self._configs = []

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"servers": [cfg.to_dict() for cfg in self._configs]}
        self.config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def servers(self) -> list[MCPServerConfig]:
        return list(self._configs)

    def add_server(self, config: MCPServerConfig) -> None:
        config.kilo_read_only_tool_names()
        self._configs = [c for c in self._configs if c.name != config.name]
        self._configs.append(config)
        self.save()
        with _FAILED_SERVER_LOCK:
            _FAILED_SERVER_CACHE.pop(self._cache_key(config.name), None)

    def remove_server(self, name: str) -> bool:
        before = len(self._configs)
        self._configs = [c for c in self._configs if c.name != name]
        if len(self._configs) != before:
            self.save()
            with _FAILED_SERVER_LOCK:
                _FAILED_SERVER_CACHE.pop(self._cache_key(name), None)
            return True
        return False

    def set_enabled(self, name: str, enabled: bool) -> bool:
        for cfg in self._configs:
            if cfg.name == name:
                cfg.enabled = enabled
                self.save()
                with _FAILED_SERVER_LOCK:
                    _FAILED_SERVER_CACHE.pop(self._cache_key(name), None)
                return True
        return False

    # -- connections ---------------------------------------------------------
    def connect(self, name: str) -> str:
        """Connect (or reconnect) one enabled server. Returns a status string."""
        cfg = next((c for c in self._configs if c.name == name), None)
        if cfg is None:
            return f"{name}: not configured"
        if not cfg.enabled:
            return f"{name}: disabled"
        session = MCPSession(cfg)
        try:
            session.start()
            session.list_tools()
        except Exception as exc:
            session.close()
            with _FAILED_SERVER_LOCK:
                _FAILED_SERVER_CACHE[self._cache_key(name)] = (
                    _server_fingerprint(cfg),
                    str(exc),
                )
            return f"{name}: error ({exc})"
        with self._lock:
            old = self._sessions.pop(name, None)
            self._sessions[name] = session
        with _FAILED_SERVER_LOCK:
            _FAILED_SERVER_CACHE.pop(self._cache_key(name), None)
        if old is not None:
            old.close()
        return f"{name}: connected ({len(session._tools)} tools)"

    def connect_all(self) -> dict[str, str]:
        return {cfg.name: self.connect(cfg.name) for cfg in self._configs if cfg.enabled}

    def disconnect_all(self) -> None:
        with self._lock:
            for session in self._sessions.values():
                session.close()
            self._sessions.clear()

    def status(self) -> dict[str, str]:
        out = {}
        for cfg in self._configs:
            if not cfg.enabled:
                out[cfg.name] = "disabled"
            else:
                session = self._sessions.get(cfg.name)
                out[cfg.name] = "connected" if session and session.connected else "disconnected"
        return out

    # -- tools ---------------------------------------------------------------
    def tools(self) -> list[MCPToolInfo]:
        out: list[MCPToolInfo] = []
        with self._lock:
            for session in self._sessions.values():
                if session.connected:
                    try:
                        out.extend(session.list_tools())
                    except Exception:
                        continue
        return out

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self.tools()]

    def call_tool(self, qualified_name: str, args: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for session in self._sessions.values():
                if not session.connected:
                    continue
                for tool in session.list_tools():
                    if tool.qualified_name == qualified_name:
                        return session.call_tool(tool.name, args)
        raise MCPError(f"Unknown MCP tool: {qualified_name}")

    def is_trusted(self, qualified_name: str) -> bool:
        with self._lock:
            for session in self._sessions.values():
                if not session.connected:
                    continue
                for tool in session.list_tools():
                    if tool.qualified_name == qualified_name:
                        return session.config.trusted
        return False

    def close(self) -> None:
        self.disconnect_all()
