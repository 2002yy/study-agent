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
| 重新生成答案 | 复用已有资料，只调用回答模型（answer_only） |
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

## 6. 批次 2 收口与生产入口清单（2026-11-30）

### 已合并

| 批次 | PR | 内容 |
| --- | --- | --- |
| 1a | #735 | 重试复用同一 run、trace 进度、浏览器夹具迁移 |
| 1b | #736 | 删除 RQCE/G18 Deep 执行器、规划器与专属测试 |
| 2a | #737 | 删除 Deep-1..3 / Standard 自动升级链、交接、执行、发布 |
| 2b | #738 | 普通研究默认自主；旧 run 续跑明确拒绝 |
| 2c | #739 | 附件材料进入自主研究提示词（复用既有解析/视觉/权限） |
| 2d | #740 | 删除旧标准研究执行栈、claim engine、active runtime、旧评测重放执行 |

累计净删除约 **5.4 万行**（生产 + 测试，不含本批）。

### 生产研究执行入口（唯一一套）

1. POST /chat → ChatService.start_turn/generate/stream → resolve_web_tools →
   PersistentWebToolAgent.resolve → _resolve_autonomous（standard / deep 两档预算）。
2. 确定性快捷路径（不进入研究执行器）：用户提供 URL、GitHub/PR、平台 site_key、
   视频/ASR/OCR 等由 known_source / _requires_planned_tools 走共享工具链。
3. 非研究工具调用：WebToolAgent 共享 web 工具循环。
4. 只复用已存来源生成答案：answer_only（不重跑研究）。

/research-runs/{id}/search 已删除；
etry/
esume 只接受 
un_kind=autonomous_research，
旧 run 返回 409 并提示新建研究或在聊天中继续。WEB_AUTONOMOUS_RESEARCH 关闭时不再回退语义链，
只保留共享 web 工具路径。

### 共享能力（保留）

搜索路由与 provider 兜底、浏览器/HTTP 读取、PDF/视频/ASR/OCR、GitHub 工具、
候选排序与证据门禁、引用与来源绑定、任务账本与 recall、spend guard 与 usage、
附件解析与受控视觉、shadow telemetry（只读观测）。

### 历史兼容层（只读）

旧 run 的 GET/list/events、answer_only、deep.notes/deep.steps 只读投影、
LEGACY_RESEARCH_STOP_REASONS / LEGACY_RESEARCH_FAILURE_CODES（旧值可读、新 writer 不可写）、
前端 recovery 面板对 autonomous run 的恢复提示。

### 本批删除（2e）

- 前端无调用方的 webLookupController.lookup、createResearchRun/executeResearchRun/
  loadResearchFollowUpCandidate 包装与专属测试。
- _resolve_semantic（253 行）及其 20 个专属语义回退测试、2 个语义授权守卫测试。

### 明确残留与下一批

- research_shadow_seam 等旧语义辅助模块已无生产入口，仍有测试引用，留待按需清理。
- 研究中追加问题的交互仍是 steer → 409；下一批改为“确认停止并以新要求继续
  （复用 continuation_of_turn_id，保留已读资料）”或“保留输入待研究结束”，
  不恢复旧转向执行系统，不自动触发付费调用。
- 真实研究质量（T1）需单独预算授权后执行。
- 执行契约（恢复状态 / 检查点顺序 / 预算结算）已冻结在
  docs/research_quality/AUTONOMOUS_EXECUTION_CONTRACT.md；本批重构只在其边界内移动代码。

