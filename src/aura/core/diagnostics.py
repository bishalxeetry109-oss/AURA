"""Parse compiler/test output into structured diagnostics.

Ports the web IDE's ``parseDiagnostics`` (server.ts) so the desktop Checks
panel can offer the same click-to-jump diagnostic list. Supported formats:

- TypeScript: ``src/app.ts(12,5): error TS2345: message``
- Unix compiler / linter: ``src/app.py:12:5: error: message`` and
  ``src/app.py:12: error: message``
- Python tracebacks: ``File "src/app.py", line 12`` followed by an
  ``SomeError: message`` line
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_DIAGNOSTICS = 60


@dataclass(frozen=True)
class Diagnostic:
    path: str
    line: int
    col: int
    severity: str
    message: str
    code: str = ""


_TSC_RE = re.compile(r"^([^\s(:]+)\((\d+),(\d+)\):\s+(\w+)\s+(TS\d+):\s*(.+)$")
_UNIX_RE = re.compile(r"^([^\s:][^:]*):(\d+):(?:(\d+):)?\s*(error|warning|note|info)\s*[:\s]\s*(.+)$")
_PY_FILE_RE = re.compile(r'^\s+File "([^"]+)", line (\d+)')
_PY_ERR_RE = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Warning))(?::\s*(.+))?$")


def parse_diagnostics(output: str) -> list[Diagnostic]:
    """Extract diagnostics from raw tool output; deduped, capped at 60."""
    found: list[Diagnostic] = []
    seen: set[tuple[str, int, int, str]] = set()
    lines = output.splitlines()
    i = 0
    while i < len(lines) and len(found) < MAX_DIAGNOSTICS:
        text = lines[i]
        m = _TSC_RE.match(text)
        if m:
            diag = Diagnostic(
                path=m.group(1),
                line=int(m.group(2)),
                col=int(m.group(3)),
                severity=m.group(4).lower(),
                code=m.group(5),
                message=m.group(6).strip(),
            )
            if diag.path.lower() != "error" and _remember(diag, seen):
                found.append(diag)
            i += 1
            continue
        m = _UNIX_RE.match(text)
        if m and not text.lstrip().startswith("File "):
            diag = Diagnostic(
                path=m.group(1),
                line=int(m.group(2)),
                col=int(m.group(3)) if m.group(3) else 1,
                severity=m.group(4).lower(),
                code="",
                message=m.group(5).strip(),
            )
            if _remember(diag, seen):
                found.append(diag)
            i += 1
            continue
        m = _PY_FILE_RE.match(text)
        if m:
            path, line = m.group(1), int(m.group(2))
            # Python tracebacks print the source line then the error line.
            j = i + 1
            while j < len(lines) and j <= i + 3 and not lines[j].strip().startswith("File "):
                err = _PY_ERR_RE.match(lines[j].strip())
                if err:
                    diag = Diagnostic(
                        path=path,
                        line=line,
                        col=1,
                        severity="error",
                        code=err.group(1),
                        message=(err.group(2) or "").strip() or err.group(1),
                    )
                    if _remember(diag, seen):
                        found.append(diag)
                    i = j + 1
                    break
                j += 1
            else:
                i += 1
                continue
            continue
        i += 1
    return found


def _remember(diag: Diagnostic, seen: set[tuple[str, int, int, str]]) -> bool:
    key = (diag.path, diag.line, diag.col, diag.message)
    if key in seen:
        return False
    seen.add(key)
    return True


def format_diagnostics(diagnostics: list[Diagnostic]) -> str:
    """Render diagnostics as compact text for attaching to an AI prompt."""
    return "\n".join(
        f"{d.path}:{d.line}:{d.col}: {d.severity}{(' ' + d.code) if d.code else ''}: {d.message}"
        for d in diagnostics
    )
