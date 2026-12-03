from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class FaultManualEditionVector:
    elv_lex_g: int
    elv_cat_g: int
    elv_res_g: int
    elv_tel_g: int

    def serialize_elv_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.elv_lex_g,
            "catalog": self.elv_cat_g,
            "restriction": self.elv_res_g,
            "telemetry": self.elv_tel_g,
        }


@dataclass(frozen=True)
class DispatchTicket:
    elv_receipt_id: str
    elv_issued_at: str
    elv_query_text: str
    elv_outcome_code: str
    elv_editions: FaultManualEditionVector
    elv_edition_digest: str
    elv_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    elv_feedback_cnt: int = 0
    # 签发时实际采用的词典绑定：规范化别名 -> (规则编号, 标准词)。
    # 回执核验只对"采用过的词条"检查其映射是否改判，未采用的词条更新不使旧单失效。
    elv_lex_bind: Dict[str, Tuple[str, str]] = field(default_factory=dict)

    def serialize_elv_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.elv_receipt_id,
            "issued_at": self.elv_issued_at,
            "query_text": self.elv_query_text,
            "outcome_code": self.elv_outcome_code,
            "editions": self.elv_editions.serialize_elv_editions(),
            "edition_digest": self.elv_edition_digest,
            "item_ids": list(self.elv_item_ids),
            "feedback_count": self.elv_feedback_cnt,
            "lexicon_bind": {
                k: {"rule_id": v[0], "canonical": v[1]}
                for k, v in sorted(self.elv_lex_bind.items())
            },
        }


@dataclass(frozen=True)
class FaultManualReceiptCheck:
    elv_receipt_id: str
    elv_valid: bool
    elv_block_reason: str
    elv_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    elv_bound_ed: Dict[str, int] = field(default_factory=dict)
    elv_live_ed: Dict[str, int] = field(default_factory=dict)

    def serialize_elv_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.elv_receipt_id,
            "valid": self.elv_valid,
            "reason_code": self.elv_block_reason,
            "mismatched_slots": list(self.elv_mismatched),
            "bound_editions": dict(self.elv_bound_ed),
            "live_editions": dict(self.elv_live_ed),
        }
