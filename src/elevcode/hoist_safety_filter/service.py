import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.hoist_safety_filter.contracts import (
    FaultManualAccessGrant,
    FaultManualRestrictionRule,
    FaultManualVisibilitySnapshot,
)
from elevcode.hoist_safety_filter.interlock_policy import elv_evaluate_visibility


class FaultManualRestrictionService:
    def __init__(self, elv_conn: sqlite3.Connection) -> None:
        self._elv_conn = elv_conn

    def current_elv_rest_gen(self) -> int:
        elv_row = self._elv_conn.execute(
            "SELECT elv_generation FROM elv_edition_ledger WHERE elv_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(elv_row[0]) if elv_row else 1

    def list_elv_restrictions(self) -> List[FaultManualRestrictionRule]:
        elv_rows = self._elv_conn.execute(
            "SELECT fault_id, elv_block_reason, elv_win_start, elv_win_end, elv_is_blocked "
            "FROM elv_restriction_rules ORDER BY fault_id ASC, elv_win_start ASC"
        ).fetchall()
        return [
            FaultManualRestrictionRule(
                fault_id=r[0],
                elv_block_reason=r[1],
                elv_win_start=r[2],
                elv_win_end=r[3],
                elv_is_blocked=bool(r[4]),
            )
            for r in elv_rows
        ]

    def set_elv_restriction(self, elv_payload: Dict[str, Any], elv_at: str) -> Dict[str, Any]:
        elv_tid = str(elv_payload.get("fault_id", elv_payload.get("item_id", ""))).strip()
        elv_rc = str(elv_payload.get("reason", elv_payload.get("reason_code", "ELV_MANUAL_HOLD"))).strip()
        elv_ws = str(elv_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        elv_we = str(elv_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        elv_sp = bool(elv_payload.get("suspended", True))
        if not elv_tid or elv_we <= elv_ws:
            raise ValueError("ELV_INVALID_RESTRICTION")
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT INTO elv_restriction_rules (fault_id, elv_block_reason, elv_win_start, elv_win_end, elv_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(fault_id, elv_win_start) DO UPDATE SET "
                "elv_block_reason=excluded.elv_block_reason, elv_win_end=excluded.elv_win_end, elv_is_blocked=excluded.elv_is_blocked",
                (elv_tid, elv_rc, elv_ws, elv_we, 1 if elv_sp else 0),
            )
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = elv_generation + 1, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_at, "restriction"),
            )
        return {"fault_id": elv_tid, "suspended": elv_sp, "restriction_generation": self.current_elv_rest_gen()}

    def upsert_elv_grant(self, elv_payload: Dict[str, Any], elv_at: str) -> Dict[str, Any]:
        elv_uid = str(elv_payload.get("user_id", "")).strip()
        elv_ten = str(elv_payload.get("tenant", "")).strip()
        elv_rol = str(elv_payload.get("role", "")).strip()
        elv_ws = str(elv_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        elv_we = str(elv_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        elv_rev = bool(elv_payload.get("revoked", False))
        if not elv_uid or elv_we <= elv_ws:
            raise ValueError("ELV_INVALID_GRANT")
        elv_k = f"elv_grant:{elv_uid}"
        elv_doc = json.dumps(
            {"user_id": elv_uid, "tenant": elv_ten, "role": elv_rol, "win_start": elv_ws, "win_end": elv_we, "revoked": elv_rev},
            ensure_ascii=False,
        )
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(elv_state_key) DO UPDATE SET elv_state_json=excluded.elv_state_json, elv_updated_at=excluded.elv_updated_at",
                (elv_k, elv_doc, elv_at),
            )
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = elv_generation + 1, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_at, "restriction"),
            )
        return {"user_id": elv_uid, "revoked": elv_rev, "restriction_generation": self.current_elv_rest_gen()}

    def get_elv_grant(self, elv_uid: Optional[str]) -> Optional[FaultManualAccessGrant]:
        if not elv_uid:
            return None
        elv_row = self._elv_conn.execute(
            "SELECT elv_state_json FROM elv_runtime_state WHERE elv_state_key = ?",
            (f"elv_grant:{elv_uid}",),
        ).fetchone()
        if elv_row is None:
            return None
        elv_d = json.loads(elv_row[0])
        return FaultManualAccessGrant(
            elv_user_id=str(elv_d["user_id"]),
            elv_tenant=str(elv_d["tenant"]),
            elv_role=str(elv_d["role"]),
            elv_win_start=str(elv_d["win_start"]),
            elv_win_end=str(elv_d["win_end"]),
            elv_revoked=bool(elv_d["revoked"]),
        )

    def evaluate_elv_items(
        self,
        fault_entries: Sequence[FaultManualCatalogItem],
        elv_at: str,
        elv_uid: Optional[str] = None,
    ) -> FaultManualVisibilitySnapshot:
        elv_gr = self.get_elv_grant(elv_uid)
        elv_vids, elv_blk, elv_am, elv_mr = elv_evaluate_visibility(
            fault_entries, self.list_elv_restrictions(), elv_at, elv_grant=elv_gr
        )
        return FaultManualVisibilitySnapshot(
            elv_rest_gen=self.current_elv_rest_gen(),
            elv_visible_ids=tuple(elv_vids),
            elv_blocked=tuple(elv_blk),
            elv_all_masked=elv_am,
            elv_mask_reason=elv_mr,
        )
