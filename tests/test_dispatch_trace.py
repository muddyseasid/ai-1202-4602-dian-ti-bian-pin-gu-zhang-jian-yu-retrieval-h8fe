"""M7 派修回执与版本失效单元测试（覆盖 TRAP-26 / TRAP-35 / TRAP-53）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from elevcode.db_store import HoistWalLedger
from elevcode.seed_loader import load_elv_baseline_seed
from elevcode.fault_glossary.service import FaultManualLexiconService
from elevcode.manual_ledger.service import FaultManualCatalogService
from elevcode.hoist_safety_filter.service import FaultManualRestrictionService
from elevcode.code_retriever.service import FaultManualRecallService
from elevcode.sensor_drift_store.service import FaultManualTelemetryService
from elevcode.triage_sorter.service import FaultManualRankerService
from elevcode.dispatch_trace.service import FaultManualAuditService, FaultManualStaleReceiptError


class TestFaultManualAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "elevcode.sqlite3"
        self.store = HoistWalLedger(self.db_path)
        load_elv_baseline_seed(self.store.connection)
        self.lex = FaultManualLexiconService(self.store.connection)
        self.cat = FaultManualCatalogService(self.store.connection)
        self.rest = FaultManualRestrictionService(self.store.connection)
        self.recall = FaultManualRecallService()
        self.tel = FaultManualTelemetryService(self.store.connection)
        self.ranker = FaultManualRankerService(self.store.connection)
        self.svc = FaultManualAuditService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _issue_sample(self, export_path: Path | None = None):
        items = self.cat.list_elv_items()
        parsed = self.lex.parse_elv_request("母线欠压跳闸 变频器", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_elv_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_elv_candidates(parsed, items, vis, "KONE-V3F")
        bundle = self.tel.resolve_elv_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.ranker.rank_elv_candidates(rec, items, bundle, 5, "subj-audit", "layer_a", "2026-12-02T10:00:00Z")
        return self.svc.issue_elv_receipt(
            parsed, vis, plan, self.cat.current_elv_cat_gen(), bundle.elv_tel_gen, "2026-12-02T10:00:00Z", export_path
        )

    def test_atomic_receipt_export_and_reload(self) -> None:
        """TRAP-26: 原子 JSON 导出回执且重建数据库连接后可完整回读。"""
        out_file = Path(self._tmp.name) / "receipt_export.json"
        slip = self._issue_sample(export_path=out_file)
        self.assertTrue(out_file.is_file())
        exported = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(exported["receipt_id"], slip.elv_receipt_id)
        reopened = HoistWalLedger(self.db_path)
        try:
            reloaded = FaultManualAuditService(reopened.connection).load_elv_receipt(slip.elv_receipt_id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.elv_edition_digest, slip.elv_edition_digest)
        finally:
            reopened.close()

    def test_stale_receipt_rejected_after_mutation(self) -> None:
        """TRAP-35: 词典改判回执采用的故障码后，沿用旧回执提交反馈立即触发陈旧异常。"""
        slip = self._issue_sample()
        self.lex.upsert_elv_rule(
            {
                "rule_id": "L-MUT-01",
                "source": "母线欠压跳闸",
                "canonical": "E012 主回路接触器粘连",
                "priority": 30,
                "equiv_group": "grp-mut",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_elv_receipt(slip.elv_receipt_id)
        self.assertFalse(chk.elv_valid)
        self.assertIn("lexicon", chk.elv_mismatched)
        with self.assertRaises(FaultManualStaleReceiptError):
            self.svc.submit_elv_feedback(slip.elv_receipt_id, "stale-note", "2026-12-02T10:35:00Z")

    def test_unrelated_lexicon_update_keeps_receipt_valid(self) -> None:
        """词典新增未采用词条只推进世代，不使采用旧故障码的回执失效。"""
        slip = self._issue_sample()
        self.lex.upsert_elv_rule(
            {
                "rule_id": "L-UNREL-01",
                "source": "无关新增简语",
                "canonical": "无关标准词条",
                "priority": 12,
                "equiv_group": "grp-unrel",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_elv_receipt(slip.elv_receipt_id)
        self.assertTrue(chk.elv_valid)
        self.assertNotIn("lexicon", chk.elv_mismatched)
        res = self.svc.submit_elv_feedback(slip.elv_receipt_id, "confirm_ok", "2026-12-02T10:35:00Z")
        self.assertTrue(res["accepted"])

    def test_edition_vector_propagation(self) -> None:
        """TRAP-53: 限制项更新推进 restriction 世代并反映在四维版本向量中。"""
        ed0 = self.svc.read_elv_editions()
        self.rest.set_elv_restriction(
            {
                "item_id": "ELV-201",
                "reason": "ELV_PROP_TEST",
                "win_start": "2026-05-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:20:00Z",
        )
        ed1 = self.svc.read_elv_editions()
        self.assertEqual(ed1.elv_res_g, ed0.elv_res_g + 1)

    def test_feedback_accepted_on_live_receipt(self) -> None:
        slip = self._issue_sample()
        res = self.svc.submit_elv_feedback(slip.elv_receipt_id, "confirm_ok", "2026-12-02T10:05:00Z")
        self.assertTrue(res["accepted"])
        self.assertEqual(res["feedback_count"], 1)

    def test_missing_receipt_returns_not_found(self) -> None:
        chk = self.svc.verify_elv_receipt("DSP-MISSING-000")
        self.assertFalse(chk.elv_valid)
        self.assertEqual(chk.elv_block_reason, "ELV_RECEIPT_NOT_FOUND")

    def test_receipt_digest_deterministic(self) -> None:
        s1 = self._issue_sample()
        s2 = self._issue_sample()
        self.assertEqual(s1.elv_edition_digest, s2.elv_edition_digest)
        self.assertEqual(s1.elv_receipt_id, s2.elv_receipt_id)


if __name__ == "__main__":
    unittest.main()
