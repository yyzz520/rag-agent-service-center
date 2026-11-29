---
name: eval-suite
description: 当需要跑项目评测、回归验证、对比优化或判断指标是否退化时使用；统一调用现有 runner，不自行发明评分逻辑。
---

# 评测套件（eval-suite）

## 何时使用

- 改完检索/生成/Agent/计划后要做回归
- 要验证某个变量（rerank、拒答收口、计划 schema）的优化效果
- 发版前检查指标是否低于 baseline

## 何时不要用

- 只改了文档/前端，没有任何模型链路变化
- 没有题集或 API Key；先 `make seed-eval` 或确认 `data/eval/`

## 执行前检查

1. `data/eval/*.json` 存在（题集）；报告里应有 `dataset.sha256` 和 `prompt_version`
2. 明确成本：默认只跑路由 + 检索重放；生成/Agent/计划/实验会真调 LLM
3. 不要手工改阈值或把不同题集的分数直接比

## 执行步骤

```bash
make eval-suite                                    # 路由 + 检索（低成本）
make eval-suite ARGS="--with-llm --gate"           # 加生成/Agent/计划 + 门禁
make eval-suite ARGS="--experiment rerank"         # 单变量 A/B
make eval-suite ARGS="--with-llm --experiment plan_schema --gate"
```

## 输出契约

suite 报告追加到 `data/eval/suite_reports.jsonl`：

```json
{"ok": true, "items": [{"name": "router", "ok": true, "metrics": {}, "dataset": {}, "prompt_version": {}, "ms": 0}], "gate_failures": [], "note": "..."}
```

## 如何解读

- 先看 `comparable` 和 `dataset.sha256`：不一致就不能归因
- 单变量看 `delta` 与配对 `delta_ci95`，区间跨 0 时不要宣称提升
- 门禁失败项看 `gate_failures`（layer/metric/actual/threshold）
- 单项 `ok=false` 时看 `error`，不要把失败项当成指标下降

## 失败处理

- 单项 `ok=false`：看 `error`，先修链路再谈指标
- `gate_failures` 非空：按 layer/metric/threshold 定位，不要手动放行
- 题集 hash / prompt 版本不一致：本次结果不可归因，先对齐再跑

## 边界

- 评分/阈值/断言在代码里（`app/rag/eval_gate.py`、各 `*_eval.py`），本 Skill 只负责调用与解读
- 固定小集只做回归和选型，不代表开放域效果
- 索引/题集变化会让绝对值不可比；A/B 只在同一快照内成立
