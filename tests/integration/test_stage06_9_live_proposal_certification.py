"""Opt-in Stage 06.9 live end-to-end coding-workflow certification.

This exercises the production Kilo ACP client, the local read-only MCP server,
the plan and proposal contracts, and the user-controlled ChangeSet transaction
boundary against a disposable workspace. It is skipped unless explicitly
enabled and never changes global Kilo/Ollama settings or downloads models.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import pytest

from aura.core.agent_instructions import plan_request_instruction, proposal_request_instruction
from aura.core.change_proposals import ChangeProposalService, ProposalError, ProposalPermissionDenied
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import CodingPlanService, PlanError, PlanPermissionDenied
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.core.kilo_change_proposals import (
    ProposalResponseProvenance,
    parse_proposal_response,
    response_digest,
    validate_proposal_provenance,
)
from aura.integrations.ide_context_server import READ_ONLY_TOOL_NAMES
from aura.services.agent_coordinator import AgentCoordinator


def _ollama_models(base_url: str) -> set[str]:
    try:
        with urlopen(f"{base_url}/api/tags", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return {
            str(item.get("name"))
            for item in payload.get("models", [])
            if isinstance(item, dict)
        }
    except Exception:
        return set()


_LIVE = os.environ.get("KALI_STAGE06_9_LIVE") == "1"
_MODEL = os.environ.get("KALI_STAGE06_9_MODEL", "qwen2.5-coder:7b").removeprefix("ollama/")
_OLLAMA_URL = os.environ.get("KALI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
_MAX_ATTEMPTS = max(1, int(os.environ.get("KALI_STAGE06_9_ATTEMPTS", "3")))

pytestmark = pytest.mark.skipif(
    not _LIVE
    or shutil.which("kilo") is None
    or not _MODEL
    or _MODEL not in _ollama_models(_OLLAMA_URL),
    reason=(
        "Set KALI_STAGE06_9_LIVE=1 with an installed Kilo CLI, reachable Ollama, "
        "and an installed model (KALI_STAGE06_9_MODEL, default qwen2.5-coder:7b)."
    ),
)


def _write_disposable_config(workspace: Path, model: str, provider_url: str) -> None:
    from aura.integrations.kilo_config import KiloConfigManager

    manager = KiloConfigManager(workspace / ".kilocode" / "kilo.json")
    manager.ensure_local_ollama(
        model=model,
        base_url=provider_url,
        context=16384,
        output=4096,
        tool_call=True,
        small_model=model,
        allow_sidecar_for_jsonc=True,
    )
    manager.ensure_local_agent(
        output=4096,
        mcp_read_only_tools=[
            f"kali-ide-context_{name}" for name in READ_ONLY_TOOL_NAMES
        ],
        allow_sidecar_for_jsonc=True,
    )


def _response_text(events: list[object]) -> str:
    return "".join(
        str(getattr(event, "text", ""))
        for event in events
        if type(event).__name__ in {"AgentMessageDelta", "AgentMessageComplete"}
    )


def _tool_events(events: list[object]) -> list[object]:
    return [
        event
        for event in events
        if type(event).__name__
        in {"ToolCallStart", "ToolCallUpdate", "ToolCallComplete", "ToolFailure"}
    ]


def _saw_read(events: list[object]) -> bool:
    return any("ide_read_file" in repr(event).lower() for event in _tool_events(events))


def test_live_plan_proposal_user_review_apply_verify_rollback_restart(
    tmp_path: Path,
) -> None:
    from aura.integrations.kilo_acp import KiloACPClient
    from aura.integrations.ollama_tool_bridge import OllamaToolBridge

    bridge = OllamaToolBridge(_OLLAMA_URL, port=0)
    bridge.start()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "service.py"
    original = "def add(a, b):\n    return a - b\n"
    target.write_text(original, encoding="utf-8")
    _write_disposable_config(workspace, _MODEL, bridge.v1_base_url)

    app_data = tmp_path / "app-data"
    store = ApplicationStore(app_data)
    coordinator = AgentCoordinator(workflow_store=store)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    proposal_service = ChangeProposalService(
        coordinator=coordinator, application_root=app_data
    )
    change_sets = ChangeSetService(proposal_service)
    change_sets.plan_scope_validator = lambda cs: _plan_scope_valid(plans, cs)

    task = tasks.create_task(
        task_id="task-stage06-9",
        workspace_root=workspace,
        conversation_id="conv-stage06-9",
        session_id="",
        title="Fix addition",
        request_summary="Make add(a, b) return the sum of its two arguments.",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.transition(task.task_id, CodingTaskState.PLANNING)
    tasks.transition(task.task_id, CodingTaskState.PLAN_GENERATING)

    events: list[object] = []
    permission_denials: list[str] = []
    client = KiloACPClient(startup_timeout=30.0, request_timeout=120.0)

    def on_event(event: object) -> None:
        events.append(event)

    def on_permission(request: object) -> None:
        permission_denials.append(str(getattr(request, "title", request)))
        reject = next(
            (
                option
                for option in getattr(request, "options", ())
                if "reject" in (option.kind + option.name).lower()
                or "deny" in (option.kind + option.name).lower()
            ),
            None,
        )
        client.resolve_permission(
            request.request_id, reject.option_id if reject is not None else None
        )

    client.on_event = on_event
    client.on_permission = on_permission
    started = time.perf_counter()
    try:
        client.connect(str(workspace))
        capabilities = client.initialize()
        assert capabilities.protocol_version == 1
        session = client.create_session(
            str(workspace),
            mcp_servers=[
                {
                    "name": "kali-ide-context",
                    "command": sys.executable,
                    "args": [
                        "-m",
                        "aura.integrations.ide_context_server",
                        "--root",
                        str(workspace),
                    ],
                    "env": [],
                }
            ],
        )
        session_id = str(session.get("sessionId") or "")
        assert session_id
        client.set_model(session_id, f"ollama/{_MODEL}")
        tasks.link_session(task.task_id, session_id, workspace_root=workspace)

        plan_prompt = (
            "Fix service.py so function add(a, b) returns the sum instead of the difference. "
            "Inspect the workspace with the read-only tools before responding.\n\n"
            + plan_request_instruction()
        )
        plan = None
        plan_attempts = 0
        plan_read = False
        plan_text = ""
        plan_error = ""
        plan_started = time.perf_counter()
        while plan_attempts < _MAX_ATTEMPTS:
            plan_attempts += 1
            before = len(events)
            result = client.send_prompt(session_id, plan_prompt, timeout=900.0)
            assert result.stop_reason == "end_turn"
            turn_events = events[before:]
            plan_text = _response_text(turn_events)
            plan_read = _saw_read(turn_events)
            try:
                plan = plans.parse_plan_response(
                    plan_text,
                    task=tasks.get(task.task_id),
                    inspected_files=["service.py"] if plan_read else [],
                )
            except PlanError as exc:
                plan = None
                plan_error = f"{type(exc).__name__}: {exc}"
                plan_prompt = (
                    "Your previous plan was rejected: "
                    + str(exc)[:600]
                    + "\nFirst inspect service.py with the ide_read_file tool, then return "
                    "ONLY the valid fenced kali-implementation-plan block for service.py, "
                    "with evidence exactly `service.py` (workspace-relative; the path is "
                    "`service.py`, never `src/service.py`). No prose.\n\n"
                    + plan_request_instruction()
                )
                continue
            if plan is not None:
                break
            plan_prompt = (
                "First inspect service.py with the ide_read_file tool, then return ONLY the "
                "valid fenced kali-implementation-plan block for service.py, including "
                "evidence service.py. No prose.\n\n"
                + plan_request_instruction()
            )
        assert plan is not None, (
            f"model never produced a valid plan: {plan_error[:400]} | {plan_text[:600]!r}"
        )
        plan_seconds = time.perf_counter() - plan_started

        tasks.link_plan(task.task_id, plan.plan_id, plan.revision, workspace_root=workspace)
        with pytest.raises(PlanPermissionDenied):
            plans.accept_plan(plan.plan_id, actor="model", revision=plan.revision)
        accepted = plans.accept_plan(
            plan.plan_id, actor="user", revision=plan.revision, workspace_root=workspace
        )
        tasks.sync_from_plan(accepted)
        assert plans.proposal_allowed(accepted, task=tasks.get(task.task_id)) is True

        proposal_prompt = (
            "Generate the complete replacement file content for service.py that makes "
            "add(a, b) return a + b. Keep the function name and two parameters. "
            "Inspect service.py with the read-only tool before responding.\n\n"
            + proposal_request_instruction(accepted, task_id=task.task_id)
        )
        proposal = None
        proposal_attempts = 0
        proposal_read = False
        proposal_text = ""
        proposal_started = time.perf_counter()
        while proposal_attempts < _MAX_ATTEMPTS:
            proposal_attempts += 1
            before = len(events)
            result = client.send_prompt(session_id, proposal_prompt, timeout=900.0)
            assert result.stop_reason == "end_turn"
            turn_events = events[before:]
            proposal_text = _response_text(turn_events)
            proposal_read = _saw_read(turn_events)
            validate_proposal_provenance(
                ProposalResponseProvenance(
                    session_id=session_id,
                    task_id=task.task_id,
                    workspace_root=str(workspace.resolve()),
                    conversation_id=task.conversation_id,
                    response_sha256=response_digest(proposal_text),
                    source="completed_assistant",
                    complete=True,
                ),
                expected_session_id=session_id,
                expected_task_id=task.task_id,
                expected_workspace=str(workspace.resolve()),
                response_text=proposal_text,
            )
            try:
                proposal = parse_proposal_response(proposal_text, workspace)
            except ProposalError as exc:
                proposal = None
                proposal_prompt = (
                    "Your previous proposal was rejected: "
                    + str(exc)[:600]
                    + "\nInspect service.py with the ide_read_file tool, then return ONLY the "
                    "valid fenced kali-change-proposal block with the full replacement "
                    "service.py content. No prose.\n\n"
                    + proposal_request_instruction(accepted, task_id=task.task_id)
                )
                continue
            if proposal is not None:
                break
            proposal_prompt = (
                "Inspect service.py with the ide_read_file tool, then return ONLY the valid "
                "fenced kali-change-proposal block with the full replacement service.py "
                "content. No prose.\n\n"
                + proposal_request_instruction(accepted, task_id=task.task_id)
            )
        assert proposal is not None, (
            f"model never produced a valid proposal: {proposal_text[:800]!r}"
        )
        proposal_seconds = time.perf_counter() - proposal_started

        tasks.transition(task.task_id, CodingTaskState.GENERATING_CHANGES)
        tasks.transition(task.task_id, CodingTaskState.VALIDATING_PROPOSAL)
        change_set = change_sets.create_change_set(
            workspace,
            proposal.to_change_set_entries(),
            task_id=task.task_id,
            summary=proposal.summary,
            instruction=proposal.rationale,
            verification_suggestions=proposal.verification_suggestions,
        )
        tasks.link_change_set(
            task.task_id,
            change_set.change_set_id,
            workspace_root=workspace,
            change_set_workspace=workspace,
        )
        plans.sync_steps_from_change_set(change_set)

        with pytest.raises(ProposalPermissionDenied):
            change_sets.review_all(change_set.change_set_id, actor="model", workspace_root=workspace)
        change_sets.review_all(change_set.change_set_id, actor="user", workspace_root=workspace)
        with pytest.raises(ProposalPermissionDenied):
            change_sets.approve(change_set.change_set_id, actor="model", workspace_root=workspace)
        change_sets.approve(change_set.change_set_id, actor="user", workspace_root=workspace)

        applied = change_sets.apply_change_set(
            change_set.change_set_id, workspace_root=workspace, actor="user"
        )
        assert applied.allowed is True, applied.reason
        applied_text = target.read_text(encoding="utf-8")
        assert applied_text != original
        namespace: dict[str, object] = {}
        exec(compile(applied_text, str(target), "exec"), namespace)
        assert namespace["add"](2, 3) == 5
        tasks.sync_from_change_set(change_sets.get(change_set.change_set_id))

        verified = change_sets.verify_change_set(
            change_set.change_set_id, workspace_root=workspace, actor="user"
        )
        assert verified.allowed is True, verified.reason
        tasks.sync_from_change_set(change_sets.get(change_set.change_set_id))
        assert tasks.get(task.task_id).state is CodingTaskState.COMPLETED

        rolled_back = change_sets.rollback_change_set(
            change_set.change_set_id, workspace_root=workspace, actor="user"
        )
        assert rolled_back.allowed is True, rolled_back.reason
        assert target.read_text(encoding="utf-8") == original

        restarted_store = ApplicationStore(app_data)
        restarted_tasks = CodingTaskService(workflow_store=restarted_store)
        restarted_plans = CodingPlanService(workflow_store=restarted_store)
        restarted_changes = ChangeSetService(
            ChangeProposalService(
                coordinator=AgentCoordinator(workflow_store=restarted_store),
                application_root=app_data,
            )
        )
        records = restarted_changes.reconcile_recovered_metadata(
            restarted_tasks, restarted_plans
        )
        record = next(
            item for item in records if item.change_set_id == change_set.change_set_id
        )
        assert record.state == "rolled_back"
        assert restarted_changes.get(change_set.change_set_id) is None

        elapsed = time.perf_counter() - started
        print(
            "STAGE06_9_LIVE_PROPOSAL",
            json.dumps(
                {
                    "protocol_version": capabilities.protocol_version,
                    "kilo_version": capabilities.runtime_version,
                    "model": _MODEL,
                    "session_created": True,
                    "plan_attempts": plan_attempts,
                    "plan_read_tool_invoked": plan_read,
                    "proposal_attempts": proposal_attempts,
                    "proposal_read_tool_invoked": proposal_read,
                    "plan_seconds": round(plan_seconds, 2),
                    "proposal_seconds": round(proposal_seconds, 2),
                    "change_set_applied": applied.allowed,
                    "verification_returned": namespace["add"](2, 3),
                    "rolled_back": rolled_back.allowed,
                    "restart_record_state": record.state,
                    "permission_denials": permission_denials,
                    "elapsed_seconds": round(elapsed, 2),
                }
            ),
        )
    finally:
        try:
            client.shutdown()
        finally:
            bridge.stop()


def _plan_scope_valid(plans: CodingPlanService, change_set) -> tuple[bool, str]:
    for item in change_set.files:
        plan_id = str(getattr(item, "plan_id", "") or "")
        if not plan_id:
            continue
        plan = plans.get(plan_id)
        if plan is None:
            return False, "plan missing"
        if item.plan_revision != plan.revision:
            return False, "stale plan revision"
        if (
            plan.validation_status.value != "valid"
            or plan.user_decision.value != "accepted"
            or plan.decision_actor != "user"
        ):
            return False, "plan not accepted"
    return True, ""
