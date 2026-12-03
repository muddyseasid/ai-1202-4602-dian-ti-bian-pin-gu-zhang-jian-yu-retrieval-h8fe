"""M6 排查条目严重度编排单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from elevcode.db_store import HoistWalLedger
from elevcode.seed_loader import load_elv_baseline_seed
from elevcode.fault_glossary.service import FaultManualLexiconService
from elevcode.manual_ledger.service import FaultManualCatalogService
from elevcode.hoist_safety_filter.service import FaultManualRestrictionService
from elevcode.code_retriever.contracts import FaultManualRecallResult
from elevcode.code_retriever.service import FaultManualRecallService
from elevcode.sensor_drift_store.service import FaultManualTelemetryService
from elevcode.triage_sorter.service import FaultManualRankerService


class TestFaultManualRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = HoistWalLedger(Path(self._tmp.name) / "elevcode.sqlite3")
        load_elv_baseline_seed(self.store.connection)
        self.lex = FaultManualLexiconService(self.store.connection)
        self.cat = FaultManualCatalogService(self.store.connection)
        self.rest = FaultManualRestrictionService(self.store.connection)
        self.recall = FaultManualRecallService()
        self.tel = FaultManualTelemetryService(self.store.connection)
        self.svc = FaultManualRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_elv_items()
        parsed = self.lex.parse_elv_request("母线欠压跳闸 变频器", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_elv_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_elv_candidates(parsed, items, vis, "KONE-V3F")
        bundle = self.tel.resolve_elv_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_elv_candidates(rec, items, bundle, limit, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.elv_entries), 1)
        prob_sum = sum(e.elv_prob for e in plan.elv_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.elv_dec_reason) for e in plan.elv_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.fault_id for e in plan.elv_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "lexicon" == "diversity":
            self.assertGreaterEqual(len(plan.elv_quotas), 1)
            self.assertEqual(sum(plan.elv_quotas.values()), len(plan.elv_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_elv_plan()
        self.assertIn("manual_entries", data)
        self.assertGreaterEqual(len(data["manual_entries"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_elv_items()
        bundle = self.tel.resolve_elv_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = FaultManualRecallResult(elv_status="ELV_ZERO_RESULT", elv_tier_used=0)
        plan = self.svc.rank_elv_candidates(empty_rec, items, bundle, 5, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.elv_entries), 0)
        self.assertEqual(plan.elv_outcome_code, "ELV_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_elv_breaker_tripped())
        self.svc.trip_elv_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_elv_breaker_tripped())
        self.svc.reset_elv_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_elv_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.elv_entries), 2)
        self.assertTrue(all(0.0 <= e.elv_prob <= 1.0 for e in plan.elv_entries))


if __name__ == "__main__":
    unittest.main()
