"""电梯变频故障简语检索 SQLite WAL 持久化存储层。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_ELV_DB_REL = Path("data/elevcode_ledger.sqlite3")
ELV_EDITION_SLOTS: Tuple[str, ...] = ("lexicon", "catalog", "restriction", "telemetry")


def resolve_elv_db_path(explicit_path: Optional[str] = None) -> Path:
    """按参数与环境变量 ELEVCODE_DB_PATH 解析 SQLite 数据库文件路径。"""
    raw_path = explicit_path or os.environ.get("ELEVCODE_DB_PATH", "").strip()
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_ELV_DB_REL


def _build_elv_schema_statements() -> Tuple[str, ...]:
    """构造电梯变频故障简语检索所需的 9 张业务与版本台账表 DDL。"""
    return (
        """
        CREATE TABLE IF NOT EXISTS elv_edition_ledger (
            elv_domain_slot TEXT PRIMARY KEY,
            elv_generation INTEGER NOT NULL,
            elv_updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_lexicon_rules (
            elv_rule_id TEXT PRIMARY KEY,
            elv_alias_src TEXT NOT NULL,
            elv_canon_dst TEXT NOT NULL,
            elv_rule_prio INTEGER NOT NULL,
            elv_equiv_grp TEXT NOT NULL,
            elv_eff_start TEXT NOT NULL,
            elv_eff_end TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_active_faults (
            fault_id TEXT PRIMARY KEY,
            fault_title TEXT NOT NULL,
            drive_series TEXT NOT NULL,
            fault_code TEXT NOT NULL,
            fault_tags_json TEXT NOT NULL,
            inverter_temp_c REAL NOT NULL,
            elv_base_score REAL NOT NULL,
            fault_exp_pos INTEGER NOT NULL,
            fault_is_new INTEGER NOT NULL,
            elv_win_start TEXT NOT NULL,
            elv_win_end TEXT NOT NULL,
            fault_meta_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_staged_faults (
            elv_batch_id TEXT NOT NULL,
            fault_id TEXT NOT NULL,
            elv_snapshot_json TEXT NOT NULL,
            elv_updated_at TEXT NOT NULL,
            PRIMARY KEY (elv_batch_id, fault_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_catalog_snapshots (
            elv_generation INTEGER PRIMARY KEY,
            elv_source_action TEXT NOT NULL,
            elv_updated_at TEXT NOT NULL,
            elv_snapshot_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_restriction_rules (
            fault_id TEXT NOT NULL,
            elv_block_reason TEXT NOT NULL,
            elv_win_start TEXT NOT NULL,
            elv_win_end TEXT NOT NULL,
            elv_is_blocked INTEGER NOT NULL,
            PRIMARY KEY (fault_id, elv_win_start)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_telemetry_feed (
            fault_id TEXT NOT NULL,
            elv_obs_val REAL NOT NULL,
            elv_obs_unit TEXT NOT NULL,
            elv_schema_ver TEXT NOT NULL,
            elv_sampled_at TEXT NOT NULL,
            elv_arrived_at TEXT NOT NULL,
            elv_exp_arm TEXT NOT NULL,
            elv_arm_impr INTEGER NOT NULL,
            elv_arm_fail INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_issued_receipts (
            elv_receipt_id TEXT PRIMARY KEY,
            elv_issued_at TEXT NOT NULL,
            elv_query_text TEXT NOT NULL,
            elv_outcome_code TEXT NOT NULL,
            elv_editions_json TEXT NOT NULL,
            elv_edition_digest TEXT NOT NULL,
            elv_result_ids_json TEXT NOT NULL,
            elv_lex_bind_json TEXT NOT NULL DEFAULT '{}',
            elv_feedback_cnt INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS elv_runtime_state (
            elv_state_key TEXT PRIMARY KEY,
            elv_state_json TEXT NOT NULL,
            elv_updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_elv_tel_item ON elv_telemetry_feed (fault_id, elv_sampled_at)",
        "CREATE INDEX IF NOT EXISTS idx_elv_rest_item ON elv_restriction_rules (fault_id, elv_is_blocked)",
    )


class HoistWalLedger:
    """管理电梯变频故障简语检索的 SQLite WAL 连接、表结构初始化与状态统计。"""

    def __init__(self, db_path: Path) -> None:
        self.elv_db_path = Path(db_path)
        self.elv_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._elv_conn: sqlite3.Connection = sqlite3.connect(
            str(self.elv_db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._elv_conn.execute("PRAGMA journal_mode=WAL")
        self._elv_conn.execute("PRAGMA synchronous=NORMAL")
        self._elv_conn.execute("PRAGMA foreign_keys=ON")
        self._elv_conn.execute("PRAGMA busy_timeout=5000")
        self.initialize_elv_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._elv_conn

    def initialize_elv_schema(self, init_at: str = "2026-12-01T00:00:00Z") -> None:
        with self._elv_conn:
            for ddl_sql in _build_elv_schema_statements():
                self._elv_conn.execute(ddl_sql)
            # 兼容旧版数据库：回执表新增"采用词条绑定"列后补齐缺列。
            elv_cols = {
                row[1]
                for row in self._elv_conn.execute("PRAGMA table_info(elv_issued_receipts)").fetchall()
            }
            if "elv_lex_bind_json" not in elv_cols:
                self._elv_conn.execute(
                    "ALTER TABLE elv_issued_receipts ADD COLUMN elv_lex_bind_json TEXT NOT NULL DEFAULT '{}'"
                )
            for slot_name in ELV_EDITION_SLOTS:
                self._elv_conn.execute(
                    "INSERT OR IGNORE INTO elv_edition_ledger (elv_domain_slot, elv_generation, elv_updated_at) VALUES (?, ?, ?)",
                    (slot_name, 1, init_at),
                )

    def fetch_elv_counts(self) -> Dict[str, int]:
        """返回关键表当前记录数，用于健康检查与运维巡检。"""
        table_map = {
            "lexicon_rules": "elv_lexicon_rules",
            "faults": "elv_active_faults",
            "staged_rows": "elv_staged_faults",
            "snapshots": "elv_catalog_snapshots",
            "restrictions": "elv_restriction_rules",
            "telemetry_points": "elv_telemetry_feed",
            "receipts": "elv_issued_receipts",
        }
        counts: Dict[str, int] = {}
        for label, tbl_name in table_map.items():
            row = self._elv_conn.execute(f"SELECT COUNT(1) FROM {tbl_name}").fetchone()
            counts[label] = int(row[0]) if row else 0
        return counts

    def read_elv_journal_mode(self) -> str:
        row = self._elv_conn.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else "unknown"

    def close(self) -> None:
        if self._elv_conn is not None:
            self._elv_conn.close()
