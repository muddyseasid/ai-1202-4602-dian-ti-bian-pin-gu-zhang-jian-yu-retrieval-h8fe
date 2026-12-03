from typing import Sequence

from elevcode.fault_glossary.contracts import FaultManualParsedQuery
from elevcode.manual_ledger.contracts import FaultManualCatalogItem
from elevcode.hoist_safety_filter.contracts import FaultManualVisibilitySnapshot
from elevcode.code_retriever.contracts import FaultManualRecallResult
from elevcode.code_retriever.prefix_index import elv_execute_recall


class FaultManualRecallService:
    def retrieve_elv_candidates(
        self,
        elv_parsed: FaultManualParsedQuery,
        fault_entries: Sequence[FaultManualCatalogItem],
        elv_vis: FaultManualVisibilitySnapshot,
        elv_tzone: str = "",
        elv_bscale: float = 1.0,
        elv_sscale: float = 1.0,
    ) -> FaultManualRecallResult:
        elv_vset = set(elv_vis.elv_visible_ids)
        elv_vitems = [it for it in fault_entries if it.fault_id in elv_vset]
        return elv_execute_recall(
            elv_vis_items=elv_vitems,
            elv_qterms=elv_parsed.elv_terms,
            elv_tzone=elv_tzone,
            elv_all_masked=elv_vis.elv_all_masked,
            elv_mreason=elv_vis.elv_mask_reason,
            elv_bscale=elv_bscale,
            elv_sscale=elv_sscale,
        )
