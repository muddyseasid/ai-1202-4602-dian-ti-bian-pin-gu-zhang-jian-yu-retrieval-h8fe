from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class FaultManualTermRule:
    elv_rule_id: str
    elv_alias_src: str
    elv_canon_dst: str
    elv_rule_prio: int
    elv_equiv_grp: str
    elv_eff_start: str
    elv_eff_end: str

    def serialize_elv_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.elv_rule_id,
            "source_phrase": self.elv_alias_src,
            "canonical_phrase": self.elv_canon_dst,
            "priority": self.elv_rule_prio,
            "equiv_group": self.elv_equiv_grp,
            "eff_start": self.elv_eff_start,
            "eff_end": self.elv_eff_end,
        }


@dataclass(frozen=True)
class FaultManualTokenSpan:
    elv_surface: str
    elv_normalized: str
    elv_orig_start: int
    elv_orig_end: int
    elv_rewritten: str
    elv_rule_id: str = ""

    def serialize_elv_span(self) -> Dict[str, Any]:
        return {
            "surface": self.elv_surface,
            "normalized": self.elv_normalized,
            "orig_start": self.elv_orig_start,
            "orig_end": self.elv_orig_end,
            "rewritten": self.elv_rewritten,
            "rule_id": self.elv_rule_id,
        }


@dataclass(frozen=True)
class FaultManualOverlapWarning:
    elv_alias_src: str
    elv_first_rule: str
    elv_second_rule: str
    elv_ov_start: str
    elv_ov_end: str

    def serialize_elv_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.elv_alias_src,
            "first_rule_id": self.elv_first_rule,
            "second_rule_id": self.elv_second_rule,
            "overlap_start": self.elv_ov_start,
            "overlap_end": self.elv_ov_end,
        }


@dataclass(frozen=True)
class FaultManualParsedQuery:
    fault_query: str
    elv_norm_query: str
    elv_rewritten_query: str
    elv_lex_gen: int
    elv_spans: Tuple[FaultManualTokenSpan, ...] = field(default_factory=tuple)
    elv_terms: Tuple[str, ...] = field(default_factory=tuple)
    elv_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    elv_overlaps: Tuple[FaultManualOverlapWarning, ...] = field(default_factory=tuple)
    elv_carryover: Tuple[str, ...] = field(default_factory=tuple)
    # 当前口述中明确排除（否定）的简语及其标准词，供召回时直接剔除旧线索。
    elv_excluded: Tuple[str, ...] = field(default_factory=tuple)
    # 命中的词典别名（规范化后）到 (规则编号, 规范化标准词) 的绑定，
    # 供派修回执按"实际采用词条"核验，而非按全局词典世代一刀切失效。
    elv_lex_bind: Dict[str, Tuple[str, str]] = field(default_factory=dict)

    def serialize_elv_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.fault_query,
            "normalized_text": self.elv_norm_query,
            "rewritten_text": self.elv_rewritten_query,
            "lexicon_generation": self.elv_lex_gen,
            "spans": [sp.serialize_elv_span() for sp in self.elv_spans],
            "expanded_terms": list(self.elv_terms),
            "equivalence_classes": {k: list(v) for k, v in self.elv_equiv_map.items()},
            "overlaps": [ow.serialize_elv_overlap() for ow in self.elv_overlaps],
            "context_carryover": list(self.elv_carryover),
            "excluded_terms": list(self.elv_excluded),
            "lexicon_bind": {
                k: {"rule_id": v[0], "canonical": v[1]}
                for k, v in sorted(self.elv_lex_bind.items())
            },
        }
