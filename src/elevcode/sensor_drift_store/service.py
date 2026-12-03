import sqlite3
from typing import Any, Dict, List, Sequence

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.sensor_drift_store.contracts import FaultManualSignalBundle, FaultManualTelemetryPoint
from elevcode.sensor_drift_store.thermal_feed import (
    elv_compute_srm_guardrail,
    elv_convert_to_canonical_unit,
    elv_resolve_point_in_time_signals,
)


class FaultManualTelemetryService:
    def __init__(self, elv_conn: sqlite3.Connection) -> None:
        self._elv_conn = elv_conn

    def current_elv_tel_gen(self) -> int:
        elv_row = self._elv_conn.execute(
            "SELECT elv_generation FROM elv_edition_ledger WHERE elv_domain_slot = ?",
            ("telemetry",),
        ).fetchone()
        return int(elv_row[0]) if elv_row else 1

    def active_elv_schema(self) -> str:
        elv_row = self._elv_conn.execute(
            "SELECT elv_state_json FROM elv_runtime_state WHERE elv_state_key = ?",
            ("elv_telemetry_schema",),
        ).fetchone()
        return str(elv_row[0]) if elv_row else "v2"

    def list_elv_points(self) -> List[FaultManualTelemetryPoint]:
        elv_rows = self._elv_conn.execute(
            "SELECT fault_id, elv_obs_val, elv_obs_unit, elv_schema_ver, elv_sampled_at, elv_arrived_at, elv_exp_arm, elv_arm_impr, elv_arm_fail "
            "FROM elv_telemetry_feed ORDER BY elv_sampled_at ASC, elv_arrived_at ASC"
        ).fetchall()
        return [
            FaultManualTelemetryPoint(
                fault_id=r[0],
                elv_obs_val=float(r[1]),
                elv_obs_unit=r[2],
                elv_schema_ver=r[3],
                elv_sampled_at=r[4],
                elv_arrived_at=r[5],
                elv_exp_arm=r[6],
                elv_arm_impr=int(r[7]),
                elv_arm_fail=int(r[8]),
            )
            for r in elv_rows
        ]

    def ingest_elv_point(self, elv_payload: Dict[str, Any], elv_at: str) -> Dict[str, Any]:
        elv_tid = str(elv_payload.get("fault_id", elv_payload.get("item_id", ""))).strip()
        elv_u = str(elv_payload.get("unit", "degC")).strip()
        elv_sv = str(elv_payload.get("schema_ver", "v2")).strip()
        elv_sa = str(elv_payload.get("sampled_at", elv_at)).strip()
        elv_ia = str(elv_payload.get("ingested_at", elv_at)).strip()
        elv_rv = float(elv_payload.get("value", elv_payload.get("raw_value", 0.0)))
        elv_cv, elv_cu = elv_convert_to_canonical_unit(elv_rv, elv_u)
        elv_arm = str(elv_payload.get("arm", "")).strip()
        elv_exp = int(elv_payload.get("exposures", 0))
        elv_fl = int(elv_payload.get("failures", 0))
        if not elv_tid:
            raise ValueError("ELV_MISSING_TELEMETRY_ID")
        with self._elv_conn:
            self._elv_conn.execute(
                "INSERT INTO elv_telemetry_feed "
                "(fault_id, elv_obs_val, elv_obs_unit, elv_schema_ver, elv_sampled_at, elv_arrived_at, elv_exp_arm, elv_arm_impr, elv_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (elv_tid, elv_rv, elv_u, elv_sv, elv_sa, elv_ia, elv_arm, elv_exp, elv_fl),
            )
            self._elv_conn.execute(
                "INSERT INTO elv_runtime_state (elv_state_key, elv_state_json, elv_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(elv_state_key) DO UPDATE SET elv_state_json=excluded.elv_state_json, elv_updated_at=excluded.elv_updated_at",
                ("elv_telemetry_schema", elv_sv, elv_at),
            )
            self._elv_conn.execute(
                "UPDATE elv_edition_ledger SET elv_generation = elv_generation + 1, elv_updated_at = ? WHERE elv_domain_slot = ?",
                (elv_at, "telemetry"),
            )
        return {
            "fault_id": elv_tid,
            "canonical_value": elv_cv,
            "canonical_unit": elv_cu,
            "schema_ver": elv_sv,
            "telemetry_generation": self.current_elv_tel_gen(),
        }

    def resolve_elv_bundle(self, fault_entries: Sequence[FaultManualCatalogItem], elv_at: str) -> FaultManualSignalBundle:
        elv_readings = self.list_elv_points()
        elv_res = elv_resolve_point_in_time_signals(fault_entries, elv_readings, elv_at)
        elv_grd = elv_compute_srm_guardrail(elv_readings, elv_at)
        return FaultManualSignalBundle(
            elv_tel_gen=self.current_elv_tel_gen(),
            elv_active_schema=self.active_elv_schema(),
            elv_signals=elv_res,
            elv_guardrail=elv_grd,
        )
