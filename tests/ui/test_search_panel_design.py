import re

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QThreadPool
from aura.ui.widgets.search_panel import SearchPanel, SearchWorker, build_search_pattern


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _run_worker(qapp, roots, query, **options):
    hits = []
    errors = []
    done = []
    worker = SearchWorker([str(r) for r in roots], query, **options)
    worker.signals.result.connect(lambda path, line, text: hits.append((path, line, text)))
    worker.signals.error.connect(lambda message: errors.append(message))
    worker.signals.finished.connect(lambda count: done.append(count))
    QThreadPool.globalInstance().start(worker)
    QThreadPool.globalInstance().waitForDone(3000)
    qapp.processEvents()
    return hits, errors, done


def test_search_pattern_options():
    assert build_search_pattern("needle").search("NEEDLE")
    assert not build_search_pattern("needle", case_sensitive=True).search("NEEDLE")
    assert build_search_pattern("cat", whole_word=True).search("cat here")
    assert not build_search_pattern("cat", whole_word=True).search("concatenate")
    assert build_search_pattern(r"neo\w+", regex=True).search("neon")
    with pytest.raises(re.error):
        build_search_pattern("(", regex=True)


def test_worker_respects_options(qapp, tmp_path):
    (tmp_path / "a.txt").write_text("Needle\nconcat\ncat\n", encoding="utf-8")
    hits, errors, done = _run_worker(qapp, [tmp_path], "Needle")
    assert not errors and len(hits) == 1
    hits, errors, done = _run_worker(qapp, [tmp_path], "needle", case_sensitive=True)
    assert not errors and hits == []
    hits, errors, done = _run_worker(qapp, [tmp_path], "cat", whole_word=True)
    assert not errors and [h[2] for h in hits] == ["cat"]
    hits, errors, done = _run_worker(qapp, [tmp_path], r"c.n\w+", regex=True)
    assert not errors and [h[2] for h in hits] == ["concat"]


def test_search_result_rows_paint_as_glass_slabs(qapp, tmp_path):
    from aura.ui.widgets.search_panel import SearchPanel, _SearchResultDelegate

    target = tmp_path / "a.py"
    target.write_text("needle\n", encoding="utf-8")
    panel = SearchPanel()
    panel.set_root(str(tmp_path))
    panel.resize(460, 360)
    panel.show()
    qapp.processEvents()
    try:
        assert isinstance(panel.results.itemDelegate(), _SearchResultDelegate)
        panel._add_result(str(target), 1, "needle")
        qapp.processEvents()
        viewport = panel.results.viewport()
        rest = viewport.grab().toImage()
        child = panel.results.topLevelItem(0).child(0)
        panel.results.setCurrentItem(child)
        qapp.processEvents()
        selected = viewport.grab().toImage()
        assert not rest.isNull() and not selected.isNull()
        assert rest != selected
    finally:
        panel.close()


def test_panel_structure_and_option_toggles(qapp, tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.txt").write_text("Needle here\n", encoding="utf-8")
    panel = SearchPanel()
    panel.set_root(str(tmp_path))
    assert panel.replace_row.isHidden()
    assert panel.case_button.isCheckable()
    assert panel.word_button.isCheckable()
    assert panel.regex_button.isCheckable()
    panel.replace_toggle.setChecked(True)
    assert not panel.replace_row.isHidden()
    panel.query_edit.setText("needle")
    panel.start_search()
    for _ in range(200):
        qapp.processEvents()
        QThreadPool.globalInstance().waitForDone(20)
        if panel.results.topLevelItemCount() >= 1:
            break
    assert panel.results.topLevelItemCount() == 1
    group = panel.results.topLevelItem(0)
    assert "sub/a.txt" in group.text(0)
    assert group.childCount() == 1
    panel.case_button.setChecked(True)
    for _ in range(200):
        qapp.processEvents()
        QThreadPool.globalInstance().waitForDone(20)
        if panel.results.topLevelItemCount() == 0 and "No" in panel.status.text():
            break
    assert panel.results.topLevelItemCount() == 0
    panel.case_button.setChecked(False)
    for _ in range(200):
        qapp.processEvents()
        QThreadPool.globalInstance().waitForDone(20)
        if panel.results.topLevelItemCount() >= 1:
            break
    assert panel.results.topLevelItemCount() == 1
    panel.close()


def test_invalid_regex_reports_status(qapp, tmp_path):
    panel = SearchPanel()
    panel.set_root(str(tmp_path))
    panel.regex_button.setChecked(True)
    panel.query_edit.setText("(")
    panel.start_search()
    for _ in range(200):
        qapp.processEvents()
        QThreadPool.globalInstance().waitForDone(20)
        if "Invalid" in panel.status.text() or "No " in panel.status.text():
            break
    assert "Invalid" in panel.status.text()
    assert panel.results.topLevelItemCount() == 0
    panel.close()


def test_replace_all_honours_case_option(qapp, tmp_path, monkeypatch):
    from aura.ui.qt import QMessageBox
    from aura.ui.widgets import search_panel as search_panel_module

    target = tmp_path / "a.txt"
    target.write_text("Needle needle\n", encoding="utf-8")
    panel = SearchPanel()
    panel.set_root(str(tmp_path))
    panel.query_edit.setText("needle")
    panel.case_button.setChecked(True)
    panel.start_search()
    for _ in range(200):
        qapp.processEvents()
        QThreadPool.globalInstance().waitForDone(20)
        if panel.results.topLevelItemCount() >= 1:
            break
    assert panel.results.topLevelItemCount() == 1
    monkeypatch.setattr(search_panel_module.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    panel.replace_edit.setText("cat")
    panel.replace_all()
    assert target.read_text(encoding="utf-8") == "Needle cat\n"
    panel.close()

