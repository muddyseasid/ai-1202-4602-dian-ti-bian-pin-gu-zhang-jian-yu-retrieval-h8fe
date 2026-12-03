from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class FaultManualCatalogItem:
    fault_id: str
    fault_title: str
    drive_series: str
    fault_code: str
    elv_tags: Tuple[str, ...]
    inverter_temp_c: float
    elv_base_score: float
    fault_exp_pos: int
    fault_is_new: bool
    elv_win_start: str
    elv_win_end: str
    elv_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_elv_item(self) -> Dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "title": self.fault_title,
            "drive_series": self.drive_series,
            "spec_code": self.fault_code,
            "tags": list(self.elv_tags),
            "inverter_temp_c": self.inverter_temp_c,
            "elv_base_score": self.elv_base_score,
            "exposure_pos": self.fault_exp_pos,
            "is_new": self.fault_is_new,
            "window_start": self.elv_win_start,
            "window_end": self.elv_win_end,
            "extra_meta": dict(self.elv_meta),
        }


@dataclass(frozen=True)
class FaultManualRejectedRow:
    elv_row_idx: int
    elv_cand_id: str
    elv_block_reason: str
    elv_detail: str

    def serialize_elv_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.elv_row_idx,
            "candidate_id": self.elv_cand_id,
            "reason_code": self.elv_block_reason,
            "detail": self.elv_detail,
        }


@dataclass(frozen=True)
class FaultManualStageSummary:
    elv_batch_id: str
    elv_accepted_n: int
    elv_rejected_rows: Tuple[FaultManualRejectedRow, ...]

    def serialize_elv_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.elv_batch_id,
            "accepted_count": self.elv_accepted_n,
            "rejected": [r.serialize_elv_rejected() for r in self.elv_rejected_rows],
        }


@dataclass(frozen=True)
class FaultManualEditionRecord:
    elv_generation: int
    elv_item_n: int
    elv_source_action: str
    elv_pub_at: str

    def serialize_elv_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.elv_generation,
            "item_count": self.elv_item_n,
            "source_action": self.elv_source_action,
            "published_at": self.elv_pub_at,
        }
