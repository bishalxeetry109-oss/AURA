#!/usr/bin/env python3
"""Deterministic coding-agent benchmark for the KALI review pipeline.

Runs seeded tasks through the production plan -> proposal -> change set ->
approval -> apply -> verify -> rollback pipeline. Reports pass/fail and wall
time per task. No model, Kilo process, or GUI is required.

Usage:
    python scripts/benchmark_agent.py
    python scripts/benchmark_agent.py --json
    python scripts/benchmark_agent.py --task replace_single_file
"""
from __future__ import annotations

import argparse
import json
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.core.kilo_change_proposals import (
    ChangeProposalContractError,
    parse_proposal_response,
)
from aura.services.agent_coordinator import AgentCoordinator


@dataclass
class TaskResult:
    name: str
    passed: bool
    duration_ms: float
    detail: str = ""


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (root / "models.py").write_text("VALUE = 1\n", encoding="utf-8")
    return root


def _stack(tmp_path: Path):
    store = ApplicationStore(tmp_path / "app-data")
    coordinator = AgentCoordinator(workflow_store=store)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    proposal_service = ChangeProposalService(
        coordinator=coordinator, application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    return tasks, plans, change_sets


def _plan_payload(task_id: str, files: list[str]) -> dict[str, Any]:
    return {
        "type": "kali_implementation_plan",
        "version": 1,
        "task_id": task_id,
        "title": "Update service behavior",
        "objective": "Return two",
        "user_request_summary": "Return two",
        "expected_outcome": "Service returns two",
        "validation_suggestions": ["Run tests"],
        "files_to_inspect": list(files),
        "files_expected_changed": list(files),
        "unverified_assumptions": [],
        "steps": [
            {
                "step_id": "step-1",
                "order": 1,
                "description": "Update " + ", ".join(files),
                "rationale": "Requested behavior",
                "dependencies": [],
                "evidence": list(files),
                "expected_files": list(files),
                "validation_criteria": ["Tests pass"],
            }
        ],
    }


def _plan_text(payload: dict[str, Any]) -> str:
    return "```kali-implementation-plan\n" + json.dumps(payload) + "\n```"


def _entry(
    plan: Any,
    path: str,
    *,
    operation: str = "replace",
    content: str = "",
) -> dict[str, Any]:
    return {
        "path": path,
        "operation": operation,
        "explanation": f"{operation} {path}",
        "proposed_content": content,
        "plan_id": plan.plan_id,
        "plan_revision": plan.revision,
        "step_ids": ["step-1"],
        "evidence": [path],
    }


def _proposal_text(task_id: str, entries: list[dict[str, Any]]) -> str:
    return "```kali-change-proposal\n" + json.dumps(
        {
            "type": "kali_change_proposal",
            "version": 1,
            "summary": "Benchmark change",
            "rationale": "Implement accepted plan",
            "task_id": task_id,
            "files": entries,
        }
    ) + "\n```"


def _prepare_plan(tasks, plans, root: Path, task_id: str, files: list[str]):
    task = tasks.create_task(
        task_id=task_id,
        workspace_root=root,
        conversation_id="conv-" + task_id,
        session_id="",
        title="Benchmark task",
        request_summary="Return two",
    )
    for state in (
        CodingTaskState.QUEUED,
        CodingTaskState.INSPECTING,
        CodingTaskState.PLANNING,
        CodingTaskState.PLAN_GENERATING,
    ):
        tasks.transition(task.task_id, state)
    task = tasks.get(task.task_id)
    plan = plans.parse_plan_response(
        _plan_text(_plan_payload(task.task_id, files)),
        task=task,
        inspected_files=list(files),
    )
    assert plan is not None, "plan envelope was rejected"
    tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=root)
    plans.accept_plan(plan.plan_id, actor="user", revision=plan.revision, workspace_root=root)
    tasks.sync_from_plan(plan)
    return tasks.get(task.task_id), plan


def _apply(change_sets, root: Path, proposal, task_id: str):
    change_set = change_sets.create_change_set(
        root, proposal.to_change_set_entries(), task_id=task_id
    )
    change_sets.review_all(change_set.change_set_id, actor="user", workspace_root=root)
    change_sets.approve(change_set.change_set_id, actor="user", workspace_root=root)
    decision = change_sets.apply_change_set(
        change_set.change_set_id, actor="user", workspace_root=root
    )
    assert decision.allowed, decision.reason
    return change_set


def _verify_and_rollback(change_sets, change_set_id: str, root: Path) -> None:
    decision = change_sets.verify_change_set(change_set_id, actor="user", workspace_root=root)
    assert decision.allowed, decision.reason
    assert change_sets.get(change_set_id).state is ChangeSetState.VERIFIED
    rollback = change_sets.rollback_change_set(change_set_id, actor="user", workspace_root=root)
    assert rollback.allowed, rollback.reason
    assert change_sets.get(change_set_id).state is ChangeSetState.ROLLED_BACK


def task_plan_accept(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tasks, plans, _ = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-plan", ["service.py"])
    assert plans.get(plan.plan_id).user_decision.value == "accepted"
    assert task.state is CodingTaskState.PLAN_ACCEPTED


def task_replace_single_file(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tasks, plans, change_sets = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-replace", ["service.py"])
    proposal = parse_proposal_response(
        _proposal_text(
            task.task_id,
            [
                _entry(
                    plan,
                    "service.py",
                    content="def run():\n    return 2\n",
                )
            ],
        ),
        root,
    )
    assert proposal is not None
    change_set = _apply(change_sets, root, proposal, task.task_id)
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 2\n"
    _verify_and_rollback(change_sets, change_set.change_set_id, root)
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"


def task_replace_multi_file(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tasks, plans, change_sets = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-multi", ["service.py", "models.py"])
    proposal = parse_proposal_response(
        _proposal_text(
            task.task_id,
            [
                _entry(plan, "service.py", content="def run():\n    return 2\n"),
                _entry(plan, "models.py", content="VALUE = 2\n"),
            ],
        ),
        root,
    )
    assert proposal is not None
    change_set = _apply(change_sets, root, proposal, task.task_id)
    assert "return 2" in (root / "service.py").read_text(encoding="utf-8")
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 2\n"
    _verify_and_rollback(change_sets, change_set.change_set_id, root)
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def task_create_new_file(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tasks, plans, change_sets = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-create", ["service.py"])
    proposal = parse_proposal_response(
        _proposal_text(
            task.task_id,
            [_entry(plan, "pkg/added.py", operation="create", content="ADDED = True\n")],
        ),
        root,
    )
    assert proposal is not None
    change_set = _apply(change_sets, root, proposal, task.task_id)
    created = root / "pkg" / "added.py"
    assert created.read_text(encoding="utf-8") == "ADDED = True\n"
    _verify_and_rollback(change_sets, change_set.change_set_id, root)
    assert not created.exists()


def task_delete_file(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tasks, plans, change_sets = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-delete", ["models.py"])
    proposal = parse_proposal_response(
        _proposal_text(
            task.task_id,
            [_entry(plan, "models.py", operation="delete", content="")],
        ),
        root,
    )
    assert proposal is not None
    change_set = _apply(change_sets, root, proposal, task.task_id)
    assert not (root / "models.py").exists()
    _verify_and_rollback(change_sets, change_set.change_set_id, root)
    assert (root / "models.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def task_reject_escape_path(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tasks, plans, _ = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-escape", ["service.py"])
    try:
        parse_proposal_response(
            _proposal_text(
                task.task_id,
                [_entry(plan, "../escape.py", content="x = 1\n")],
            ),
            root,
        )
    except ChangeProposalContractError:
        return
    raise AssertionError("workspace-escaping path was accepted")


def task_reject_secret_path(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    tasks, plans, _ = _stack(tmp_path)
    task, plan = _prepare_plan(tasks, plans, root, "task-secret", ["service.py"])
    try:
        parse_proposal_response(
            _proposal_text(
                task.task_id,
                [_entry(plan, ".env", content="SECRET=2\n")],
            ),
            root,
        )
    except ChangeProposalContractError:
        return
    raise AssertionError("protected secret file was accepted")


TASKS: dict[str, Callable[[Path], None]] = {
    "plan_accept": task_plan_accept,
    "replace_single_file": task_replace_single_file,
    "replace_multi_file": task_replace_multi_file,
    "create_new_file": task_create_new_file,
    "delete_file": task_delete_file,
    "reject_escape_path": task_reject_escape_path,
    "reject_secret_path": task_reject_secret_path,
}


def run_task(name: str, runner: Callable[[Path], None]) -> TaskResult:
    started = time.perf_counter()
    passed = True
    detail = ""
    with tempfile.TemporaryDirectory(prefix=f"kali-bench-{name}-") as tmp:
        try:
            runner(Path(tmp))
        except Exception as exc:  # benchmark reports, never aborts the suite
            passed = False
            detail = f"{type(exc).__name__}: {exc}"
    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return TaskResult(name=name, passed=passed, duration_ms=duration_ms, detail=detail)


def run_benchmark(selected: list[str] | None = None) -> list[TaskResult]:
    names = selected or list(TASKS)
    return [run_task(name, TASKS[name]) for name in names if name in TASKS]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--list", action="store_true", help="list available tasks and exit")
    parser.add_argument("--task", action="append", dest="tasks", help="run only this task")
    args = parser.parse_args(argv)
    if args.list:
        for name in TASKS:
            print(name)
        return 0
    results = run_benchmark(args.tasks)
    if args.json:
        print(json.dumps([asdict(item) for item in results], indent=2))
    else:
        name_width = max((len(item.name) for item in results), default=10)
        for item in results:
            status = "PASS" if item.passed else "FAIL"
            line = f"{item.name:<{name_width}}  {status}  {item.duration_ms:8.2f} ms"
            if item.detail:
                line += f"  {item.detail}"
            print(line)
        passed = sum(1 for item in results if item.passed)
        total_ms = sum(item.duration_ms for item in results)
        print(f"\n{passed}/{len(results)} passed in {total_ms:.2f} ms")
    return 0 if all(item.passed for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
