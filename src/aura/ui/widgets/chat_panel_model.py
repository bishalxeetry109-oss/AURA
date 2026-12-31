"""ChatPanel model selection mixin: compatibility chip and active model."""
from __future__ import annotations


class ChatPanelModelMixin:
    @staticmethod
    def _normalize_model_id(value: str) -> str:
        clean = str(value or "").strip()
        if not clean:
            return ""
        return clean if "/" in clean else f"ollama/{clean}"

    def _routed_kilo_model_id(self) -> str:
        """Return the single selected Ollama model for every agent turn."""
        return self._normalize_model_id(self._kilo_model_id())
