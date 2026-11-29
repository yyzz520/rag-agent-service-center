# 五维代码审查报告

> 范围：app/、scripts/、前端工作台与评测链路。方法：静态审查 + 测试/故障注入 + 一次真实 A/B 实验。
> 不是渗透测试，也不覆盖真实并发压力；结论按"已修 / 残留 / 证据"记录。

## 结论摘要

- 本次修复 4 类问题：**异常泄露、上传内存边界、计划步骤幂等、AI JSON 提取不稳**
- A/B 实验还抓到一个真实业务 bug：拒答收口误清正常回答引用（已修 + 测试）
- 仍有 5 项中低风险残留，已在下方列出，不当作"已解决"

## 1. 接口契约（入参/出参/错误码）

| 级别 | 发现 | 状态 | 证据 |
|---|---|---|---|
| 中 | 500 响应把原始异常拼进 `message`（可能泄露供应商 URL/密钥片段/内部路径） | **已修**：统一返回通用文案，细节进日志 | `app/api/v1/{rag,agent,plan,eval}.py` |
| 中 | 没有 `response_model` / OpenAPI 快照测试；错误码分散在各路由 | 残留：字段靠前端约定 | `app/api/responses.py`、各路由 |
| 低 | `GET /docs` 只列本人文档，但 `visible_doc` 允许纵向可见（能按 ID 打开、列表看不到） | 残留：口径不一致 | `app/services/access.py`、`app/api/v1/docs.py` |

## 2. 异常路径（超时/空值/上游失败/断连）

| 级别 | 发现 | 状态 | 证据 |
|---|---|---|---|
| 高 | 上传先 `read()` 全文件、再判断大小，超大文件先吃内存 | **已修**：`read(max_bytes+1)` 后再判 | `app/api/v1/docs.py:upload_doc` |
| 中 | 路由级异常已统一兜底，但 checkpoint/DB 写失败等路径仍依赖全局 500 处理 | 部分覆盖 | 故障注入测试 `tests/test_fault_injection.py` |
| 低 | SSE 在已吐字后失败只发 error 事件，无法回收前半段 | 设计边界（流式固有） | `app/api/v1/{rag,agent}.py` |

## 3. 状态机与数据一致性

| 级别 | 发现 | 状态 | 证据 |
|---|---|---|---|
| 高 | 计划步骤没有幂等：崩溃/重放可能重复执行外部工具 | **已修**：外部工具步骤执行前按 `(scope, step_index)` 落台账，重复则跳过 | `app/agent/planner.py`、`tests/test_planner.py` |
| 中 | 并发审批没有按会话加锁；两个 approve 可能同时恢复同一线程 | 残留：执行台账能挡住重复副作用，但会多花模型调用 | `app/api/v1/{agent,plan}.py` |
| 低 | 执行台账是 at-most-once：工具失败后同一调用不会自动重试 | 设计选择（宁可漏执行让人复核） | `app/agent/execution_ledger.py` |
| 低 | token 预算 Redis 不可用时退回进程内计数，多副本会低估 | 残留：与限流同一降级口径 | `app/core/token_budget.py` |

## 4. AI 输出解析兜底

| 级别 | 发现 | 状态 | 证据 |
|---|---|---|---|
| 高 | `re.search(r"\{.*\}")` 贪婪匹配，多个 JSON/尾随文本会解析错 | **已修**：`extract_json` 从第一个 `{` 逐个尝试 `raw_decode` | `app/rag/json_utils.py`、`tests/test_json_utils.py` |
| 高 | 拒答判定只看"300 字内出现拒答词"，正文末尾一句"资料中未提及"会误清正常回答引用 | **已修**：拒答词必须在开头 40 字内；A/B 重跑验证 | `app/rag/refusal.py`、`tests/test_refusal.py` |
| 低 | judge 返回字段没有严格 schema 校验（只取 `correct`/`reason`） | 残留：异常已记 `judge_error`，不会算模型错 | `app/rag/gen_eval.py` |

## 5. 安全边界

| 级别 | 发现 | 状态 | 证据 |
|---|---|---|---|
| 高 | 500 错误泄露内部异常（同接口契约项） | **已修** | 见上 |
| 中 | 工作台静态页内置 admin/admin123 默认账号，仅适合合成演示 | 残留：部署前必须改 | `app/static/workspace.html` |
| 中 | trace/评测报告保存问题与答案原文，未做 PII 脱敏 | 残留：导出时做了清洗，日志没有 | `app/rag/trace.py` |
| 中 | 检索上下文注入只做行级正则清洗，复杂绕过仍可能 | 残留：第一道防线，非完整内容安全 | `app/rag/guard.py` |
| 中 | 输出侧没有统一 PII 红线（手机号/身份证等） | 残留 | 无 |
| 低 | `/metrics` 不鉴权（内网抓取设计） | 设计边界 | `app/main.py` |

已具备的正面项：RBAC/管理员评测、横向+纵向隔离、缓存 key 带文档范围、父块跨文档拒绝、上传 MIME 嗅探、密钥检查、HITL/审批审计。

## 6. 证据

- 142 个 pytest 用例通过（含故障注入、跨租户隔离、HITL 批准/拒绝/重放/超时、计划步骤幂等、JSON 解析）
- 一次真实 A/B 实验发现并修复拒答误判：`refusal_rate 0.875→1.0`、`negative_cited_rate 0.125→0`、`correct_rate 0.917→1.0`
- 评测套件/门禁/定时任务可复跑

## 7. 建议的下一步

1. 给关键接口补 `response_model` + OpenAPI 契约测试
2. 按会话加审批锁（单机 lock + 多副本分布式锁/幂等键）
3. 输出侧 PII 统一红线 + trace 脱敏
4. 输入注入从正则升级到"指令/数据分离"（结构化上下文 + 模型侧约束）
5. 并发审批/计划重放的压测
