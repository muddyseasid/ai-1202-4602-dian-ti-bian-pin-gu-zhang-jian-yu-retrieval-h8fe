from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class FaultManualRecallHit:
    fault_id: str
    elv_bm25: float
    elv_sec_raw: float
    elv_rrf: float
    elv_ips: float
    elv_matched: Tuple[str, ...]
    elv_ch_note: str
    elv_tier: int = 0

    def serialize_elv_hit(self) -> Dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "bm25_raw": round(self.elv_bm25, 6),
            "secondary_raw": round(self.elv_sec_raw, 6),
            "rrf_score": round(self.elv_rrf, 6),
            "ips_weight": round(self.elv_ips, 6),
            "matched_terms": list(self.elv_matched),
            "channel_note": self.elv_ch_note,
            "relaxation_tier": self.elv_tier,
        }


@dataclass(frozen=True)
class FaultManualRecallResult:
    elv_status: str
    elv_tier_used: int
    elv_trace: Tuple[str, ...] = field(default_factory=tuple)
    elv_hits: Tuple[FaultManualRecallHit, ...] = field(default_factory=tuple)

    def serialize_elv_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.elv_status,
            "relaxation_tier": self.elv_tier_used,
            "relaxation_trace": list(self.elv_trace),
            "hits": [h.serialize_elv_hit() for h in self.elv_hits],
        }
