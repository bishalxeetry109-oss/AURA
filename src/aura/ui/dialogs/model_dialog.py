"""Model picker dialog with connection test."""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aura.ai.model_catalog import recommend_profiles
from aura.ai.model_manager import ModelManager
from aura.ai.model_registry import all_providers, presets_for_provider, provider_label
from aura.core.config import AISettings, AppConfig
from aura.core.hardware import detect_hardware
from aura.integrations.kilo_acp import KiloACPClient
from aura.integrations.kilo_config import (
    KiloConfigManager,
    default_global_config_path,
    default_project_config_path,
    discover_rules,
    inspect_effective_ollama,
)
from aura.integrations.ollama_runtime import OllamaRuntimeManager
from aura.ui.qt import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QObject,
    QPushButton,
    QRunnable,
    QScrollArea,
    QSpinBox,
    QThreadPool,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.page_header import PageHeader
from aura.ui.widgets.premium_pages import GlassListDelegate, GlassSection

_CONNECTION_TEST_TIMEOUT_SECONDS = 15.0


class _ConnectionTestSignals(QObject):
    completed = Signal(bool, str, list)


class _ConnectionTestWorker(QRunnable):
    """Probe the provider's ``list_models`` off the GUI thread.

    Mirrors main_window's ``_ProviderHealthWorker``: ``asyncio.run`` must
    never execute on the GUI thread, or the whole dialog freezes while a
    cold/slow endpoint answers.
    """

    def __init__(self, list_models: Callable[[], Awaitable[list[Any]]]) -> None:
        super().__init__()
        self._list_models = list_models
        self.signals = _ConnectionTestSignals()
        self._cancelled = False
        self._signal_lock = threading.Lock()

    def cancel(self) -> None:
        with self._signal_lock:
            self._cancelled = True

    def run(self) -> None:
        from aura.ai.http_pool import run_async
        from aura.ai.model_manager import ModelConnectionError

        models: list[Any] = []
        try:
            models = run_async(
                asyncio.wait_for(
                    self._list_models(),
                    timeout=_CONNECTION_TEST_TIMEOUT_SECONDS,
                )
            )
            result = (True, f"Found {len(models)} model(s)", models)
        except ModelConnectionError as exc:
            result = (False, str(exc), [])
        except TimeoutError:
            result = (
                False,
                f"Connection test timed out after {_CONNECTION_TEST_TIMEOUT_SECONDS:g} seconds",
                [],
            )
        except Exception as exc:
            result = (False, f"{type(exc).__name__}: {exc}", [])
        with self._signal_lock:
            if not self._cancelled:
                try:
                    self.signals.completed.emit(*result)
                except RuntimeError:
                    pass  # dialog (signal source) was deleted mid-test


class _RuntimeCheckSignals(QObject):
    completed = Signal(str, str, str, str, list)


class _RuntimeCheckWorker(QRunnable):
    """Gather Ollama runtime status, Kilo labels and hardware info off the GUI thread.

    ``OllamaRuntimeManager.status()`` probes the local API and ``detect_hardware()``
    can take hundreds of milliseconds on Windows; both would freeze the dialog
    when run on the GUI thread. The worker emits plain strings/lists and the
    dialog paints them in ``_on_runtime_check_result``.
    """

    def __init__(self, base_url: str, project_root: Path | None, expected_model: str) -> None:
        super().__init__()
        self._base_url = base_url
        self._project_root = project_root
        self._expected_model = expected_model
        self.signals = _RuntimeCheckSignals()
        self._cancelled = False
        self._signal_lock = threading.Lock()

    def cancel(self) -> None:
        with self._signal_lock:
            self._cancelled = True

    def run(self) -> None:
        status_text = self._runtime_status_text()
        kilo_text, ext_text = _kilo_label_texts(self._project_root, self._expected_model)
        hw_text, recs = self._hardware_texts()
        with self._signal_lock:
            if not self._cancelled:
                try:
                    self.signals.completed.emit(status_text, kilo_text, ext_text, hw_text, recs)
                except RuntimeError:
                    pass  # dialog (signal source) was deleted mid-check

    def _runtime_status_text(self) -> str:
        try:
            mgr = OllamaRuntimeManager(base_url=self._base_url)
            st = mgr.status()
            parts = [
                f"Installed: {'yes' if st.installed else 'no'}",
                f"Version: {st.version or 'unknown'}",
                f"API reachable: {'yes' if st.api_reachable else 'no'}",
                f"Models installed: {len(st.models)}",
            ]
            if st.running_models:
                parts.append(f"Loaded: {OllamaRuntimeManager.format_running_models(st.running_models)}")
            if st.error:
                parts.append(f"Error: {st.error}")
            return " | ".join(parts)
        except Exception as exc:
            return f"Runtime check failed: {exc}"

    def _hardware_texts(self) -> tuple[str, list[tuple[str, str, dict[str, Any]]]]:
        try:
            hw = detect_hardware()
            ram = f"{hw.ram_total_bytes / (1024**3):.1f} GB" if hw.ram_total_bytes else "unknown"
            disk = f"{hw.disk_free_bytes / (1024**3):.1f} GB free" if hw.disk_free_bytes else "unknown"
            gpu = hw.gpu_name or "unknown GPU"
            vram = f"{hw.gpu_vram_bytes / (1024**3):.1f} GB VRAM" if hw.gpu_vram_bytes else "VRAM unknown"
            text = f"RAM {ram} | Disk {disk} | GPU {gpu} ({vram}) | Accel {hw.acceleration}"
            recs: list[tuple[str, str, dict[str, Any]]] = []
            for rec in recommend_profiles(hw):
                label = f"[{rec['fit_status']}] {rec['label']}"
                if rec.get("fit_reasons"):
                    label += " \u2014 " + "; ".join(rec["fit_reasons"][:2])
                recs.append((label, rec["id"], rec))
            return text, recs
        except Exception as exc:
            return f"Hardware check failed: {exc}", []


def _kilo_label_texts(project_root: Path | None, expected_model: str) -> tuple[str, str]:
    """Kilo config + rules/MCP label texts. File reads only, safe off the GUI thread."""
    target = (
        default_project_config_path(project_root)
        if project_root is not None
        else default_global_config_path()
    )
    scope = "project" if project_root is not None else "global"
    exists = "exists" if target.exists() else "will be created"
    effective_msg = ""
    try:
        eff = inspect_effective_ollama(project_root, expected_model=expected_model)
        eff_scope = eff.get("effective_scope") or "none"
        ready = "ready" if eff.get("configured") else "unconfigured"
        effective_msg = f" | Effective: {eff_scope} ({ready})"
    except Exception:
        pass
    ext_text = "Unavailable"
    try:
        rules = discover_rules(project_root)
        mcp_global = KiloConfigManager(default_global_config_path()).list_mcp_servers()
        mcp_proj = (
            KiloConfigManager(default_project_config_path(project_root)).list_mcp_servers()
            if project_root is not None
            else {}
        )
        mcp_names = sorted({*mcp_global.keys(), *mcp_proj.keys()})
        mcp_text = ", ".join(mcp_names[:4]) if mcp_names else "none"
        if len(mcp_names) > 4:
            mcp_text += f" (+{len(mcp_names) - 4})"
        ext_text = f"{len(rules)} rule file(s) | MCP servers ({len(mcp_names)}): {mcp_text}"
    except Exception:
        pass
    return f"{scope}: {target} ({exists}){effective_msg}", ext_text


class ModelDialog(QDialog):
    def __init__(
        self,
        config: AppConfig,
        parent: QWidget | None = None,
        project_root: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("modelDialog")
        self.setWindowTitle("Model Settings")
        self.setMinimumSize(620, 620)
        self._config = config.model_copy(deep=True)
        self._ai: AISettings = self._config.ai
        self._project_root = Path(project_root) if project_root else None
        self._connection_test_worker: _ConnectionTestWorker | None = None
        self._runtime_check_worker: _RuntimeCheckWorker | None = None
        self._build_ui()
        self._load()
        self._refresh_model_list()
        from aura.ui.widgets.living_chrome import attach_pointer_light

        self.pointer_light = attach_pointer_light(self)
        self.pointer_light.raise_()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.theme.tokens import active_tokens

            self.pointer_light.set_tokens(active_tokens())
            self.pointer_light.follow_host()
            self.pointer_light.raise_()
        except Exception:
            pass
        try:
            from aura.ui.motion import fade_window, motion_allowed

            parent = self.parentWidget()
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            if motion_allowed(config_service):
                fade_window(self, 150)
        except Exception:
            pass

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = PageHeader(
            "Model Settings",
            "Configure AI providers, local Ollama runtime, and Kilo integration.",
            icon="models",
            compact=True,
        )
        outer.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(12)

        provider_group = GlassSection(
            "Provider",
            "Endpoint, credentials and connection test for the active provider.",
            icon="models",
        )
        provider_form = QFormLayout()
        provider_form.setSpacing(10)
        provider_group.add_layout(provider_form)
        self.provider = QComboBox()
        self.provider.addItems([provider_label(p) for p in all_providers()])
        self.provider.currentTextChanged.connect(self._on_provider_changed)
        provider_form.addRow("Provider", self.provider)

        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("e.g. http://127.0.0.1:11434")
        provider_form.addRow("Base URL", self.base_url)

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("API key (optional for local providers)")
        provider_form.addRow("API key", self.api_key)

        self.test_btn = QPushButton("Test Connection")
        self.test_btn.setProperty("secondary", True)
        self.test_btn.clicked.connect(self._test_connection)
        provider_form.addRow("", self.test_btn)

        self.local_only = QCheckBox("Local-only mode (block remote providers/endpoints)")
        provider_form.addRow("", self.local_only)

        layout.addWidget(provider_group)

        runtime_group = GlassSection(
            "Local Ollama / Kilo",
            "Local runtime health, hardware fit and Kilo integration.",
            icon="activity",
        )
        runtime_form = QFormLayout()
        runtime_form.setSpacing(10)
        runtime_group.add_layout(runtime_form)
        self.runtime_status = QLabel("Not checked")
        self.runtime_status.setWordWrap(True)
        runtime_form.addRow("Status", self.runtime_status)

        runtime_buttons = QGridLayout()
        runtime_buttons.setSpacing(6)
        runtime_buttons.setColumnStretch(0, 1)
        runtime_buttons.setColumnStretch(1, 1)
        self.refresh_runtime_btn = QPushButton("Refresh")
        self.refresh_runtime_btn.setObjectName("compactButton")
        self.refresh_runtime_btn.setProperty("secondary", True)
        self.refresh_runtime_btn.clicked.connect(self._refresh_runtime)
        self.start_ollama_btn = QPushButton("Start Ollama")
        self.start_ollama_btn.setObjectName("compactButton")
        self.start_ollama_btn.setProperty("secondary", True)
        self.start_ollama_btn.clicked.connect(self._start_ollama)
        self.stop_ollama_btn = QPushButton("Stop (Kali-managed)")
        self.stop_ollama_btn.setObjectName("compactButton")
        self.stop_ollama_btn.setProperty("danger", True)
        self.stop_ollama_btn.clicked.connect(self._stop_ollama)
        self.apply_kilo_btn = QPushButton("Apply to Kilo config")
        self.apply_kilo_btn.setObjectName("compactButton")
        self.apply_kilo_btn.setProperty("secondary", True)
        self.apply_kilo_btn.clicked.connect(self._apply_kilo_config)
        self.test_kilo_btn = QPushButton("Test Kilo + Ollama")
        self.test_kilo_btn.setObjectName("compactButton")
        self.test_kilo_btn.setProperty("secondary", True)
        self.test_kilo_btn.clicked.connect(self._test_kilo_ollama)
        for index, button in enumerate(
            (
                self.refresh_runtime_btn,
                self.start_ollama_btn,
                self.stop_ollama_btn,
                self.apply_kilo_btn,
                self.test_kilo_btn,
            )
        ):
            runtime_buttons.addWidget(button, index // 2, index % 2)
        runtime_form.addRow("", runtime_buttons)

        self.kilo_config_label = QLabel("")
        self.kilo_config_label.setObjectName("mutedLabel")
        self.kilo_config_label.setWordWrap(True)
        runtime_form.addRow("Kilo config", self.kilo_config_label)

        self.kilo_ext_label = QLabel("")
        self.kilo_ext_label.setObjectName("mutedLabel")
        self.kilo_ext_label.setWordWrap(True)
        runtime_form.addRow("Kilo Rules / MCP", self.kilo_ext_label)

        self.ollama_context = QSpinBox()
        self.ollama_context.setRange(2048, 262144)
        self.ollama_context.setSingleStep(1024)
        self.ollama_context.setValue(32768)
        runtime_form.addRow("Context tokens", self.ollama_context)

        self.ollama_output = QSpinBox()
        self.ollama_output.setRange(256, 65536)
        self.ollama_output.setSingleStep(256)
        self.ollama_output.setValue(8192)
        runtime_form.addRow("Output tokens", self.ollama_output)

        self.hardware_label = QLabel("")
        self.hardware_label.setObjectName("mutedLabel")
        self.hardware_label.setWordWrap(True)
        runtime_form.addRow("Hardware", self.hardware_label)

        self.recommendations = QListWidget()
        self.recommendations.setItemDelegate(GlassListDelegate(self.recommendations, row_height=42))
        self.recommendations.setMouseTracking(True)
        self.recommendations.setSpacing(2)
        self.recommendations.setMaximumHeight(120)
        self.recommendations.itemClicked.connect(self._on_recommendation_clicked)
        runtime_form.addRow("Recommendations", self.recommendations)
        layout.addWidget(runtime_group)

        model_group = GlassSection(
            "Model",
            "Choose the model and context window used by the agent.",
            icon="chat",
        )
        model_layout = QVBoxLayout()
        model_layout.setSpacing(8)
        model_group.add_layout(model_layout)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Custom")
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        preset_row.addWidget(QLabel("Preset"))
        preset_row.addWidget(self.preset_combo, 1)
        model_layout.addLayout(preset_row)

        self.model_id = QLineEdit()
        self.model_id.setPlaceholderText("Model ID, e.g. qwen2.5-coder:3b")
        model_layout.addWidget(self.model_id)

        self.available_list = QListWidget()
        self.available_list.setItemDelegate(GlassListDelegate(self.available_list, row_height=42))
        self.available_list.setMouseTracking(True)
        self.available_list.setSpacing(2)
        self.available_list.setMaximumHeight(140)
        self.available_list.itemClicked.connect(self._on_available_clicked)
        avail_label = QLabel("Available models (click to use):")
        avail_label.setObjectName("mutedLabel")
        model_layout.addWidget(avail_label)
        model_layout.addWidget(self.available_list)

        layout.addWidget(model_group)

        scroll.setWidget(body)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(scroll)
        outer.addWidget(scroll, 1)

        footer = QWidget()
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(18, 10, 18, 14)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setProperty("primary", True)
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_btn.setProperty("secondary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer_layout.addWidget(buttons)
        outer.addWidget(footer)

    def _load(self) -> None:
        ai = self._ai
        provider = ai.provider or "ollama"
        if provider in all_providers():
            self.provider.setCurrentIndex(all_providers().index(provider))
        self.base_url.setText(ai.base_url)
        self.api_key.setText(ai.api_key)
        self.model_id.setText(ai.model_name or ai.model_path)
        self.local_only.setChecked(bool(getattr(ai, "local_only", False)))
        self.ollama_context.setValue(int(getattr(ai, "ollama_context_tokens", 32768) or 32768))
        self.ollama_output.setValue(int(getattr(ai, "ollama_output_tokens", 8192) or 8192))
        self._refresh_runtime()

    def _on_provider_changed(self, _text: str) -> None:
        self._refresh_model_list()
        # If base URL is empty, fill in a sensible default
        provider = self._current_provider()
        if not self.base_url.text().strip():
            from aura.ai.model_manager import ModelManager

            dummy_cfg = AppConfig()
            dummy_cfg.ai.provider = provider
            mm = ModelManager(dummy_cfg)
            pc = mm._provider_config()
            self.base_url.setText(pc.base_url)

    def _on_preset_changed(self, index: int) -> None:
        if index <= 0:
            return
        preset = self.preset_combo.itemData(index)
        if preset is None:
            return
        self.model_id.setText(preset.id)

    def _on_available_clicked(self, item: QListWidgetItem) -> None:
        model_id = item.data(256)
        if model_id:
            self.model_id.setText(str(model_id))

    def _current_provider(self) -> str:
        labels = [provider_label(p) for p in all_providers()]
        idx = labels.index(self.provider.currentText())
        return all_providers()[idx]

    def _refresh_model_list(self) -> None:
        self.preset_combo.clear()
        self.preset_combo.addItem("Custom")
        provider = self._current_provider()
        for preset in presets_for_provider(provider):
            self.preset_combo.addItem(preset.label, preset)
        # Preserve selected model if it matches a preset
        current = self.model_id.text().strip()
        for i in range(self.preset_combo.count()):
            p = self.preset_combo.itemData(i)
            if isinstance(p, object) and getattr(p, "id", None) == current:
                self.preset_combo.setCurrentIndex(i)
                break

    def _kilo_config_target(self) -> Path:
        if self._project_root is not None:
            return default_project_config_path(self._project_root)
        return default_global_config_path()

    def _refresh_kilo_config_label(self) -> None:
        if not hasattr(self, "kilo_config_label"):
            return
        kilo_text, ext_text = _kilo_label_texts(self._project_root, self.model_id.text().strip())
        self.kilo_config_label.setText(kilo_text)
        if hasattr(self, "kilo_ext_label"):
            self.kilo_ext_label.setText(ext_text)

    def _test_kilo_ollama(self) -> None:
        model = self.model_id.text().strip() or "qwen2.5-coder:3b"
        base = (self.base_url.text().strip() or "http://127.0.0.1:11434").rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        base_v1 = base + "/v1"
        try:
            from aura.integrations.ollama_tool_bridge import ensure_tool_bridge

            base_v1 = ensure_tool_bridge(base_v1)
        except Exception:
            pass
        root = str(self._project_root) if self._project_root is not None else str(Path.cwd())
        cfg_path = self._kilo_config_target()
        self.test_kilo_btn.setEnabled(False)
        self.test_kilo_btn.setText("Testing...")
        try:
            # Ensure config exists for the selected local Ollama model.
            mgr = KiloConfigManager(cfg_path)
            change = mgr.ensure_local_ollama(
                model=model,
                small_model=model,
                base_url=base_v1,
                context=int(self.ollama_context.value()),
                output=int(self.ollama_output.value()),
                tool_call=True,
                allow_sidecar_for_jsonc=cfg_path.suffix.lower() == ".jsonc",
            )
            client = KiloACPClient()
            try:
                client.connect(root)
                caps = client.initialize()
                session = client.create_session(root)
                sid = session.get("sessionId")
                model_set = "skipped"
                try:
                    client.set_model(str(sid), f"ollama/{model.removeprefix('ollama/')}")
                    model_set = "ok"
                except Exception as exc:
                    model_set = f"{type(exc).__name__}: {exc}"
            finally:
                try:
                    client.close()
                except Exception:
                    pass
            msg = (
                f"Kilo ACP OK (v{caps.runtime_version}, protocol {caps.protocol_version})\n"
                f"Session: {sid}\n"
                f"Model set: {model_set}\n"
                f"Config: {change.path} ({'updated' if change.changed else 'no changes'})"
            )
            if change.warnings:
                msg += "\n" + "\n".join(change.warnings)
            QMessageBox.information(self, "Kilo + Ollama", msg)
            self._refresh_kilo_config_label()
        except Exception as exc:
            QMessageBox.critical(self, "Kilo + Ollama test failed", f"{type(exc).__name__}: {exc}")
        finally:
            self.test_kilo_btn.setEnabled(True)
            self.test_kilo_btn.setText("Test Kilo + Ollama")

    def done(self, result: int) -> None:
        # Workers still running when the dialog closes must not touch widgets.
        if self._connection_test_worker is not None:
            self._connection_test_worker.cancel()
            self._connection_test_worker = None
        if self._runtime_check_worker is not None:
            self._runtime_check_worker.cancel()
            self._runtime_check_worker = None
        super().done(result)

    def _test_connection(self) -> None:
        if self._connection_test_worker is not None:
            QMessageBox.information(self, "Test Connection", "A connection test is already running.")
            return
        cfg = self._apply_to_config(AppConfig()).ai
        mm = ModelManager(self._config)
        # Temporarily override with dialog values
        mm.config.ai = cfg
        self.test_btn.setEnabled(False)
        self.test_btn.setText("Testing...")
        worker = _ConnectionTestWorker(mm.list_models)
        self._connection_test_worker = worker
        worker.signals.completed.connect(self._on_connection_test_result)
        QThreadPool.globalInstance().start(worker)

    def _on_connection_test_result(self, ok: bool, detail: str, models: list) -> None:
        self._connection_test_worker = None
        self.test_btn.setEnabled(True)
        self.test_btn.setText("Test Connection")
        if not ok:
            QMessageBox.critical(self, "Connection Failed", detail)
            return
        self.available_list.clear()
        for m in models[:100]:
            item = QListWidgetItem(m.label or m.id)
            item.setData(256, m.id)
            self.available_list.addItem(item)
        if not models and self._current_provider() == "ollama":
            model = self.model_id.text().strip() or "qwen2.5-coder:3b"
            QMessageBox.warning(
                self,
                "Ollama has no models",
                f"Ollama is reachable, but no local models are installed. "
                f"Run `ollama pull {model}` and test again.",
            )
        else:
            QMessageBox.information(
                self,
                "Connection OK",
                f"Found {len(models)} model(s). Available models listed above.",
            )

    def _refresh_runtime(self) -> None:
        # Status, Kilo labels and hardware info are gathered off the GUI
        # thread; a stale in-flight check is cancelled so the newest wins.
        if self._runtime_check_worker is not None:
            self._runtime_check_worker.cancel()
        base_url = self.base_url.text().strip() or "http://127.0.0.1:11434"
        worker = _RuntimeCheckWorker(base_url, self._project_root, self.model_id.text().strip())
        self._runtime_check_worker = worker
        worker.signals.completed.connect(self._on_runtime_check_result)
        QThreadPool.globalInstance().start(worker)

    def _on_runtime_check_result(
        self, status_text: str, kilo_text: str, ext_text: str, hw_text: str, recs: list
    ) -> None:
        self._runtime_check_worker = None
        self.runtime_status.setText(status_text)
        self.kilo_config_label.setText(kilo_text)
        if hasattr(self, "kilo_ext_label"):
            self.kilo_ext_label.setText(ext_text)
        self.hardware_label.setText(hw_text)
        self.recommendations.clear()
        for label, rec_id, rec in recs:
            item = QListWidgetItem(label)
            item.setData(256, rec_id)
            item.setData(257, rec)
            self.recommendations.addItem(item)

    def _on_recommendation_clicked(self, item: QListWidgetItem) -> None:
        rec = item.data(257) or {}
        model_id = str(item.data(256) or "")
        if not model_id:
            return
        if rec.get("fit_status") == "too_heavy":
            answer = QMessageBox.warning(
                self,
                "Model may be too large",
                f"{rec.get('label', model_id)} may not run well on this machine.\n\n"
                + "\n".join(rec.get("fit_reasons") or [])
                + "\n\nSelect it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.model_id.setText(model_id)
        if self._current_provider() not in ("ollama", "ollama_v1"):
            idx = [provider_label(p) for p in all_providers()].index(provider_label("ollama"))
            self.provider.setCurrentIndex(idx)

    def _start_ollama(self) -> None:
        answer = QMessageBox.question(
            self,
            "Start Ollama",
            "Start the local Ollama service on 127.0.0.1:11434? Kali will run it as a managed local process.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            mgr = OllamaRuntimeManager(base_url=self.base_url.text().strip() or "http://127.0.0.1:11434")
            st = mgr.start()
            if st.error:
                QMessageBox.warning(self, "Ollama", st.error)
            self._refresh_runtime()
        except Exception as exc:
            QMessageBox.critical(self, "Ollama start failed", str(exc))

    def _stop_ollama(self) -> None:
        mgr = OllamaRuntimeManager(base_url=self.base_url.text().strip() or "http://127.0.0.1:11434")
        st = mgr.status()
        if not st.managed_by_kali:
            QMessageBox.information(
                self,
                "Ollama",
                "No Kali-managed Ollama process is running. Kali will not stop an external Ollama process.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Stop Ollama",
            f"Stop Kali-managed Ollama process (PID {st.managed_pid})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        st = mgr.stop(force=True)
        if st.error:
            QMessageBox.warning(self, "Ollama", st.error)
        self._refresh_runtime()

    def _apply_kilo_config(self) -> None:
        model = self.model_id.text().strip()
        if not model:
            QMessageBox.warning(self, "Kilo config", "Select a model first.")
            return
        cfg_path = default_global_config_path()
        sidecar = False
        if cfg_path.exists() and cfg_path.suffix.lower() == ".jsonc":
            answer = QMessageBox.warning(
                self,
                "Kilo config (JSONC)",
                f"Existing JSONC config found at {cfg_path}.\n\n"
                "Kali will NOT overwrite JSONC. It can write a JSON sidecar (kilo.json) next to it "
                "and leave JSONC untouched. Verify Kilo config precedence after writing.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            sidecar = True
        target = cfg_path.with_suffix(".json") if sidecar else cfg_path
        base = (self.base_url.text().strip() or "http://127.0.0.1:11434").rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        base_v1 = base + "/v1"
        try:
            from aura.integrations.ollama_tool_bridge import ensure_tool_bridge

            base_v1 = ensure_tool_bridge(base_v1)
        except Exception:
            pass
        answer = QMessageBox.question(
            self,
            "Apply to Kilo config",
            f"Write local Ollama provider settings to:\n{target}\n\n"
            f"model = ollama/{model}\nbaseURL = {base_v1}\n\n"
            "A backup will be created if the target file exists. Other config keys are preserved.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            mgr = KiloConfigManager(cfg_path)
            change = mgr.ensure_local_ollama(
                model=model,
                small_model=model,
                base_url=base_v1,
                context=int(self.ollama_context.value()),
                output=int(self.ollama_output.value()),
                tool_call=True,
                allow_sidecar_for_jsonc=sidecar,
            )
            msg = f"Updated {change.path}" if change.changed else f"No changes needed for {change.path}"
            if change.backup_path:
                msg += f"\nBackup: {change.backup_path}"
            if change.warnings:
                msg += "\n" + "\n".join(change.warnings)
            QMessageBox.information(self, "Kilo config", msg)
        except Exception as exc:
            QMessageBox.critical(self, "Kilo config failed", str(exc))

    def _apply_to_config(self, config: AppConfig) -> AppConfig:
        provider = self._current_provider()
        config.ai.provider = provider
        config.ai.base_url = self.base_url.text().strip()
        config.ai.api_key = self.api_key.text().strip()
        config.ai.model_name = self.model_id.text().strip()
        config.ai.model_path = config.ai.model_name
        config.ai.local_only = self.local_only.isChecked()
        config.ai.ollama_context_tokens = int(self.ollama_context.value())
        config.ai.ollama_output_tokens = int(self.ollama_output.value())
        # These are the user's choices, not defaults: record them so .env can
        # never silently override a value picked in this dialog.
        for key in (
            "ai.provider",
            "ai.base_url",
            "ai.api_key",
            "ai.model_name",
            "ai.local_only",
        ):
            if key not in config.explicit_keys:
                config.explicit_keys.append(key)
        return config

    def apply_to(self, config: AppConfig) -> AppConfig:
        return self._apply_to_config(config)
