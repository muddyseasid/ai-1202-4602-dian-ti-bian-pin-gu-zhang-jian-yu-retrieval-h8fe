import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from elevcode.fault_glossary.contracts import FaultManualParsedQuery, FaultManualTermRule
from elevcode.fault_glossary.shorthand_map import (
    elv_build_equivalence_classes,
    elv_detect_rule_overlaps,
    elv_extract_exclusions,
    elv_merge_dialog_context,
    elv_project_nfkc_offsets,
    elv_rewrite_with_spans,
    elv_select_best_rules,
)


class FaultManualLexiconService:
    def __init__(self, elv_conn: sqlite3.Connection) -> None:
        self._elv_conn = elv_conn

    def current_elv_lex_gen(self) -> int:
        elv_row = self._elv_conn.execute(
            "SELECT elv_generation FROM elv_edition_ledger WHERE elv_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(elv_row[0]) if elv_row else 1

    def list_elv_rules(self) -> List[FaultManualTermRule]:
        elv_rows = self._elv_conn.execute(
            "SELECT elv_rule_id, elv_alias_src, elv_canon_dst, elv_rule_prio, elv_equiv_grp, elv_eff_start, elv_eff_end "
            "FROM elv_lexicon_rules ORDER BY elv_rule_prio DESC, elv_rule_id ASC"
        ).fetchall()
        return [
            FaultManualTermRule(
                elv_rule_id=r[0],
                elv_alias_src=r[1],
                elv_canon_dst=r[2],
                elv_rule_prio=int(r[3]),
                elv_equiv_grp=r[4],
                elv_eff_start=r[5],
                elv_eff_end=r[6],
            )
            for r in elv_rows
        ]

    def upsert_elv_rule(self, elv_payload: Dict[str, Any], elv_at: str) -> Dict[str, Any]:
        elv_rid = str(elv_payload.get("rule_id", "")).strip()
        elv_src = str(elv_payload.get("source", elv_payload.get("source_phrase", ""))).strip()
        elv_dst = str(elv_payload.get("canonical", elv_payload.get("canonical_phrase", ""))).strip()
        if not elv_rid or not elv_src or not elv_dst:
            raise ValueError("ELV_INVALID_LEXICON_RULE")
        elv_prio = int(elv_payload.get("priority", 10))
        elv_grp = str(elv_payload.get("equiv_group", "")).strip()
        elv_es = str(elv_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        elv_ee = str(elv_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if elv_ee <= elv_es:
            raise ValueError("ELV_INVALID_EFFECTIVE_WINDOW")
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT INTO elv_lexicon_rules "
                "(elv_rule_id, elv_alias_src, elv_canon_dst, elv_rule_prio, elv_equiv_grp, elv_eff_start, elv_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(elv_rule_id) DO UPDATE SET "
                "elv_alias_src=excluded.elv_alias_src, elv_canon_dst=excluded.elv_canon_dst, "
                "elv_rule_prio=excluded.elv_rule_prio, elv_equiv_grp=excluded.elv_equiv_grp, "
                "elv_eff_start=excluded.elv_eff_start, elv_eff_end=excluded.elv_eff_end",
                (elv_rid, elv_src, elv_dst, elv_prio, elv_grp, elv_es, elv_ee),
            )
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = elv_generation + 1, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_at, "lexicon"),
            )
        elv_gen = self.current_elv_lex_gen()
        elv_ovs = elv_detect_rule_overlaps(self.list_elv_rules())
        return {
            "rule_id": elv_rid,
            "lexicon_generation": elv_gen,
            "overlap_count": len(elv_ovs),
            "overlaps": [o.serialize_elv_overlap() for o in elv_ovs],
        }

    def parse_elv_request(
        self,
        fault_query: str,
        elv_at: str,
        elv_history: Optional[Sequence[str]] = None,
    ) -> FaultManualParsedQuery:
        elv_rules = self.list_elv_rules()
        elv_amap = elv_select_best_rules(elv_rules, elv_at)
        elv_ntxt, elv_rtxt, elv_sp, elv_exp = elv_rewrite_with_spans(fault_query, elv_amap)
        elv_excl_alias, elv_excl_terms = elv_extract_exclusions(elv_ntxt, elv_amap)
        if elv_excl_alias:
            elv_ntxt, elv_rtxt, elv_sp, elv_exp = elv_rewrite_with_spans(
                fault_query, elv_amap, elv_excl_alias
            )
        elv_carry = elv_merge_dialog_context(
            elv_ntxt, elv_exp, list(elv_history or ()), elv_amap, elv_excl_terms
        )
        for elv_ct in elv_carry:
            if elv_ct not in elv_exp:
                elv_exp.append(elv_ct)
        elv_eq = elv_build_equivalence_classes(elv_rules)
        elv_ovs = elv_detect_rule_overlaps(elv_rules)
        elv_bind = {}
        for elv_spn in elv_sp:
            if elv_spn.elv_rule_id:
                elv_rule = next(
                    (r for r in elv_rules if r.elv_rule_id == elv_spn.elv_rule_id),
                    None,
                )
                if elv_rule is not None:
                    # 以规则别名的规范化键（即召回时实际命中的词条）绑定，
                    # 保证核验时用同一键重算，不会因整词包含别名而误判。
                    _, elv_alias_norm, _ = elv_project_nfkc_offsets(elv_rule.elv_alias_src)
                    elv_bind[elv_alias_norm.strip()] = (
                        elv_rule.elv_rule_id,
                        elv_rule.elv_canon_dst,
                    )
        return FaultManualParsedQuery(
            fault_query=fault_query,
            elv_norm_query=elv_ntxt,
            elv_rewritten_query=elv_rtxt,
            elv_lex_gen=self.current_elv_lex_gen(),
            elv_spans=tuple(elv_sp),
            elv_terms=tuple(elv_exp),
            elv_equiv_map=elv_eq,
            elv_overlaps=tuple(elv_ovs),
            elv_carryover=elv_carry,
            elv_excluded=elv_excl_terms,
            elv_lex_bind=elv_bind,
        )
