import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from elevcode.fault_glossary.contracts import (
    FaultManualOverlapWarning,
    FaultManualTermRule,
    FaultManualTokenSpan,
)

_ELV_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")


def elv_project_nfkc_offsets(fault_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    elv_spans: List[Tuple[int, int]] = []
    elv_chars: List[str] = []
    elv_pos = 0
    elv_len = len(fault_query)
    while elv_pos < elv_len:
        elv_end = elv_pos + 1
        while elv_end < elv_len and unicodedata.combining(fault_query[elv_end]):
            elv_end += 1
        elv_cluster = fault_query[elv_pos:elv_end]
        elv_nfkc = unicodedata.normalize("NFKC", elv_cluster)
        elv_bare = "".join(ch for ch in elv_nfkc if not unicodedata.combining(ch))
        elv_low = elv_bare.lower()
        for elv_ch in elv_low:
            elv_chars.append(elv_ch)
            elv_spans.append((elv_pos, elv_end))
        elv_pos = elv_end
    return elv_spans, "".join(elv_chars), elv_chars


def elv_detect_rule_overlaps(elv_rules: Sequence[FaultManualTermRule]) -> List[FaultManualOverlapWarning]:
    elv_grouped: Dict[str, List[FaultManualTermRule]] = {}
    for elv_rule in elv_rules:
        _, elv_k, _ = elv_project_nfkc_offsets(elv_rule.elv_alias_src)
        elv_grouped.setdefault(elv_k.strip(), []).append(elv_rule)
    elv_warns: List[FaultManualOverlapWarning] = []
    for elv_src in sorted(elv_grouped):
        elv_ord = sorted(elv_grouped[elv_src], key=lambda r: (r.elv_eff_start, r.elv_eff_end, r.elv_rule_id))
        for elv_i in range(len(elv_ord)):
            elv_l = elv_ord[elv_i]
            for elv_j in range(elv_i + 1, len(elv_ord)):
                elv_r = elv_ord[elv_j]
                if elv_r.elv_eff_start < elv_l.elv_eff_end and elv_l.elv_eff_start < elv_r.elv_eff_end:
                    if elv_l.elv_canon_dst != elv_r.elv_canon_dst:
                        elv_warns.append(
                            FaultManualOverlapWarning(
                                elv_alias_src=elv_src,
                                elv_first_rule=elv_l.elv_rule_id,
                                elv_second_rule=elv_r.elv_rule_id,
                                elv_ov_start=max(elv_l.elv_eff_start, elv_r.elv_eff_start),
                                elv_ov_end=min(elv_l.elv_eff_end, elv_r.elv_eff_end),
                            )
                        )
    return elv_warns


def elv_build_equivalence_classes(elv_rules: Sequence[FaultManualTermRule]) -> Dict[str, Tuple[str, ...]]:
    elv_parent: Dict[str, str] = {}

    def elv_find(elv_node: str) -> str:
        while elv_parent[elv_node] != elv_node:
            elv_parent[elv_node] = elv_parent[elv_parent[elv_node]]
            elv_node = elv_parent[elv_node]
        return elv_node

    def elv_unite(elv_a: str, elv_b: str) -> None:
        elv_parent.setdefault(elv_a, elv_a)
        elv_parent.setdefault(elv_b, elv_b)
        elv_ra, elv_rb = elv_find(elv_a), elv_find(elv_b)
        if elv_ra != elv_rb:
            if elv_ra < elv_rb:
                elv_parent[elv_rb] = elv_ra
            else:
                elv_parent[elv_ra] = elv_rb

    for elv_rule in sorted(elv_rules, key=lambda r: r.elv_rule_id):
        _, elv_sn, _ = elv_project_nfkc_offsets(elv_rule.elv_alias_src)
        _, elv_cn, _ = elv_project_nfkc_offsets(elv_rule.elv_canon_dst)
        elv_sc, elv_cc = elv_sn.strip(), elv_cn.strip()
        if elv_sc and elv_cc:
            elv_unite(elv_sc, elv_cc)
            if elv_rule.elv_equiv_grp:
                elv_unite(elv_rule.elv_equiv_grp.lower(), elv_cc)

    elv_buckets: Dict[str, List[str]] = {}
    for elv_node in sorted(elv_parent):
        elv_buckets.setdefault(elv_find(elv_node), []).append(elv_node)
    elv_classes: Dict[str, Tuple[str, ...]] = {}
    for elv_members in elv_buckets.values():
        elv_sorted_m = tuple(sorted(set(elv_members)))
        elv_classes[elv_sorted_m[0]] = elv_sorted_m
    return elv_classes


def elv_select_best_rules(elv_rules: Sequence[FaultManualTermRule], elv_at: str) -> Dict[str, FaultManualTermRule]:
    elv_active: Dict[str, List[FaultManualTermRule]] = {}
    for elv_rule in elv_rules:
        if elv_rule.elv_eff_start <= elv_at < elv_rule.elv_eff_end:
            _, elv_ns, _ = elv_project_nfkc_offsets(elv_rule.elv_alias_src)
            elv_key = elv_ns.strip()
            if elv_key:
                elv_active.setdefault(elv_key, []).append(elv_rule)
    elv_chosen: Dict[str, FaultManualTermRule] = {}
    for elv_key, elv_cands in elv_active.items():
        elv_ranked = sorted(elv_cands, key=lambda r: (-r.elv_rule_prio, r.elv_rule_id))
        elv_chosen[elv_key] = elv_ranked[0]
    return elv_chosen


def elv_rewrite_with_spans(
    fault_query: str,
    elv_active_map: Dict[str, FaultManualTermRule],
) -> Tuple[str, str, List[FaultManualTokenSpan], List[str]]:
    elv_cspans, elv_norm_txt, _ = elv_project_nfkc_offsets(fault_query)
    elv_tok_spans: List[FaultManualTokenSpan] = []
    elv_parts: List[str] = []
    elv_exp: List[str] = []
    elv_seen = set()

    for elv_m in _ELV_TOKEN_RE.finditer(elv_norm_txt):
        elv_ns, elv_ne = elv_m.start(), elv_m.end()
        if elv_ns >= len(elv_cspans) or elv_ne - 1 >= len(elv_cspans):
            continue
        elv_os = elv_cspans[elv_ns][0]
        elv_oe = elv_cspans[elv_ne - 1][1]
        elv_surf = fault_query[elv_os:elv_oe]
        elv_tn = elv_m.group(0)
        elv_hit_rule = elv_active_map.get(elv_tn)
        if elv_hit_rule is None:
            for elv_sk in sorted(elv_active_map, key=lambda k: (-len(k), k)):
                if elv_sk in elv_tn:
                    elv_hit_rule = elv_active_map[elv_sk]
                    break
        if elv_hit_rule is not None:
            _, elv_cn, _ = elv_project_nfkc_offsets(elv_hit_rule.elv_canon_dst)
            elv_rw = elv_cn.strip()
            elv_rid = elv_hit_rule.elv_rule_id
        else:
            elv_rw = elv_tn
            elv_rid = ""
        elv_tok_spans.append(
            FaultManualTokenSpan(
                elv_surface=elv_surf,
                elv_normalized=elv_tn,
                elv_orig_start=elv_os,
                elv_orig_end=elv_oe,
                elv_rewritten=elv_rw,
                elv_rule_id=elv_rid,
            )
        )
        elv_parts.append(elv_rw)
        for elv_w in elv_rw.split():
            if elv_w and elv_w not in elv_seen:
                elv_seen.add(elv_w)
                elv_exp.append(elv_w)
        if elv_tn and elv_tn not in elv_seen:
            elv_seen.add(elv_tn)
            elv_exp.append(elv_tn)

    return elv_norm_txt, " ".join(elv_parts), elv_tok_spans, elv_exp


def elv_merge_dialog_context(elv_cur_terms: List[str], elv_history: List[str]) -> Tuple[str, ...]:
    elv_extra: List[str] = []
    for elv_hint in elv_history[:2]:
        elv_clean = elv_hint.strip()
        if elv_clean and elv_clean not in elv_cur_terms:
            elv_extra.append(elv_clean)
    return tuple(elv_extra)

