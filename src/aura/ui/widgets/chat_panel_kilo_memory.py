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
        from aura.core.context_budget import session_digest
    
        return session_digest(list(getattr(self, "_session_digest_turns", []) or []))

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
