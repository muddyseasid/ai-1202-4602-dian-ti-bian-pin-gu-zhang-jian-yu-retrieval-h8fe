# 电梯变频故障简语检索接口与数据契约规范

## 1. 服务定位

- **包名**：`elevcode`
- **使用角色**：楼宇电梯维保技师
- **主业务对象**：电梯停梯故障报修口述单
- **主业务结果**：附原始故障位次与标准故障码的排查手册条目
- **核心指标字段**：`inverter_temp_c`（标准单位 `degC`，兼容辅助单位 `mdegC`，换算倍率 `0.001`）
- **业务分区字段**：`drive_series`

## 2. SQLite WAL 数据表清单

| 表名 | 角色 | 主键 / 唯一约束 |
| --- | --- | --- |
| `elv_edition_ledger` | 四维世代台账（lexicon/catalog/restriction/telemetry） | `PRIMARY KEY (elv_domain_slot)` |
| `elv_lexicon_rules` | 词典映射与生效时间窗规则 | `PRIMARY KEY (elv_rule_id)` |
| `elv_active_faults` | 在线主目录记录 | `PRIMARY KEY (fault_id)` |
| `elv_staged_faults` | 暂存待发布批次（坏行已隔离） | `PRIMARY KEY (elv_batch_id, fault_id)` |
| `elv_catalog_snapshots` | 历史目录世代全量快照 | `PRIMARY KEY (elv_generation)` |
| `elv_restriction_rules` | 禁售/停权独立约束表（不随目录回滚覆盖） | `PRIMARY KEY (fault_id, elv_win_start)` |
| `elv_telemetry_feed` | 双时点（采样/到达）遥测与实验观测流水 | 索引 `(fault_id, elv_sampled_at)` |
| `elv_issued_receipts` | 已签发回执与四维世代摘要台账 | `PRIMARY KEY (elv_receipt_id)` |
| `elv_runtime_state` | 授权凭据、Schema 版本与熔断开关状态 | `PRIMARY KEY (elv_state_key)` |

## 3. HTTP API 端点与状态码

- `GET /healthz` → `200 OK`：返回 WAL 模式、各表计数、四维世代与熔断状态。
- `GET /routes` → `200 OK`：返回全部已注册路由清单。
- `GET /api/v1/editions` → `200 OK`：返回当前四维世代号与有效 Schema。
- `GET|POST /api/v1/faults` → `200 OK`：执行主查询，返回 `manual_entries`、词典解析、可见性决策、召回轨迹、遥测摘要及绑定世代的 `receipt`。
- `POST /api/v1/lexicon` → `200 OK` / `400 Bad Request`：写入或更新词典规则并递增 `lexicon` 世代。
- `POST /api/v1/catalog/stage` → `200 OK`：校验待发布批次，合法行写入暂存表，非法行原样返回至 `rejected`。
- `POST /api/v1/catalog/publish` → `200 OK` / `409 Conflict`：校验 `expected_generation` 乐观锁后签发新世代。
- `POST /api/v1/catalog/restore` → `200 OK` / `409 Conflict`：按历史快照恢复主目录并继续递增目录世代号，保留独立禁售约束。
- `POST /api/v1/restrictions` / `POST /api/v1/grants` / `POST /api/v1/telemetry` → `200 OK`：分别推进 `restriction` / `telemetry` 世代。
- `GET /api/v1/receipts/<receipt_id>` → `200 OK`（有效） / `409 Conflict`（采用词条映射改判或目录/限制/遥测世代已漂移） / `404 Not Found`。
- `POST /api/v1/receipts/<receipt_id>/feedback` → `200 OK` / `409 Conflict`（陈旧回执拦截；无关词条更新不拦截）。

## 4. CLI 子命令约定

- `python3 -m elevcode init-db [--force]`：建表并幂等装载 `sample_data/baseline_seed.json`。
- `python3 -m elevcode status`：打印当前数据库状态与四维世代。
- `python3 -m elevcode diagnose-fault --query "..." [--at ...] [--zone ...]`：执行单次查询并输出结构化 JSON。
- `python3 -m elevcode demo-dirty`：一键演示脏查询退化、零结果轨迹与坏行隔离。
- `python3 -m elevcode stage / publish / restore / verify-receipt / feedback`：直接从终端验证目录发布、回滚与回执防漂移。
