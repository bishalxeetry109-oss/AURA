"""Live Stage 05 integration checks against the installed Kilo CLI + Ollama.

Skipped unless KALI_STAGE05_LIVE=1 and both services are reachable. These are
real end-to-end checks (no mocks): ACP handshake, session creation, prompt
lifecycle, streaming events and the Ollama capability probe.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from urllib.request import Request, urlopen

import pytest


def _ollama_post(path: str, payload: dict) -> dict:
    req = Request(
        f"http://127.0.0.1:11434{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=300) as resp:
        raw = resp.read().decode("utf-8", "replace")
    try:
        return json.loads(raw) if raw.strip() else {}
    except Exception:
        return {"raw": raw}


def _installed_models() -> set[str]:
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {str(m.get("name")) for m in data.get("models", []) if isinstance(m, dict)}
    except Exception:
        return set()


_LIVE = os.environ.get("KALI_STAGE05_LIVE") == "1"
_MODEL = os.environ.get("KALI_KILO_OLLAMA_MODEL", "qwen2.5-coder:3b")

pytestmark = pytest.mark.skipif(
    not _LIVE or shutil.which("kilo") is None or _MODEL not in _installed_models(),
    reason="Set KALI_STAGE05_LIVE=1 with kilo CLI and an installed Ollama model.",
)


def test_live_acp_prompt_lifecycle_timings(capsys) -> None:
    from aura.ai.model_catalog import default_context_for
    from aura.integrations.kilo_acp import KiloACPClient, PromptTimeoutPolicy
    from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path

    cwd = str(Path(__file__).resolve().parents[2])
    mgr = KiloConfigManager(default_project_config_path(Path(cwd)))
    mgr.ensure_local_ollama(
        model=_MODEL,
        base_url="http://127.0.0.1:11434/v1",
        context=default_context_for(_MODEL),
        output=8192,
        tool_call=True,
        small_model=_MODEL,
        allow_sidecar_for_jsonc=True,
    )

    client = KiloACPClient()
    events: list[str] = []
    client.on_event = lambda e: events.append(type(e).__name__)
    try:
        t0 = time.perf_counter()
        client.connect(cwd)
        client.initialize()
        t_init = time.perf_counter() - t0

        t_s = time.perf_counter()
        session = client.create_session(cwd)
        sid = str(session.get("sessionId") or "")
        t_session = time.perf_counter() - t_s
        assert sid

        client.set_model(sid, f"ollama/{_MODEL}")
        t_p = time.perf_counter()
        result = client.send_prompt(sid, "Reply with exactly: OK", policy=PromptTimeoutPolicy.agent())
        t_prompt = time.perf_counter() - t_p

        measurements = {
            "initialize_seconds": round(t_init, 2),
            "session_seconds": round(t_session, 2),
            "prompt_seconds": round(t_prompt, 2),
            "first_event_seconds": result.first_event_seconds,
            "events": len(events),
        }
        print("STAGE05_LIVE_TIMINGS", json.dumps(measurements))
        assert result.stop_reason == "end_turn"
        assert events
    finally:
        try:
            client.shutdown()
        except Exception:
            pass


