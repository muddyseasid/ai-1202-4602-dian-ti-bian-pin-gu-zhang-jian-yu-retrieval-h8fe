import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

from elevcode.dispatch_trace.contracts import FaultManualEditionVector, FaultManualReceiptCheck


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


def elv_compare_editions(
    elv_receipt_id: str,
    elv_bound: FaultManualEditionVector,
    elv_live: FaultManualEditionVector,
) -> FaultManualReceiptCheck:
    elv_bm = elv_bound.serialize_elv_editions()
    elv_lm = elv_live.serialize_elv_editions()
    elv_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if elv_bm[sl] != elv_lm[sl]]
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
