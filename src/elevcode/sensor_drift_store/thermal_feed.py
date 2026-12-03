from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Sequence, Tuple

from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.sensor_drift_store.contracts import (
    FaultManualGuardrailSummary,
    FaultManualResolvedSignal,
    FaultManualTelemetryPoint,
)

_ELV_PRI_UNIT = "degC"
_ELV_ALT_UNIT = "mdegC"
_ELV_ALT_SCALE = Decimal("0.0010000000")


def elv_convert_to_canonical_unit(elv_val: float, elv_unit: str) -> Tuple[float, str]:
    elv_cu = elv_unit.strip()
    elv_dv = Decimal(str(elv_val))
    if elv_cu == _ELV_PRI_UNIT:
        elv_q = elv_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(elv_q), _ELV_PRI_UNIT
    if elv_cu == _ELV_ALT_UNIT:
        elv_c = (elv_dv * _ELV_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(elv_c), _ELV_PRI_UNIT
    raise ValueError(f"ELV_UNSUPPORTED_UNIT: {elv_cu}")


def elv_welford_standardize(elv_vals: Dict[str, float], elv_eps: float = 1e-9) -> Dict[str, float]:
    if not elv_vals:
        return {}
    elv_keys = sorted(elv_vals)
    elv_n = 0
    elv_mu = 0.0
    elv_m2 = 0.0
    for elv_k in elv_keys:
        elv_x = float(elv_vals[elv_k])
        elv_n += 1
        elv_d1 = elv_x - elv_mu
        elv_mu += elv_d1 / elv_n
        elv_d2 = elv_x - elv_mu
        elv_m2 += elv_d1 * elv_d2
    elv_var = max(0.0, elv_m2 / elv_n)
    elv_den = math.sqrt(elv_var + elv_eps)
    return {elv_k: (float(elv_vals[elv_k]) - elv_mu) / elv_den for elv_k in elv_keys}


def elv_time_decay(elv_samp_iso: str, elv_at: str, elv_hl_h: float = 24.0) -> float:
    elv_t0 = datetime.fromisoformat(elv_samp_iso.replace("Z", "+00:00"))
    elv_t1 = datetime.fromisoformat(elv_at.replace("Z", "+00:00"))
    elv_age = max(0.0, (elv_t1 - elv_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * elv_age / max(1.0, elv_hl_h))


def elv_compute_srm_guardrail(
    elv_readings: Sequence[FaultManualTelemetryPoint],
    elv_at: str,
) -> FaultManualGuardrailSummary:
    _ = (elv_readings, elv_at)
    return FaultManualGuardrailSummary()


def elv_resolve_point_in_time_signals(
    fault_entries: Sequence[FaultManualCatalogItem],
    elv_readings: Sequence[FaultManualTelemetryPoint],
    elv_at: str,
) -> Dict[str, FaultManualResolvedSignal]:
    elv_latest: Dict[str, FaultManualTelemetryPoint] = {}
    elv_late = set()
    for elv_obs in elv_readings:
        if elv_obs.elv_sampled_at <= elv_at and elv_obs.elv_arrived_at <= elv_at:
            elv_prev = elv_latest.get(elv_obs.fault_id)
            if elv_prev is None or (elv_obs.elv_sampled_at, elv_obs.elv_arrived_at) >= (elv_prev.elv_sampled_at, elv_prev.elv_arrived_at):
                elv_latest[elv_obs.fault_id] = elv_obs
        else:
            elv_late.add(elv_obs.fault_id)

    elv_nums: Dict[str, float] = {}
    elv_st: Dict[str, Tuple[str, str, str, float]] = {}
    for fault_entry in sorted(fault_entries, key=lambda x: x.fault_id):
        elv_obs = elv_latest.get(fault_entry.fault_id)
        if elv_obs is not None:
            try:
                elv_cv, _ = elv_convert_to_canonical_unit(elv_obs.elv_obs_val, elv_obs.elv_obs_unit)
                elv_dc = elv_time_decay(elv_obs.elv_sampled_at, elv_at)
                elv_nums[fault_entry.fault_id] = elv_cv
                elv_st[fault_entry.fault_id] = ("telemetry_live", elv_obs.elv_schema_ver, "", elv_dc)
                continue
            except ValueError:
                pass
        elv_fbr = "ELV_TELEMETRY_LATE_FALLBACK" if fault_entry.fault_id in elv_late else "ELV_CATALOG_NOMINAL_FALLBACK"
        elv_nums[fault_entry.fault_id] = float(fault_entry.inverter_temp_c)
        elv_st[fault_entry.fault_id] = ("catalog_fallback", "nominal", elv_fbr, 1.0)

    elv_zmap = elv_welford_standardize(elv_nums)
    elv_res: Dict[str, FaultManualResolvedSignal] = {}
    for elv_iid in sorted(elv_nums):
        elv_sk, elv_sv, elv_fb, elv_dc = elv_st[elv_iid]
        elv_res[elv_iid] = FaultManualResolvedSignal(
            fault_id=elv_iid,
            elv_canon_val=elv_nums[elv_iid],
            elv_obs_unit=_ELV_PRI_UNIT,
            elv_zscore=elv_zmap.get(elv_iid, 0.0),
            elv_src_kind=elv_sk,
            elv_schema_ver=elv_sv,
            elv_fb_reason=elv_fb,
            elv_decay=elv_dc,
        )
    return elv_res
