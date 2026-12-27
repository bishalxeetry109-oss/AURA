"""Unit tests for Kilo discovery and the explicit legacy CLI fallback."""
from __future__ import annotations

from types import SimpleNamespace

from aura.integrations import kilo_cli


def test_strip_ansi() -> None:
    assert kilo_cli.strip_ansi("\x1b[31mred\x1b[0m text") == "red text"


def test_missing_cli(monkeypatch) -> None:
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: None)
    status = kilo_cli.KiloCLI().status()
    assert status.available is False
    assert "not found" in status.error
    assert kilo_cli.KiloCLI().free_models() == []


def test_status_reports_unlaunchable_windows_shim(monkeypatch, tmp_path) -> None:
    shim = tmp_path / "kilo.CMD"
    shim.touch()
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: str(shim))

    status = kilo_cli.KiloCLI().status()

    assert status.available is False
    assert "Node CLI entry point" in status.error


def test_status_detects_acp_capability(monkeypatch) -> None:
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")

    def fake_run(args, **_kwargs):
        if "acp" in args:
            return SimpleNamespace(
                returncode=0,
                stdout="start ACP (Agent Client Protocol) server",
                stderr="",
            )
        return SimpleNamespace(returncode=0, stdout="7.8.12\n", stderr="")

    monkeypatch.setattr(kilo_cli.subprocess, "run", fake_run)

    status = kilo_cli.KiloCLI().status()

    assert status.available is True
    assert status.version == "7.8.12"
    assert status.acp_supported is True


def test_status_accepts_successful_acp_help_with_any_wording(monkeypatch) -> None:
    kilo_cli._status_cache.clear()
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")

    def fake_run(args, **_kwargs):
        if "acp" in args:
            return SimpleNamespace(returncode=0, stdout="start ACP server", stderr="")
        return SimpleNamespace(returncode=0, stdout="7.8.40\n", stderr="")

    monkeypatch.setattr(kilo_cli.subprocess, "run", fake_run)

    status = kilo_cli.KiloCLI().status()

    assert status.acp_supported is True
    assert status.acp_probe_inconclusive is False


def test_status_retries_timed_out_acp_probe(monkeypatch) -> None:
    kilo_cli._status_cache.clear()
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")
    acp_calls: list[int] = []

    def fake_run(args, **_kwargs):
        if "acp" in args:
            acp_calls.append(1)
            if len(acp_calls) == 1:
                raise kilo_cli.subprocess.TimeoutExpired(args, 1.0)
            return SimpleNamespace(returncode=0, stdout="start ACP server", stderr="")
        return SimpleNamespace(returncode=0, stdout="7.8.40\n", stderr="")

    monkeypatch.setattr(kilo_cli.subprocess, "run", fake_run)

    status = kilo_cli.KiloCLI().status()

    assert len(acp_calls) == 2
    assert status.acp_supported is True
    assert status.acp_probe_inconclusive is False


def test_inconclusive_acp_probe_is_not_cached(monkeypatch) -> None:
    kilo_cli._status_cache.clear()
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")
    acp_calls: list[int] = []

    def fake_run(args, **_kwargs):
        if "acp" in args:
            acp_calls.append(1)
            raise kilo_cli.subprocess.TimeoutExpired(args, 1.0)
        return SimpleNamespace(returncode=0, stdout="7.8.40\n", stderr="")

    monkeypatch.setattr(kilo_cli.subprocess, "run", fake_run)

    first = kilo_cli.KiloCLI().status()
    kilo_cli.KiloCLI().status()

    assert first.acp_supported is False
    assert first.acp_probe_inconclusive is True
    assert len(acp_calls) == 4


def test_status_reports_missing_acp_subcommand(monkeypatch) -> None:
    kilo_cli._status_cache.clear()
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")

    def fake_run(args, **_kwargs):
        if "acp" in args:
            return SimpleNamespace(returncode=1, stdout="", stderr="unknown command 'acp'")
        return SimpleNamespace(returncode=0, stdout="7.0.0\n", stderr="")

    monkeypatch.setattr(kilo_cli.subprocess, "run", fake_run)

    status = kilo_cli.KiloCLI().status()

    assert status.acp_supported is False
    assert status.acp_probe_inconclusive is False


def test_free_models_filters_output(monkeypatch) -> None:
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")
    output = "kilo/meta/model:free\nkilo/paid/model\n\nerror line\n"
    monkeypatch.setattr(
        kilo_cli.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout=output, stderr=""),
    )
    assert kilo_cli.KiloCLI().free_models() == ["kilo/meta/model:free"]


class _FakeProc:
    def __init__(self, lines: list[str]) -> None:
        self.stdout = iter(lines)
        self.returncode: int | None = None
        self.terminated = False

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = 0
        return 0

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.terminated = True


def test_run_stream_uses_model_and_cleans_output(monkeypatch) -> None:
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")
    captured: dict = {}

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["cwd"] = kwargs.get("cwd")
        return _FakeProc(["\x1b[32mworking\x1b[0m\n", "done\n"])

    monkeypatch.setattr(kilo_cli.subprocess, "Popen", fake_popen)
    lines: list[str] = []
    code = kilo_cli.KiloCLI().run_stream(
        "fix the bug",
        model="kilo/kilo-auto/free",
        cwd="C:/work",
        on_line=lines.append,
    )
    assert code == 0
    assert captured["cwd"] == "C:/work"
    assert captured["args"][:3] == ["kilo", "run", "fix the bug"]
    assert captured["args"][3:5] == ["-m", "kilo/kilo-auto/free"]
    assert "--auto" not in captured["args"]
    assert lines == ["working", "done"]


def test_run_stream_enables_auto_approval_only_when_requested(monkeypatch) -> None:
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")
    captured: dict = {}

    def fake_popen(args, **_kwargs):
        captured["args"] = args
        return _FakeProc(["done\n"])

    monkeypatch.setattr(kilo_cli.subprocess, "Popen", fake_popen)
    assert kilo_cli.KiloCLI().run_stream("implement feature", auto_approve=True) == 0
    assert captured["args"][-1] == "--auto"


def test_run_stream_cancels(monkeypatch) -> None:
    monkeypatch.setattr(kilo_cli.shutil, "which", lambda _name: "kilo")
    proc = _FakeProc(["line one\n", "line two\n"])
    monkeypatch.setattr(kilo_cli.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(kilo_cli, "terminate_process_tree", lambda process: process.kill())
    lines: list[str] = []

    code = kilo_cli.KiloCLI().run_stream(
        "task",
        on_line=lines.append,
        cancelled=lambda: True,
    )

    assert code == 0
    assert proc.terminated is True
    assert lines == []


def test_windows_npm_shim_resolves_to_direct_node_entry(tmp_path, monkeypatch) -> None:
    npm_root = tmp_path / "npm"
    entry = npm_root / "node_modules" / "@kilocode" / "cli" / "bin" / "kilo"
    entry.parent.mkdir(parents=True)
    entry.touch()
    node = npm_root / "node.exe"
    node.touch()
    shim = npm_root / "kilo.CMD"
    shim.write_text("@echo off\n", encoding="utf-8")

    assert kilo_cli.KiloCLI()._command(str(shim)) == [str(node), str(entry)]


def test_discovery_worker_gives_slow_acp_probe_enough_time(monkeypatch) -> None:
    """Kilo's ``acp --help`` can take >5s on cold or slow hosts; a 5s probe
    marked ACP unsupported and blocked the send behind the legacy-mode dialog."""
    from aura.ai.providers.ollama import OllamaProvider
    from aura.ui.widgets.chat_workers import KiloDiscoveryWorker

    seen: dict[str, float] = {}

    def fake_status(self, timeout: float = 15.0):
        seen["timeout"] = timeout
        return kilo_cli.KiloStatus(True, path="kilo", version="7.8.40", acp_supported=True)

    monkeypatch.setattr(kilo_cli.KiloCLI, "status", fake_status)
    monkeypatch.setattr(kilo_cli.KiloCLI, "free_models", lambda self, timeout=30.0: [])
    monkeypatch.setattr(OllamaProvider, "list_models", lambda self: _async_empty())

    worker = KiloDiscoveryWorker(kilo_cli.KiloCLI(), include_all_models=False)
    worker.run()

    assert seen["timeout"] >= 15.0


async def _async_empty():
    return []
