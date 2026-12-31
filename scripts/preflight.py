"""Environment preflight for the KALI coding agent.

Checks the external prerequisites the agent needs — Python, the Kilo CLI, a
reachable Ollama server and the selected local model
— and prints one line per check with a copyable remedy when something is
missing. Optional developer tools (ripgrep, mypy, ruff) are reported as
warnings and never fail the run. Exits non-zero when any required check fails.

    python scripts/preflight.py
    python scripts/preflight.py --model granite4.1:3b --json
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from aura.integrations.kilo_cli import KiloCLI  # noqa: E402
from aura.integrations.ollama_runtime import (  # noqa: E402
    DEFAULT_OLLAMA_BASE_URL,
    OllamaRuntimeManager,
)

MIN_PYTHON = (3, 11)


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    remedy: str = ""
    optional: bool = False


def check_python() -> Check:
    version = sys.version_info
    ok = (version.major, version.minor) >= MIN_PYTHON
    return Check(
        "python",
        ok,
        f"{version.major}.{version.minor}.{version.micro}",
        "" if ok else f"Install Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer.",
    )


def check_kilo(binary: str = "kilo") -> Check:
    status = KiloCLI(binary).status(timeout=8)
    if status.available:
        version = status.version or "unknown version"
        return Check("kilo", True, f"{version} ({status.path or binary})")
    return Check(
        "kilo",
        False,
        status.error or "kilo command not found in PATH",
        "Install the Kilo CLI (`npm install -g @kilocode/cli`) and reopen the terminal.",
    )


def check_ollama(base_url: str = DEFAULT_OLLAMA_BASE_URL) -> Check:
    manager = OllamaRuntimeManager(base_url)
    status = manager.status()
    if status.api_reachable:
        models = len(status.models)
        version = status.version or "unknown version"
        return Check("ollama", True, f"{base_url} · {version} · {models} model(s)")
    return Check(
        "ollama",
        False,
        status.error or f"{base_url} is not reachable",
        "Start Ollama (`ollama serve`) or set KALI_OLLAMA_URL to the right address.",
    )


def check_model(model: str, base_url: str = DEFAULT_OLLAMA_BASE_URL) -> Check:
    wanted = str(model or "").strip().removeprefix("ollama/")
    if not wanted:
        return Check("model", True, "no model requested")
    manager = OllamaRuntimeManager(base_url)
    try:
        installed = {
            str(entry.get("name") or entry.get("model") or "")
            for entry in manager.list_models()
            if isinstance(entry, dict)
        }
    except Exception as exc:  # pragma: no cover - defensive
        installed = set()
        return Check(
            "model",
            False,
            f"could not list models: {exc}",
            "Check that Ollama is running, then run `ollama list`.",
        )
    if wanted in installed:
        return Check("model", True, wanted)
    return Check(
        "model",
        False,
        f"{wanted} is not installed",
        f"Run `ollama pull {wanted}` or pick an installed model.",
    )


def check_dev_tools() -> Check:
    """Optional developer tools that improve agent answers when present."""
    import shutil

    found = [name for name in ("rg", "mypy", "ruff") if shutil.which(name)]
    missing = [name for name in ("rg", "mypy", "ruff") if name not in found]
    if not missing:
        return Check("dev-tools", True, ", ".join(found), optional=True)
    return Check(
        "dev-tools",
        False,
        f"missing: {', '.join(missing)}"
        + (f" · found: {', '.join(found)}" if found else ""),
        "Install ripgrep for whole-repo search and mypy/ruff for the typecheck and lint "
        "check kinds; without them those tools fall back to a bounded scan or report "
        "the check as unavailable.",
        optional=True,
    )


def run_checks(model: str = "", base_url: str = DEFAULT_OLLAMA_BASE_URL) -> list[Check]:
    return [
        check_python(),
        check_kilo(),
        check_ollama(base_url),
        check_model(model, base_url),
        check_dev_tools(),
    ]


def passed(results: list[Check]) -> bool:
    return all(item.ok or item.optional for item in results)


def render(results: list[Check]) -> str:
    lines = []
    for item in results:
        flag = "ok  " if item.ok else ("warn" if item.optional else "FAIL")
        lines.append(f"[{flag}] {item.name}: {item.detail}")
        if not item.ok and item.remedy:
            lines.append(f"       fix: {item.remedy}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="KALI coding-agent environment preflight")
    parser.add_argument(
        "--model",
        default="",
        help="Local Ollama model to verify (e.g. granite4.1:3b)",
    )
    parser.add_argument(
        "--ollama-url",
        default=DEFAULT_OLLAMA_BASE_URL,
        help="Ollama base URL",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    results = run_checks(model=args.model, base_url=args.ollama_url)
    if args.json:
        print(
            json.dumps(
                {
                    "ok": passed(results),
                    "checks": [asdict(item) for item in results],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(render(results))
    return 0 if passed(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
