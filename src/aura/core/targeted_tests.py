"""Derive targeted pytest commands from changed files.

Pure logic (no Qt, no subprocess): callers pass the changed repo-relative
paths and the workspace root. The Checks panel and the agent verify loop
share this so iteration runs only the affected tests instead of the whole
suite on every edit.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

_IGNORED_PARTS = {".pytest_cache", "__pycache__", ".git", "node_modules"}
_TEST_DIR_PARTS = {"tests", "test"}


def _normalize(path: str) -> str:
    rel = path.replace("\\", "/").strip()
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def derive_targeted_tests(changed_paths: list[str], root: str | Path | None = None) -> list[str]:
    """Map changed files to existing test files, deduplicated, order-preserved.

    - A changed file under a ``tests/`` tree maps to itself.
    - Any other ``<name>.py`` maps to ``tests/unit/test_<name>.py`` or
      ``tests/ui/test_<name>.py`` when that file exists under ``root``.
    - When ``root`` is None, existence cannot be checked, so the conventional
      ``tests/unit/test_<name>.py`` path is returned for source files.
    """
    root_path = Path(root) if root is not None else None
    out: list[str] = []
    seen: set[str] = set()

    def _add(rel: str) -> None:
        if rel not in seen:
            seen.add(rel)
            out.append(rel)

    for raw in changed_paths or []:
        rel = _normalize(str(raw))
        if not rel or not rel.endswith(".py"):
            continue
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if any(part in _IGNORED_PARTS for part in parts):
            continue
        if any(part in _TEST_DIR_PARTS for part in parts[:-1]):
            _add(rel)
            continue
        stem = Path(parts[-1]).stem
        if stem.startswith("test_"):
            stem = stem[len("test_") :]
        candidates = [f"tests/unit/test_{stem}.py", f"tests/ui/test_{stem}.py"]
        if root_path is None:
            _add(candidates[0])
            continue
        matched = [c for c in candidates if (root_path / c).is_file()]
        for candidate in matched:
            _add(candidate)
    return out


def targeted_pytest_command(changed_paths: list[str], root: str | Path | None = None) -> str:
    """Full-suite fallback when no targeted test file can be derived."""
    targets = derive_targeted_tests(changed_paths, root)
    targets = [t for t in targets if " " not in t]
    if not targets:
        return "python -m pytest -q"
    return "python -m pytest -q " + " ".join(targets)


_JS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
_JS_IGNORED_PARTS = {
    ".next",
    ".pytest_cache",
    "__pycache__",
    ".git",
    "build",
    "coverage",
    "dist",
    "node_modules",
}


def _js_test_file(rel: str) -> bool:
    lower = rel.lower()
    parts = Path(rel).parts
    return (
        ".test." in lower
        or ".spec." in lower
        or any(part in {"__tests__", "tests", "test"} for part in parts[:-1])
    )


def derive_js_tests(changed_paths: list[str], root: str | Path | None = None) -> list[str]:
    """Map changed JS/TS files to existing sibling or ``__tests__`` test files."""
    root_path = Path(root) if root is not None else None
    out: list[str] = []
    seen: set[str] = set()

    def _add(rel: str) -> None:
        if rel not in seen:
            seen.add(rel)
            out.append(rel)

    for raw in changed_paths or []:
        rel = _normalize(str(raw))
        path = Path(rel)
        if not rel or path.suffix.lower() not in _JS_SUFFIXES:
            continue
        if any(part in _JS_IGNORED_PARTS for part in path.parts):
            continue
        if path.name.lower().endswith(".d.ts"):
            continue
        if _js_test_file(rel):
            _add(rel)
            continue
        if root_path is None:
            continue
        stem = path.stem
        extensions = [path.suffix]
        if path.suffix.lower() in {".ts", ".tsx"}:
            extensions.extend([".ts", ".tsx"])
        elif path.suffix.lower() in {".js", ".jsx"}:
            extensions.extend([".js", ".jsx"])
        candidates: list[str] = []
        for ext in dict.fromkeys(extensions):
            candidates.extend(
                [
                    path.with_name(f"{stem}.test{ext}").as_posix(),
                    path.with_name(f"{stem}.spec{ext}").as_posix(),
                    (path.parent / "__tests__" / f"{stem}.test{ext}").as_posix(),
                    (path.parent / "__tests__" / f"{stem}.spec{ext}").as_posix(),
                    (Path("tests") / f"{stem}.test{ext}").as_posix(),
                    (Path("test") / f"{stem}.test{ext}").as_posix(),
                ]
            )
        for candidate in dict.fromkeys(candidates):
            if (root_path / candidate).is_file():
                _add(candidate)
    return out


def has_npm_test_script(root: str | Path | None) -> bool:
    if root is None:
        return False
    package = Path(root) / "package.json"
    if not package.is_file():
        return False
    try:
        data = json.loads(package.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    script = str(((data or {}).get("scripts") or {}).get("test") or "").strip()
    return bool(script) and "no test specified" not in script.lower()


def targeted_verify_commands(
    changed_paths: list[str], root: str | Path | None = None
) -> list[tuple[str, list[str], str]]:
    """Return ``(command, targets, label)`` checks for all changed languages.

    A mixed Python + JS/TS change gets one targeted pytest step and one npm
    test step. Each language is still skipped when no runnable target exists.
    """
    steps: list[tuple[str, list[str], str]] = []
    py_targets = derive_targeted_tests(changed_paths, root)
    if py_targets:
        steps.append((targeted_pytest_command(changed_paths, root), py_targets, "pytest"))
    js_changed = any(
        Path(_normalize(str(path))).suffix.lower() in _JS_SUFFIXES
        for path in changed_paths or []
    )
    if js_changed and has_npm_test_script(root):
        js_targets = derive_js_tests(changed_paths, root)
        safe_targets = [target for target in js_targets if " " not in target]
        command = "npm test --silent"
        if safe_targets:
            command += " -- " + " ".join(safe_targets)
        steps.append((command, safe_targets, "npm test"))
    if root is not None:
        root_path = Path(root)
        suffixes = {Path(_normalize(str(path))).suffix.lower() for path in changed_paths or []}
        if ".rs" in suffixes and (root_path / "Cargo.toml").is_file() and shutil.which("cargo"):
            steps.append(("cargo test", [], "cargo test"))
        if ".go" in suffixes and (root_path / "go.mod").is_file() and shutil.which("go"):
            steps.append(("go test ./...", [], "go test"))
    return steps


def targeted_verify_command(
    changed_paths: list[str], root: str | Path | None = None
) -> tuple[str, list[str], str]:
    """Return the primary ``(command, targets, label)`` for the changed language.

    Kept for callers that only run one check; multi-language auto-verify uses
    :func:`targeted_verify_commands`.
    """
    steps = targeted_verify_commands(changed_paths, root)
    return steps[0] if steps else ("", [], "")
