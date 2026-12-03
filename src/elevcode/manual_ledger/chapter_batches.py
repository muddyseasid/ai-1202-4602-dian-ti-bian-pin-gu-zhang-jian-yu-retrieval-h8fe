import json
from typing import Any, Dict, List, Sequence, Tuple

from elevcode.manual_ledger.contracts import FaultManualCatalogItem, FaultManualRejectedRow

_ELV_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def elv_validate_stage_rows(
    elv_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[FaultManualCatalogItem], List[FaultManualRejectedRow]]:
    elv_ok: List[FaultManualCatalogItem] = []
    elv_bad: List[FaultManualRejectedRow] = []
    elv_seen_keys = set()

    for elv_idx, elv_rec in enumerate(elv_raw_batch):
        if not isinstance(elv_rec, dict):
            elv_bad.append(FaultManualRejectedRow(elv_idx, "", "ELV_MALFORMED_ROW", "fault row must be dict"))
            continue
        elv_iid = str(elv_rec.get("fault_id", elv_rec.get("item_id", ""))).strip()
        elv_ttl = str(elv_rec.get("title", elv_rec.get("fault_title", ""))).strip()
        elv_zn = str(elv_rec.get("drive_series", elv_rec.get("zone", ""))).strip()
        elv_cd = str(elv_rec.get("spec_code", elv_rec.get("code", ""))).strip()

        if elv_iid.lower() in _ELV_EMPTY_SENTINELS:
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_MISSING_ID", "missing fault_id"))
            continue
        if elv_iid in elv_seen_keys:
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_DUPLICATE_BATCH_ID", "duplicate fault_id"))
            continue
        if elv_ttl.lower() in _ELV_EMPTY_SENTINELS or elv_zn.lower() in _ELV_EMPTY_SENTINELS or elv_cd.lower() in _ELV_EMPTY_SENTINELS:
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_MISSING_REQUIRED_FIELD", "fault title/zone/code missing"))
            continue

        elv_rtags = elv_rec.get("tags", [])
        if not isinstance(elv_rtags, list) or not [t for t in elv_rtags if str(t).strip()]:
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_EMPTY_TAGS", "fault tags empty"))
            continue
        elv_tags = tuple(str(t).strip() for t in elv_rtags if str(t).strip())

        try:
            elv_mv = float(elv_rec.get("inverter_temp_c", elv_rec.get("base_metric", -1.0)))
            elv_sv = float(elv_rec.get("elv_base_score", elv_rec.get("base_score", -1.0)))
            elv_ep = max(1, int(elv_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_INVALID_NUMERIC", "invalid inverter_temp_c or score"))
            continue

        if elv_mv < 0.0:
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_NEGATIVE_METRIC", f"inverter_temp_c {elv_mv} < 0"))
            continue
        if not (0.0 <= elv_sv <= 1.0):
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_SCORE_OUT_OF_RANGE", f"elv_base_score {elv_sv} out of range"))
            continue

        elv_ws = str(elv_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        elv_we = str(elv_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if elv_we <= elv_ws:
            elv_bad.append(FaultManualRejectedRow(elv_idx, elv_iid, "ELV_INVALID_WINDOW", "elv_win_end <= elv_win_start"))
            continue

        elv_std_keys = {
            "fault_id", "item_id", "title", "fault_title", "drive_series", "zone",
            "spec_code", "code", "tags", "inverter_temp_c", "base_metric",
            "elv_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        elv_meta = dict(elv_rec.get("extra_meta", {})) if isinstance(elv_rec.get("extra_meta"), dict) else {}
        for elv_mk, elv_mv2 in elv_rec.items():
            if elv_mk not in elv_std_keys:
                elv_meta[elv_mk] = elv_mv2

        elv_seen_keys.add(elv_iid)
        elv_ok.append(
            FaultManualCatalogItem(
                fault_id=elv_iid,
                fault_title=elv_ttl,
                drive_series=elv_zn,
                fault_code=elv_cd,
                elv_tags=elv_tags,
                inverter_temp_c=elv_mv,
                elv_base_score=elv_sv,
                fault_exp_pos=elv_ep,
                fault_is_new=bool(elv_rec.get("is_new", False)),
                elv_win_start=elv_ws,
                elv_win_end=elv_we,
                elv_meta=elv_meta,
            )
        )
    return elv_ok, elv_bad


def elv_serialize_catalog(fault_entries: Sequence[FaultManualCatalogItem]) -> str:
    elv_ord = sorted(fault_entries, key=lambda x: x.fault_id)
    return json.dumps([it.serialize_elv_item() for it in elv_ord], ensure_ascii=False, sort_keys=True)


def elv_deserialize_catalog(elv_blob: str) -> List[FaultManualCatalogItem]:
    elv_raw = json.loads(elv_blob)
    elv_out: List[FaultManualCatalogItem] = []
    for elv_e in elv_raw:
        elv_out.append(
            FaultManualCatalogItem(
                fault_id=str(elv_e["fault_id"]),
                fault_title=str(elv_e["title"]),
                drive_series=str(elv_e["drive_series"]),
                fault_code=str(elv_e["spec_code"]),
                elv_tags=tuple(elv_e["tags"]),
                inverter_temp_c=float(elv_e["inverter_temp_c"]),
                elv_base_score=float(elv_e["elv_base_score"]),
                fault_exp_pos=int(elv_e.get("exposure_pos", 1)),
                fault_is_new=bool(elv_e.get("is_new", False)),
                elv_win_start=str(elv_e["window_start"]),
                elv_win_end=str(elv_e["window_end"]),
                elv_meta=dict(elv_e.get("extra_meta", {})),
            )
        )
    return elv_out
