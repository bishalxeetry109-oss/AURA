"""Application configuration models and persistence."""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir, user_data_dir
from pydantic import BaseModel, Field

APP_NAME = "AURA_IDE"
APP_AUTHOR = "AURA"


def config_dir() -> Path:
    """Config folder. ``AURA_CONFIG_DIR`` keeps it inside the repo if you want."""
    override = os.environ.get("AURA_CONFIG_DIR")
    path = Path(override) if override else Path(user_config_dir(APP_NAME, APP_AUTHOR))
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    """Data folder (SQLite, logs). ``AURA_DATA_DIR`` overrides the default."""
    override = os.environ.get("AURA_DATA_DIR")
    path = Path(override) if override else Path(user_data_dir(APP_NAME, APP_AUTHOR))
    path.mkdir(parents=True, exist_ok=True)
    return path


class WindowState(BaseModel):
    width: int = 1400
    height: int = 900
    maximized: bool = False


class SidebarState(BaseModel):
    explorer_visible: bool = True
    # Primary side bar placement, matching VS Code's left/right option.
    position: str = "left"
    # Bottom panel placement: docked at the bottom or moved to the right.
    panel_position: str = "bottom"
    # Activity bar placement: left/right edge or hidden (VS Code parity).
    activity_bar_position: str = "left"
    # Explorer tree sort order: name / type / modified.
    sort_order: str = "name"
    # Status bar visibility (View → Appearance → Status Bar).
    status_bar_visible: bool = True
    explorer_width: int = 280
    explorer_view: str = "files"
    agent_visible: bool = True
    agent_width: int = 560
    agent_inner_visible: bool = False
    agent_inner_view: str = "chats"
    panel_visible: bool = False
    panel_height: int = 200
    panel_view: str = "Problems"
    open_editors_collapsed: bool = False
    layout_preset: str = "default"
    sessions_collapsed_groups: list[str] = Field(default_factory=list)
    sessions_minimap_visible: bool = True


class EditorSettings(BaseModel):
    font_family: str = "Consolas"
    font_size: int = 11
    tab_width: int = 4
    word_wrap: bool = False
    sticky_scroll: bool = True
    auto_save: bool = False
    format_on_save: bool = False
    trim_whitespace_on_save: bool = False
    insert_final_newline_on_save: bool = False
    render_whitespace: bool = False
    rulers: bool = False
    indent_guides: bool = True
    auto_closing_brackets: bool = True
    bracket_colorization: bool = True
    minimap: bool = True
    diff_overview_rail: bool = True
    line_numbers: bool = True
    # Rendering engine: auto prefers the bundled Monaco/Qt WebEngine editor and
    # falls back to the native QPlainTextEdit editor when WebEngine is absent.
    engine: str = "auto"
    restore_session: bool = True
    # Inline ghost-text completion (Ollama FIM). Disabled automatically while
    # an agent task runs so completion never competes with the coding model.
    completion_enabled: bool = True
    completion_model: str = "qwen2.5-coder:1.5b"
    completion_base_url: str = ""  # empty -> ai.base_url / loopback default


class TerminalSettings(BaseModel):
    shell: str = ""
    font_family: str = "Consolas"
    font_size: int = 10
    profiles: list[dict[str, str]] = Field(default_factory=list)


class AISettings(BaseModel):
    # Local providers by default: Ollama on loopback. No cloud account or key needed.
    provider: str = "ollama"
    base_url: str = ""
    api_key: str = Field(default="", exclude=True)  # Stored in keyring, not config
    model_path: str = ""
    model_name: str = ""
    temperature: float = 0.2
    top_p: float = 1.0
    # Soft ceiling for a single agent session, in USD. None disables the warning.
    session_budget_usd: float | None = 2.0
    # When true, block non-local model endpoints (best-effort).
    local_only: bool = False
    # Local Ollama/Kilo model limits (used when writing Kilo config).
    # 16384 default: CPU-first sizing (see model_catalog.default_context_for);
    # raise to 32768 on discrete-GPU machines with >16 GB VRAM.
    ollama_context_tokens: int = 16384
    ollama_output_tokens: int = 8192
    # How long Ollama keeps the model in VRAM/RAM after the last request.
    # Reloading a model costs tens of seconds; "1h" keeps it warm across
    # agent steps, verification gates and subagent bursts. "0" unloads fast.
    ollama_keep_alive: str = "1h"
    # Fewer IDE tool schemas for the compact local agent; cuts local-model
    # prefill on slower machines at the cost of some read-only tools.
    lean_local_tools: bool = False
    # Capability intelligence: warn when the selected local model has not
    # been verified for structured tool calls.
    warn_unverified_local_model: bool = True
    # Optional bypass for tool-dependent tasks after the user's explicit
    # acknowledgement; never changed automatically.
    allow_unverified_tool_models: bool = False
    chat_think: bool = False
    prewarm_on_startup: bool = True
    test_daemon: bool = True
    # Semantic embedding cache: local SQLite vector store for code chunks.
    # embed_model empty => deterministic local embedder (no model download);
    # set e.g. "nomic-embed-text" to use Ollama /api/embed for real semantics.
    embed_model: str = ""
    embed_enabled: bool = True
    embed_chunk_lines: int = 40
    # Optional role assignments (model IDs/names). Empty means use active model.
    role_coding_agent: str = ""
    role_fast_assistant: str = ""
    role_code_review: str = ""
    role_prompt_enhancement: str = ""
    role_documentation: str = ""
    # Verification gate: after the agent edits files, automatically run lint
    # and tests and feed failures back to the model so it fixes them.
    auto_verify: bool = True
    auto_verify_max_retries: int = 3
    # Expose the model-initiated check runner (ide_run_checks) to the agent.
    allow_model_checks: bool = True
    # On workspace open, generate AGENTS.md + .kilocode/rules/*.md when the
    # project has no agent rules yet (never overwrites existing files).
    repo_rules_autogen: bool = True
    # Composer toggles persisted across launches (agent menu checkboxes).
    auto_approve_default: bool = False
    autonomous_default: bool = False
    # Model resilience: retry transient failures before falling back to a
    # cheaper resident model (e.g. qwen2.5-coder:1.5b) so a long agent turn
    # never dies on a single Ollama hiccup.
    retry_max_attempts: int = 3
    retry_base_delay: float = 1.0
    fallback_model: str = "ollama/qwen2.5-coder:1.5b"
    # Hardware-aware model recommendations. "auto" prefers a tier that fits
    # available RAM; lightweight/balanced/quality override the tier bias.
    model_preference: str = "auto"
    max_recommended_model_gb: float | None = None
    os_ram_reserve_gb: float | None = None
    # Never pull large models automatically; recommendations only.
    auto_download_models: bool = False


class ApprovalSettings(BaseModel):
    """Controls how the agent's destructive tools are gated.

    ``policy`` values:
      * ``"ask"``   - always prompt (safest; current behaviour)
      * ``"auto"``  - approve automatically unless the rule is ``deny``
      * ``"deny"``  - refuse destructive tools entirely
    ``auto_approve_tools`` overrides individual tools to auto under the ``ask`` policy.
    ``deny_patterns`` are regexes matched against shell commands; a match forces a prompt
    even under ``auto``.
    """

    policy: str = "ask"
    # Local execution mode: supervised, trusted (recommended), advanced.
    mode: str = "trusted"
    auto_approve_tools: list[str] = Field(default_factory=list)
    deny_patterns: list[str] = Field(
        default_factory=lambda: [
            r"\brm\s+-rf\s+[/~]",
            r"\bformat\b",
            r"\bmkfs\b",
            r"\bdd\s+if=",
            r":\(\)\s*\{.*\};\s*:",
            r"\bshutdown\b",
            r"\bgit\s+push\s+--force",
        ]
    )


class KiloSettings(BaseModel):
    """Settings for the separately installed Kilo CLI / ACP integration."""

    binary: str = "kilo"
    default_mode: str = ""
    default_model: str = ""
    prefer_project_config: bool = True


class AppConfig(BaseModel):
    recent_workspaces: list[str] = Field(default_factory=list)
    recent_files: list[str] = Field(default_factory=list)
    last_workspace: str = ""
    workspace_roots: list[str] = Field(default_factory=list)
    window: WindowState = Field(default_factory=WindowState)
    sidebar: SidebarState = Field(default_factory=SidebarState)
    editor: EditorSettings = Field(default_factory=EditorSettings)
    terminal: TerminalSettings = Field(default_factory=TerminalSettings)
    ai: AISettings = Field(default_factory=AISettings)
    kilo: KiloSettings = Field(default_factory=KiloSettings)
    approval: ApprovalSettings = Field(default_factory=ApprovalSettings)
    theme: str = "kali"
    # Optional accent override (hex) for the Aurora Glass chrome; empty = theme default.
    accent_color: str = ""
    ambient_background: bool = True
    # Ambient depth level: "subtle" | "balanced" | "cinematic" scales the live
    # 3D stage (parallax strength, glow intensity and pane presence).
    depth_level: str = "balanced"
    # Aurora Glass chrome. Off falls back to the flat lightweight surfaces.
    glass_effects: bool = True
    # Interface density: "comfortable" (default) or "compact" (tighter chrome).
    ui_density: str = "comfortable"
    reduce_motion: bool = False
    # Dotted names of settings the user explicitly chose in the UI
    # (e.g. "ai.provider"). Those values always beat .env, even when they
    # happen to equal the built-in default; keys not listed here still let
    # .env act as a default.
    explicit_keys: list[str] = Field(default_factory=list)
    keybindings: dict[str, str] = Field(default_factory=dict)
    # Most-recently used command palette labels, persisted across launches.
    palette_recents: list[str] = Field(default_factory=list)


_ENV_AI_MAPPING = {
    "AURA_PROVIDER": "provider",
    "AURA_BASE_URL": "base_url",
    "AURA_MODEL_NAME": "model_name",
    "AURA_API_KEY": "api_key",
}


def apply_env_overrides(config: AppConfig, *, explicit: set[str] | None = None) -> AppConfig:
    """Let ``.env`` / real environment act as local defaults.

    A setting the user saved from the UI always wins: its dotted name is
    recorded in ``AppConfig.explicit_keys``, so choosing a value that happens
    to equal the built-in default (e.g. provider ``ollama``) still beats
    ``.env``. Everything else is filled from the environment while the stored
    value is empty or still the default, which keeps ``.env`` useful on a
    fresh install or after the config was wiped.

    Only keys that exist in the environment are applied.
    """
    chosen = set(config.explicit_keys) if explicit is None else set(explicit)
    defaults = AISettings()
    for env_key, attr in _ENV_AI_MAPPING.items():
        value = os.environ.get(env_key)
        if not value:
            continue
        if f"ai.{attr}" in chosen:
            continue
        current = getattr(config.ai, attr, "")
        default = getattr(defaults, attr, None)
        if current in ("", None) or current == default:
            setattr(config.ai, attr, value)
    return config


class ConfigService:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "config.json")
        self.config = AppConfig()
        self._migrated = False

    def load(self) -> AppConfig:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                # Migrate API keys to keyring if they exist in config
                from aura.core.secrets import SecretStore, migrate_config_to_keyring

                store = SecretStore()
                if store.is_secure:
                    before = json.dumps(data, sort_keys=True, default=str)
                    data = migrate_config_to_keyring(data, store)
                    if json.dumps(data, sort_keys=True, default=str) != before:
                        self._migrated = True
                        try:
                            self._write_text(json.dumps(data, indent=2))
                        except OSError:
                            pass
                self.config = AppConfig.model_validate(data)
            except Exception:
                # A broken or old config file must never block startup.
                self.config = AppConfig()
        return apply_env_overrides(self.config)

    def save(self) -> None:
        payload: dict[str, Any] = self.config.model_dump()
        self._write_text(json.dumps(payload, indent=2))

    def _write_text(self, text: str) -> None:
        """Write the config file atomically (temp file plus os.replace)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f"{self.path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            self._replace_with_retry(tmp_path)
        except OSError:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise

    def _replace_with_retry(self, tmp_path: Path, attempts: int = 6) -> None:
        """Replace the config file, retrying transient Windows sharing locks."""
        for attempt in range(attempts):
            try:
                os.replace(tmp_path, self.path)
                return
            except PermissionError:
                if attempt == attempts - 1:
                    raise
                time.sleep(0.02 * (attempt + 1))

    def mark_explicit(self, *keys: str) -> None:
        """Remember settings the user chose, so ``.env`` cannot override them."""
        for key in keys:
            if key not in self.config.explicit_keys:
                self.config.explicit_keys.append(key)

    def add_recent_file(self, path: str) -> None:
        target = str(Path(path))
        if self.config.recent_files and self.config.recent_files[0] == target:
            return
        recents = [p for p in self.config.recent_files if p != target]
        recents.insert(0, target)
        self.config.recent_files = recents[:10]
        self.save()

    def add_recent_workspace(self, workspace: str) -> None:
        ws = str(Path(workspace))
        recents = [p for p in self.config.recent_workspaces if p != ws]
        recents.insert(0, ws)
        self.config.recent_workspaces = recents[:10]
        self.config.last_workspace = ws
        self.save()
