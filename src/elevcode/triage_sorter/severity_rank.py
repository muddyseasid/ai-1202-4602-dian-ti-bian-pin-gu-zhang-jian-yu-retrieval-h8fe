import hashlib
import math
from typing import Dict, List, Optional, Sequence, Tuple

from elevcode.fault_glossary.contracts import FaultManualTokenSpan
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


def elv_find_citation(
    elv_matched: Sequence[str],
    elv_spans: Optional[Sequence[FaultManualTokenSpan]],
) -> Optional[FaultManualTokenSpan]:
    """在一句话原文中定位能精确圈住命中词条的字符区间。

    优先选用带词典规则的跨度（即"生效的高优先规则"实际命中处），
    同一命中点有多个跨度时取最靠前者；无规则跨度时退回按字面命中定位。
    """
    if not elv_spans:
        return None
    elv_matched_l = {t.lower() for t in elv_matched}
    elv_cands: List[FaultManualTokenSpan] = []
    for elv_sp in elv_spans:
        if elv_sp.elv_orig_start < 0 or elv_sp.elv_orig_end <= elv_sp.elv_orig_start:
            continue
        elv_keys = [elv_sp.elv_normalized.lower()]
        elv_keys.extend(w.lower() for w in elv_sp.elv_rewritten.split())
        if elv_matched_l and not any(k in elv_matched_l for k in elv_keys):
            continue
        elv_cands.append(elv_sp)
    if not elv_cands:
        return None
    elv_cands.sort(
        key=lambda sp: (
            0 if sp.elv_rule_id else 1,
            sp.elv_orig_start,
            sp.elv_orig_end,
        )
    )
    return elv_cands[0]


def elv_select_entries(
    elv_hits: Sequence[FaultManualRecallHit],
    elv_imap: Dict[str, FaultManualCatalogItem],
    elv_smap: Dict[str, FaultManualResolvedSignal],
    elv_limit: int,
    elv_spans: Optional[Sequence[FaultManualTokenSpan]] = None,
    elv_raw_query: str = "",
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
        elv_cite = elv_find_citation(elv_hit.elv_matched, elv_spans)
        elv_quote = ""
        elv_qs = -1
        elv_qe = -1
        if elv_cite is not None and elv_raw_query:
            elv_quote = elv_raw_query[elv_cite.elv_orig_start:elv_cite.elv_orig_end]
            elv_qs = elv_cite.elv_orig_start
            elv_qe = elv_cite.elv_orig_end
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
                elv_quote=elv_quote,
                elv_qstart=elv_qs,
                elv_qend=elv_qe,
            )
        )
    return elv_res

