from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class FaultManualTelemetryPoint:
    fault_id: str
    elv_obs_val: float
    elv_obs_unit: str
    elv_schema_ver: str
    elv_sampled_at: str
    elv_arrived_at: str
    elv_exp_arm: str = ""
    elv_arm_impr: int = 0
    elv_arm_fail: int = 0

    def serialize_elv_point(self) -> Dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "raw_value": self.elv_obs_val,
            "unit": self.elv_obs_unit,
            "schema_ver": self.elv_schema_ver,
            "sampled_at": self.elv_sampled_at,
            "ingested_at": self.elv_arrived_at,
            "arm": self.elv_exp_arm,
            "exposures": self.elv_arm_impr,
            "failures": self.elv_arm_fail,
        }


@dataclass(frozen=True)
class FaultManualResolvedSignal:
    fault_id: str
    elv_canon_val: float
    elv_obs_unit: str
    elv_zscore: float
    elv_src_kind: str
    elv_schema_ver: str
    elv_fb_reason: str = ""
    elv_decay: float = 1.0

    def serialize_elv_signal(self) -> Dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "canonical_value": round(self.elv_canon_val, 6),
            "unit": self.elv_obs_unit,
            "z_score": round(self.elv_zscore, 6),
            "source_kind": self.elv_src_kind,
            "schema_ver": self.elv_schema_ver,
            "fallback_reason": self.elv_fb_reason,
            "decay_factor": round(self.elv_decay, 6),
        }


@dataclass(frozen=True)
class FaultManualGuardrailSummary:
    elv_ctrl_n: int = 0
    elv_trt_n: int = 0
    elv_trt_fail: int = 0
    elv_chi2: float = 0.0
    elv_fail_rate: float = 0.0
    elv_breached: bool = False
    elv_breach_msg: str = ""

    def serialize_elv_guardrail(self) -> Dict[str, Any]:
        return {
            "control_exposures": self.elv_ctrl_n,
            "treatment_exposures": self.elv_trt_n,
            "treatment_failures": self.elv_trt_fail,
            "srm_chi2": round(self.elv_chi2, 6),
            "failure_rate": round(self.elv_fail_rate, 6),
            "breached": self.elv_breached,
            "breach_reason": self.elv_breach_msg,
        }


@dataclass(frozen=True)
class FaultManualSignalBundle:
    elv_tel_gen: int
    elv_active_schema: str
    elv_signals: Dict[str, FaultManualResolvedSignal] = field(default_factory=dict)
    elv_guardrail: FaultManualGuardrailSummary = field(default_factory=FaultManualGuardrailSummary)

    def serialize_elv_bundle(self) -> Dict[str, Any]:
        return {
            "telemetry_generation": self.elv_tel_gen,
            "active_schema": self.elv_active_schema,
            "signals": {k: v.serialize_elv_signal() for k, v in sorted(self.elv_signals.items())},
            "guardrail": self.elv_guardrail.serialize_elv_guardrail(),
        }
