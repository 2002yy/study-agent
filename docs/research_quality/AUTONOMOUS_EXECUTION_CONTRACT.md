# 自主研究执行契约（冻结 2026-11-30）

本文件冻结自主研究执行的三个契约：**恢复状态**、**检查点顺序**、**预算结算**。
后续精简重构（把 5 类职责分开）只能在不改变这些契约的前提下进行；
需要改契约时，先改本文件并说明理由，再改代码与守卫测试。

适用范围：`PersistentWebToolAgent._resolve_autonomous`（标准 / 深度两档），
以及它依赖的 `WebLookupService` / `WebLookupRepository` / `llm_client.run_tool_loop` /
`llm_spend_guard` / `llm_usage`。旧 RQCE/G18 Deep 与语义回退链已退役，不在本契约内。

## 0. 五类职责的归属

| 职责 | 唯一负责者 | 不负责 |
| --- | --- | --- |
| 研究状态与恢复 | `WebLookupRepository` + `WebLookupService`（create / begin_tool_trace / checkpoint / complete / fail / cancel / latest_owned_by_turn）；chat 侧 `research_continuity` | 不做检索决策，不调模型 |
| 检索及读取调度 | `AutonomousToolBudget`（`src/tools/research_budget.py`：配额、去重、读身份、缓存、来源表、任务清单）；`run_tool_loop` 的并行分组 | 不决定研究问题，不写最终答案 |
| 模型调用与预算 | `llm_client.run_tool_loop`（轮次/截止/停止原因）+ `llm_spend_guard`（reserve/ledger/scope）+ `llm_usage`（用量归因） | 不解释证据，不持久化研究状态 |
| 证据整理与发布 | `admit_tool_evidence`、`WebToolTrace.to_dict`、`web_lookup_service.record_tool_trace` 投影、`chat_research_publication` | 不重试研究，不改预算 |
| 诊断与性能观测 | `stop_state` 键、`recovery_summary`、`exploration_reads`、`provider_errors`、`performance_budget`、shadow telemetry（只读） | 不得成为判定或支付的依据 |

检索调度与预算上限已物理归入 `src/tools/research_budget.py`；`persistent_web_agent.py`
只保留执行上下文、恢复解析、提示词组装与持久化适配。

`_resolve_autonomous` 只做**组装**：解析恢复状态 → 建/取 run → 建预算闸门 → 组提示词 →
调一次 `run_tool_loop` → 结算并写最终 trace。它不应再承载上述任何一类职责的实现细节。

## 1. 恢复状态（冻结）

恢复状态分三层，权威顺序固定：

1. **run 检查点**（权威）：`WebLookupRun.research_context`
   - `run_kind`（`autonomous_research` / `chat_tool_loop` / 旧值只读）
   - `research_mode`（`standard` / `deep`）
   - `owner`（`thread_id` / `turn_id`）
   - `attachment_material`（已解析的附件正文；续跑复用，不重新解析）
   - `tool_trace.calls`（含正文的展示调用）、`tool_trace.evidence_calls`
   - `continuity`：`tasks`、`sources`、`read_ids`、`unusable_reads`、`question`、`usage`
   - `run_attempt`（每次写入 +1，只增不减）
2. **run 列**：`status`、`stop_reason`、`version`、`active_operation_id`、`query_attempts`、
   `selected_sources`、`items`。
3. **chat turn 快照**（补充）：`rag_snapshot.web_tools` 的 `calls`、`resume_calls`、
   `research_tasks`、`stop_reason`、`continuity_gap`、`run_id`、`query`。

冻结规则：

- **合并**：多层恢复用 `merge_calls(older, newer)`，身份是 `read_id`（无 id 时退回请求身份：
  URL + 片段 + 模式 + 视频窗口 + OCR + 评论页 + 读取深度）。旧层在前、新调用在后，同身份只留一条。
- **来源优先级**：同一 turn 有多个 run 时，`latest_owned_by_turn` 的最新 run 检查点优先于
  chat turn 快照；turn 快照只在确实带有调用时使用（崩溃后可能从未提交）。
- **恢复标注**：被恢复的调用一律标 `resumed=True`，结果同样带 `resumed`；问题不同（规范化后
  不等）时标 `cross_task=True`，并在提示词里声明这些读取是线索、不能当作本轮新证据。
- **本轮证据边界**：恢复调用只用于重建来源表/读取表；本轮 `evidence_calls` 只来自本轮采纳结果，
  恢复调用不重复计数为读取，也不计入 `read_count`。闸门判定不可用的读取（空正文、读取失败、
  JS/反爬挑战页，或显式 `answer_eligible=False`）在结果上同时标 `read_usable=False` 与
  `answer_eligible=False`，只能作为探索记录，不能进入 `evidence_calls`。

### 1.1 读取语义分级（2026-12-01 修订，冻结）

五个问题必须分开回答，不能用一个阈值代替：

| # | 问题 | 判定者 | 规则 |
| --- | --- | --- | --- |
| 1 | 网络读取是否成功 | reader / provider | `ok` 为真；否则 `failed` |
| 2 | 返回内容是否真实可用 | `classify_read_outcome` | 空正文、JS shell、反爬挑战页 → `unusable` |
| 3 | 正文是否足够充分、是否值得继续读 | `classify_reader_result`（`short_doc` 等） | 只是继续读取的提示，不是证据裁决 |
| 4 | 内容是否具有答案证据资格 | `classify_read_outcome` + admission | 1 成功且 2 可用即可；短正文仍有资格 |
| 5 | 最终是否被答案采纳 | `admit_tool_evidence` / 引用绑定 | 独立的采纳与引用统计 |

因此：**`SHORT_CHAR_THRESHOLD`（800）不是证据门禁**。短正文可以被引用；只有读取失败、
空正文、反爬/JS 壳页和显式不可用才被拒绝。`read_usable` 表示“结构上可用”（进入来源表与
缓存），`answer_eligible` 只在这类不可用时为 `false`。
- **只读旧 run**：`retry`/`resume` 只接受 `run_kind=autonomous_research`；旧 run 返回 409，
  可查看 / 导出 / `answer_only`，不可续跑。
- **附件**：续跑优先复用 run 上已存的 `attachment_material`；调用方没有新附件时才回填。

## 2. 检查点顺序（冻结）

状态机与写入顺序：

```
create(status=pending)
  → begin_tool_trace / begin_operation(status=running, active_operation_id=op)
  → record_tool_trace(final=False)   # 0..N 次，每轮工具批次之后
  → 恰好一次终态写入：complete | fail | finish_cancel
```

冻结规则：

- **先建后跑**：run 必须在任何 provider 访问之前创建（恢复依赖这个顺序）。
- **单一写者**：每轮检查点必须带当前 `operation_id`；被新 operation 取代的写者写入时
  必须失败（`ResearchCancelled`），不得覆盖新状态。
- **检查点在轮后**：`on_round` 在工具批次执行完、下一次模型调用之前触发；中途取消时，
  已完成批次仍要先落盘，再返回部分证据。
- **终态唯一且最后**：终态写入之后不再写检查点。最终 trace 的 `calls` = 恢复层 + 本轮调用，
  正文用 `hydrate_calls` 还原；`final=False` 的检查点可以有多次，`final=True` 只能有一次。
- **正文与续跑状态分离**：检查点里 `tool_trace.calls` 保留正文（有界），`continuity` 只放
  无正文的任务/来源/读取身份，避免续跑路径重复传正文。
- **停止原因映射**（循环 `reason` → 记录 `stop_reason`）：

  | 循环 reason | 记录值 |
  | --- | --- |
  | `completed` | 由证据推导（`read_backed_tool_evidence_found` / `search_candidates_only` / `providers_returned_no_results` / `no_tool_calls`） |
  | `provider_error` | `chat_tool_loop_failed` |
  | `cancelled` | `user_cancelled` |
  | `deadline` / `model_call_budget` / `max_rounds` / `spend_reserve` / `continuation_limit` / `unfinished_gap` | 有调用时 `sources_partially_read`，否则 `no_tool_calls` |

- **错误优先级**：运行时错误 > 持久化错误 > 检查点错误；取消是终态，不追加持久化错误。
- **重启恢复**：被杀进程留下的最近一轮检查点必须足以恢复（来源表、任务、读取身份）；
  接管者是新 operation，旧写者之后的写入一律拒绝。

## 3. 预算结算（冻结）

- **单一付费作用域**：整次研究（含所有规划轮）包在
  `spend_scope(run_id, operation_id, purpose="autonomous_research", experiment=experiment_id())` 里；
  最终答案生成在该作用域之外，按会话轮结算。一次实验预算覆盖整个样本，而不是只覆盖最终答案。
- **答案预留**：`spend_reserve_cny=_answer_spend_reserve_cny(deep)` 传给循环；余额不足以支付
  “预留 + 下一次最坏请求”时循环以 `reason=spend_reserve` 停止。预留本身不是花费。
- **硬上限唯一权威**：`llm_spend_guard` 的 reserve/ledger 是唯一硬上限；循环不自行发明可用余额，
  读不到余额时交给 `reserve_call` 判定。失败/取消不退还已发生的用量。
- **时间预算分层**：检索窗口 = `AutonomousBudget.max_seconds`；写作窗口单独预留
  `ANSWER_GENERATION_RESERVE_SECONDS`（180s），通过 `answer_deadline` 传下去，
  进程本地值，不进入持久化证据，也不构成授权。
- **用量归因**：`_observed_usage` 先按 `research_run:{run_id}` 取账本，空则退回
  `turn:{owner_turn_id}`，标签写明来源；不把别的路径的调用算进本次研究。
- **无授权不付费**：排队/续跑的研究中追加消息不会自动触发新的付费调用；预算、模型、
  实验上限的变更需要单独授权。

## 4. 现状：`_resolve_autonomous` 内部共享可变状态（2026-11-30 审计）

| 名称 | 类型 | 写者 | 读者（隐式捕获） | 归属职责 |
| --- | --- | --- | --- | --- |
| `service` | `WebLookupService \| None` | 组装时一次 | 取消、持久化、恢复 | 状态与恢复 |
| `run` | `WebLookupRun \| None` | 创建/恢复时一次 | 取消、检查点、终态、用量 | 状态与恢复 |
| `operation_id` | `str` | 创建/恢复时一次 | 取消、检查点、终态、作用域 | 状态与恢复 + 预算 |
| `budget` / `deadline` / `started` | 数值 | 组装时一次 | 状态行、取消、最终 trace | 预算 |
| `gate` | `AutonomousToolBudget` | 循环内自增（加锁） | 状态行、检查点、终态统计 | 检索调度 |
| `stop` | `dict` | `run_tool_loop` 写入 | 状态行、终态组装 | 诊断 + 预算 |
| `checkpoint_resume` | `list` | 恢复解析时一次 | 每轮检查点、终态 | 恢复 |
| `user_urls` | `tuple` | 组装时一次 | 每轮检查点、证据采纳 | 证据 |
| `query` / `user_input` / `deep` | 值 | 组装时一次 | 提示词、trace、状态 | 组装 |
| `calls` / `trace_error` / `persistence_error` | 值 | 循环后 | 终态组装 | 发布 |

内部闭包及其隐式依赖：

- `continuity_snapshot()` → `gate`、`run`、`query`
- `state_provider(evidence, next_round)` → `gate`、`stop`、`budget`、`deadline`
- `should_cancel()` → `service`、`run`、`operation_id`
- `persist_round(rows)` → `run`、`checkpoint_resume`、`gate`、`user_urls`、`user_input`、
  `operation_id`、`stop`、`continuity_snapshot()`

这些闭包是本文件第 1–3 节契约的实际写者，却靠外围变量隐式连接；重构目标是把它们变成
带显式字段的执行上下文对象，且不改变任何顺序与归属。

## 5. 分批精简顺序与状态（2026-11-30 更新）

1. **冻结**（本文件 + `tests/test_autonomous_execution_contract.py`）：顺序、恢复标注、
   续跑状态无正文、取消终态、预算作用域与答案预留。**已完成**。
2. **显式上下文**：把上述闭包收进 `_AutonomousExecution`，字段即第 4 节的状态表；
   `_resolve_autonomous` 只做组装与结算。**已完成**（415 → 276 行）。
3. **恢复解析**：`prior_state` / `resume_*` / `same_question` / 续跑提示提取为
   `_resume_plan` + `_continuation_block`，输入是显式数据。**已完成**。
4. **提示词组装**：问题、上下文、附件、续跑块与预算数字收进 `_research_messages`，
   与执行状态分离。**已完成**（`_resolve_autonomous` 245 行）。
5. **测试去重**：`FakeService` / `FakeRunLoop` / `autonomous_agent` 收敛到
   `tests/support/autonomous.py`；`test_persistent_web_agent` 的内联 service 与
   `_ResumeService` 已迁移。**已完成第一轮**。仍保留：该文件里两处刻意不同的 fake
   （六次超时的唯一 run id、必须拒绝 legacy Deep 的 `execute` 守卫）、`test_d1_r0_d2_fixes`
   的 `FakeGateway`、以及各文件自带的 gateway stub；它们的差异本身是测试意图，不再强行合并。

## 6. 守卫测试映射

| 契约 | 守卫 |
| --- | --- |
| 先建 run 再访问 provider | `tests/test_research_run_recovery.py::test_create_persists_planned_run_before_provider_access` |
| 被取代的写者不能写 | `tests/test_research_run_recovery.py::test_stale_owner_cannot_write_after_new_operation_takes_over`、`tests/test_research_sigkill.py::test_the_killed_process_cannot_write_after_being_replaced` |
| 每轮检查点在终态之前 | `tests/test_autonomous_research.py::test_partial_rounds_are_persisted_before_the_final_trace` |
| 失败仍保留部分证据 | `tests/test_autonomous_research.py::test_provider_failure_keeps_partial_calls_and_reports_the_error` |
| 损坏的读取不得成为证据 | `tests/test_autonomous_execution_contract.py::test_an_unusable_read_is_exploration_not_answer_evidence` |
| 短正文仍是证据 | `tests/test_autonomous_execution_contract.py::test_a_short_but_normal_read_remains_answer_evidence` |
| 研究在实验作用域内 | `tests/test_autonomous_research.py::test_autonomous_loop_runs_inside_the_experiment_spend_scope` |
| 用量归因 run → turn | `tests/test_research_usage_attribution.py` |
| 被杀后的检查点恢复 | `tests/test_research_process_recovery.py`、`tests/test_research_sigkill.py` |
| 同 run 续跑不分叉 | `tests/test_research_retry_resume.py::test_agent_resume_attaches_to_the_same_run` |
| 旧 run 拒绝续跑 | `tests/test_research_retry_resume.py::test_route_refuses_to_resume_a_retired_run` |

`tests/test_autonomous_execution_contract.py` 补齐上面没有覆盖的：恢复调用标注
（`resumed` / `cross_task`）、续跑状态不含正文、取消只写一次终态（`final=True, stop_reason=user_cancelled`，由 run 仓储收敛为取消，不再追检查点）、
`spend_scope` 同时绑定 run 与 operation、`answer_deadline` 等于检索截止 + 写作预留。

## 7. 不在本契约内

- 检索质量（选哪个词、读哪一页、证据是否足够）由研究能力验收（T1）单独评估。
- 旧的 `research_shadow_seam` 等只读观测模块、旧测试集合命名：可清理，但不改变本契约。
- 排队追加问题的交互形态（完成后继续 / 停止后带要求继续）属于产品交互，不改执行顺序。
