"""Tests for command-output diagnostic parsing."""
from __future__ import annotations

from aura.core.diagnostics import format_diagnostics, parse_diagnostics


def test_parses_tsc_format() -> None:
    out = (
        "src/app.ts(12,5): error TS2345: Argument of type 'string' is not assignable.\n"
        "src/util.ts(3,1): warning TS6133: 'x' is declared but never used.\n"
    )
    diags = parse_diagnostics(out)
    assert len(diags) == 2
    assert diags[0].path == "src/app.ts"
    assert diags[0].line == 12
    assert diags[0].col == 5
    assert diags[0].code == "TS2345"
    assert diags[0].severity == "error"
    assert "not assignable" in diags[0].message


def test_parses_unix_compiler_format() -> None:
    out = "src/main.py:10:5: error: undefined variable 'x'\nsrc/main.py:14: warning: unused import\n"
    diags = parse_diagnostics(out)
    assert len(diags) == 2
    assert diags[0].path == "src/main.py"
    assert diags[0].line == 10
    assert diags[0].col == 5
    assert diags[1].line == 14
    assert diags[1].col == 1


def test_parses_python_traceback() -> None:
    out = (
        "Traceback (most recent call last):\n"
        '  File "src/aura/app.py", line 42, in main\n'
        "    run()\n"
        '  File "src/aura/core.py", line 7, in run\n'
        "    raise ValueError('boom')\n"
        "ValueError: boom\n"
    )
    diags = parse_diagnostics(out)
    assert diags
    last = diags[-1]
    assert last.path == "src/aura/core.py"
    assert last.line == 7
    assert last.code == "ValueError"
    assert last.message == "boom"


def test_dedupes_and_caps_results() -> None:
    line = "src/a.py:1:1: error: dup\n"
    out = line * 100
    diags = parse_diagnostics(out)
    assert len(diags) == 1

    many = "".join(f"src/f{i}.py:{i}:1: error: e{i}\n" for i in range(100))
    assert len(parse_diagnostics(many)) == 60


def test_format_diagnostics_renders_compact_text() -> None:
    diags = parse_diagnostics("src/app.ts(12,5): error TS2345: bad type\n")
    text = format_diagnostics(diags)
    assert text == "src/app.ts:12:5: error TS2345: bad type"
