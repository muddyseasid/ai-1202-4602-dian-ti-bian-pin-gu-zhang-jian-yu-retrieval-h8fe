import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from elevcode.fault_glossary.contracts import (
    FaultManualOverlapWarning,
    FaultManualTermRule,
    FaultManualTokenSpan,
)

_ELV_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")
_ELV_NEG_MARK_RE = re.compile(r"(?:\u6392\u9664\u6389|\u6392\u9664|\u4e0d\u662f|\u5e76\u975e|\u4e0d\u8981|\u4e0d\u7b97|\u53d6\u6d88|\u5254\u9664|\u522b\u67e5|\u4e0d\u67e5|\u975e)")
_ELV_CLAUSE_BREAK_RE = re.compile(r"[\uff0c,\u3002;\uff1b\u3001\s]")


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


def elv_extract_exclusions(
    elv_norm_txt: str,
    elv_active_map: Dict[str, FaultManualTermRule],
) -> Tuple[set, Tuple[str, ...]]:
    """从规范化口述中识别被否定的简语，返回 (被排除别名集合, 被排除术语集合)。

    只在含有否定标记的分句内判定，避免把"不是那个保护"之外的正向描述也误排除。
    """
    elv_alias_keys: set = set()
    elv_terms: set = set()
    for elv_clause in elv_norm_txt.split():
        for elv_sub in _ELV_CLAUSE_BREAK_RE.split(elv_clause):
            elv_sub = elv_sub.strip()
            if not elv_sub or not _ELV_NEG_MARK_RE.search(elv_sub):
                continue
            elv_body = _ELV_NEG_MARK_RE.sub("", elv_sub).strip()
            for elv_key, elv_rule in elv_active_map.items():
                if not elv_key:
                    continue
                if elv_key in elv_sub or (elv_body and (elv_body in elv_key or elv_key in elv_body)):
                    elv_alias_keys.add(elv_key)
                    elv_terms.add(elv_key)
                    _, elv_cn, _ = elv_project_nfkc_offsets(elv_rule.elv_canon_dst)
                    for elv_w in elv_cn.strip().split():
                        if elv_w:
                            elv_terms.add(elv_w.lower())
    return elv_alias_keys, tuple(sorted(elv_terms))


def elv_rewrite_with_spans(
    fault_query: str,
    elv_active_map: Dict[str, FaultManualTermRule],
    elv_excluded_aliases: set | frozenset = frozenset(),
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
        elv_hit_key = elv_tn if elv_hit_rule is not None else ""
        if elv_hit_rule is None:
            for elv_sk in sorted(elv_active_map, key=lambda k: (-len(k), k)):
                if elv_sk in elv_tn:
                    elv_hit_rule = elv_active_map[elv_sk]
                    elv_hit_key = elv_sk
                    break
        elv_excluded = elv_hit_rule is not None and elv_hit_key in elv_excluded_aliases
        if elv_excluded:
            # 被技师明确排除的简语不再改写与扩展，也不参与召回。
            elv_hit_rule = None
            elv_hit_key = ""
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
        if elv_excluded:
            # 排除词保留原样但不进入召回扩展词。
            continue
        for elv_w in elv_rw.split():
            if elv_w and elv_w not in elv_seen:
                elv_seen.add(elv_w)
                elv_exp.append(elv_w)
        if elv_tn and elv_tn not in elv_seen:
            elv_seen.add(elv_tn)
            elv_exp.append(elv_tn)

    return elv_norm_txt, " ".join(elv_parts), elv_tok_spans, elv_exp


def elv_overlap_score(elv_norm_query: str, elv_terms: Sequence[str]) -> int:
    """衡量当前口述与某条历史口述在字面二元组上的重合度。"""
    elv_bigrams = {
        elv_norm_query[i:i + 2]
        for i in range(max(0, len(elv_norm_query) - 1))
        if elv_norm_query[i:i + 2].strip()
    }
    if not elv_bigrams:
        return 0
    elv_score = 0
    for elv_term in elv_terms:
        elv_low = elv_term.lower()
        for elv_bg in elv_bigrams:
            if elv_bg in elv_low:
                elv_score += 1
    return elv_score


def elv_merge_dialog_context(
    elv_cur_norm: str,
    elv_cur_terms: List[str],
    elv_history: List[str],
    elv_active_map: Dict[str, FaultManualTermRule],
    elv_excluded_terms: Sequence[str] = (),
) -> Tuple[str, ...]:
    """从多轮历史中选择与当前口述最相关的一条作为补充线索。

    - 口述本身已含明确业务词时，只补充字面重合度最高的历史（混讲多种故障也只取其一，
      避免把其他故障的词条一并带入而误召回）。
    - 口述是"还是那个…"这类指代性短句（无任何词典命中）时，回退到最近一轮口述，
      让前文补足召回。
    - 当前口述与历史毫无重合且非指代句时不补充，防止旧线索污染新报修。
    """
    elv_excl = {t.lower() for t in elv_excluded_terms}

    elv_has_lex_hit = any(elv_key and elv_key in elv_cur_norm for elv_key in elv_active_map)
    elv_best_exp: List[str] = []
    elv_best_score = 0
    elv_recent_exp: List[str] = []
    for elv_hint in elv_history:
        elv_clean = elv_hint.strip()
        if not elv_clean:
            continue
        elv_hnorm, _, _, elv_hexp = elv_rewrite_with_spans(elv_clean, elv_active_map)
        # 历史口述若整体围绕被技师明确排除的简语展开，则整条线索作废，
        # 不能借由该历史单独召回已被排除的手册。
        if any(t in elv_hnorm.lower() for t in elv_excl):
            continue
        elv_hexp = [t for t in elv_hexp if t.lower() not in elv_excl]
        if not elv_hexp:
            continue
        elv_recent_exp = elv_hexp
        elv_score = elv_overlap_score(elv_cur_norm, elv_hexp)
        if elv_score >= elv_best_score and elv_score > 0:
            elv_best_score = elv_score
            elv_best_exp = elv_hexp

    if elv_best_score > 0:
        elv_source = elv_best_exp
    elif not elv_has_lex_hit:
        elv_source = elv_recent_exp
    else:
        return ()

    elv_extra: List[str] = []
    for elv_term in elv_source:
        if elv_term.lower() in elv_excl:
            continue
        if elv_term not in elv_cur_terms:
            elv_extra.append(elv_term)
    return tuple(elv_extra)

