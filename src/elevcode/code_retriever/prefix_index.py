import math
import re
from typing import Dict, List, Sequence, Tuple

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.code_retriever.contracts import FaultManualRecallHit, FaultManualRecallResult

_ELV_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")


def elv_doc_tokens(fault_entry: FaultManualCatalogItem) -> List[str]:
    elv_pass = str(fault_entry.elv_meta.get("passage", ""))
    elv_comb = f"{fault_entry.fault_title} {fault_entry.fault_code} {' '.join(fault_entry.elv_tags)} {elv_pass}".lower()
    elv_base = _ELV_DOC_TOK_RE.findall(elv_comb)
    elv_pcs = list(elv_base)
    for elv_tk in elv_base:
        if any("\u4e00" <= ch <= "\u9fff" for ch in elv_tk) and len(elv_tk) >= 2:
            for elv_bi in range(len(elv_tk) - 1):
                elv_pcs.append(elv_tk[elv_bi:elv_bi + 2])
    return elv_pcs


def elv_query_subterms(elv_terms: Sequence[str]) -> List[str]:
    elv_out: List[str] = []
    elv_seen = set()
    for elv_tm in elv_terms:
        elv_cl = elv_tm.lower().strip()
        if elv_cl and elv_cl not in elv_seen:
            elv_seen.add(elv_cl)
            elv_out.append(elv_cl)
        if any("\u4e00" <= ch <= "\u9fff" for ch in elv_cl) and len(elv_cl) >= 2:
            for elv_bi in range(len(elv_cl) - 1):
                elv_bg = elv_cl[elv_bi:elv_bi + 2]
                if elv_bg not in elv_seen:
                    elv_seen.add(elv_bg)
                    elv_out.append(elv_bg)
    return elv_out


def elv_bm25_scores(
    fault_entries: Sequence[FaultManualCatalogItem],
    elv_qterms: Sequence[str],
    elv_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    elv_ndocs = len(fault_entries)
    if elv_ndocs == 0:
        return {}, {}
    elv_exp_q = elv_query_subterms(elv_qterms)
    elv_tok_map = {it.fault_id: elv_doc_tokens(it) for it in fault_entries}
    elv_avg = sum(len(t) for t in elv_tok_map.values()) / float(elv_ndocs)
    if elv_avg <= 0.0:
        return {}, {}
    elv_df: Dict[str, int] = {}
    for elv_tlist in elv_tok_map.values():
        for elv_ut in set(elv_tlist):
            elv_df[elv_ut] = elv_df.get(elv_ut, 0) + 1

    elv_scores: Dict[str, float] = {}
    elv_m_map: Dict[str, Tuple[str, ...]] = {}
    for fault_entry in fault_entries:
        elv_dtoks = elv_tok_map[fault_entry.fault_id]
        elv_dlen = len(elv_dtoks)
        elv_tf: Dict[str, int] = {}
        for elv_t in elv_dtoks:
            elv_tf[elv_t] = elv_tf.get(elv_t, 0) + 1
        elv_tot = 0.0
        elv_matched: List[str] = []
        elv_blob = f"{fault_entry.fault_title} {fault_entry.fault_code} {' '.join(fault_entry.elv_tags)} {fault_entry.elv_meta.get('passage', '')}".lower()
        for elv_qt in elv_exp_q:
            elv_fr = elv_tf.get(elv_qt, 0)
            if elv_fr == 0 and elv_qt in elv_blob:
                elv_fr = 1
            if elv_fr > 0:
                elv_matched.append(elv_qt)
                elv_dfv = elv_df.get(elv_qt, 1)
                elv_idf = math.log(1.0 + (elv_ndocs - elv_dfv + 0.5) / (elv_dfv + 0.5))
                elv_den = elv_fr + 1.5 * (0.25 + 0.75 * (elv_dlen / elv_avg))
                elv_tot += elv_idf * (elv_fr * 2.5) / elv_den
        if elv_tot > 0.0:
            elv_scores[fault_entry.fault_id] = elv_tot * elv_bscale
            elv_m_map[fault_entry.fault_id] = tuple(sorted(set(elv_matched)))
    return elv_scores, elv_m_map


def elv_secondary_channel_score(
    fault_entry: FaultManualCatalogItem,
    elv_qterms: Sequence[str],
    elv_tzone: str,
    elv_sscale: float = 1.0,
) -> Tuple[float, str]:
    elv_cl = fault_entry.fault_code.lower()
    elv_tt = " ".join(fault_entry.elv_tags).lower()
    elv_ph = 0.50 if any(t and (t in elv_cl or elv_cl.startswith(t)) for t in elv_qterms) else 0.0
    elv_th = sum(1 for t in elv_qterms if t and t in elv_tt)
    elv_co = elv_th / float(max(1, len(elv_qterms)))
    elv_zb = 0.35 if (elv_tzone and fault_entry.drive_series == elv_tzone) else 0.0
    return (elv_ph + 0.5 * elv_co + elv_zb) * elv_sscale, "elv_lexicon_channel"


def elv_ips_weight(elv_exp_pos: int) -> float:
    elv_p = max(1, int(elv_exp_pos))
    elv_prop = 1.0 / math.log2(elv_p + 1.0)
    return min(2.0, 1.0 / elv_prop)


def _elv_dual_pass(
    elv_vis_items: Sequence[FaultManualCatalogItem],
    elv_qterms: Sequence[str],
    elv_tzone: str,
    elv_bscale: float,
    elv_sscale: float,
    elv_tier: int,
) -> List[FaultManualRecallHit]:
    elv_pool = [it for it in elv_vis_items if not elv_tzone or it.drive_series == elv_tzone]
    if not elv_pool:
        return []
    elv_bmap, elv_mmap = elv_bm25_scores(elv_pool, elv_qterms, elv_bscale=elv_bscale)
    if not elv_bmap:
        return []
    elv_smap: Dict[str, float] = {}
    elv_nmap: Dict[str, str] = {}
    for fault_entry in elv_pool:
        if fault_entry.fault_id in elv_bmap:
            elv_sv, elv_nt = elv_secondary_channel_score(fault_entry, elv_qterms, elv_tzone, elv_sscale=elv_sscale)
            elv_smap[fault_entry.fault_id] = elv_sv
            elv_nmap[fault_entry.fault_id] = elv_nt

    elv_bord = sorted(elv_bmap, key=lambda iid: (-elv_bmap[iid], iid))
    elv_sord = sorted(elv_smap, key=lambda iid: (-elv_smap[iid], iid))
    elv_brk = {iid: idx + 1 for idx, iid in enumerate(elv_bord)}
    elv_srk = {iid: idx + 1 for idx, iid in enumerate(elv_sord)}
    elv_imap = {it.fault_id: it for it in elv_pool}

    elv_out: List[FaultManualRecallHit] = []
    for elv_iid in elv_bord:
        elv_ra = elv_brk[elv_iid]
        elv_rb = elv_srk.get(elv_iid, len(elv_sord) + 1)
        elv_rrf = (1.0 / (60.0 + elv_ra)) + (1.0 / (60.0 + elv_rb))
        elv_iw = elv_ips_weight(elv_imap[elv_iid].fault_exp_pos)
        elv_out.append(
            FaultManualRecallHit(
                fault_id=elv_iid,
                elv_bm25=elv_bmap[elv_iid],
                elv_sec_raw=elv_smap.get(elv_iid, 0.0),
                elv_rrf=elv_rrf * (0.85 + 0.15 * elv_iw),
                elv_ips=elv_iw,
                elv_matched=elv_mmap.get(elv_iid, ()),
                elv_ch_note=elv_nmap.get(elv_iid, "elv_rrf"),
                elv_tier=elv_tier,
            )
        )
    elv_out.sort(key=lambda h: (-h.elv_rrf, h.fault_id))
    return elv_out


def elv_execute_recall(
    elv_vis_items: Sequence[FaultManualCatalogItem],
    elv_qterms: Sequence[str],
    elv_tzone: str = "",
    elv_all_masked: bool = False,
    elv_mreason: str = "",
    elv_bscale: float = 1.0,
    elv_sscale: float = 1.0,
) -> FaultManualRecallResult:
    if elv_all_masked:
        return FaultManualRecallResult(
            elv_status=elv_mreason or "ELV_ALL_MASKED",
            elv_tier_used=0,
            elv_trace=("elv:all_candidates_masked",),
            elv_hits=(),
        )
    if not elv_vis_items:
        return FaultManualRecallResult(
            elv_status="ELV_CORPUS_EMPTY",
            elv_tier_used=0,
            elv_trace=("elv:visible_corpus_empty",),
            elv_hits=(),
        )
    elv_trc: List[str] = ["elv:tier0_strict_visible_recall"]
    elv_rhits = _elv_dual_pass(elv_vis_items, elv_qterms, elv_tzone, elv_bscale, elv_sscale, elv_tier=0)

    if not elv_rhits and elv_tzone:
        elv_rhits = _elv_dual_pass(elv_vis_items, elv_qterms, "", elv_bscale, elv_sscale, elv_tier=0)

    if not elv_rhits:
        elv_trc.append("elv:zero_relevant_hits")
        return FaultManualRecallResult(
            elv_status="ELV_ZERO_RELEVANT_HITS",
            elv_tier_used=0,
            elv_trace=tuple(elv_trc),
            elv_hits=(),
        )
    elv_tu = elv_rhits[0].elv_tier
    elv_code = "ELV_RELAXED_OK" if elv_tu > 0 else "ELV_OK"
    return FaultManualRecallResult(
        elv_status=elv_code,
        elv_tier_used=elv_tu,
        elv_trace=tuple(elv_trc),
        elv_hits=tuple(elv_rhits),
    )
