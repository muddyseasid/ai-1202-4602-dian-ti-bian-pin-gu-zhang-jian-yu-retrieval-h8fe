import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.code_retriever.contracts import FaultManualRecallHit
from elevcode.sensor_drift_store.contracts import FaultManualResolvedSignal
from elevcode.triage_sorter.contracts import FaultManualRankedEntry


def elv_stable_softmax(elv_logits: Sequence[float], elv_temp: float = 1.0) -> List[float]:
    if not elv_logits:
        return []
    elv_t = max(1e-6, float(elv_temp))
    elv_sc = [float(x) / elv_t for x in elv_logits]
    elv_pk = max(elv_sc)
    elv_ex = [math.exp(x - elv_pk) for x in elv_sc]
    elv_dn = sum(elv_ex)
    if elv_dn <= 0.0:
        return [1.0 / len(elv_logits) for _ in elv_logits]
    return [v / elv_dn for v in elv_ex]


def elv_select_entries(
    elv_hits: Sequence[FaultManualRecallHit],
    elv_imap: Dict[str, FaultManualCatalogItem],
    elv_smap: Dict[str, FaultManualResolvedSignal],
    elv_limit: int,
) -> List[FaultManualRankedEntry]:
    elv_sc: List[Tuple[float, FaultManualCatalogItem, FaultManualRecallHit, FaultManualResolvedSignal]] = []
    for elv_hit in elv_hits:
        fault_entry = elv_imap[elv_hit.fault_id]
        elv_sig = elv_smap[elv_hit.fault_id]
        elv_tp = elv_hit.elv_tier * 0.25
        elv_val = (elv_hit.elv_rrf * 32.0) + (fault_entry.elv_base_score * 1.2) + max(-0.4, min(0.4, elv_sig.elv_zscore * 0.15)) - elv_tp
        elv_sc.append((elv_val, fault_entry, elv_hit, elv_sig))
    elv_sc.sort(key=lambda r: (-r[0], r[1].fault_id))
    elv_prs = elv_stable_softmax([r[0] for r in elv_sc], elv_temp=1.0)
    elv_res: List[FaultManualRankedEntry] = []
    for elv_idx, (elv_val, fault_entry, elv_hit, elv_sig) in enumerate(elv_sc[:elv_limit]):
        elv_rsn = "ELV_RELAXED_RANKED" if elv_hit.elv_tier > 0 else "ELV_DIRECT_RANKED"
        elv_res.append(
            FaultManualRankedEntry(
                fault_id=fault_entry.fault_id,
                fault_title=fault_entry.fault_title,
                drive_series=fault_entry.drive_series,
                elv_score=elv_val,
                elv_prob=elv_prs[elv_idx],
                elv_sig_val=elv_sig.elv_canon_val,
                elv_sig_src=elv_sig.elv_src_kind,
                elv_fb_reason=elv_sig.elv_fb_reason,
                elv_dec_reason=elv_rsn,
            )
        )
    return elv_res

