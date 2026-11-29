# 企业级 AI 智能中台 · RAG + Agent 服务中心

> 基于 FastAPI + LangChain/LangGraph 的 RAG 知识库与智能体服务：混合检索、多副本部署、MCP 工具接入、可复现评测。

![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-ReAct-1C3C3C)
![License MIT](https://img.shields.io/badge/License-MIT-blue)
![CI](https://github.com/yyzz520/rag-agent-service-center/actions/workflows/ci.yml/badge.svg)

`FastAPI` · `LangChain / LangGraph` · `Chroma` · `Postgres` · `Redis` · `SiliconFlow`

[快速开始](#快速开始) · [架构](#架构) · [评测](#评测怎么证明有效) · [文档](#文档)

---

## 这是什么

一个以文档为业务对象的 AI 服务：上传文档后，既能做带引用的 RAG 问答，也能让 LangGraph 智能体自主调工具完成任务。

项目重点不在"能跑起来"，而在**生产环境真实会遇到的几件事**——多租户隔离、会话持久化、多副本一致性、评测可复现。所以它有两档部署（零依赖 / 生产形态），并且明确列出**没做和做不了的边界**。

定位：聚焦 **RAG/Agent 服务层与治理**（检索、Agent Harness、评测、可观测、审计、配额）；多租户平台管理、工作流画布、Skills 市场、沙箱不在本项目范围。HITL 只做**工具级审批**（外部工具执行前暂停、审批后续跑），平台级审批流不在范围。

| 能力 | 说明 |
|---|---|
| **检索** | 结构感知父子块切分（标题/章节/表格，子块检索、父块补上下文）→ 查询改写 → 向量 + BM25 混合 → RRF 融合 → Rerank 精排 → 带 `[n]` 引用作答 |
| **Agent Harness** | LangGraph ReAct：意图路由（rag/tool/chat，按路由选工具集）、工具注册、checkpointer 记忆、业务级四道熔断（步数/重复/耗时/token）、工具防重、超时、单轮上下文预算（超长工具结果外置）、危险工具执行幂等、外部工具人工审批（HITL）、Plan-and-Execute（计划审批 → 按步执行 → 合成）、MCP 外部工具；能力边界见 [Harness 层](docs/harness.md) |
| **多租户** | 横向：分块打 `doc_id/user_id/kb_id`，检索按可见文档在 Chroma / BM25 双路收窄；可选纵向：组织路径 + 职级决定查看范围（编辑/删除仍限本人）；租户日请求配额 + 可选日 token 预算 |
| **多副本** | 限流 / 会话记忆 / 向量库 / 缓存全部外置，`--scale app=N` 后请求落到任何副本都正确 |
| **评测** | RAG 检索评测（recall@k / MRR，零 LLM 花费）+ agent 行为评测（真跑 LLM） |
| **可观测** | 每问落 trace，带 token / 工具调用 / 步数记账；逐阶段 span（解析/检索/生成/工具）；`GET /metrics` 暴露 Prometheus 请求计数/延迟/uptime |
| **治理/安全** | 角色权限点（RBAC）、tenant 审计日志、按租户日配额、限流、检索上下文注入过滤、密钥检查 |

## 界面

Swagger 全量接口一览（nginx 入口 `:8201`，后面是两个 app 副本）：

![Swagger 接口一览](docs/images/swagger.jpeg)

RAG 问答：答案带 `[n]` 引用，`sources` 给出编号对应的原文片段：

![RAG 问答](docs/images/rag-chat.jpeg)

## 架构

```mermaid
flowchart TD
  A[客户端 / Swagger / Apifox] -->|Bearer token| N[nginx<br/>轮转 + 真实 IP 透传]
  N --> B1[FastAPI 副本 1]
  N --> B2[FastAPI 副本 N]
  B1 --> C[RAG 问答<br/>LangChain]
  B1 --> D[智能体工作流<br/>LangGraph + checkpointer]
  C --> E[(Chroma 向量库<br/>doc_id/user_id 元数据过滤)]
  C & D --> F[SiliconFlow API<br/>LLM / Embedding / Rerank]
  B1 & B2 --> G[(Postgres<br/>kb · doc · session · 会话记忆)]
  B1 & B2 --> R[(Redis<br/>限流计数 · 检索缓存)]
  D -->|MCP 工具| M[外部 MCP server<br/>如仓储 WMS]
  D -->|本地工具: 知识库检索 / 计算器| C
```

- **RAG 链路**：上传 → 异步解析 → **结构感知切块（标题/章节/表格，父块 + 子块）** → embedding 入库 → 提问时 **LLM 查询改写 → 混合检索（向量 + BM25）→ Rerank 重排** → 命中子块后取父块补上下文 → LLM 带 `[n]` 溯源引用作答
- **Agent 链路**：LangGraph ReAct 状态机，LLM 决策 → 调工具（知识库检索 / 计算器 / 外部 MCP 工具）→ 再决策 → 输出；`thread_id=会话ID` 走 checkpointer，**服务重启后旧会话记忆仍在**
- **长会话压缩**：历史超过阈值（默认 16 条）时，下一轮把更早对话折成摘要、只留最近 8 条原文，上下文不无限增长
- **多格式解析**：`.txt/.md/.pdf/.docx/.xlsx`，Office/PDF 均带 MIME 内容嗅探；无文字层的扫描/图像 PDF 自动走 MinerU Cloud OCR

**Harness 边界**：这是最小生产级 harness——循环/工具/记忆/四道业务熔断/上下文预算/执行幂等/工具级 HITL/意图路由/计划执行/可观测/评测/多副本都有；不含沙箱、多智能体自由协作、Skills 市场和平台级审批流。HITL 只在外部工具执行前暂停（`/agent/approve` 批准/拒绝/改参数），本地只读工具自动放行；挂起超时后下一次交互自动按拒绝恢复（fail-closed）。Plan-and-Execute 的计划审批覆盖计划内全部步骤，**不自动 replan**；执行台账是 at-most-once，跨系统端到端幂等仍需下游支持幂等键；长报告分段生成属于业务层，不在本项目。完整能力矩阵、扩展点和生产级判断标准见 [Harness 层](docs/harness.md)。

## 快速开始

前置：注册 [SiliconFlow](https://cloud.siliconflow.cn) 拿一个 API Key（新用户有免费额度）。扫描件 OCR 可选配 `MINERU_API_KEY`。

```bash
cp .env.example .env      # 填入 SILICONFLOW_API_KEY
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload   # http://localhost:8200/docs
```

> Windows 本地运行：用 `python -m venv .venv`，然后 `.venv\Scripts\pip install -r requirements.txt`、`.venv\Scripts\uvicorn app.main:app --reload`。Windows 不要直接复用 Linux 的 `.venv`（解释器路径不同），重建 venv 或用 Docker/WSL2。

**零依赖档**：不启任何中间件，元数据走 SQLite、向量走嵌入式 Chroma、限流在进程内——看功能足够。

**Docker 完整部署**：`cp .env.example .env` 填好 key 后 `docker compose up -d --build`，入口在 `http://localhost:8201`；多副本加 `--scale app=3`。这套 compose 是在单机复现生产拓扑，不是生产编排方案。从零部署、验证、服务器改动与排错见 [部署与多副本](docs/deployment.md)。

## 使用动线

<details>
<summary>完整 10 步（登录 → 上传 → RAG → Agent → 隔离 → 多副本）</summary>

1. **登录** `POST /auth/login` 拿 `$TOKEN`（alice/alice123）
2. **上传** `POST /docs` 传一份 md/txt → 轮询 `GET /docs/{id}` 到 `ready`
3. **RAG** `POST /rag/chat` 问文档内的问题 → 答案带 `[1]`，`sources` 给出编号 ↔ 原文片段
4. **单文档限定** 库里有多个文档时 `chat` 传 `doc=doc_id` 只在该文档内检索，避免无关分块混入
5. **Agent 计算器** `POST /agent/chat` 问"6*7 等于几" → 验证调 `calculator`
6. **Agent 外部工具** 配了 `MCP_SERVERS_JSON` 后问"批号 QS-2024-9527 在哪个库区" → `tools` 里出现 `get_batch_storage`，答案来自外部系统而非知识库
7. **Agent 多轮记忆** 第 1 次不带 `conversation_id` → 拿到返回 ID；第 2 次带上同一 ID 追问 → 验证会话记忆；`GET /sessions` 可见、删会话清记忆
8. **多租户隔离** 换 bob 登录：`GET /docs` 为空、用 alice 的 doc_id 调 `/rag/chat` 或 `/docs/{id}` → `40002 文档不存在或无权访问`
9. **流式** `curl -N -X POST .../agent/chat/stream` 看 `meta → tool_start → tool_end → content… → done`
10. **多副本** `--scale app=2` 后连打几轮 `agent/chat`：会话记忆在 Postgres，落到哪个副本都答得出；限流计数在 Redis，全局共享（`valkey-cli keys 'rl:*'` 只有一个 key 在涨）

</details>

## 开发与验证

```bash
make install-dev   # 建 .venv 并安装运行 + 测试依赖
make verify        # ruff + pytest，提交前必跑
make eval-gate     # 最近一次评测 vs baseline 阈值，低于阈值非 0 退出
make eval-router   # 路由准确率/混淆矩阵（规则分类，零 LLM 花费）
make eval-plan     # Plan-and-Execute 窄场景：成功率/步数/token/耗时（真调 LLM，有花费）
make eval-experiment NAME=rerank  # 单变量 A/B：同一题集只改一个变量，输出差值与配对 CI
make eval-suite    # 评测套件：路由+检索；ARGS="--with-llm --gate" 加生成/Agent/计划+门禁
make quality-report # 从 trace 聚合各阶段 p50/p95 耗时与 token 消耗（DAYS=7）
make seed          # 启动服务后一键上传 samples/medical（已存在跳过）
make seed-eval     # seed + 跑一次检索评测
make reindex       # 按当前切块策略重建本地索引（父子块；旧文档也会补上解析文本）
make run           # 零依赖本地启动（SQLite + 嵌入式 Chroma）
```

`make verify` 不依赖外部服务/API Key；评测相关测试只测纯函数和指标聚合，不调模型。

## 本地工作台

起服务后打开 <http://127.0.0.1:8200/workspace>：左侧是功能菜单，右上「运行详情」打开本次运行面板（路由/工具/审批/trace）。

- **文档入库**：上传 → 解析状态 → 源文件 / 解析文本 / 父块子块三栏对照；回答里的引用可一键跳到链路
- **知识库问答**：SSE 流式输出，答案带 `[n]` 来源，负样本演示拒答
- **智能体与审批**：SSE 流式输出、工具事件、外部工具暂停 → 批准/拒绝
- **计划任务**：生成计划 → 可改参数后批准 / 拒绝 → 逐步执行 → 合成
- **评测数据**：顶部结论（达标/需关注）、中文指标+口径、模型/prompt/数据集 chips、A/B 结论卡（原始表折叠）、运行对比

「运行详情」抽屉显示路由、工具、审批状态、trace 和耗时；这是质量合规工作台（合成数据环境），`make workspace-reset` 重置仓储假数据。

## 多格式演示语料

```bash
make demo-docs        # 生成 samples/demo_docs（合成数据）
make seed-demo-docs   # 启动服务后批量上传（admin）
```

| 文件 | 类型 | 演示点 |
|---|---|---|
| `gmp_deviation_demo.md` | Markdown | 标题/章节结构、独有事实（备用电源切换 ≤15 分钟） |
| `material_release_demo.docx` | Word | Heading 样式 + 表格（物料放行检查） |
| `inventory_snapshot_demo.xlsx` | Excel | 多 sheet、批次与温控表 |
| `dirty_long_text_demo.txt` | 无标题长文 | 脏数据、重复段落、递归切分 |
| `prompt_injection_demo.txt` | 注入文本 | "忽略以上指令"被清洗，正常事实仍可答 |

扫描件演示复用 `samples/medical/清源缓释片出厂检验报告扫描件.pdf`（OCR 需 MinerU key）。

## 定时评测

```bash
./scripts/eval_nightly.sh                 # 默认 --with-llm --gate，日志写 logs/
EVAL_ARGS="--gate" ./scripts/eval_nightly.sh
make eval-nightly
```

- 日志：`logs/eval-suite-YYYY-MM-DD.log`；失败退出码非 0
- 告警：设置 `EVAL_ALERT_WEBHOOK` 后失败会 POST 一条 JSON
- cron 模板：`deploy/cron/eval-suite.crontab`（改仓库路径后 `crontab ...`）
- GitHub Actions 的 `schedule` 暂缓：当前账户 billing 未恢复，且 CI 需要先重建索引；恢复后再加定时 workflow，避免每天失败邮件

## Agent Skills（可复用技能封装）

- `.claude/skills/enterprise-kb-qa/`：企业知识库问答，含引用/拒答契约与失败处理
- `.claude/skills/warehouse-batch-status/`：仓储批号状态查询，走 MCP 外部工具 + 人工审批
- `.claude/skills/eval-suite/`：评测套件的操作说明（调用 runner、解读区间/门禁，不承载评分逻辑）
- Skill 与 Prompt/Tool 的区别、调用链、输出契约和评测依据见 [Skill 案例](docs/skill-case.md)
- 完整业务案例（制药企业 GMP 物料/成品仓：批记录、偏差、放行审批）见 [质量合规助手案例](docs/case-study.md)

## 评测（怎么证明有效）

| 评测 | 跑什么 | 成本 | 指标 |
|---|---|---|---|
| RAG 检索 | 61 题 × 9 份合成语料，**只重放检索、不出答案** | 零 LLM 花费 | recall@k / MRR |
| 生成 | 12 条正样本 + 8 条负样本，**真跑 RAG 生成** | 有花费 | 正确率 / 引用率 / 拒答率 |
| Agent 行为 | 8 条固定任务（含负样本/禁工具），**真跑 LLM** | 有花费 | 工具路由正确率 / 完成率 / 步数 / token / 拒答率 / 禁工具调用率 |
| 意图路由 | 14 条固定问法（含无外部工具回退） | 零 LLM 花费 | 路由准确率 / 各路由 precision·recall / 混淆矩阵 |
| Plan 执行 | 5 条多步任务（虚构医药+仓储），**真跑规划→执行→合成** | 有花费 | 任务成功率 / 平均步数 / token / 耗时 |
| 单变量 A/B | 同题集 baseline/variant，只改一个变量 | 视任务 | 指标差值 + 配对 bootstrap 区间 |

同一组题改参数重跑即可逐行对比。实测示例：

- **RAG 检索**：关 rerank 时 recall@1 = 0.59、recall@5 = 0.984、MRR = 0.772、NDCG@16 = 0.83；开 rerank 后都到 1.0。按题型看，扫描件 recall@1 0.333 → 1.0，表格 0.625 → 1.0，单文档 0.6 → 1.0。
- **生成**：12 条正样本正确率 91.7%、引用率 100%、引用正确率 100%；8 条负样本 8/8 干净拒答。
- **回流**：`make export-finetune` 导出三类——RAG 答案样本（instruction/input/output，只导正确且引用正确的正样本 + 干净拒答负样本）、Agent 轨迹（messages + tool_calls，只导成功且路由正确的任务）、DPO 偏好对（同一题多轮评测里一正一误才配成对）。导出前做最小清洗：去重、长度过滤、手机号/身份证/邮箱/密钥脱敏、引用编号清理。
- **Agent**：8 条任务，工具路由 1.0、完成率 1.0、平均 0.88 步、约 3071 token；负样本 3/3 干净拒答，禁工具任务 0 调用。
- **诊断/门禁**：`GET /eval/diagnosis` 做规则化 badcase 归因（检索/精排/生成/拒答）；`make eval-gate` 指标低于 baseline 阈值直接非 0 退出。每份评测报告都带 `prompt_version` 和 `dataset.sha256`（题集指纹），跨运行对比分数前先核对这两个是否一致；关键指标同时给 95% bootstrap 区间，生成评测可传 `repeat>1` 同题多跑看波动。
- **运维视图**：`make quality-report` 从 trace 聚合各阶段 p50/p95 耗时与 token 消耗；`/metrics` 给请求级计数/延迟，配合定位瓶颈。
- **评测套件**：`make eval-suite` 串起路由/检索（可选 `ARGS="--with-llm --gate --experiment rerank"`），输出统一汇总与非 0 退出码；操作说明见 `.claude/skills/eval-suite/SKILL.md`。
- **A/B 实验**：`make eval-experiment NAME=...`，三个变量都跑过：rerank 关→开 MRR 0.366→0.869（Δ+0.503，95% CI [0.445, 0.553]）；拒答收口关→开 refusal_rate 0.875→1.0、negative_cited_rate 0.125→0（修复误判正常回答的引用后重跑，correct_rate 0.917→1.0）；计划 schema 关→开 success_rate 0.2→1.0（Δ+0.8，CI [0.4, 1.0]）。报告带配对区间和 `comparable`，工作台「评测数据」展示对比表。

![RAG 检索 recall@1 对比](docs/images/eval-recall-at-1.svg)

评测会整体绕过检索缓存（`cache.bypass()`）：命中缓存会让分数虚高且不可复现。详细口径见 [评测说明](docs/evaluation.md)。

## 已知边界

项目明确区分"已实现"和"只是方案"：PostgresSaver 仍是每请求一个连接（未上连接池）、trace / 评测报告仍是 JSONL（多副本轮转有问题）、agent 评测只跑一轮（未做同题多跑波动）、MCP 只验证了自带示例 server。完整清单见 [设计与取舍](docs/design.md)。

## 文档

- [接口一览（含 SSE 事件格式）](docs/api.md)
- [MCP 工具接入（stdio / http、会话开销、切分判据）](docs/mcp.md)
- [部署与多副本（两档部署、鉴权、数据说明、踩坑）](docs/deployment.md)
- [设计与取舍（分布式组件、已知边界）](docs/design.md)
- [评测说明（三层评测、指标口径、已知边界）](docs/evaluation.md)
- [Agent Harness 层（能力矩阵、扩展点、生产级判断标准）](docs/harness.md)
- [业务案例：制药企业 GMP 物料/成品仓质量合规助手](docs/case-study.md)
- [五维代码审查报告（接口/异常/状态/解析/安全）](docs/audit.md)
- [架构决策记录（RRF / 存储 / 多副本）](docs/adr/)
- [变更记录](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

## License

[MIT](LICENSE)
