"""ChatPanel Kilo memory mixin: project memory and per-session turn digests."""

from __future__ import annotations


class ChatPanelKiloMemoryMixin:
    def _record_turn_digest(self, response_text: str) -> None:
        """Remember a compact (prompt, reply) pair for long-session compaction."""
        prompt = str(getattr(self, "_last_prompt", "") or "").strip()
        if not prompt:
            return
        turns = list(getattr(self, "_session_digest_turns", []) or [])
        turns.append((prompt[:400], str(response_text or "").strip()[:400]))
        self._session_digest_turns = turns[-24:]

    def _session_digest_block(self) -> str:
        from aura.core.context_budget import compact_session_digest

        turns = list(getattr(self, "_session_digest_turns", []) or [])
        if not turns:
            return ""
        try:
            config = getattr(self.state.config_service, "config", None)
            ai = getattr(config, "ai", None)
            configured = int(getattr(ai, "ollama_context_tokens", 0) or 0)
        except (TypeError, ValueError):
            configured = 0
        # The digest shares the prompt budget with tools, repo map and attached
        # context: keep it to a small token slice of the configured window.
        cap = max(120, min(320, int(configured * 0.06))) if configured > 0 else 240
        return compact_session_digest(turns, max_tokens=cap)

    def _project_memory_root(self) -> str:
        root = getattr(self.state.workspace, "root", None)
        return str(root) if root else ""

    def _forget_project_memory(self, keyword: str) -> None:
        storage = self.state.storage
        root = self._project_memory_root()
        if storage is None or not root:
            self._add_bubble(
                "System", "Project memory needs a workspace and local storage.", kind="tool"
            )
            return
        removed = storage.forget_learned_facts(root, keyword.strip())
        self._add_bubble(
            "System",
            f"Forget {removed} learned fact(s)" + (f" matching '{keyword.strip()}'" if keyword.strip() else "") + ".",
            kind="tool",
        )
