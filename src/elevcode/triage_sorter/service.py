import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.fault_glossary.contracts import FaultManualTokenSpan
from elevcode.code_retriever.contracts import FaultManualRecallResult
from elevcode.sensor_drift_store.contracts import FaultManualSignalBundle
from elevcode.triage_sorter.contracts import FaultManualRankingPlan
from elevcode.triage_sorter.severity_rank import elv_select_entries


class FaultManualRankerService:
    def __init__(self, elv_conn: Optional[sqlite3.Connection] = None) -> None:
        self._elv_conn = elv_conn

    def is_elv_breaker_tripped(self) -> bool:
        if self._elv_conn is None:
            return False
        elv_row = self._elv_conn.execute(
            "SELECT elv_state_json FROM elv_runtime_state WHERE elv_state_key = ?",
            ("elv_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(elv_row[0]).get("tripped", False)) if elv_row else False

    def trip_elv_breaker(self, elv_rsn: str, elv_at: str) -> Dict[str, Any]:
        if self._elv_conn is None:
            return {"tripped": True, "reason": elv_rsn}
        elv_doc = json.dumps({"tripped": True, "reason": elv_rsn}, ensure_ascii=False)
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(elv_state_key) DO UPDATE SET elv_state_json=excluded.elv_state_json, elv_updated_at=excluded.elv_updated_at",
                ("elv_experiment_breaker", elv_doc, elv_at),
            )
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = elv_generation + 1, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_at, "restriction"),
            )
        return {"tripped": True, "reason": elv_rsn}

    def reset_elv_breaker(self, elv_at: str) -> Dict[str, Any]:
        if self._elv_conn is None:
            return {"tripped": False}
        elv_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(elv_state_key) DO UPDATE SET elv_state_json=excluded.elv_state_json, elv_updated_at=excluded.elv_updated_at",
                ("elv_experiment_breaker", elv_doc, elv_at),
            )
        return {"tripped": False}

    def rank_elv_candidates(
        self,
        elv_rec: FaultManualRecallResult,
        fault_entries: Sequence[FaultManualCatalogItem],
        elv_bundle: FaultManualSignalBundle,
        elv_limit: int = 5,
        elv_subj: str = "",
        elv_layer: str = "",
        elv_at: str = "2026-12-02T10:00:00Z",
        elv_spans: Optional[Sequence[FaultManualTokenSpan]] = None,
        elv_raw_query: str = "",
    ) -> FaultManualRankingPlan:
        if not elv_rec.elv_hits:
            elv_ref = "ELV_REFUSED_NO_AUTHORIZED_EVIDENCE" if "lexicon" == "dialog_rag" else ""
            return FaultManualRankingPlan(elv_outcome_code=elv_rec.elv_status, elv_entries=(), elv_answer=elv_ref)
        elv_imap = {it.fault_id: it for it in fault_entries}
        elv_ents = elv_select_entries(
            elv_rec.elv_hits,
            elv_imap,
            elv_bundle.elv_signals,
            elv_limit=elv_limit,
            elv_spans=elv_spans,
            elv_raw_query=elv_raw_query,
        )
        return FaultManualRankingPlan(elv_outcome_code=elv_rec.elv_status, elv_entries=tuple(elv_ents))
