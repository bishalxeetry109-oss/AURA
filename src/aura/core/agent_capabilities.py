"""Independent capability permissions for agent operations.

The model may inspect, search, and propose. Review is available to the user,
approval requires an explicit user action, and application remains denied
until a proposal has passed the lifecycle and a fresh permission check.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class AgentCapability(StrEnum):
    READ_WORKSPACE = "read_workspace"
    INSPECT_PROJECT_METADATA = "inspect_project_metadata"
    SEARCH_WORKSPACE = "search_workspace"
    ANALYZE_CODE = "analyze_code"
    PROPOSE_CHANGE = "propose_change"
    REVIEW_CHANGE = "review_change"
    REQUEST_USER_APPROVAL = "request_user_approval"
    APPROVE_CHANGE = "approve_change"
    APPLY_APPROVED_CHANGE = "apply_approved_change"
    VERIFY_CHANGE = "verify_change"
    ROLLBACK_CHANGE = "rollback_change"


class CapabilityState(StrEnum):
    ALLOWED = "allowed"
    REQUIRES_USER_ACTION = "requires_user_action"
    DENIED_UNTIL_APPROVAL = "denied_until_approval"
    ALLOWED_AFTER_APPROVED_APPLICATION = "allowed_after_approved_application"
    DENIED = "denied"


DEFAULT_CAPABILITY_STATES: dict[AgentCapability, CapabilityState] = {
    AgentCapability.READ_WORKSPACE: CapabilityState.ALLOWED,
    AgentCapability.INSPECT_PROJECT_METADATA: CapabilityState.ALLOWED,
    AgentCapability.SEARCH_WORKSPACE: CapabilityState.ALLOWED,
    AgentCapability.ANALYZE_CODE: CapabilityState.ALLOWED,
    AgentCapability.PROPOSE_CHANGE: CapabilityState.ALLOWED,
    AgentCapability.REVIEW_CHANGE: CapabilityState.ALLOWED,
    AgentCapability.REQUEST_USER_APPROVAL: CapabilityState.ALLOWED,
    AgentCapability.APPROVE_CHANGE: CapabilityState.REQUIRES_USER_ACTION,
    AgentCapability.APPLY_APPROVED_CHANGE: CapabilityState.DENIED_UNTIL_APPROVAL,
    AgentCapability.VERIFY_CHANGE: CapabilityState.ALLOWED_AFTER_APPROVED_APPLICATION,
    AgentCapability.ROLLBACK_CHANGE: CapabilityState.REQUIRES_USER_ACTION,
}

USER_ACTOR = "user"
MODEL_ACTOR = "model"
SYSTEM_ACTOR = "system"


@dataclass
class AgentPermissionModel:
    """A capability matrix copied independently from the static defaults."""

    states: dict[AgentCapability, CapabilityState] = field(
        default_factory=lambda: dict(DEFAULT_CAPABILITY_STATES)
    )

    def state_for(self, capability: AgentCapability) -> CapabilityState:
        return self.states.get(capability, CapabilityState.DENIED)

    def state_dict(self) -> dict[str, str]:
        return {cap.value: state.value for cap, state in self.states.items()}

    def can_execute(
        self,
        capability: AgentCapability,
        *,
        actor: str = MODEL_ACTOR,
        proposal_state: str = "",
    ) -> bool:
        state = self.state_for(capability)
        if state is CapabilityState.ALLOWED:
            return True
        if capability is AgentCapability.APPROVE_CHANGE:
            return actor == USER_ACTOR and proposal_state == "reviewed"
        if capability is AgentCapability.APPLY_APPROVED_CHANGE:
            return actor == USER_ACTOR and proposal_state == "approved"
        if capability is AgentCapability.VERIFY_CHANGE:
            return actor == USER_ACTOR and proposal_state == "applied"
        if capability is AgentCapability.ROLLBACK_CHANGE:
            return actor == USER_ACTOR and proposal_state in {
                "applied",
                "verified",
                "failed",
                "partial_failure",
                "manual_recovery_required",
            }
        return False

    def require_user_approval(self) -> bool:
        return self.state_for(AgentCapability.APPROVE_CHANGE) is CapabilityState.REQUIRES_USER_ACTION
