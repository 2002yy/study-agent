# 研究引擎退役审计（2026-11-30）

目标：只保留一套自主研究引擎。旧 RQCE/G18 Deep 停止承接新任务，按批次删除，
不等待真实实验全部结束；历史记录只保留读取与最小恢复能力。

本轮已完成：新深度研究默认进入自主路径（PR #734）；旧引擎代码未删。

## 1. 分类

### A. 共享能力（保留并继续优化）

| 能力 | 位置 |
| --- | --- |
| 搜索路由、平台检索、provider 兜底 | `src/web/search_router.py`、`src/web/tool_gateway.py` |
| 读取器（HTTP/浏览器/视频/ASR/OCR/PDF） | `src/web/browse_read.py`、`src/news/*`、`src/web/audio_read.py` |
| 证据行、来源表、引用绑定 | `src/web/research/*`、`src/domain/answer_links.py` |
| 运行仓储、检查点、取消 | `src/repositories/*`、`src/domain/runtime_entities.py` |
| 答案生成、发布门禁、引用治理 | `src/application/chat_service.py` |
| 费用账本与用量 | `src/llm_spend_guard.py`、`src/llm_usage.py` |
| 任务账本、Recall、上下文压缩（自主） | `src/tools/persistent_web_agent.py`、`src/llm_context.py` |

### B. 旧引擎专属（停止服务新任务，随批次删除）

| 模块 | 规模 | 调用方 | 处置 |
| --- | --- | --- | --- |
| `PersistentWebToolAgent._resolve_deep_research` | 162 行 | 仅 `resolve()` 的显式回退分支 | 批次 1 删除 |
| `WebLookupService._execute_deep` | 691 行 | `execute()` 中 `research_mode=="deep"` | 批次 1 删除 |
| `src/web/research/deep_planner.py` | 311 行 | 仅 `_execute_deep` | 批次 1 删除 |
| `WEB_RESEARCH_DEEP_*` / `WEB_DEEP_*` | 2 + 8 个文件引用 | 旧引擎与启发式 | 随代码删除（`WEB_DEEP_RESEARCH_ENABLED` 判据保留到路由统一后） |
| 旧深测 16 个文件（`deep.notes`/rounds 断言） | — | 仅旧引擎 | 批次 1 删除或改写为自主 trace |

### C. 待审计：升级/续跑相关

| 模块 | 现状 | 待定问题 |
| --- | --- | --- |
| `src/application/deep_trigger.py`（165 行）及 `DeepTriggerRunner` | app lifespan 启动 | 若只把旧 Deep 排队 → 批次 2 删除；若可调度自主研究 → 迁移为通用研究调度 |
| `src/application/deep_continuation.py` + `DeepContinuationService` | `runtime_repository` 已装配 | 它续跑的是旧 run；引擎删除后要么改为自主续跑，要么只保留历史查看 |
| `src/web/deep_research.py`（68 行） | 启发式 `should_use_deep_research` | 保留为“是否升级到深预算”的路由判断，不承载执行 |

### D. 历史兼容（保留最小实现）

- 读取旧 run/turn（`/research-runs`、`rag_snapshot.web_tools`）。
- 用旧 run 的 `source_block` 只生成答案（`answer_only`），不重跑研究。
- 进程崩溃后的 turn 恢复（`recover_stale_chat_operations`）。
- **不保留**：继续执行旧 run（`_execute_deep` 删除后，旧 run 不再可续跑）。
  若产品需要，改为“以旧 run 的已读来源为起点新建自主任务”。

## 2. 批次计划

### 批次 1（已完成）

1. ✅ `frontend/e2e/real-stack-deep-journey.spec.ts` 夹具已迁到自主确定性 `run_loop`
   （搜索→读取→跟进→读取），断言改为 `tool_trace.calls` 与用户可见行为（#735）。
2. ✅ 删除 B 组代码（`_execute_deep`、`deep_planner`、`_resolve_deep_research`、
   `WEB_DEEP_BACKEND`、`planner` 注入）与 9 个旧深测模块 + 3 个 planner 模块；
   自动升级链（C 组）保留到批次 2。
3. ✅ 验证：后端全量 pytest（CI）、两个浏览器套件、Ruff、mypy baseline。

### 批次 2（免费）

4. 普通联网研究统一到自主引擎（小预算 12 次调用/300 秒），删除旧语义/确定性链中
   不再被调用的分支；核查 `deep_trigger` 与 `deep_continuation` 的去留。

### 批次 3

5. 清理残留适配层、环境变量、文档与测试；确认 CI 只覆盖一套引擎。

## 3. 风险与现状

- 浏览器深测当前**显式钉在旧引擎**（`tools/real_stack_test_server.py` 设置
  `WEB_DEEP_BACKEND=legacy`），这是批次 1 的已知债务，不是产品默认。
- 自主引擎尚无真实 T1 质量证据；批次 1 只保证结构与回归，不代表研究质量。
- 删除旧引擎会失去“旧 run 续跑”能力；这是有意取舍，历史查看与 answer-only 保留。
- 付费实验独立授权，不在退役批次内。

## 4. 批次 1 的耦合点（2026-11-30 补充核查）

删除旧引擎前必须先处理三处**用户可见**的耦合，否则会出现功能回退：

| 耦合点 | 现状 | 影响 |
| --- | --- | --- |
| "重试研究" 按钮 | POST /research-runs/{id}/retry → WebLookupService.retry → execute() 的 deep 分支 | 删 _execute_deep 后深度 run 的重试直接失效 |
| 研究进度 | SSE 
esearch 事件读 
esearch_context.deep.steps（旧引擎写入） | 自主 run 不写 deep.steps，实时进度/阶段文案会消失 |
| 已读资料摘录 | 前端读 web_tools/deep.notes 两种形状 | 自主 trace 只有 calls，旧的标题/轮次字段不存在 |

因此批次 1 拆成两个 PR：

- **1a（先做）**：把重试路由改为对自主 run 走 agent resume（或明确改为“继续研究”聊天轮），
  并让进度/摘录只依赖通用字段（	ool_trace.calls、run 状态）。补一条离线测试锁住语义。
- **1b（随后）**：删除 _execute_deep、deep_planner、_resolve_deep_research、旧深测与配置；
  浏览器深测改为行为断言（完成、可停止、刷新可见、可恢复），不再断言 deep.notes/轮次。

这也解释了为什么不能"先删代码再修测试"：重试与进度是产品功能，不是测试内部结构。

## 5. 批次 1a 的产品语义（2026-11-30 裁定）

四种操作必须分开，不能共用一条路径：

| 用户操作 | 行为 |
| --- | --- |
| 重试研究 | 同一个 run 上恢复失败/中断的自主任务，保留原始问题、任务账本、读取记录、来源编号、未解决问题与累计费用；不重复已完成工作 |
| 继续研究 | 在已有资料基础上继续探索，允许追加要求（新的聊天轮 + 显式继承） |
| 重新生成答案 | 复用已有资料，只调用回答模型（nswer_only） |
| 重新研究 | 新建任务，从零开始，不继承状态 |

旧引擎 run 不再支持续跑执行；若用户要继续，创建新的自主任务并显式继承旧资料（只读）。

### 1a 的实现边界

1. POST /research-runs/{id}/retry 保留接口与按钮；对自主 run 改为 agent resume（同一 run）。
2. SSE 仍用现有 
esearch 事件，但内容改为通用字段：run 状态、	ool_trace.calls
   的实时变化、成功/失败读取数、任务账本；不再依赖 deep.steps，不展示固定阶段或百分比。
3. 已读资料摘录改用 source_id/
ead_id 与真实读取结果（标题、链接、正文预览、状态）；
   deep.notes 只保留只读兼容。
4. 浏览器测试覆盖：研究中进度更新、完成、停止、刷新可见、重试恢复、资料摘录。
5. 验收后再执行 1b 删除（执行器、规划器、调度、配置、回退开关、旧测试）。

注意：实时进度必须来自研究过程中持续写入的通用字段；若 	ool_trace.calls 只在结束时
落库，需要先补写入时机，而不是伪造阶段。
