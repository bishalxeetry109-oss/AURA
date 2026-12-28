"""ChatPanel model/role selection mixin: compatibility chip and per-role model selector."""
from __future__ import annotations


class ChatPanelModelMixin:
    def _refresh_model_compat_chip(self) -> None:
        """Show the stored verification state of the selected model."""
        chip = getattr(self, "model_compat_chip", None)
        if chip is None:
            return
        try:
            kilo = getattr(self, "kilo_model", None)
            combo = kilo if kilo is not None and kilo.isVisible() else self.runtime_model_combo
            model = str(combo.currentData() or combo.currentText() or "").strip()
            from aura.ai.model_compat_badge import compat_badge, status_record

            record = status_record(model)
            label, tone = compat_badge(model, record)
            failure_reason = str(getattr(record, "failure_reason", "") or "")
        except Exception:
            label, tone, failure_reason = "", "neutral", ""
        chip.setVisible(bool(label))
        chip.setText(label)
        chip.setProperty("compat", tone)
        style = chip.style()
        if style is not None:
            style.unpolish(chip)
            style.polish(chip)
        if label:
            detail = f" {failure_reason}" if failure_reason else ""
            chip.setToolTip(
                f"Model capability: {label}.{detail} Based on stored local verification results only."
            )

    def _populate_role_models(self) -> None:
        """Populate the per-role model selector from config role_* settings."""
        if not hasattr(self, "role_combo"):
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is None:
            return
        self.role_combo.blockSignals(True)
        self.role_combo.clear()
        self._role_models = {}
        # Default: use the active model (no role override)
        active = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
        self.role_combo.addItem("Default model", "")
        self._role_models["Default model"] = ""
        role_map = [
            ("Coding agent", "role_coding_agent"),
            ("Fast assistant", "role_fast_assistant"),
            ("Code review", "role_code_review"),
            ("Prompt enhancement", "role_prompt_enhancement"),
            ("Documentation", "role_documentation"),
        ]
        for label, attr in role_map:
            model = str(getattr(ai, attr, "") or "").strip()
            if not model:
                continue
            self.role_combo.addItem(label, model)
            self._role_models[label] = model
        if active:
            # If active model matches a role, preselect it
            for label, m in self._role_models.items():
                if m and m == active:
                    idx = self.role_combo.findData(m)
                    if idx >= 0:
                        self.role_combo.setCurrentIndex(idx)
                    self._active_role = label
                    break
        self.role_combo.blockSignals(False)
        self.role_combo.setVisible(self.role_combo.count() > 1)

    def _on_role_changed(self, index: int) -> None:
        """Switch the Kilo model to the selected role's model."""
        if index < 0:
            return
        model_id = str(self.role_combo.itemData(index) or "").strip()
        self._active_role = str(self.role_combo.itemText(index) or "").strip()
        if not model_id:
            # Reset to default: restore the previously selected Kilo model
            return
        # Update the Kilo model selector to match the role
        if hasattr(self, "kilo_model"):
            idx = self.kilo_model.findData(model_id)
            if idx >= 0:
                self.kilo_model.blockSignals(True)
                self.kilo_model.setCurrentIndex(idx)
                self.kilo_model.blockSignals(False)
            self._update_placeholder()
