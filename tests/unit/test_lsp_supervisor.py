"""WorkspaceLSP: language detection, doc sync and diagnostic aggregation."""
from pathlib import Path

from aura.core.lsp_client import _path_to_uri, language_server_command
from aura.core.lsp_supervisor import WorkspaceLSP, detect_languages


class _FakeClient:
    def __init__(self) -> None:
        self.opened: list[str] = []
        self.changed: list[str] = []
        self.closed: list[str] = []
        self._diags: dict[str, list[dict]] = {}

    def open_document(self, path, lang, text):  # noqa: ANN001
        self.opened.append(str(path))

    def change_document(self, path, text):  # noqa: ANN001
        self.changed.append(str(path))

    def close_document(self, path):  # noqa: ANN001
        self.closed.append(str(path))

    def all_diagnostics(self) -> dict[str, list[dict]]:
        return dict(self._diags)

    def shutdown(self, timeout: float = 3.0) -> None:
        pass


def test_detect_languages_counts_supported_suffixes(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("y = 2\n", encoding="utf-8")
    (tmp_path / "c.rs").write_text("fn main() {}\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("no\n", encoding="utf-8")
    ignored = tmp_path / "node_modules" / "pkg"
    ignored.mkdir(parents=True)
    (ignored / "d.py").write_text("z = 3\n", encoding="utf-8")

    langs = detect_languages(tmp_path)
    assert langs[0] == "python"
    assert "rust" in langs
    assert "javascript" not in langs


def test_typescript_uses_real_lsp_server() -> None:
    assert language_server_command("typescript") == [
        "typescript-language-server",
        "--stdio",
    ]


def test_sync_file_opens_then_changes(tmp_path: Path) -> None:
    target = tmp_path / "mod.py"
    target.write_text("x = 1\n", encoding="utf-8")

    sup = WorkspaceLSP(tmp_path)
    fake = _FakeClient()
    sup._clients["python"] = fake  # type: ignore[assignment]

    sup.sync_file(target)
    assert fake.opened == [str(target.resolve())] or fake.opened == [str(target)]

    target.write_text("x = 2\n", encoding="utf-8")
    sup.sync_file(target)
    assert fake.changed, "second sync should didChange the open document"


def test_sync_file_ignores_unsupported(tmp_path: Path) -> None:
    target = tmp_path / "data.txt"
    target.write_text("hi\n", encoding="utf-8")
    sup = WorkspaceLSP(tmp_path)
    sup._clients["python"] = _FakeClient()  # type: ignore[assignment]
    sup.sync_file(target)  # must not raise or touch clients


def test_diagnostics_aggregates_and_sorts(tmp_path: Path) -> None:
    a = tmp_path / "a.py"
    b = tmp_path / "b.rs"
    client_py = _FakeClient()
    client_rs = _FakeClient()
    client_py._diags[_path_to_uri(a)] = [
        {
            "range": {"start": {"line": 2, "character": 0}},
            "severity": 2,
            "message": "warn msg",
            "source": "pylsp",
        }
    ]
    client_rs._diags[_path_to_uri(b)] = [
        {
            "range": {"start": {"line": 0, "character": 4}},
            "severity": 1,
            "message": "err msg",
            "source": "rust-analyzer",
        }
    ]

    sup = WorkspaceLSP(tmp_path)
    sup._clients["python"] = client_py  # type: ignore[assignment]
    sup._clients["rust"] = client_rs  # type: ignore[assignment]

    rows = sup.diagnostics()
    assert len(rows) == 2
    assert rows[0]["severity"] == 1  # errors first
    assert rows[0]["path"].endswith("b.rs")
    assert rows[0]["line"] == 1
    assert rows[1]["line"] == 3

    text = sup.diagnostics_text()
    assert "b.rs:1:5 error: err msg" in text
    assert "a.py:3:1 warning: warn msg" in text


def test_shutdown_clears_clients(tmp_path: Path) -> None:
    sup = WorkspaceLSP(tmp_path)
    sup._clients["python"] = _FakeClient()  # type: ignore[assignment]
    sup.shutdown()
    assert sup._clients == {}
