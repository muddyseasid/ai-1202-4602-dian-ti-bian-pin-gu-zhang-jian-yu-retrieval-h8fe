> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 电梯变频故障简语检索（`elevcode`）

面向**楼宇电梯维保技师**的纯 Python 3.11 标准库后端服务，围绕**电梯停梯故障报修口述单**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**附原始故障位次与标准故障码的排查手册条目**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `fault_glossary`（故障简语规范与偏移）**：将现场简语改写为标准故障码并记录原报修字符位次。
- **M2 `manual_ledger`（维保手册增量与回滚）**：隔离缺字段手册草稿并执行带世代校验的发布与撤回。
- **M3 `hoist_safety_filter`（梯型安全准入过滤）**：按机型适配与停用固件黑名单拦截不安全排查步骤。
- **M4 `code_retriever`（故障码前缀与全文召回）**：融合故障码前缀匹配与手册正文倒排得分。
- **M5 `sensor_drift_store`（变频温漂双时点特征）**：读取请求前已达的变频器温漂记录并提供机型兜底。
- **M6 `triage_sorter`（排查条目严重度编排）**：结合安全等级、召回秩次与温漂特征编排排查顺序。
- **M7 `dispatch_trace`（派修回执与版本失效）**：持久化派修追踪回执并在词典或手册升版后拒绝旧单。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m elevcode init-db
PYTHONPATH=src python3 -m elevcode status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m elevcode diagnose-fault --query "母线欠压跳闸 变频器" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m elevcode demo-dirty

# 3. 启动 HTTP 服务（默认端口 18241）
PYTHONPATH=src python3 -m elevcode serve --host 0.0.0.0 --port 18241
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18241/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。
