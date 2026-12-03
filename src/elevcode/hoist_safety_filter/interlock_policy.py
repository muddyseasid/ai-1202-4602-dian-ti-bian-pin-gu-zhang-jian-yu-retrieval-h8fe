from typing import Dict, List, Optional, Sequence, Tuple

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.hoist_safety_filter.contracts import (
    FaultManualAccessGrant,
    FaultManualGateDecision,
    FaultManualRestrictionRule,
)


def elv_in_half_open(elv_at: str, elv_start: str, elv_end: str) -> bool:
    return elv_start <= elv_at < elv_end


def elv_verify_user_acl(
    fault_entry: FaultManualCatalogItem,
    elv_grant: Optional[FaultManualAccessGrant],
    elv_at: str,
) -> Optional[str]:
    if elv_grant is not None and elv_grant.elv_revoked:
        return "ELV_OPERATOR_SUSPENDED"
    return None


def elv_evaluate_visibility(
    fault_entries: Sequence[FaultManualCatalogItem],
    elv_rules: Sequence[FaultManualRestrictionRule],
    elv_at: str,
    elv_grant: Optional[FaultManualAccessGrant] = None,
) -> Tuple[List[str], List[FaultManualGateDecision], bool, str]:
    elv_by_id: Dict[str, List[FaultManualRestrictionRule]] = {}
    for elv_rule in elv_rules:
        elv_by_id.setdefault(elv_rule.fault_id, []).append(elv_rule)

    elv_vis: List[str] = []
    elv_blk: List[FaultManualGateDecision] = []

    for fault_entry in sorted(fault_entries, key=lambda x: x.fault_id):
        elv_irules = sorted(elv_by_id.get(fault_entry.fault_id, []), key=lambda r: (r.elv_win_start, r.elv_block_reason))
        elv_hit_reason: Optional[str] = None
        for elv_rule in elv_irules:
            if elv_rule.elv_is_blocked and elv_in_half_open(elv_at, elv_rule.elv_win_start, elv_rule.elv_win_end):
                elv_hit_reason = elv_rule.elv_block_reason
                break
        if elv_hit_reason is not None:
            elv_blk.append(FaultManualGateDecision(fault_entry.fault_id, False, elv_hit_reason))
            continue

        if not elv_in_half_open(elv_at, fault_entry.elv_win_start, fault_entry.elv_win_end):
            elv_blk.append(FaultManualGateDecision(fault_entry.fault_id, False, "ELV_OUTSIDE_EFFECTIVE_WINDOW"))
            continue

        elv_acl_err = elv_verify_user_acl(fault_entry, elv_grant, elv_at)
        if elv_acl_err is not None:
            elv_blk.append(FaultManualGateDecision(fault_entry.fault_id, False, elv_acl_err))
            continue

        elv_vis.append(fault_entry.fault_id)

    if not fault_entries:
        return [], elv_blk, False, "ELV_CORPUS_EMPTY"
    if not elv_vis:
        elv_top = elv_blk[0].elv_block_reason if elv_blk else "ELV_ALL_MASKED"
        return [], elv_blk, True, elv_top
    return elv_vis, elv_blk, False, ""
