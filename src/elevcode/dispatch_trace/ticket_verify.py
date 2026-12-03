import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from elevcode.dispatch_trace.contracts import FaultManualEditionVector, FaultManualReceiptCheck
from elevcode.fault_glossary.contracts import FaultManualTermRule
from elevcode.fault_glossary.shorthand_map import elv_select_best_rules


def elv_compute_edition_digest(elv_editions: FaultManualEditionVector, elv_iids: Sequence[str], elv_outc: str) -> str:
    elv_body = json.dumps(
        {"editions": elv_editions.serialize_elv_editions(), "items": list(elv_iids), "outcome": elv_outc, "pkg": "elevcode"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(elv_body.encode("utf-8")).hexdigest()[:24]


def elv_build_receipt_id(elv_at: str, fault_query: str, elv_dig: str) -> str:
    elv_seed = f"{elv_at}|{fault_query}|{elv_dig}|DSP"
    return "DSP-" + hashlib.sha256(elv_seed.encode("utf-8")).hexdigest()[:12].upper()


def elv_load_active_lexicon_bind(
    elv_rules: Sequence[FaultManualTermRule],
    elv_at: str,
    elv_referenced_aliases: Sequence[str],
) -> Dict[str, Tuple[str, str]]:
    """按回执签发时刻重算"被引用别名"当前的词典判定结果。

    只对回执实际采用过的别名求值，未采用的词条改动不会影响该回执。
    """
    elv_amap = elv_select_best_rules(elv_rules, elv_at)
    elv_live: Dict[str, Tuple[str, str]] = {}
    for elv_alias in elv_referenced_aliases:
        elv_rule = elv_amap.get(elv_alias)
        if elv_rule is not None:
            elv_live[elv_alias] = (elv_rule.elv_rule_id, elv_rule.elv_canon_dst)
    return elv_live


def elv_lexicon_bind_equal(
    elv_bound: Dict[str, Tuple[str, str]],
    elv_live: Dict[str, Tuple[str, str]],
) -> bool:
    """比较回执采用的别名映射是否仍指向同一标准故障码。

    只比较标准词（故障码本身）；规则编号或优先级变动但结论不变时，仍视为未改判。
    """
    for elv_alias, elv_pair in elv_bound.items():
        elv_live_pair = elv_live.get(elv_alias)
        if elv_live_pair is None:
            return False
        if str(elv_live_pair[1]) != str(elv_pair[1]):
            return False
    return True


def elv_compare_editions(
    elv_receipt_id: str,
    elv_bound: FaultManualEditionVector,
    elv_live: FaultManualEditionVector,
    elv_bound_bind: Optional[Dict[str, Tuple[str, str]]] = None,
    elv_live_bind: Optional[Dict[str, Tuple[str, str]]] = None,
) -> FaultManualReceiptCheck:
    elv_bm = elv_bound.serialize_elv_editions()
    elv_lm = elv_live.serialize_elv_editions()
    elv_diffs: List[str] = [sl for sl in ("catalog", "restriction", "telemetry") if elv_bm[sl] != elv_lm[sl]]
    # 词典槽位做"按采用词条"的定向核验：仅当回执实际用作故障码的别名改判时才失效；
    # 未采用的无关词条更新不使旧单失效。
    if elv_bound_bind is not None and elv_live_bind is not None:
        if not elv_lexicon_bind_equal(elv_bound_bind, elv_live_bind):
            elv_diffs.insert(0, "lexicon")
    elif elv_bm["lexicon"] != elv_lm["lexicon"]:
        elv_diffs.insert(0, "lexicon")
    if elv_diffs:
        return FaultManualReceiptCheck(
            elv_receipt_id=elv_receipt_id,
            elv_valid=False,
            elv_block_reason="ELV_STALE_EDITION_MISMATCH",
            elv_mismatched=tuple(elv_diffs),
            elv_bound_ed=elv_bm,
            elv_live_ed=elv_lm,
        )
    return FaultManualReceiptCheck(
        elv_receipt_id=elv_receipt_id,
        elv_valid=True,
        elv_block_reason="ELV_RECEIPT_VALID",
        elv_mismatched=(),
        elv_bound_ed=elv_bm,
        elv_live_ed=elv_lm,
    )


def elv_atomic_write_json(elv_dst: Path, elv_payload: Dict[str, object]) -> Path:
    elv_dst.parent.mkdir(parents=True, exist_ok=True)
    elv_tmp = elv_dst.with_suffix(elv_dst.suffix + ".tmp")
    elv_tmp.write_text(json.dumps(elv_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(elv_tmp, elv_dst)
    return elv_dst
