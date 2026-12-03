from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class FaultManualRankedEntry:
    fault_id: str
    fault_title: str
    drive_series: str
    elv_score: float
    elv_prob: float
    elv_sig_val: float
    elv_sig_src: str
    elv_fb_reason: str
    elv_dec_reason: str
    elv_ood: bool = False
    elv_exp_arm: str = ""
    elv_quote: str = ""
    elv_qstart: int = -1
    elv_qend: int = -1
    elv_members: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_elv_entry(self) -> Dict[str, Any]:
        elv_out: Dict[str, Any] = {
            "fault_id": self.fault_id,
            "title": self.fault_title,
            "drive_series": self.drive_series,
            "final_score": round(self.elv_score, 6),
            "calibrated_prob": round(self.elv_prob, 6),
            "signal": {
                "value": round(self.elv_sig_val, 6),
                "unit": "degC",
                "source": self.elv_sig_src,
                "fallback_reason": self.elv_fb_reason,
            },
            "decision_reason": self.elv_dec_reason,
            "ood_rejected": self.elv_ood,
        }
        if self.elv_exp_arm:
            elv_out["assigned_arm"] = self.elv_exp_arm
        if self.elv_quote:
            elv_out["citation"] = {
                "quote": self.elv_quote,
                "start": self.elv_qstart,
                "end": self.elv_qend,
            }
        if self.elv_members:
            elv_out["cluster_members"] = list(self.elv_members)
        return elv_out


@dataclass(frozen=True)
class FaultManualRankingPlan:
    elv_outcome_code: str
    elv_entries: Tuple[FaultManualRankedEntry, ...] = field(default_factory=tuple)
    elv_quotas: Dict[str, int] = field(default_factory=dict)
    elv_exp_arm: str = ""
    elv_tripped: bool = False
    elv_trip_msg: str = ""
    elv_answer: str = ""

    def serialize_elv_plan(self) -> Dict[str, Any]:
        return {
            "outcome_code": self.elv_outcome_code,
            "manual_entries": [e.serialize_elv_entry() for e in self.elv_entries],
            "quota_allocation": dict(self.elv_quotas),
            "experiment_arm": self.elv_exp_arm,
            "breaker_tripped": self.elv_tripped,
            "breaker_reason": self.elv_trip_msg,
            "grounded_answer": self.elv_answer,
        }
