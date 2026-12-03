"""M3 梯型安全准入过滤单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from elevcode.db_store import HoistWalLedger
from elevcode.seed_loader import load_elv_baseline_seed
from elevcode.manual_ledger.service import FaultManualCatalogService
from elevcode.hoist_safety_filter.service import FaultManualRestrictionService


class TestFaultManualRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = HoistWalLedger(Path(self._tmp.name) / "elevcode.sqlite3")
        load_elv_baseline_seed(self.store.connection)
        self.cat = FaultManualCatalogService(self.store.connection)
        self.svc = FaultManualRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_elv_restriction(
            {
                "item_id": "ELV-201",
                "reason": "ELV_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_elv_items()
        vis_start = self.svc.evaluate_elv_items(items, "2026-12-02T11:00:00Z", None)
        vis_end = self.svc.evaluate_elv_items(items, "2026-12-02T12:00:00Z", None)
        self.assertNotIn("ELV-201", vis_start.elv_visible_ids)
        self.assertIn("ELV-201", vis_end.elv_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'ELV-206', 'title': 'E041 直流母线欠压保护 预充电阻检查', 'zone': 'KONE-V3F', 'code': 'E041-PRE', 'tags': ['E041', '直流母线欠压保护', '预充电阻', '变频器'], 'base_metric': 52.0, 'base_score': 0.89, 'exposure_pos': 2, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_elv_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_elv_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_elv_restriction(
            {
                "item_id": "ELV-201",
                "reason": "ELV_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_elv_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_elv_items(self.cat.list_elv_items(), "2026-12-02T11:08:00Z", None)
        self.assertNotIn("ELV-201", vis.elv_visible_ids)
        self.assertNotIn("ELV-205", vis.elv_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_elv_rest_gen()
        res = self.svc.set_elv_restriction(
            {
                "item_id": "ELV-201",
                "reason": "ELV_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_elv_restriction(
            {
                "item_id": "ELV-205",
                "reason": "ELV_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_elv_items(self.cat.list_elv_items(), "2026-12-02T10:10:00Z", None)
        self.assertIn("ELV-205", vis.elv_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_elv_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_elv_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_elv_items(self.cat.list_elv_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.elv_all_masked)
        self.assertEqual(len(vis.elv_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_elv_restriction(
                {
                    "item_id": "ELV-201",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
