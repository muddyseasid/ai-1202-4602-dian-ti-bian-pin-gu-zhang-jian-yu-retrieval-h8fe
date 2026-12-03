from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class FaultManualRestrictionRule:
    fault_id: str
    elv_block_reason: str
    elv_win_start: str
    elv_win_end: str
    elv_is_blocked: bool

    def serialize_elv_restriction(self) -> Dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "reason_code": self.elv_block_reason,
            "win_start": self.elv_win_start,
            "win_end": self.elv_win_end,
            "suspended": self.elv_is_blocked,
        }


@dataclass(frozen=True)
class FaultManualAccessGrant:
    elv_user_id: str
    elv_tenant: str
    elv_role: str
    elv_win_start: str
    elv_win_end: str
    elv_revoked: bool

    def serialize_elv_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.elv_user_id,
            "tenant": self.elv_tenant,
            "role": self.elv_role,
            "win_start": self.elv_win_start,
            "win_end": self.elv_win_end,
            "revoked": self.elv_revoked,
        }


@dataclass(frozen=True)
class FaultManualGateDecision:
    fault_id: str
    elv_allowed: bool
    elv_block_reason: str

    def serialize_elv_decision(self) -> Dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "allowed": self.elv_allowed,
            "reason_code": self.elv_block_reason,
        }


@dataclass(frozen=True)
class FaultManualVisibilitySnapshot:
    elv_rest_gen: int
    elv_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    elv_blocked: Tuple[FaultManualGateDecision, ...] = field(default_factory=tuple)
    elv_all_masked: bool = False
    elv_mask_reason: str = ""

    def serialize_elv_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.elv_rest_gen,
            "visible_ids": list(self.elv_visible_ids),
            "blocked": [b.serialize_elv_decision() for b in self.elv_blocked],
            "all_masked": self.elv_all_masked,
            "mask_reason": self.elv_mask_reason,
        }
