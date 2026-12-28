"""Composition root: builds and owns the application's long-lived services."""
from __future__ import annotations

from typing import Any

from aura.core.acp_session_registry import LiveACPSessionRegistry
from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_recovery import CodingRecoveryService
from aura.core.coding_tasks import CodingTaskService
from aura.core.coordination import WorkspaceCoordinationService
from aura.core.service_registry import ServiceRegistry
from aura.core.state import AppState
from aura.core.task_manager import TaskManager
from aura.services.agent_coordinator import AgentCoordinator
from aura.services.ai_assistant_service import AIAssistantService
from aura.services.automation_service import AutomationService
from aura.services.indexing_service import IndexingService
from aura.services.provider_health_service import ProviderHealthService
from aura.services.workspace_service import WorkspaceService


class ApplicationController:
    """Wires services together without any UI widgets.

    ``MainWindow`` calls this once and coordinates presentation through the
    services. Services depend only on ``AppState`` and each other — never on
    the window — which keeps imports acyclic.
    """

    def __init__(self, state: AppState) -> None:
        self.state = state
        self.startup_recovery_failures: list[dict[str, str]] = []
        self.registry = ServiceRegistry()
        self.tasks = TaskManager()
        self.agent_coordinator: AgentCoordinator = (
            getattr(state, "agent_coordinator", None) or AgentCoordinator()
        )
        state.agent_coordinator = self.agent_coordinator

        self.workspace_service = WorkspaceService(state, self.tasks)
        self.indexing_service = IndexingService(state, self.tasks)
        self.automation_service = AutomationService(state)
        self.provider_health_service = ProviderHealthService()
        self.ai_assistant_service = AIAssistantService(
            state, self.agent_coordinator, self.tasks
        )
        self.change_proposal_service = ChangeProposalService(
            coordinator=self.agent_coordinator,
            storage=getattr(state, "storage", None),
        )
        state.change_proposal_service = self.change_proposal_service
        self.change_set_service = ChangeSetService(self.change_proposal_service)
        state.change_set_service = self.change_set_service
        workflow_store = self.change_set_service.transaction_engine.store
        self.agent_coordinator.configure_workflow_store(workflow_store)
        self.coding_task_service = CodingTaskService(workflow_store=workflow_store)
        state.coding_task_service = self.coding_task_service
        self.coding_plan_service = CodingPlanService(workflow_store=workflow_store)
        state.coding_plan_service = self.coding_plan_service
        self.acp_session_registry = LiveACPSessionRegistry(workflow_store=workflow_store)
        state.acp_session_registry = self.acp_session_registry

        def _validate_change_set_plan_scope(change_set) -> tuple[bool, str]:
            for item in getattr(change_set, "files", []) or []:
                plan_id = str(getattr(item, "plan_id", "") or "")
                if not plan_id:
                    continue
                plan = self.coding_plan_service.get(plan_id)
                if plan is None:
                    return False, "Referenced implementation plan no longer exists"
                revision = int(getattr(item, "plan_revision", 0) or 0)
                if revision and revision != plan.revision:
                    return False, (
                        "Change set references an outdated plan revision "
                        f"({revision} != {plan.revision})"
                    )
                if (
                    plan.validation_status.value != "valid"
                    or plan.user_decision.value != "accepted"
                    or plan.decision_actor != "user"
                ):
                    return False, "Implementation plan acceptance is no longer valid"
            return True, ""

        self.change_set_service.plan_scope_validator = _validate_change_set_plan_scope
        self.coding_recovery_service = CodingRecoveryService(
            self.coding_task_service,
            self.coding_plan_service,
            self.change_set_service,
            proposal_service=self.change_proposal_service,
            session_validator=self.acp_session_registry.is_live_session,
        )
        state.coding_recovery_service = self.coding_recovery_service

        def _recover(stage: str, callback: Any) -> None:
            try:
                callback()
            except Exception as exc:
                self.startup_recovery_failures.append(
                    {"stage": stage, "error": str(exc)[:500]}
                )

        _recover(
            "proposal-applications",
            self.change_proposal_service.recover_unfinished_applications,
        )
        _recover("changesets", self.change_set_service.recover_unfinished)
        _recover("coding-workflow", self.coding_recovery_service.recover_on_startup)
        for failure in self.startup_recovery_failures:
            self.coding_recovery_service.record_startup_failure(
                failure["stage"], failure["error"]
            )
        state.startup_recovery_failures = list(self.startup_recovery_failures)
        self.coordination_service = WorkspaceCoordinationService(
            self.agent_coordinator,
            self.acp_session_registry,
            self.coding_task_service,
            recovery_service=self.coding_recovery_service,
        )
        state.coordination_service = self.coordination_service
        try:
            self.coordination_service.reconcile()
        except Exception:
            pass

        self.registry.register("tasks", self.tasks)
        self.registry.register("agent_coordinator", self.agent_coordinator)
        self.registry.register("workspace", self.workspace_service)
        self.registry.register("indexing", self.indexing_service)
        self.registry.register("automation", self.automation_service)
        self.registry.register("provider_health", self.provider_health_service)
        self.registry.register("ai_assistant", self.ai_assistant_service)
        self.registry.register("change_proposals", self.change_proposal_service)
        self.registry.register("change_sets", self.change_set_service)
        self.registry.register("coding_tasks", self.coding_task_service)
        self.registry.register("coding_plans", self.coding_plan_service)
        self.registry.register("coding_recovery", self.coding_recovery_service)
        self.registry.register("acp_sessions", self.acp_session_registry)
        self.registry.register("coordination", self.coordination_service)
        state.controller = self

    def initialize(self) -> None:
        self.registry.start_all()

    def service(self, name: str, default: Any = None) -> Any:
        return self.registry.get(name, default)

    @property
    def coordinator(self) -> AgentCoordinator:
        return self.agent_coordinator

    def shutdown(self) -> None:
        try:
            self.coordination_service.reconcile()
        except Exception:
            pass
        try:
            self.acp_session_registry.shutdown()
        except Exception:
            pass
        try:
            self.coding_task_service.flush()
        except Exception:
            pass
        try:
            self.coding_plan_service.flush()
        except Exception:
            pass
        try:
            self.change_set_service.close()
        except Exception:
            pass
        try:
            self.change_proposal_service.close()
        except Exception:
            pass
        self.provider_health_service.cancel()
        self.ai_assistant_service.cancel_all()
        self.automation_service.shutdown()
        self.workspace_service.shutdown()
        self.indexing_service.shutdown()
        self.registry.shutdown_all()
        self.tasks.shutdown()
        self.agent_coordinator.shutdown()
