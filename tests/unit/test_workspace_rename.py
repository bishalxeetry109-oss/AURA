from pathlib import Path

from aura.core.workspace_rename import apply_rename, find_occurrences


def test_find_occurrences_across_workspace(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("value = 1\nprint(value)\n", encoding="utf-8")
    src = tmp_path / "src"
    src.mkdir()
    (src / "b.py").write_text("def f(value):\n    return value\n", encoding="utf-8")
    (src / "c.py").write_text("value_extra = 1\nmyvalue = 2\n", encoding="utf-8")
    ignored = tmp_path / "node_modules"
    ignored.mkdir()
    (ignored / "lib.js").write_text("value", encoding="utf-8")
    (tmp_path / "secret.png").write_bytes(b"value")

    found = {path.name: count for path, count in find_occurrences([str(tmp_path)], "value")}
    assert found == {"a.py": 2, "b.py": 2}


def test_apply_rename_updates_only_whole_words(tmp_path: Path) -> None:
    target = tmp_path / "a.py"
    target.write_text("value = 1\nvalue_extra = value + myvalue\n", encoding="utf-8")
    files_changed, hits, changed = apply_rename([str(tmp_path)], "value", "total")
    assert files_changed == 1
    assert hits == 2
    assert [path.name for path in changed] == ["a.py"]
    assert target.read_text(encoding="utf-8") == "total = 1\nvalue_extra = total + myvalue\n"


def test_apply_rename_ignores_invalid_names(tmp_path: Path) -> None:
    target = tmp_path / "a.py"
    target.write_text("value = 1\n", encoding="utf-8")
    assert apply_rename([str(tmp_path)], "value", "value") == (0, 0, [])
    assert apply_rename([str(tmp_path)], "", "total") == (0, 0, [])
    assert target.read_text(encoding="utf-8") == "value = 1\n"
