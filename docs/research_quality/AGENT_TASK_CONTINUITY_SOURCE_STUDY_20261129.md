# 成熟 Agent 的任务连续性：Codex / OpenCode / DSH 模块级源码对照（2026-11-29）

范围：只研究**任务管理、工具结果存储、多级压缩、会话恢复、Prompt Cache、子代理**六个模块。
不重复已完成的核循环、Stop Hook、预算上限综述（见 `BUDGET_CONTRACT_20261128.md`、
`RESEARCH_COMPLETION_AND_RECOVERY_20261128.md`）。Claude Code 的对应结论见
`CLAUDE_CODE_SOURCE_STUDY_20261128.md`，本文只在横向表中引用，不重抄。

## 0. 固定版本与许可

| 项目 | 仓库 | 固定 commit | 许可 | 用途 |
| --- | --- | --- | --- | --- |
| Codex | `openai/codex` | `065e18b04021008e2e7d504db8dc50275f589f73` | Apache-2.0 | 读机制，可借鉴实现 |
| OpenCode | `anomalyco/opencode` | `eeeeaa0db3c18567bccbd2fca68b9cc6fe6227ee` | MIT | 读机制，可借鉴实现 |
| DeepSeek Harness (DSH) | `deepseek-ai/deepseek-harness` | `4b399c39a6d1479cd84ca591b4d7c88e24d38a96` | MIT | 读机制，可借鉴实现 |
| Claude Code | `PM-Shawn/claude-code-source` | `ae56bff1abdb503b2673122e23060c08bafd7bbb` | 无许可证 | 只读研究，不复制 |

本文所有行号都对应上述 commit 的原始文件；引用的是机制与数据形状，不是逐行搬运。

## 1. 三个问题的直接答案

| 问题 | 成熟 Agent 的共同答案 | 关键差异 |
| --- | --- | --- |
| 怎么记住“我正在做什么” | 模型维护一份**整表快照**（todo/plan），宿主只负责持久化与展示，不用它当执行门禁 | Codex 限“同时一个 in_progress”；OpenCode/DSH 允许多个并行 |
| 怎么记住“我已经发现了什么” | 原始内容不塞进摘要：工具结果要么截断保留头尾，要么落盘/落事件，正文始终可按 id 取回 | Codex 走截断 + 可跨窗口保留；OpenCode 落盘 7 天；DSH 用可重放事件 + 影子价格 |
| 中断后怎么继续 | 恢复的是**状态**，不是“再问一遍”：待办、已读来源、未完成缺口、停止原因、上一轮请求前缀都要能重建 | OpenCode 有 resume 计数与孤儿 claim；DSH 在副作用前强制 checkpoint；Codex 先恢复祖先再恢复子代理 |

这三条正好对应 Study Agent 当前缺的三件事：轻量任务账本、来源/读取记录跨轮持久化、
同一研究任务中断续跑。

## 2. Codex（`065e18b0`）

### 2.1 任务管理：`update_plan` 是 UI 清单，不是执行门禁

- 工具名 `update_plan`，参数是 `{ explanation?, plan: [{step, status}] }`，
  状态只有 `pending / in_progress / completed`：
  `codex-rs/protocol/src/plan_tool.rs` L7–30，schema 在
  `codex-rs/core/src/tools/handlers/plan_spec.rs` L7–57。
- 描述明确要求“同一时间最多一个 `in_progress`”（plan_spec.rs L44–47）。
- Handler 不执行任何任务，只发 `EventMsg::PlanUpdate` 并返回固定文本
  `"Plan updated"`：`codex-rs/core/src/tools/handlers/plan.rs` L85–95。
- 它和 **Plan mode** 是两件事：Plan mode 下调用 `update_plan` 会被拒绝
  （plan.rs L85–89）。这避免了“计划模式”和“待办清单”互相冒充。

可借鉴：账本只服务模型与用户观察，不参与发布门禁；整表替换，避免增量合并的歧义。
不适合照搬：`in_progress` 唯一性对并行研究过严，Study Agent 允许多个子问题同时进行。

### 2.2 工具结果：截断有边界、有标记、有保留策略

- 文本截断保留头尾、删中间，并插入 `…N tokens/chars truncated…` 标记：
  `codex-rs/utils/string/src/truncate.rs` L26–54。
- 工具输出在进入模型前统一加头部：
  `Warning: truncated output (original token count: …) / Total output lines: …`，
  再套用字节或 token 策略：`codex-rs/utils/output-truncation/src/lib.rs` L54–96。
- 混合内容（文本/音频/图片）按 `TruncationPolicy` 逐项预算，音频保留原 token 计费，
  不会因为截断把音频的账算错（lib.rs L271–356）。
- 被标记 `retain_across_windows` 的独立工具输出可以跨压缩窗口保留：
  `codex-rs/core/src/compact_retained_tool_outputs.rs` L8–19。
  这是“正文可以不进摘要、但仍属于历史”的显式机制。

与 OpenCode 的差别：Codex 这一层不落盘，重点是**有损但有标记**；完整正文仍在
rollout/thread store 里，压缩只改变模型可见历史。

### 2.3 多级压缩：前台替换 + 后台预压缩

- 被替换历史的选择顺序是：显式 pinned 项 → 最近用户消息（上限 20k token，
  `COMPACT_USER_MESSAGE_MAX_TOKENS`）→ 摘要放最后：
  `codex-rs/core/src/compact.rs` L69、L733–859。
  超出预算的用户消息会按头尾截断，并标记“保留来源不完整”（compact.rs L780–843）。
- 摘要不是唯一保留物：`insert_initial_context_before_last_real_user_or_summary`
  把初始上下文插到最后一条真实用户消息/摘要之前（compact.rs L672–706）。
- 后台压缩在超过阈值百分比时启动，但会绑定当次 `history_version / model / compaction_hash /
  auth_owner`；任何一项变了，候选结果直接丢弃：
  `codex-rs/core/src/session/async_compaction.rs` L54–154、L156–199。
  这解决“压缩完成时历史已经变了”的竞态。

可借鉴：压缩结果要带**版本校验**；摘要与“必须保留的原始项”分开。
不迁移：后台压缩服务与远程 compaction 协议，Study Agent 当前不需要第二套生命周期。

### 2.4 会话恢复：先恢复祖先，再恢复子代理

- `load_suspended_child` 先沿 `parent_thread_id` 建链、做环检测，再按祖先到子代理顺序
  逐个恢复 runtime 与权限：`codex-rs/core/src/agent/control/resume.rs` L26–90。
- 子代理 runtime 不在时，从 rollout 恢复，然后重新取 thread：
  resume.rs L95–130。
- 压缩记录里单独保存恢复元数据：thread clock floor、冷恢复后允许续跑的 turn identity、
  上一轮用户设置：`codex-rs/history/src/compaction_resume_metadata.rs` L15–60。
  这保证“压缩之后继续”不会把旧 turn 当成新 turn，也不会丢模型/权限设置。

### 2.5 Prompt Cache 与子代理续跑

- `prompt_cache_key` 有三种策略：`SessionDerived`（默认用 session id）、`Custom`、`Omit`；
  key 跨 turn 稳定，子代理继承同一策略：
  `codex-rs/core/tests/suite/prompt_cache_key.rs` L37–80、L100 起。
- `followup_task` 不是“往旧 turn 塞消息”，而是以 `TriggerTurn` 模式给目标代理开一个新 turn：
  `codex-rs/core/src/tools/handlers/multi_agents_v2/followup_task.rs` L24–48。
  目标代理的持久 thread 是恢复单位，消息只是触发器。

## 3. OpenCode（`eeeeaa0d`）

### 3.1 任务管理：四状态、整表替换、权限前置

- 工具 `todowrite`，输入是完整 `todos` 数组；每条只有 `content + status`，
  状态为 `pending / in_progress / completed / cancelled`：
  `packages/core/src/tool/plugin/todo.ts` L10–27。
- 执行前走统一 permission 检查，返回内容不是 JSON 而是人类可读摘要
  （`3/5 completed, 1 in progress`），同时把完整列表放进 `metadata`：
  todo.ts L42–75。
- 工具描述要求“3 步以上或用户明确要多任务时主动用；每次发送完整列表；只在变化时调用”：
  `packages/core/src/tool/todowrite.txt` L1–9。
- 允许多个 `in_progress`（摘要会列出全部进行中项）。

可借鉴：`cancelled` 状态比“删除”更适合研究（放弃的子问题仍应可见）；工具返回摘要而非
整表 JSON，减少上下文占用。

### 3.2 工具结果：大输出落盘，上下文只留标记

- 默认上限 2000 行 / 50 KiB，文件保留 7 天：
  `packages/core/src/tool-output.ts` L13–15。
- 超限时：先按“行数或字节数先到者”截断，完整内容写入
  `tool-output/tool_<id>`，再在正文里插入
  `[showing lines 1-N of M; full output saved to <path>]`；
  写盘失败也要给出失败原因，不能假装保存成功：tool-output.ts L96–165。
- `metadata.truncated / outputPath` 随结果返回，后续工具可按路径再读。

这是本轮最直接可借的机制：Study Agent 的 `research_recall` 已经是“按 id 取回”，
但读取结果仍可能把 30k 正文塞进上下文。应改成“正文落已有存储 + 预览 + read_id 指针”。

### 3.3 多级压缩：后台预计算 + 保留尾部 + 五级降级

- 关键常量：压缩后至少保留 `RESERVE_MIN=16k`、预留 15% 窗口、摘要输出下限 32k、
  transcript 每段裁剪 2000 字符、缓存寿命 5 分钟、提前 60k token 启动后台摘要：
  `packages/core/src/session/compaction.ts` L129–173。
- 摘要 transcript 有 5 级降级：完整 → 裁剪工具输出 → 去掉工具输出并裁剪工具输入 →
  只留用户文本 → 整段省略；实现按 level 逐条渲染：
  compaction.ts L143–153、L1116–1155。
- 保留的最近消息不复制进摘要，只用 `metadata.keepID` 指向；历史读取时在内存中
  重建这段文本：compaction.ts L1060–1081；`packages/core/src/session/history.ts` L241–280。
- 后台摘要复用“刚刚处理过的前缀”，因此能命中 prompt cache；摘要先**持有不替换**，
  等真正需要压缩时才换入，避免每次预计算都改写前缀：
  compaction.ts L349–420、L434–463。
- 历史读取从最近一次完成的压缩开始；如果该窗口不可重放，就回退到上一次压缩：
  history.ts L202–239。
- 子代理与后台任务在压缩时单独快照：最多 20 个子代理（运行中优先，另加最多 10 个最近空闲），
  最多 20 个后台任务，shell 命令截到 200 字符：
  `packages/core/src/session/compaction-subagents.ts` L12–80、
  `packages/core/src/session/compaction-background.ts` L10–60。

可借鉴：保留尾部用“引用”而不是复制；压缩摘要单独列出“仍在运行的子任务/后台任务”。
不迁移：五级 transcript 与后台预计算服务，复杂度高于 Study Agent 当前收益。

### 3.4 会话恢复与 Prompt Cache

- Session 有显式 claim：`time_suspended` 表示被占用，`resume_attempts` 持久计数；
  release 时清零；父会话删除后清理孤儿子会话 claim：
  `packages/core/src/session/store.ts` L85–100、L256–301。
  启动时能识别“上一进程崩溃留下的未完成 turn”。
- Prompt cache 是自动断点策略：默认在最后一个工具定义、system 段末尾、以及会话尾部
  放 ephemeral 断点，总共 4 个槽位；手写断点优先，自动只填剩余槽位：
  `packages/ai/src/cache-policy.ts` L1–12、L105–160。
- 提供商差异被显式编码：Gemini 只用最后一个断点（否则每一步都写新缓存）、
  Qwen 忽略工具定义断点、OpenRouter 等走隐式缓存（cache-policy.ts L57–90、L231–245）。

可借鉴：缓存断点要避开“每轮都变的尾部内容”；压缩摘要不要无故改写稳定前缀。
不迁移：多家 provider 的断点矩阵；Study Agent 只服务当前 provider，按实际支持实现即可。

## 4. DeepSeek Harness（`4b399c39`）

### 4.1 任务管理：`todo/write` 是日志事件，不进入摘要

- 每条 todo 只有 `content + status`（`pending / in_progress / completed`），
  整表替换、last-write-wins：`packages/todo/tool-todo/src/types.ts` L20–40。
- `todo/write` 是**log-only** 事件，不产生模型消息；投影 `todos` 明确标记为
  `SessionProjectionSummaryExcluded`，即当前待办不塞进会话摘要 payload：
  types.ts L42–60。
- 多个任务可同时 `in_progress`（注释明确“parallel work may mark several”）。

这给出一个和 Codex/OpenCode 不同的取舍：待办是**独立持久投影**，不是消息历史的一部分。
对 Study Agent 正合适：账本不参与发布门禁，也不应被压缩摘要改写或吞掉。

### 4.2 工具结果：模型无关的确定性裁剪 + 可重放

- `ToolResultPruner` 不调用模型，按 Unicode code point 保留头/尾、删除中间，
  对每个超预算 `tool/result` 生成替换节点：
  `packages/compaction/compaction-tool-result-pruner/src/index.ts` L83–134。
- 替换前先追加 `compaction/prune` 事件，记录被遮蔽节点与 token 估值（影子价格），
  纯消费者可以据此扣账，不需要维护每节点状态；原始事件仍在日志里可重放：
  index.ts L136–190。
- 只处理“当前 surface”的节点；历史事件不被删除，恢复时仍能拿到原文。

可借鉴：裁剪必须是**可重放、可计价、可解释**的替换，而不是就地丢内容。
不迁移：surface/seq/影子价格整套事件模型，Study Agent 没有对应的事件溯源层。

### 4.3 多级压缩：锁、平衡边界、摘要复用前缀

- 压缩是独立 capability seam，事件为 `compaction/start / summary / end`，
  三个都是 log-only；摘要通过一条带 `surfaceOp: replace` 的 `user/message` 换入：
  `docs/subsystems/compaction.md` §The `compaction/*` session events。
- 锁覆盖整个操作：先写 `start`，再摘要、写 `summary`、落替换消息，最后 `end`；
  崩溃留下“有 start 无 end”的孤儿锁，可检测；新一轮 `session/end-seed` 之前的孤儿锁
  视为旧生命周期并忽略：同上。
- 区域边界保持 tool-call/tool-result 配对，允许压缩一个超大 turn 的早期闭合步骤：
  `packages/compaction/compaction/src/tool-pairing.ts`；
  边界函数 `toolPairingBalancedBefore/After` 由 seam 导出。
- 压缩前可选先跑 `ctx.toolResultPruner`，再重新计量、选择范围；没有摘要也能推进 surface：
  同上 §The service。
- 摘要请求复用会话的 system prompt、工具定义和前缀消息，以对齐 prefix cache；
  摘要输出必须完整，截断到 token 上限会明确报错而不是产出半份 checkpoint：
  `packages/compaction/compaction-basic/src/summarizer.ts` L31–90、L124–165。
- 阈值/保留比例有约束：`retainTokens < thresholdTokens`，否则配置直接失败：
  `packages/compaction/compaction-basic/src/config.ts` L191–208。

可借鉴：压缩开始/结束要有持久标记；恢复时先判断“上次压缩是否完成”，不要假设。
不迁移：surface 位置语义与锁协议。

### 4.4 会话恢复：副作用前 checkpoint，fail-closed

- JSONL 持久化，live write 批量上限 200 ms；打开时先截断撕裂的物理尾部：
  `packages/session/session-persistence-jsonl/src/storage.ts` L37、L50–51、L322–355。
- 语义 checkpoint 放在三个位置：模型请求发出前、顶层工具 dispatch 前、每个 step 之后；
  checkpoint 失败则**不调用**下游 adapter / 工具体：
  `packages/session/session-checkpoint-policy/src/index.ts` L40–85。
- 可续跑子代理必须加载 session persistence 与 session query；冷恢复加载持久 descriptor，
  descriptor 损坏时明确报“不能恢复”，而不是悄悄新建：
  `packages/subagent/subagent/src/manager.ts` L1219–1250、L1360–1370、L866。
- 子代理结束时给父会话一条 `subagent-settled` 通知，带精确 `stopReason`
  （completed/aborted/max-tokens/refusal/error）；父会话拿不到子代理完整 transcript，
  只有最终答案与证据：`packages/subagent/subagent/src/continuation-messages.ts` L100–160。

可借鉴：恢复点放在“会产生外部副作用”的边界之前；恢复失败要显式失败，不能假装新任务。

## 5. 横向对照（只列本文六个模块）

| 模块 | Codex `065e18b0` | OpenCode `eeeeaa0d` | DSH `4b399c39` | Study Agent 当前 |
| --- | --- | --- | --- | --- |
| 任务清单 | `update_plan`，3 状态，单 in_progress，UI 事件 | `todowrite`，4 状态，可多 in_progress，权限前置 | `todo/write` 日志事件，3 状态，独立投影且不进摘要 | 无 |
| 工具结果 | 头尾截断 + 明确标记；可跨窗口保留 | 2000 行/50 KiB 内联，超出落盘 7 天 + 路径标记 | 确定性头/中/尾裁剪，影子价格，可重放 | 30k 正文本地保存 + `research_recall`，尚无预览/落盘 |
| 多级压缩 | 前台替换 + 后台预压缩，版本校验 | 后台预计算 + keepID 尾部 + 五级降级 | 锁事件 + 先裁剪后选范围 + 配对边界 | 检查点 + 摘要/笔记/来源块，无独立压缩生命周期 |
| 会话恢复 | rollout + 祖先链 + resume metadata | claim / resume_attempts / 最近压缩窗口 | 副作用前 checkpoint，fail-closed | 同一 run 重试可续，跨 turn 来源表未持久化 |
| Prompt cache | session/custom/omit 缓存键，跨 turn 稳定 | 自动 4 断点 + provider 差异 | 摘要复用 system/tools/前缀 | 未显式管理 |
| 子代理 | followup_task 开新 turn，冷恢复先祖先 | 持久子会话 + 压缩时状态快照 | 可续跑 + 冷恢复 + 结构化结束通知 | 暂缓 |

Claude Code 的同模块结论（多级压缩、Todo、sidechain、续跑提示）见
`CLAUDE_CODE_SOURCE_STUDY_20261128.md` §2、§4，本表不重复。

## 6. 对 Study Agent 的取舍

### 6.1 应该借

1. **任务账本作为独立持久投影**（DSH 取舍）：整表替换、模型维护、UI 可见，
   不进摘要、不做发布门禁。状态用 `pending / in_progress / completed / cancelled`
   （OpenCode 的 cancelled 有用），允许多个并行。
2. **正文与预览分离**（OpenCode）：读取结果进入上下文的是有界预览 + `read_id`；
   完整正文留在已有存储，`research_recall` 按 id 取回。这样第 30 轮不会因为
   20 条 30k 正文而爆上下文。
3. **恢复点放在副作用前**（DSH）：续跑前先确认当前 checkpoint 完整；
   恢复失败显式说明，不新建一个“看起来一样”的任务。
4. **压缩结果版本校验**（Codex）：续跑时如果来源/计划版本已经变化，
   旧摘要不能直接当当前状态使用。
5. **待办与后台任务分开快照**（OpenCode）：账本里除了子问题，还应列出仍在进行的
   读取/检索任务，避免压缩后模型以为它们已经完成。

### 6.2 不迁移

- Codex 的后台压缩服务、远程 compaction 协议与 `retain_across_windows` 元数据层。
- OpenCode 的五级 transcript 渲染、provider 缓存断点矩阵、完整 SQLite 事件模型。
- DSH 的 surface/seq/影子价格事件溯源与 capability seam 拆分。
- 任何形式的“Todo 未完成就禁止发布”的硬门禁。

### 6.3 第三批实现映射

| 目标 | 复用的现有能力 | 新增的最小状态 |
| --- | --- | --- |
| 同一任务中断续跑 | `research trace`、逐轮 checkpoint、`completion_gap`、stop reason | 当前阶段、待办快照、最后完成的 read_id、下次继续指令 |
| 来源跨轮重建 | #717 的 `S##` / `R##`、`rag_snapshot` | 来源表与读取记录随 checkpoint 持久化，恢复时按 id 重建 |
| 轻量任务账本 | 现有研究计划 `plan` 字段 | 独立 `research_tasks` 投影，整表替换，模型增删改 |
| 上下文减负 | `research_recall` | 读取结果预览上限 + 完整正文指针 |

顺序仍是：先同一任务恢复，再同一对话继续，最后才考虑跨会话复用。
跨会话必须带版本、时间、权限与来源边界，不能把旧任务的资料直接混进新任务。

## 7. 实现状态（2026-11-29）

第三批已按 §6.3 落地到 `main@f3edcb57`（PR #721）：

- DSH 式“独立持久投影”的任务账本：`research_tasks` 整表替换，不进入摘要、不做门禁。
- OpenCode 式“正文与指针分离”：此前 #719 已落地 `S##/R##` 与 `research_recall`；
  本轮把来源/读取记录随 trace 恢复，续跑不再重读。
- DSH 式“副作用前 checkpoint”：自主研究每轮照旧 checkpoint；续跑只从已有 trace
  重建来源表与任务账本，恢复失败则退回普通研究，不伪造完成。
- Codex 式“版本校验”尚未移植：当前只按 read id / URL 去重，没有 plan/memo 版本号。
  这是下一批的可选项，不是本轮缺口。

没有采用：后台压缩服务、surface/seq 事件溯源、影子价格、provider 缓存断点矩阵、
完整子代理树。跨会话复用仍未开放。

后续 `main@14aa296c`（PR #723/#724）补上了本文指出的恢复缺陷：保留原始
`read_id`、不同深度不误去重、去掉 80 条静默上限、逐轮 checkpoint 保存
“继承 + 新增”读取、从最新 run checkpoint 恢复崩溃尝试，并加入大工具结果
预览 + `read_id` 指针。仍未做真实进程 kill 验证、cached token 观测和动态工具加载。

## 8. 证据与限制

- 已核对：三个仓库的固定 commit 存在，tree 与 raw 文件均可读取；本文引用行号来自
  对应 commit 的原始文件。
- 未运行：Codex / OpenCode / DSH 本体；未执行其测试；未验证其运行时行为。
  因此本文只声称“源码这样写”，不声称“运行时一定这样表现”。
- 未逐文件审计：只读了与六个模块直接相关的文件，没有做全仓库调用图。
- 许可：Codex/OpenCode/DSH 均为宽松许可，可借鉴实现；Claude 恢复源码无许可证，
  继续只读、不复制。
- 无付费模型调用；未改变预算账本。
