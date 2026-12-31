from aura.ui.widgets.problems_panel import pick_next_problem

ROWS = [
    {"path": "a.py", "line": 5, "severity": 1, "message": "a5"},
    {"path": "a.py", "line": 12, "severity": 2, "message": "a12"},
    {"path": "b.py", "line": 3, "severity": 1, "message": "b3"},
]


def test_next_problem_orders_by_path_and_line():
    assert pick_next_problem(ROWS, "a.py", 1, 1)["message"] == "a5"
    assert pick_next_problem(ROWS, "a.py", 5, 1)["message"] == "a12"
    assert pick_next_problem(ROWS, "a.py", 12, 1)["message"] == "b3"


def test_next_problem_wraps_and_project_less_editor_starts_at_first():
    assert pick_next_problem(ROWS, "b.py", 3, 1)["message"] == "a5"
    assert pick_next_problem(ROWS, "", 1, 1)["message"] == "a5"
    assert pick_next_problem([], "a.py", 1, 1) is None


def test_previous_problem_moves_backwards_and_wraps():
    assert pick_next_problem(ROWS, "a.py", 5, -1)["message"] == "b3"
    assert pick_next_problem(ROWS, "b.py", 3, -1)["message"] == "a12"
    assert pick_next_problem(ROWS, "a.py", 1, -1)["message"] == "b3"
