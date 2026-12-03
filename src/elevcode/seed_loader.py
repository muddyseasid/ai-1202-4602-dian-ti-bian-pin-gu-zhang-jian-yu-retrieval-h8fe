"""电梯变频故障简语检索基线样例数据与脏场景数据装载器。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_ELV_SEED_REL = Path("sample_data/baseline_seed.json")
DEFAULT_ELV_DIRTY_REL = Path("sample_data/dirty_scenario.json")


def locate_elv_asset(rel_path: Path) -> Path:
    """从当前工作目录或包上级目录定位样例 JSON 文件。"""
    if rel_path.is_file():
        return rel_path
    pkg_root = Path(__file__).resolve().parents[2]
    candidate = pkg_root / rel_path
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"ELV_ASSET_NOT_FOUND:{rel_path}")


def load_elv_dirty_bundle(path: Optional[Path] = None) -> Dict[str, Any]:
    """读取脏数据演练包（含脏查询、零结果查询与含坏行的暂存批次）。"""
    target = Path(path) if path is not None else locate_elv_asset(DEFAULT_ELV_DIRTY_REL)
    return json.loads(target.read_text(encoding="utf-8"))


def _seed_elv_is_populated(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(1) FROM elv_active_faults").fetchone()
    return bool(row and int(row[0]) > 0)


def load_elv_baseline_seed(
    conn: sqlite3.Connection,
    seed_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """幂等装载电梯变频故障简语检索基线词典、主目录、限制项、授权与遥测读数。"""
    if _seed_elv_is_populated(conn) and not force:
        cat_cnt = int(conn.execute("SELECT COUNT(1) FROM elv_active_faults").fetchone()[0])
        return {"seeded": False, "reason": "already_populated", "faults_count": cat_cnt}

    target = Path(seed_path) if seed_path is not None else locate_elv_asset(DEFAULT_ELV_SEED_REL)
    payload = json.loads(target.read_text(encoding="utf-8"))
    init_at = str(payload.get("seeded_at", "2026-12-01T00:00:00Z"))

    with conn:
        if force:
            for tbl in (
                "elv_lexicon_rules",
                "elv_active_faults",
                "elv_staged_faults",
                "elv_catalog_snapshots",
                "elv_restriction_rules",
                "elv_telemetry_feed",
                "elv_issued_receipts",
                "elv_runtime_state",
            ):
                conn.execute(f"DELETE FROM {tbl}")
            for slot in ("lexicon", "catalog", "restriction", "telemetry"):
                conn.execute(
                    "INSERT OR REPLACE INTO elv_edition_ledger (elv_domain_slot, elv_generation, elv_updated_at) VALUES (?, ?, ?)",
                    (slot, 1, init_at),
                )

        for rule in payload.get("lexicon", []):
            conn.execute(
                "INSERT OR REPLACE INTO elv_lexicon_rules "
                "(elv_rule_id, elv_alias_src, elv_canon_dst, elv_rule_prio, elv_equiv_grp, elv_eff_start, elv_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(rule["rule_id"]),
                    str(rule["source"]),
                    str(rule["canonical"]),
                    int(rule.get("priority", 10)),
                    str(rule.get("equiv_group", "")),
                    str(rule.get("eff_start", "2026-01-01T00:00:00Z")),
                    str(rule.get("eff_end", "2027-01-01T00:00:00Z")),
                ),
            )

        snapshot_items = []
        for row in payload.get("items", []):
            extra = dict(row.get("extra_meta", {}))
            tags = list(row.get("tags", []))
            conn.execute(
                "INSERT OR REPLACE INTO elv_active_faults "
                "(fault_id, fault_title, drive_series, fault_code, fault_tags_json, inverter_temp_c, "
                "elv_base_score, fault_exp_pos, fault_is_new, elv_win_start, elv_win_end, fault_meta_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(row["item_id"]),
                    str(row["title"]),
                    str(row["zone"]),
                    str(row["code"]),
                    json.dumps(tags, ensure_ascii=False),
                    float(row["base_metric"]),
                    float(row["base_score"]),
                    int(row.get("exposure_pos", 1)),
                    1 if row.get("is_new", False) else 0,
                    str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    json.dumps(extra, ensure_ascii=False),
                ),
            )
            snapshot_items.append(
                {
                    "fault_id": str(row["item_id"]),
                    "title": str(row["title"]),
                    "drive_series": str(row["zone"]),
                    "spec_code": str(row["code"]),
                    "tags": tags,
                    "inverter_temp_c": float(row["base_metric"]),
                    "elv_base_score": float(row["base_score"]),
                    "exposure_pos": int(row.get("exposure_pos", 1)),
                    "is_new": bool(row.get("is_new", False)),
                    "window_start": str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    "window_end": str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    "extra_meta": extra,
                }
            )

        conn.execute(
            "INSERT OR REPLACE INTO elv_catalog_snapshots (elv_generation, elv_source_action, elv_updated_at, elv_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (1, "seed_baseline", init_at, json.dumps(snapshot_items, ensure_ascii=False)),
        )

        for rest in payload.get("restrictions", []):
            conn.execute(
                "INSERT OR REPLACE INTO elv_restriction_rules "
                "(fault_id, elv_block_reason, elv_win_start, elv_win_end, elv_is_blocked) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    str(rest["item_id"]),
                    str(rest.get("reason", "ELV_HOLD")),
                    str(rest.get("win_start", "2026-01-01T00:00:00Z")),
                    str(rest.get("win_end", "2027-01-01T00:00:00Z")),
                    1 if rest.get("suspended", True) else 0,
                ),
            )

        for grant in payload.get("grants", []):
            uid = str(grant["user_id"]).strip()
            if uid:
                conn.execute(
                    "INSERT OR REPLACE INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) "
                    "VALUES (?, ?, ?)",
                    (f"elv_grant:{uid}", json.dumps(grant, ensure_ascii=False), init_at),
                )

        for pt in payload.get("telemetry", []):
            conn.execute(
                "INSERT INTO elv_telemetry_feed "
                "(fault_id, elv_obs_val, elv_obs_unit, elv_schema_ver, elv_sampled_at, elv_arrived_at, "
                "elv_exp_arm, elv_arm_impr, elv_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(pt["item_id"]),
                    float(pt["value"]),
                    str(pt.get("unit", "degC")),
                    str(pt.get("schema_ver", "v2")),
                    str(pt.get("sampled_at", init_at)),
                    str(pt.get("ingested_at", init_at)),
                    str(pt.get("arm", "")),
                    int(pt.get("exposures", 0)),
                    int(pt.get("failures", 0)),
                ),
            )

        conn.execute(
            "INSERT OR REPLACE INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) VALUES (?, ?, ?)",
            ("elv_telemetry_schema", "v2", init_at),
        )

    return {
        "seeded": True,
        "lexicon_count": len(payload.get("lexicon", [])),
        "faults_count": len(payload.get("items", [])),
        "restriction_count": len(payload.get("restrictions", [])),
        "telemetry_count": len(payload.get("telemetry", [])),
        "grant_count": len(payload.get("grants", [])),
    }
