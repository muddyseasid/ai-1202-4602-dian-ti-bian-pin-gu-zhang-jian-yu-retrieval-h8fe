# 电梯变频故障简语检索架构与工程深度登记

- **所属领域**：AI/ML — 搜索与推荐（查询改写与词典版本生效）
- **服务角色**：面向楼宇电梯维保技师，承接电梯停梯故障报修口述单并输出附原始故障位次与标准故障码的排查手册条目
- **运行依赖**：Python 3.11 纯标准库（零第三方依赖），持久化基于 SQLite WAL 与原子 JSON 导出
- **跨模块版本传播**：词典（lexicon）、目录（catalog）、限制/授权（restriction）、遥测（telemetry）四维世代号经 SQLite 台账单调推进，并在回执核验与反馈提交时严格校对

## 功能模块

| 编号 | 模块名称 | 职责摘要 | 核心文件 | 验证测试 |
| --- | --- | --- | --- | --- |
| M1 | 故障简语规范与偏移 | 将现场简语改写为标准故障码并记录原报修字符位次。 | `src/elevcode/fault_glossary/contracts.py`, `src/elevcode/fault_glossary/shorthand_map.py`, `src/elevcode/fault_glossary/service.py` | `tests/test_fault_glossary.py` |
| M2 | 维保手册增量与回滚 | 隔离缺字段手册草稿并执行带世代校验的发布与撤回。 | `src/elevcode/manual_ledger/contracts.py`, `src/elevcode/manual_ledger/chapter_batches.py`, `src/elevcode/manual_ledger/service.py` | `tests/test_manual_ledger.py` |
| M3 | 梯型安全准入过滤 | 按机型适配与停用固件黑名单拦截不安全排查步骤。 | `src/elevcode/hoist_safety_filter/contracts.py`, `src/elevcode/hoist_safety_filter/interlock_policy.py`, `src/elevcode/hoist_safety_filter/service.py` | `tests/test_hoist_safety_filter.py` |
| M4 | 故障码前缀与全文召回 | 融合故障码前缀匹配与手册正文倒排得分。 | `src/elevcode/code_retriever/contracts.py`, `src/elevcode/code_retriever/prefix_index.py`, `src/elevcode/code_retriever/service.py` | `tests/test_code_retriever.py` |
| M5 | 变频温漂双时点特征 | 读取请求前已达的变频器温漂记录并提供机型兜底。 | `src/elevcode/sensor_drift_store/contracts.py`, `src/elevcode/sensor_drift_store/thermal_feed.py`, `src/elevcode/sensor_drift_store/service.py` | `tests/test_sensor_drift_store.py` |
| M6 | 排查条目严重度编排 | 结合安全等级、召回秩次与温漂特征编排排查顺序。 | `src/elevcode/triage_sorter/contracts.py`, `src/elevcode/triage_sorter/severity_rank.py`, `src/elevcode/triage_sorter/service.py` | `tests/test_triage_sorter.py` |
| M7 | 派修回执与版本失效 | 持久化派修追踪回执并在词典或手册升版后拒绝旧单。 | `src/elevcode/dispatch_trace/contracts.py`, `src/elevcode/dispatch_trace/ticket_verify.py`, `src/elevcode/dispatch_trace/service.py` | `tests/test_dispatch_trace.py` |

## 深度陷阱登记表

| 陷阱编号 | 业务边界与故障场景 | 处理位置 | 验证测试 |
| --- | --- | --- | --- |
| TRAP-19 | 禁售与授权有效窗口严格按左闭右开 [start, end) 判定，起止边界不误放也不误杀 | `src/elevcode/hoist_safety_filter/interlock_policy.py` | `tests/test_hoist_safety_filter.py::TestFaultManualRestriction::test_half_open_window_boundary` |
| TRAP-22 | 词典同义等价组按对称关系归并，并对生效窗口重叠且映射冲突的规则发出告警 | `src/elevcode/fault_glossary/shorthand_map.py` | `tests/test_fault_glossary.py::TestFaultManualLexicon::test_equivalence_and_overlap_detection` |
| TRAP-23 | 目录发布与回滚校验预期世代号（乐观锁），冲突返回冲突异常，回滚时世代继续单调递增 | `src/elevcode/manual_ledger/service.py` | `tests/test_manual_ledger.py::TestFaultManualCatalog::test_optimistic_lock_and_monotonic_restore` |
| TRAP-25 | 输入含全角字符或 Unicode 组合音标时先做规范化匹配，并精确回溯原始字符偏移区间 | `src/elevcode/fault_glossary/shorthand_map.py` | `tests/test_fault_glossary.py::TestFaultManualLexicon::test_unicode_nfkc_preserves_char_spans` |
| TRAP-26 | 回执与审计快照经临时文件刷盘后原子替换写入，服务重启后可完整回读状态 | `src/elevcode/dispatch_trace/ticket_verify.py` | `tests/test_dispatch_trace.py::TestFaultManualAudit::test_atomic_receipt_export_and_reload` |
| TRAP-35 | 回执绑定词典/目录/限制/遥测四维世代摘要；词典只按回执实际采用的别名定向核验（映射改判即拦截，无关词条更新不失效），其余维度世代漂移即拦截 | `src/elevcode/dispatch_trace/service.py`, `src/elevcode/dispatch_trace/ticket_verify.py` | `tests/test_dispatch_trace.py::TestFaultManualAudit::test_stale_receipt_rejected_after_mutation`, `tests/test_dispatch_trace.py::TestFaultManualAudit::test_unrelated_lexicon_update_keeps_receipt_valid` |
| TRAP-42 | 结合词条倒排与代码编码双路召回并采用倒数秩融合（RRF）生成稳定候选集 | `src/elevcode/code_retriever/prefix_index.py` | `tests/test_code_retriever.py::TestFaultManualRecall::test_dual_channel_rrf_fusion` |
| TRAP-43 | 禁售/停权规则独立于目录快照持久化，目录回滚至旧世代后不会复活已禁售项 | `src/elevcode/hoist_safety_filter/service.py` | `tests/test_hoist_safety_filter.py::TestFaultManualRestriction::test_restriction_survives_catalog_restore` |
| TRAP-45 | 严格匹配无命中时按预设层级记录放宽轨迹或返回明确零结果/拒答状态码 | `src/elevcode/code_retriever/prefix_index.py` | `tests/test_code_retriever.py::TestFaultManualRecall::test_zero_result_or_relaxation_trace` |
| TRAP-50 | 监测实验分组流量配比偏斜（SRM）及异常失败率，超阈值立即触发护栏告警与熔断 | `src/elevcode/sensor_drift_store/thermal_feed.py` | `tests/test_sensor_drift_store.py::TestFaultManualTelemetry::test_srm_guardrail_breach_detection` |
| TRAP-53 | 上游词典、目录、禁售或遥测任一变更均推进对应世代位并向回执与审计模块实时传播 | `src/elevcode/dispatch_trace/service.py` | `tests/test_dispatch_trace.py::TestFaultManualAudit::test_edition_vector_propagation` |
| TRAP-54 | 脏查询、空白字符或过期凭据进入请求链时优雅退化并返回清晰可观测状态，不崩溃 | `src/elevcode/fault_glossary/service.py` | `tests/test_fault_glossary.py::TestFaultManualLexicon::test_dirty_query_graceful_degradation` |
| TRAP-55 | 指代性短句（"还是那个…"）由前一轮口述补足召回；混讲多种故障时只取重合度最高的一条历史，防止错召回他故障 | `src/elevcode/fault_glossary/shorthand_map.py` | `tests/test_fault_glossary.py::TestFaultManualLexicon::test_pronoun_carryover_recalls_from_prior_turn`, `tests/test_fault_glossary.py::TestFaultManualLexicon::test_mixed_history_picks_single_relevant_turn` |
| TRAP-56 | 技师明确否定（"排除/不是…"）的简语退出召回扩展，由该旧线索单独召回的手册同步退出候选，避免排序倒挂 | `src/elevcode/fault_glossary/shorthand_map.py` | `tests/test_fault_glossary.py::TestFaultManualLexicon::test_exclusion_withdraws_old_lead`, `tests/test_end_to_end.py::TestFaultManualEndToEnd::test_http_exclusion_withdraws_old_lead` |
| TRAP-57 | 带音标的全角简语经 NFKC 规范化命中生效的高优先规则，排查条目引用精确回溯原文命中字偏移区间 | `src/elevcode/fault_glossary/shorthand_map.py`, `src/elevcode/triage_sorter/severity_rank.py` | `tests/test_fault_glossary.py::TestFaultManualLexicon::test_unicode_hit_span_circles_matched_surface` |
