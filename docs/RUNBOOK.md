# 电梯变频故障简语检索运行与验收手册

## 1. 本地直接运行（零装包）

```bash
PYTHONPATH=src python3 -m elevcode init-db --force
PYTHONPATH=src python3 -m elevcode status
PYTHONPATH=src python3 -m elevcode diagnose-fault --query "母线欠压跳闸 变频器" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m elevcode demo-dirty
```

## 2. 本地测试验证

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## 3. 容器化启动与重启持久化检查

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18241/healthz
curl -s http://127.0.0.1:18241/routes
docker compose restart
curl -s http://127.0.0.1:18241/api/v1/editions
docker compose down -v --remove-orphans
```

## 4. 常见问题排查

- **409 冲突（目录发布或回滚失败）**：先请求 `GET /api/v1/editions` 获取最新 `catalog` 世代号，再填入 `expected_generation`。
- **409 陈旧回执（反馈被拒）**：回执实际采用的故障码词典映射被改判（同一别名指向新的标准词），或目录、禁售约束、遥测读数之一发生过更新，需重新调用 `/api/v1/faults` 获取新回执。仅新增与本次查询无关的词条不会使旧回执失效。
- **SQLite 路径覆盖**：通过环境变量 `ELEVCODE_DB_PATH` 或命令行 `--db` 指定独立数据文件路径。
