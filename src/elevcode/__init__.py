"""电梯变频故障简语检索后端服务包。"""

from elevcode.db_store import HoistWalLedger, resolve_elv_db_path
from elevcode.pipeline import FaultTriagePipeline
from elevcode.seed_loader import load_elv_baseline_seed, load_elv_dirty_bundle

PACKAGE_NAME = "elevcode"
SERVICE_TITLE = "电梯变频故障简语检索"
DEFAULT_PORT = 18241
DEFAULT_ENDPOINT = "/api/v1/faults"
METRIC_FIELD = "inverter_temp_c"
METRIC_UNIT = "degC"
ALT_METRIC_UNIT = "mdegC"
ZONE_FIELD = "drive_series"
ARCHETYPE_MODE = "lexicon"
RESULT_COLLECTION_KEY = "manual_entries"


def describe_elv_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "HoistWalLedger",
    "FaultTriagePipeline",
    "describe_elv_package",
    "load_elv_baseline_seed",
    "load_elv_dirty_bundle",
    "resolve_elv_db_path",
]
