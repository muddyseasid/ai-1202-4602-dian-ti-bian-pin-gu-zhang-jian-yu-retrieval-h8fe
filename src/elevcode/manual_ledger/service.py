import json
import sqlite3
from typing import Any, Dict, List, Sequence

from elevcode.manual_ledger.contracts import FaultManualCatalogItem, FaultManualEditionRecord, FaultManualStageSummary
from elevcode.manual_ledger.chapter_batches import (
    elv_deserialize_catalog,
    elv_serialize_catalog,
    elv_validate_stage_rows,
)


class FaultManualCatalogConflictError(RuntimeError):
    pass


class FaultManualCatalogService:
    def __init__(self, elv_conn: sqlite3.Connection) -> None:
        self._elv_conn = elv_conn

    def current_elv_cat_gen(self) -> int:
        elv_row = self._elv_conn.execute(
            "SELECT elv_generation FROM elv_edition_ledger WHERE elv_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(elv_row[0]) if elv_row else 1

    def list_elv_items(self) -> List[FaultManualCatalogItem]:
        elv_rows = self._elv_conn.execute(
            "SELECT fault_id, fault_title, drive_series, fault_code, fault_tags_json, inverter_temp_c, "
            "elv_base_score, fault_exp_pos, fault_is_new, elv_win_start, elv_win_end, fault_meta_json "
            "FROM elv_active_faults ORDER BY fault_id ASC"
        ).fetchall()
        return [
            FaultManualCatalogItem(
                fault_id=r[0],
                fault_title=r[1],
                drive_series=r[2],
                fault_code=r[3],
                elv_tags=tuple(json.loads(r[4])),
                inverter_temp_c=float(r[5]),
                elv_base_score=float(r[6]),
                fault_exp_pos=int(r[7]),
                fault_is_new=bool(r[8]),
                elv_win_start=r[9],
                elv_win_end=r[10],
                elv_meta=json.loads(r[11]),
            )
            for r in elv_rows
        ]

    def stage_elv_batch(self, elv_batch_id: str, elv_rows: Sequence[Dict[str, Any]], elv_at: str) -> FaultManualStageSummary:
        elv_bid = elv_batch_id.strip()
        if not elv_bid:
            raise ValueError("ELV_EMPTY_BATCH_ID")
        elv_ok, elv_bad = elv_validate_stage_rows(elv_rows)
        with self._elv_conn:
            self._elv_conn.execute("DELETE FROM elv_staged_faults WHERE elv_batch_id = ?", (elv_bid,))
            for fault_entry in elv_ok:
                self._elv_conn.execute(
                    "INSERT INTO elv_staged_faults (elv_batch_id, fault_id, elv_snapshot_json, elv_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (elv_bid, fault_entry.fault_id, json.dumps(fault_entry.serialize_elv_item(), ensure_ascii=False), elv_at),
                )
        return FaultManualStageSummary(elv_batch_id=elv_bid, elv_accepted_n=len(elv_ok), elv_rejected_rows=tuple(elv_bad))

    def _save_elv_snapshot(self, elv_gen: int, elv_act: str, elv_at: str) -> FaultManualEditionRecord:
        elv_cur = self.list_elv_items()
        elv_blob = elv_serialize_catalog(elv_cur)
        self._elv_conn.execute(
            "INSERT OR REPLACE INTO elv_catalog_snapshots (elv_generation, elv_source_action, elv_updated_at, elv_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (elv_gen, elv_act, elv_at, elv_blob),
        )
        return FaultManualEditionRecord(elv_generation=elv_gen, elv_item_n=len(elv_cur), elv_source_action=elv_act, elv_pub_at=elv_at)

    def _upsert_elv_row(self, fault_entry: FaultManualCatalogItem) -> None:
        self._elv_conn.execute(
            "INSERT INTO elv_active_faults "
            "(fault_id, fault_title, drive_series, fault_code, fault_tags_json, inverter_temp_c, "
            "elv_base_score, fault_exp_pos, fault_is_new, elv_win_start, elv_win_end, fault_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(fault_id) DO UPDATE SET "
            "fault_title=excluded.fault_title, drive_series=excluded.drive_series, fault_code=excluded.fault_code, "
            "fault_tags_json=excluded.fault_tags_json, inverter_temp_c=excluded.inverter_temp_c, "
            "elv_base_score=excluded.elv_base_score, fault_exp_pos=excluded.fault_exp_pos, "
            "fault_is_new=excluded.fault_is_new, elv_win_start=excluded.elv_win_start, "
            "elv_win_end=excluded.elv_win_end, fault_meta_json=excluded.fault_meta_json",
            (
                fault_entry.fault_id,
                fault_entry.fault_title,
                fault_entry.drive_series,
                fault_entry.fault_code,
                json.dumps(list(fault_entry.elv_tags), ensure_ascii=False),
                fault_entry.inverter_temp_c,
                fault_entry.elv_base_score,
                fault_entry.fault_exp_pos,
                1 if fault_entry.fault_is_new else 0,
                fault_entry.elv_win_start,
                fault_entry.elv_win_end,
                json.dumps(fault_entry.elv_meta, ensure_ascii=False),
            ),
        )

    def publish_elv_batch(self, elv_batch_id: str, elv_exp_gen: int, elv_at: str) -> FaultManualEditionRecord:
        elv_live = self.current_elv_cat_gen()
        if int(elv_exp_gen) != elv_live:
            raise FaultManualCatalogConflictError(f"ELV_STALE_GENERATION: expected={elv_exp_gen} live={elv_live}")
        elv_staged = self._elv_conn.execute(
            "SELECT elv_snapshot_json FROM elv_staged_faults WHERE elv_batch_id = ? ORDER BY fault_id ASC",
            (elv_batch_id,),
        ).fetchall()
        if not elv_staged:
            raise ValueError(f"ELV_EMPTY_STAGE_BATCH: {elv_batch_id}")
        with self._elv_conn:
            elv_has = self._elv_conn.execute("SELECT 1 FROM elv_catalog_snapshots WHERE elv_generation = ?", (elv_live,)).fetchone()
            if elv_has is None:
                self._save_elv_snapshot(elv_live, "baseline", elv_at)
            for (elv_pstr,) in elv_staged:
                fault_entry = elv_deserialize_catalog("[" + elv_pstr + "]")[0]
                self._upsert_elv_row(fault_entry)
            self._elv_conn.execute("DELETE FROM elv_staged_faults WHERE elv_batch_id = ?", (elv_batch_id,))
            elv_next = elv_live + 1
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = ?, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_next, elv_at, "catalog"),
            )
            return self._save_elv_snapshot(elv_next, f"publish:{elv_batch_id}", elv_at)

    def restore_elv_generation(self, elv_target_gen: int, elv_exp_gen: int, elv_at: str) -> FaultManualEditionRecord:
        elv_live = self.current_elv_cat_gen()
        if int(elv_exp_gen) != elv_live:
            raise FaultManualCatalogConflictError(f"ELV_STALE_GENERATION: expected={elv_exp_gen} live={elv_live}")
        elv_snap = self._elv_conn.execute(
            "SELECT elv_snapshot_json FROM elv_catalog_snapshots WHERE elv_generation = ?",
            (int(elv_target_gen),),
        ).fetchone()
        if elv_snap is None:
            raise ValueError(f"ELV_UNKNOWN_SNAPSHOT: {elv_target_gen}")
        fault_entries = elv_deserialize_catalog(elv_snap[0])
        with self._elv_conn:
            self._elv_conn.execute("DELETE FROM elv_active_faults")
            for fault_entry in fault_entries:
                self._upsert_elv_row(fault_entry)
            elv_next = elv_live + 1
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = ?, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_next, elv_at, "catalog"),
            )
            return self._save_elv_snapshot(elv_next, f"restore:{elv_target_gen}", elv_at)
