import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from elevcode.fault_glossary.contracts import FaultManualParsedQuery
from elevcode.hoist_safety_filter.contracts import FaultManualVisibilitySnapshot
from elevcode.triage_sorter.contracts import FaultManualRankingPlan
from elevcode.dispatch_trace.contracts import FaultManualEditionVector, FaultManualReceiptCheck, DispatchTicket
from elevcode.dispatch_trace.ticket_verify import (
    elv_atomic_write_json,
    elv_build_receipt_id,
    elv_compare_editions,
    elv_compute_edition_digest,
)


class FaultManualStaleReceiptError(RuntimeError):
    def __init__(self, elv_chk: FaultManualReceiptCheck) -> None:
        super().__init__(elv_chk.elv_block_reason)
        self.elv_check = elv_chk


class FaultManualAuditService:
    def __init__(self, elv_conn: sqlite3.Connection) -> None:
        self._elv_conn = elv_conn

    def read_elv_editions(self) -> FaultManualEditionVector:
        elv_rows = self._elv_conn.execute("SELECT elv_domain_slot, elv_generation FROM elv_edition_ledger").fetchall()
        elv_vals = {str(sl): int(gn) for sl, gn in elv_rows}
        return FaultManualEditionVector(
            elv_lex_g=elv_vals.get("lexicon", 1),
            elv_cat_g=elv_vals.get("catalog", 1),
            elv_res_g=elv_vals.get("restriction", 1),
            elv_tel_g=elv_vals.get("telemetry", 1),
        )

    def issue_elv_receipt(
        self,
        elv_parsed: FaultManualParsedQuery,
        elv_vis: FaultManualVisibilitySnapshot,
        elv_plan: FaultManualRankingPlan,
        elv_cat_gen: int,
        elv_tel_gen: int,
        elv_at: str,
        elv_export: Optional[Path] = None,
    ) -> DispatchTicket:
        elv_editions = FaultManualEditionVector(
            elv_lex_g=elv_parsed.elv_lex_gen,
            elv_cat_g=elv_cat_gen,
            elv_res_g=elv_vis.elv_rest_gen,
            elv_tel_g=elv_tel_gen,
        )
        elv_iids = tuple(e.fault_id for e in elv_plan.elv_entries)
        elv_dig = elv_compute_edition_digest(elv_editions, elv_iids, elv_plan.elv_outcome_code)
        elv_rid = elv_build_receipt_id(elv_at, elv_parsed.fault_query, elv_dig)
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT OR REPLACE INTO elv_issued_receipts "
                "(elv_receipt_id, elv_issued_at, elv_query_text, elv_outcome_code, elv_editions_json, elv_edition_digest, elv_result_ids_json, elv_feedback_cnt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT elv_feedback_cnt FROM elv_issued_receipts WHERE elv_receipt_id = ?), 0))",
                (
                    elv_rid,
                    elv_at,
                    elv_parsed.fault_query,
                    elv_plan.elv_outcome_code,
                    json.dumps(elv_editions.serialize_elv_editions(), sort_keys=True),
                    elv_dig,
                    json.dumps(list(elv_iids), ensure_ascii=False),
                    elv_rid,
                ),
            )
        elv_slip = DispatchTicket(
            elv_receipt_id=elv_rid,
            elv_issued_at=elv_at,
            elv_query_text=elv_parsed.fault_query,
            elv_outcome_code=elv_plan.elv_outcome_code,
            elv_editions=elv_editions,
            elv_edition_digest=elv_dig,
            elv_item_ids=elv_iids,
            elv_feedback_cnt=0,
        )
        if elv_export is not None:
            elv_atomic_write_json(elv_export, elv_slip.serialize_elv_receipt())
        return elv_slip

    def load_elv_receipt(self, elv_receipt_id: str) -> Optional[DispatchTicket]:
        elv_row = self._elv_conn.execute(
            "SELECT elv_receipt_id, elv_issued_at, elv_query_text, elv_outcome_code, elv_editions_json, elv_edition_digest, elv_result_ids_json, elv_feedback_cnt "
            "FROM elv_issued_receipts WHERE elv_receipt_id = ?",
            (elv_receipt_id,),
        ).fetchone()
        if elv_row is None:
            return None
        elv_ed = json.loads(elv_row[4])
        return DispatchTicket(
            elv_receipt_id=elv_row[0],
            elv_issued_at=elv_row[1],
            elv_query_text=elv_row[2],
            elv_outcome_code=elv_row[3],
            elv_editions=FaultManualEditionVector(
                elv_lex_g=int(elv_ed["lexicon"]),
                elv_cat_g=int(elv_ed["catalog"]),
                elv_res_g=int(elv_ed["restriction"]),
                elv_tel_g=int(elv_ed["telemetry"]),
            ),
            elv_edition_digest=elv_row[5],
            elv_item_ids=tuple(json.loads(elv_row[6])),
            elv_feedback_cnt=int(elv_row[7]),
        )

    def verify_elv_receipt(self, elv_receipt_id: str) -> FaultManualReceiptCheck:
        elv_slip = self.load_elv_receipt(elv_receipt_id)
        if elv_slip is None:
            return FaultManualReceiptCheck(elv_receipt_id=elv_receipt_id, elv_valid=False, elv_block_reason="ELV_RECEIPT_NOT_FOUND")
        elv_live = self.read_elv_editions()
        return elv_compare_editions(elv_receipt_id, elv_slip.elv_editions, elv_live)

    def submit_elv_feedback(self, elv_receipt_id: str, elv_note: str, elv_at: str) -> Dict[str, Any]:
        elv_chk = self.verify_elv_receipt(elv_receipt_id)
        if not elv_chk.elv_valid:
            raise FaultManualStaleReceiptError(elv_chk)
        with self._elv_conn:
            self._elv_conn.execute(
                "UPDATE elv_issued_receipts SET elv_feedback_cnt = elv_feedback_cnt + 1 WHERE elv_receipt_id = ?",
                (elv_receipt_id,),
            )
            self._elv_conn.execute(
                "INSERT INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(elv_state_key) DO UPDATE SET elv_state_json=excluded.elv_state_json, elv_updated_at=excluded.elv_updated_at",
                (f"elv_fb:{elv_receipt_id}", json.dumps({"note": elv_note, "at": elv_at}, ensure_ascii=False), elv_at),
            )
        elv_upd = self.load_elv_receipt(elv_receipt_id)
        return {
            "receipt_id": elv_receipt_id,
            "accepted": True,
            "feedback_count": elv_upd.elv_feedback_cnt if elv_upd else 1,
            "live_editions": elv_chk.elv_live_ed,
        }
