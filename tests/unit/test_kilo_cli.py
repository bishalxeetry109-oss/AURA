"""Unit tests for Kilo discovery probes."""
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
