"""电梯变频故障简语检索主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from elevcode.db_store import HoistWalLedger
from elevcode.fault_glossary.service import FaultManualLexiconService
from elevcode.manual_ledger.service import FaultManualCatalogConflictError, FaultManualCatalogService
from elevcode.hoist_safety_filter.service import FaultManualRestrictionService
from elevcode.code_retriever.service import FaultManualRecallService
from elevcode.sensor_drift_store.service import FaultManualTelemetryService
from elevcode.triage_sorter.service import FaultManualRankerService
from elevcode.dispatch_trace.service import FaultManualAuditService, FaultManualStaleReceiptError


class FaultTriagePipeline:
    """负责电梯变频故障简语检索的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: HoistWalLedger) -> None:
        self.elv_store = store
        self.elv_lock = threading.RLock()
        conn = store.connection
        self.elv_lexicon = FaultManualLexiconService(conn)
        self.elv_catalog = FaultManualCatalogService(conn)
        self.elv_restriction = FaultManualRestrictionService(conn)
        self.elv_recall = FaultManualRecallService()
        self.elv_telemetry = FaultManualTelemetryService(conn)
        self.elv_ranker = FaultManualRankerService(conn)
        self.elv_audit = FaultManualAuditService(conn)

    def read_elv_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.elv_lock:
            editions = self.elv_audit.read_elv_editions()
            return {
                "service": "elevcode",
                "title": "电梯变频故障简语检索",
                "mode": "lexicon",
                "db_path": str(self.elv_store.elv_db_path),
                "journal_mode": self.elv_store.read_elv_journal_mode(),
                "editions": editions.serialize_elv_editions(),
                "active_schema": self.elv_telemetry.active_elv_schema(),
                "breaker_tripped": self.elv_ranker.is_elv_breaker_tripped(),
                "counts": self.elv_store.fetch_elv_counts(),
            }

    def execute_elv_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.elv_lock:
            parsed = self.elv_lexicon.parse_elv_request(
                query_text,
                at,
                history,
            )
            items = self.elv_catalog.list_elv_items()
            cat_gen = self.elv_catalog.current_elv_cat_gen()
            visibility = self.elv_restriction.evaluate_elv_items(
                items,
                at,
                user_id,
            )
            recall_res = self.elv_recall.retrieve_elv_candidates(
                parsed,
                items,
                visibility,
                zone,
            )
            bundle = self.elv_telemetry.resolve_elv_bundle(items, at)
            plan = self.elv_ranker.rank_elv_candidates(
                recall_res,
                items,
                bundle,
                limit,
                subject_id,
                layer,
                at,
                elv_spans=parsed.elv_spans,
                elv_raw_query=parsed.fault_query,
            )
            slip = self.elv_audit.issue_elv_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.elv_tel_gen,
                at,
                export_receipt_path,
            )
            plan_data = plan.serialize_elv_plan()
            return {
                "service": "elevcode",
                "evaluated_at": at,
                "outcome_code": plan_data["outcome_code"],
                "manual_entries": plan_data["manual_entries"],
                "quota_allocation": plan_data["quota_allocation"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "grounded_answer": plan_data["grounded_answer"],
                "query_analysis": parsed.serialize_elv_query(),
                "visibility": visibility.serialize_elv_visibility(),
                "recall": recall_res.serialize_elv_recall(),
                "telemetry": bundle.serialize_elv_bundle(),
                "receipt": slip.serialize_elv_receipt(),
            }

    def upsert_elv_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_lexicon.upsert_elv_rule(payload, at)

    def list_elv_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.elv_lock:
            return [r.serialize_elv_rule() for r in self.elv_lexicon.list_elv_rules()]

    def stage_elv_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.elv_lock:
            summary = self.elv_catalog.stage_elv_batch(batch_id, rows, at)
            return summary.serialize_elv_stage()

    def publish_elv_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.elv_lock:
            edition = self.elv_catalog.publish_elv_batch(batch_id, expected_generation, at)
            return edition.serialize_elv_edition()

    def restore_elv_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.elv_lock:
            edition = self.elv_catalog.restore_elv_generation(target_generation, expected_generation, at)
            return edition.serialize_elv_edition()

    def list_elv_catalog_items(self) -> List[Dict[str, Any]]:
        with self.elv_lock:
            return [it.serialize_elv_item() for it in self.elv_catalog.list_elv_items()]

    def set_elv_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_restriction.set_elv_restriction(payload, at)

    def upsert_elv_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_restriction.upsert_elv_grant(payload, at)

    def ingest_elv_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_telemetry.ingest_elv_point(payload, at)

    def trip_elv_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_ranker.trip_elv_breaker(reason, at)

    def reset_elv_breaker(self, at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_ranker.reset_elv_breaker(at)

    def verify_elv_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.elv_lock:
            chk = self.elv_audit.verify_elv_receipt(receipt_id)
            return chk.serialize_elv_check()

    def submit_elv_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.elv_lock:
            return self.elv_audit.submit_elv_feedback(receipt_id, note, at)


FaultManualPipelineConflictError = FaultManualCatalogConflictError
FaultManualPipelineStaleReceiptError = FaultManualStaleReceiptError
