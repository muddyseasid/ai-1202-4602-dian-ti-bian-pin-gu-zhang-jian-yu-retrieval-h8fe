"""M1 故障简语规范与偏移单元测试（覆盖 TRAP-22 / TRAP-25 / TRAP-54）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from elevcode.db_store import HoistWalLedger
from elevcode.seed_loader import load_elv_baseline_seed
from elevcode.fault_glossary.service import FaultManualLexiconService


class TestFaultManualLexicon(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = HoistWalLedger(Path(self._tmp.name) / "elevcode.sqlite3")
        load_elv_baseline_seed(self.store.connection)
        self.svc = FaultManualLexiconService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_unicode_nfkc_preserves_char_spans(self) -> None:
        """TRAP-25: 含全角与组合音标输入在规范化匹配后仍保留原文字符跨度。"""
        parsed = self.svc.parse_elv_request("Ｅ０４１́ 母线欠压跳闸", "2026-12-02T10:00:00Z")
        self.assertGreaterEqual(len(parsed.elv_spans), 1)
        for sp in parsed.elv_spans:
            self.assertGreaterEqual(sp.elv_orig_start, 0)
            self.assertLessEqual(sp.elv_orig_end, len(parsed.fault_query))
            self.assertGreater(sp.elv_orig_end, sp.elv_orig_start)
        self.assertEqual(parsed.elv_lex_gen, self.svc.current_elv_lex_gen())

    def test_equivalence_and_overlap_detection(self) -> None:
        """TRAP-22: 对称等价组归并并检出重叠窗口映射冲突。"""
        before = self.svc.current_elv_lex_gen()
        res = self.svc.upsert_elv_rule(
            {
                "rule_id": "L-CONFLICT-99",
                "source": "母线欠压跳闸",
                "canonical": "E041 直流母线欠压保护修订版",
                "priority": 35,
                "equiv_group": "err-e041",
                "eff_start": "2026-06-01T00:00:00Z",
                "eff_end": "2026-12-31T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        self.assertEqual(res["lexicon_generation"], before + 1)
        self.assertGreaterEqual(res["overlap_count"], 1)
        parsed = self.svc.parse_elv_request("母线欠压跳闸 变频器", "2026-12-02T10:35:00Z")
        self.assertTrue(len(parsed.elv_overlaps) >= 1)
        self.assertTrue(len(parsed.elv_equiv_map) >= 1)

    def test_dirty_query_graceful_degradation(self) -> None:
        """TRAP-54: 空白与符号噪音查询优雅退化而不抛未捕获异常。"""
        parsed = self.svc.parse_elv_request("   \t\n   ", "2026-12-02T10:00:00Z")
        data = parsed.serialize_elv_query()
        self.assertEqual(data["expanded_terms"], [])
        self.assertEqual(data["spans"], [])

    def test_upsert_rule_increments_lexicon_generation(self) -> None:
        g0 = self.svc.current_elv_lex_gen()
        out = self.svc.upsert_elv_rule(
            {
                "rule_id": "L-EXTRA-01",
                "source": "新增业务别名",
                "canonical": "标准替代词条",
                "priority": 18,
                "equiv_group": "grp-extra",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:40:00Z",
        )
        self.assertEqual(out["lexicon_generation"], g0 + 1)
        self.assertEqual(self.svc.current_elv_lex_gen(), g0 + 1)

    def test_expired_rule_not_applied(self) -> None:
        self.svc.upsert_elv_rule(
            {
                "rule_id": "L-EXPIRED-01",
                "source": "旧季临时缩写",
                "canonical": "已作废标准名",
                "priority": 50,
                "equiv_group": "grp-old",
                "eff_start": "2025-01-01T00:00:00Z",
                "eff_end": "2025-12-31T00:00:00Z",
            },
            "2026-12-02T10:00:00Z",
        )
        parsed = self.svc.parse_elv_request("旧季临时缩写", "2026-12-02T10:00:00Z")
        self.assertNotIn("已作废标准名", parsed.elv_terms)

    def test_dialog_history_carryover(self) -> None:
        parsed = self.svc.parse_elv_request(
            "确认细则",
            "2026-12-02T10:00:00Z",
            ["母线欠压跳闸 变频器"],
        )
        self.assertTrue(len(parsed.elv_terms) >= 1)
        with self.assertRaises(ValueError):
            self.svc.upsert_elv_rule(
                {"rule_id": "L-BAD", "source": "a", "canonical": "b", "eff_start": "2026-12-01T00:00:00Z", "eff_end": "2026-11-01T00:00:00Z"},
                "2026-12-02T10:00:00Z",
            )

    def test_pronoun_carryover_recalls_from_prior_turn(self) -> None:
        """指代性短句"还是那个…"由前一轮口述补足召回词条。"""
        parsed = self.svc.parse_elv_request(
            "还是那个保护",
            "2026-12-02T10:00:00Z",
            ["母线欠压跳闸 变频器"],
        )
        self.assertIn("母线欠压跳闸", parsed.elv_carryover)
        self.assertIn("变频器", parsed.elv_carryover)
        self.assertIn("母线欠压跳闸", parsed.elv_terms)

    def test_mixed_history_picks_single_relevant_turn(self) -> None:
        """混讲多种故障时，只补充与当前口述最相关的一条历史，避免错召回他故障。"""
        parsed = self.svc.parse_elv_request(
            "母线欠压跳闸 变频器",
            "2026-12-02T10:00:00Z",
            ["门锁抖动急停 厅门安全回路", "溜梯编码器丢脉"],
        )
        self.assertEqual(parsed.elv_carryover, ())
        self.assertNotIn("厅门安全回路瞬断", parsed.elv_terms)
        self.assertNotIn("旋转编码器断线检出", parsed.elv_terms)

    def test_exclusion_withdraws_old_lead(self) -> None:
        """改口排除门锁抖动后，由旧线索单独召回的手册退出候选。"""
        parsed = self.svc.parse_elv_request(
            "排除门锁抖动急停，母线欠压跳闸",
            "2026-12-02T10:00:00Z",
            ["门锁抖动急停 厅门安全回路"],
        )
        self.assertIn("门锁抖动急停", parsed.elv_excluded)
        self.assertIn("厅门安全回路瞬断", parsed.elv_excluded)
        self.assertEqual(parsed.elv_carryover, ())
        self.assertNotIn("厅门安全回路瞬断", parsed.elv_terms)
        self.assertNotIn("厅门安全回路", parsed.elv_terms)

    def test_unicode_hit_span_circles_matched_surface(self) -> None:
        """带音标的全角简语能命中规则，且跨度精确圈住原话中的命中字。"""
        raw = "Ｅ０４１́ 母线欠压跳闸"
        parsed = self.svc.parse_elv_request(raw, "2026-12-02T10:00:00Z")
        hit_spans = [sp for sp in parsed.elv_spans if sp.elv_rule_id == "E-01"]
        self.assertEqual(len(hit_spans), 1)
        sp = hit_spans[0]
        self.assertEqual(raw[sp.elv_orig_start:sp.elv_orig_end], "母线欠压跳闸")
        self.assertEqual(sp.elv_normalized, "母线欠压跳闸")
        self.assertIn("母线欠压跳闸", parsed.elv_lex_bind)


if __name__ == "__main__":
    unittest.main()
