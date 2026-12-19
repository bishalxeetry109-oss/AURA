"""Local execution permission policy for tool calls.

The policy answers one question: should this tool call run immediately, ask the
user, or be refused? It only classifies; callers still enforce workspace scope,
timeouts and log records.

Modes
-----
supervised  Read tools run. Every file write, delete and command asks first.
trusted     Ordinary local development runs automatically: reads, edits, file
            creation and normal commands (tests, lint, builds). Deletes and
            installs still ask.
advanced    Everything runs except deny-pattern matches, which are refused.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal


class CommandClass(Enum):
    """Classification of a shell command by risk level."""

    READ_ONLY = "read_only"
    WRITE_LOCAL = "write_local"
    NETWORK = "network"
    DESTRUCTIVE = "destructive"
    BLOCKED = "blocked"


class ApprovalDecision(Enum):
    """Final decision on whether to execute a command."""

    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


@dataclass
class DecisionResult:
    """Result of policy evaluation for a command."""

    decision: ApprovalDecision
    command_class: CommandClass
    reason: str
    matched_rule: str | None = None


# -- Blocked patterns (never allowed) ---------------------------------------
_BLOCKED_PATTERNS = [
    # System destruction
    r"rm\s+-rf\s+/",
    r"rm\s+-rf\s+~",
    r"rm\s+-fr\s+/",
    r"rm\s+-[a-z]*r[a-z]*\s+[/~]",
    r"rm\s+-rf\s+\.\.",
    r"rm\s+-rf\s+\./",
    r"del\s+/f/s/q\s+C:\\",
    r"del\s+/f/s/q\s+\\",
    r"format\s+[A-Za-z]:",
    r"mkfs",
    r"dd\s+of=/dev/",
    # Fork bombs
    r":\(\)\{\s*:\|:&\s*};:",
    r"fork\s*\(\)\s*while\s*true",
    # Pipe to shell (execute arbitrary code from network)
    r"curl.*\|\s*sh",
    r"wget.*\|\s*bash",
    r"curl.*\|\s*bash",
    r"wget.*\|\s*sh",
    # Writes to sensitive directories
    r">.*\.ssh/",
    r">.*\.aws/",
    r">.*\.config/gcloud/",
    r">.*\.kube/",
    r"echo.*>>.*\.ssh/",
    r"echo.*>>.*\.aws/",
]


# -- Destructive patterns (always ask) ------------------------------------
_DESTRUCTIVE_PATTERNS = [
    r"rm\s+-r",
    r"rm\s+-f",
    r"rmdir",
    r"git\s+reset\s+--hard",
    r"git\s+clean\s+-fd",
    r"git\s+push\s+--force",
    r"git\s+push\s+-f",
    r"drop\s+table",
    r"truncate\s+table",
    r"DROP\s+TABLE",
    r"TRUNCATE",
    r"shutil\.rmtree",
]


# -- Network patterns (external communication) ---------------------------
_NETWORK_PATTERNS = [
    r"curl",
    r"wget",
    r"pip\s+install",
    r"pip3\s+install",
    r"npm\s+install",
    r"yarn\s+add",
    r"pnpm\s+install",
    r"git\s+push",
    r"git\s+pull",
    r"git\s+fetch",
    r"git\s+clone",
    r"svn\s+(checkout|co)",
    r"hg\s+(clone|pull)",
]


# -- Write local patterns (file modifications) ---------------------------
_WRITE_LOCAL_PATTERNS = [
    r"git\s+add",
    r"git\s+commit",
    r"mkdir",
    r"touch",
    r"mv\s+",
    r"cp\s+",
    r"echo\s+.*>",
    r"cat\s+.*>",
    r"tee\s+",
    r"rsync",
]


# -- Read only patterns (safe to auto-approve) ---------------------------
_READ_ONLY_PATTERNS = [
    r"git\s+status",
    r"git\s+log",
    r"git\s+diff",
    r"git\s+show",
    r"git\s+branch",
    r"ls",
    r"dir",
    r"cat\s",
    r"less",
    r"more",
    r"head",
    r"tail",
    r"pwd",
    r"cd\s",
    r"python\s+-m\s+pytest",
    r"pytest",
    r"ruff",
    r"black",
    r"mypy",
    r"flake8",
    r"eslint",
    r"prettier",
]


# -- Secret patterns for redaction ---------------------------------------
_SECRET_PATTERNS = [
    r"sk-[a-zA-Z0-9_-]{16,}",  # OpenAI-style keys
    r"sk-ant-[a-zA-Z0-9_-]{10,}",  # Anthropic-style keys
    r"gh[pousr]_[a-zA-Z0-9]{20,}",  # GitHub PAT / OAuth / App tokens
    r"AKIA[0-9A-Z]{16}",  # AWS access key
    r"AIza[0-9A-Za-z_-]{35}",  # Google API key
    r"xoxb-[a-zA-Z0-9-]{10,}",  # Slack bot token
    r"Bearer\s+[a-zA-Z0-9\-._~+/]+",  # Bearer tokens
    r"api[_-]?key\s*[:=]\s*['\"]?[a-zA-Z0-9\-._~+/]+",
    r"password\s*[:=]\s*['\"]?[^\s'\"]+",
    r"(?s)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
]


MODES = ("supervised", "trusted", "advanced")
MODE_LABELS = {"supervised": "Supervised", "trusted": "Trusted", "advanced": "Advanced"}

READ_TOOLS = {
    "list_files",
    "get_file_info",
    "read_file",
    "search_files",
    "search_code",
    "get_workspace_info",
    "get_command_output",
    "git_status",
    "git_diff",
    "update_plan",
}
WRITE_TOOLS = {"write_file", "edit_file", "git_stage", "git_commit", "git_branch", "git_checkout"}
EXEC_TOOLS = {"run_command", "run_python", "run_project", "run_tests", "run_lint"}

DEFAULT_DENY_PATTERNS = [
    r"\brm\s+-rf\s+[/~]",
    r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*\s+(?:[/~]|\./|\.\./)",
    r"\bformat\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r":\(\)\s*\{.*\};\s*:",
    r"\bshutdown\b",
    r"\bgit\s+push\s+--force",
    r"\bsudo\b",
    r"\bdoas\b",
    r"\brunas\b",
]

INSTALL_PATTERNS = [
    r"\b(pip|pip3)\s+install\b",
    r"\bnpm\s+(i|install|add)\b",
    r"\bpnpm\s+(add|install)\b",
    r"\byarn\s+add\b",
    r"\bcargo\s+install\b",
    r"\bwinget\s+install\b",
    r"\bchoco\s+install\b",
]

_DENY_RE = re.compile("|".join(DEFAULT_DENY_PATTERNS), re.IGNORECASE)
_INSTALL_RE = re.compile("|".join(INSTALL_PATTERNS), re.IGNORECASE)


def classify_command(cmd: str) -> CommandClass:
    """Classify a shell command by its risk level.

    Returns the highest-risk class that matches any pattern.
    """
    cmd_lower = cmd.lower().strip()

    for pattern in _BLOCKED_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.BLOCKED

    for pattern in _DESTRUCTIVE_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.DESTRUCTIVE

    for pattern in _NETWORK_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.NETWORK

    for pattern in _WRITE_LOCAL_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.WRITE_LOCAL

    for pattern in _READ_ONLY_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.READ_ONLY

    return CommandClass.WRITE_LOCAL


def redact_secrets(text: str) -> str:
    """Redact secret patterns from text.

    Replaces detected secrets with [REDACTED] markers.
    """
    result = text
    for pattern in _SECRET_PATTERNS:
        result = re.sub(pattern, "[REDACTED]", result, flags=re.IGNORECASE)
    return result


def redact_args(value: Any) -> Any:
    """Recursively redact secret-looking strings inside tool arguments."""
    if isinstance(value, dict):
        return {key: redact_args(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_args(item) for item in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


def normalize_mode(mode: str) -> str:
    return mode if mode in MODES else "supervised"


def command_text(args: dict) -> str:
    for key in ("command", "cmd", "script"):
        value = args.get(key)
        if value:
            return str(value)
    return ""


def is_blocked(command: str, patterns: list[str] | None = None) -> bool:
    """Whether a command matches a deny pattern.

    The built-in deny patterns are always applied; user patterns can only
    add to them, never weaken them.
    """
    if not command:
        return False
    if patterns:
        return any(re.search(p, command, re.IGNORECASE) for p in patterns) or bool(
            _DENY_RE.search(command)
        )
    return bool(_DENY_RE.search(command))


def is_install(command: str) -> bool:
    return bool(_INSTALL_RE.search(command)) if command else False


def decide(mode: str, tool: str, args: dict, deny_patterns: list[str] | None = None) -> str:
    """Return ``allow``, ``ask`` or ``deny`` for this tool call."""
    mode = normalize_mode(mode)
    command = command_text(args)

    if is_blocked(command, deny_patterns):
        return "deny"

    if mode == "supervised":
        return "allow" if tool in READ_TOOLS else "ask"

    if mode == "trusted":
        if tool in READ_TOOLS or tool in WRITE_TOOLS:
            return "allow"
        if tool == "delete_file":
            return "ask"
        if tool in EXEC_TOOLS:
            return "ask" if is_install(command) else "allow"
        return "ask"

    return "allow"


def kilo_command_text(tool_call: dict) -> str:
    """Best-effort shell command text from an ACP toolCall payload."""
    raw = tool_call.get("rawInput") or tool_call.get("raw_input") or tool_call.get("input") or {}
    if isinstance(raw, dict):
        command = command_text(raw)
        if command:
            return command
        nested = raw.get("args")
        if isinstance(nested, dict):
            command = command_text(nested)
            if command:
                return command
    return ""


def decide_kilo_permission(
    mode: str,
    tool_call: dict,
    *,
    auto_approve_tools=(),
    deny_patterns: list[str] | None = None,
) -> str:
    """Return ``allow``/``ask``/``deny`` for a Kilo ACP permission request.

    ``tool_call`` is the ACP payload (``name``/``kind``/``title``/``rawInput``).
    ACP kinds (read/edit/delete/execute/search/...) and tool names are mapped
    onto the canonical tool sets used by :func:`decide`; shell executions are
    classified by :func:`check_command_policy` so pytest/git-status run
    automatically in trusted mode while installs and destructive commands ask
    (or are denied when blocked). Unknown actions ask.
    """
    mode = normalize_mode(mode)
    name = str(tool_call.get("name") or "")
    kind = str(tool_call.get("kind") or "")
    title = str(tool_call.get("title") or "")
    command = kilo_command_text(tool_call)

    if is_blocked(command or title, deny_patterns):
        return "deny"

    auto = {str(t).strip().lower() for t in auto_approve_tools or ()}
    if name.lower() in auto or kind.lower() in auto:
        return "allow"

    hay = f"{name} {kind} {title}".lower()
    kind_low = kind.lower()
    if kind_low == "delete" or "delete" in hay or "remove_file" in hay:
        canonical = "delete_file"
    elif kind_low == "execute" or any(tok in hay for tok in ("bash", "shell", "terminal", "run_command", "execute")):
        canonical = "run_command"
    elif kind_low == "edit" or any(tok in hay for tok in ("edit_file", "write_file", "patch", "apply_patch")):
        canonical = "edit_file"
    elif kind_low in ("read", "search") or any(
        tok in hay for tok in ("read_file", "search", "list_files", "get_file", "grep", "glob")
    ):
        canonical = "read_file"
    elif kind_low == "move":
        canonical = "move_file"
    else:
        canonical = name or "kilo_tool"

    if canonical == "run_command":
        decision, _reason = check_command_policy(mode, command or title, deny_patterns)
        return decision

    raw = tool_call.get("rawInput") or tool_call.get("raw_input") or tool_call.get("input") or {}
    args = raw if isinstance(raw, dict) else {}
    return decide(mode, canonical, args, deny_patterns)


def describe(mode: str) -> str:
    return {
        "supervised": "Read tools run. Edits, deletes and commands ask first.",
        "trusted": "Edits, file creation and normal commands run. Deletes and installs ask.",
        "advanced": "All tools run. Deny-pattern commands are always refused.",
    }.get(normalize_mode(mode), "")


def classify_command_risk(command: str) -> str:
    """Classify a command by risk level using the policy engine.

    Returns: "blocked", "destructive", "network", "write_local", "read_only"
    """
    return classify_command(command).value


def redact_command_secrets(command: str) -> str:
    """Redact secrets from a command string for logging/display."""
    return redact_secrets(command)


def redact_tool_args(args: Any) -> Any:
    """Redact secrets inside tool arguments before they are logged."""
    return redact_args(args)


def check_command_policy(mode: str, command: str, deny_patterns: list[str] | None = None) -> tuple[str, str]:
    """Check a command against the policy.

    Returns: (decision, reason) where decision is "allow", "ask", or "deny"
    """
    mode = normalize_mode(mode)
    cmd_class = classify_command(command)

    if cmd_class.value == "blocked":
        return "deny", f"Command is blocked: {command[:100]}"

    if is_blocked(command, deny_patterns):
        return "deny", "Command matches deny pattern"

    if mode == "supervised":
        if cmd_class.value == "read_only":
            return "allow", "Read-only command in supervised mode"
        return "ask", "Command requires approval in supervised mode"

    if mode == "trusted":
        if cmd_class.value in ("read_only", "write_local"):
            return "allow", f"{cmd_class.value} command in trusted mode"
        return "ask", f"{cmd_class.value} command requires approval in trusted mode"

    if mode == "advanced":
        return "allow", "Command allowed in advanced mode"

    return "ask", "Unknown permission mode"


class ApprovalPolicy:
    """Policy engine for command approval decisions."""

    def __init__(
        self,
        mode: Literal["always_ask", "auto_trusted", "auto_workspace", "deny_untrusted"] = "always_ask",
        trusted_workspaces: set[str] | None = None,
        allowlist: list[str] | None = None,
        denylist: list[str] | None = None,
    ) -> None:
        self.mode = mode
        self.trusted_workspaces = trusted_workspaces or set()
        self.allowlist = allowlist or []
        self.denylist = denylist or []

    def evaluate(
        self,
        cmd: str,
        workspace_path: str | None = None,
    ) -> DecisionResult:
        """Evaluate a command against the policy."""
        cmd_class = classify_command(cmd)

        for pattern in self.denylist:
            if re.search(pattern, cmd, re.IGNORECASE):
                return DecisionResult(
                    decision=ApprovalDecision.DENY,
                    command_class=cmd_class,
                    reason="Command matches denylist pattern",
                    matched_rule=pattern,
                )

        for pattern in self.allowlist:
            if re.search(pattern, cmd, re.IGNORECASE):
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Command matches allowlist pattern",
                    matched_rule=pattern,
                )

        if cmd_class == CommandClass.BLOCKED:
            return DecisionResult(
                decision=ApprovalDecision.DENY,
                command_class=cmd_class,
                reason="Command is blocked by policy (destructive system operation)",
            )

        is_trusted = workspace_path is not None and workspace_path in self.trusted_workspaces

        if self.mode == "always_ask":
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Always-ask mode: all commands require approval",
            )

        if self.mode == "auto_trusted":
            if cmd_class == CommandClass.READ_ONLY:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Auto-trusted mode: read-only command auto-approved",
                )
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Auto-trusted mode: non-read-only command requires approval",
            )

        if self.mode == "auto_workspace":
            if cmd_class == CommandClass.READ_ONLY:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Auto-workspace mode: read-only command auto-approved",
                )
            if cmd_class == CommandClass.WRITE_LOCAL and is_trusted:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Auto-workspace mode: write-local command on trusted workspace",
                )
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Auto-workspace mode: command requires approval",
            )

        if self.mode == "deny_untrusted":
            if not is_trusted:
                return DecisionResult(
                    decision=ApprovalDecision.DENY,
                    command_class=cmd_class,
                    reason="Deny-untrusted mode: workspace is not trusted",
                )
            if cmd_class == CommandClass.READ_ONLY:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Deny-untrusted mode: read-only on trusted workspace",
                )
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Deny-untrusted mode: command requires approval",
            )

        return DecisionResult(
            decision=ApprovalDecision.ASK,
            command_class=cmd_class,
            reason="Unknown policy mode",
        )

    def set_trusted_workspace(self, workspace_path: str, trusted: bool) -> None:
        if trusted:
            self.trusted_workspaces.add(workspace_path)
        elif workspace_path in self.trusted_workspaces:
            self.trusted_workspaces.remove(workspace_path)

    def is_workspace_trusted(self, workspace_path: str) -> bool:
        return workspace_path in self.trusted_workspaces
