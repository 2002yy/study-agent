# 成熟 Agent 的研究效率与质量：源码专题（2026-11-29）

范围：**系统提示词、工具描述、动态工具加载、多级压缩、Prompt Cache、主动验证、子代理使用**。
不重复已完成的循环、停止条件、预算上限、任务连续性综述；那些见
`AGENT_TASK_CONTINUITY_SOURCE_STUDY_20261129.md` 与
`BUDGET_CONTRACT_20261128.md`。

固定版本与许可同上一份报告：

| 项目 | 固定 commit | 许可 |
| --- | --- | --- |
| Codex | `065e18b04021008e2e7d504db8dc50275f589f73` | Apache-2.0 |
| OpenCode | `eeeeaa0db3c18567bccbd2fca68b9cc6fe6227ee` | MIT |
| DSH | `4b399c39a6d1479cd84ca591b4d7c88e24d38a96` | MIT |
| Claude Code | `ae56bff1abdb503b2673122e23060c08bafd7bbb` | 无许可证，只读 |

## 0. 结论

四个项目真正的差距不在“能不能调用工具”，而在四件更基础的事：

1. 提示词是否明确要求**持续解决问题**，而不是停在计划或部分修复；
2. 工具描述是否让模型知道**下一步怎么继续**（分页、偏移、重试、限制）；
3. 上下文压缩是否保留**目标、约束、决策、待办、来源 id**，而不是只留一段摘要；
4. 验证是否**独立于主上下文**，以及子代理是否只在明确需要时启动。

这四件事都不需要新框架。Study Agent 当前最值得补的是第 1、3 条，其次是第 2 条的
“读完之后怎么继续”，最后才是动态工具加载和子代理。

## 1. 系统提示词：要求“做完”，而不是“给出下一步”

### 1.1 Codex

- 自主性与持久性：
  - `codex-rs/protocol/src/prompts/base_instructions/default.md` L123–127：
    “keep going until the query is completely resolved”“Only terminate your turn
    when you are sure the problem is solved”“Do NOT guess or make up an answer”。
  - `codex-rs/core/gpt_5_2_prompt.md` L29–32 进一步要求
    “carry changes through implementation, verification, and a clear explanation
    of outcomes”，不要在分析或部分修复处停下。
- 计划：
  - default.md L52–72：计划不是填充；只拆可验证的步骤；不要在 `update_plan`
    后复述整份计划。
  - gpt_5_2_prompt.md L46：状态必须及时迁移；不允许从 `pending` 直接跳到
    `completed`；范围变化时先更新计划。
- 验证：
  - default.md L149–163：从改动附近的窄测试开始，再逐步扩大；不修无关 bug；
    不要在 `apply_patch` 后重复读文件。
- 产出：
  - default.md L181–191、gpt_5_2_prompt.md L240：默认简洁；最终答案按任务
    调整深度，不把工作草稿直接倒给用户。

### 1.2 OpenCode

- `packages/core/src/plugin/system-prompt/gpt-6.2.txt` L10–14：
  “Persist until you've completed the task”；如果最终回复只是“建议下一步 /
  给计划 / 让用户做常规决定”，应当自己继续做，除非被阻塞或需要授权。
- 同文件 L40–42：不要发明需求、规则或政策来阻止/延迟工作；自己引入的
  限制挡路时，回到源头修正。
- L26–30：中间 commentary 只在有发现、权衡或阻塞时发；不要叙述例行读取。
- L34–38：最终答案要主动说明工作中的缺陷和未经用户确认的决定，方便用户复核；
  不要复制推理过程或工具调用里的缩写。
- L65–69：没有用户或 `AGENTS.md`/skill 的明确要求，不启动子代理。

### 1.3 DSH

- 系统提示词是**有序 section 注册表**：`packages/core/system-prompt/src/index.ts`
  L191–231 把 persona、bash、read、write、edit、patch、glob、grep、web search、
  subagent 等固定到数值顺序；section 按 order 拼接，同 order 按名字排序。
  这保证工具说明和提示词段落不会因注册顺序变化而抖动。
- 动态上下文 `PromptContext` 与普通 section 分开：
  `docs/subsystems/system-prompt.md` L90–101 说明它作为**持久 user-role 快照**
  跟在保留历史之后，只在变化时写入；这是 cache 友好的设计。
- `complete` section 语义：一个 section 可以声明自己就是完整系统提示词；
  合并后仍会被恢复为唯一 section，插件不能在其上追加：
  `docs/subsystems/system-prompt.md` L210–216。
- 压缩后下一次模型尝试会提交一次完整重置，作为后续增量比较的基线：
  同文件 L48。

### 1.4 对 Study Agent 的直接含义

当前研究提示词更像“工具使用说明”，缺少三条高价值约束：

1. “只有在证据足够或明确受阻时才结束；不要把‘给出下一步’当成完成。”
2. “最终答案要列出仍未解决的问题和不确定性，不要把部分结果说成完整结论。”
3. “不要发明额外的研究规则或最低来源数；按任务需要决定深度。”

这三条可以加进 `_AUTONOMOUS_SYSTEM_PROMPT`，不需要新门禁。它们与现有的
`research_completion_gap` 互补：前者约束模型，后者只检查可观察缺口。

## 2. 工具描述：告诉模型“读完之后怎么继续”

### 2.1 OpenCode 的 read / grep

- `packages/core/src/tool/plugin/read.ts` L31–42：
  - 明确“一次返回一页，最多 N 行 / N KB”；
  - 文本行带 1-based 行号，行号不是正文；
  - 大文件用 `offset`/`limit` 分段，优先一次大读，找具体内容用 grep。
- 读取结果被截断时，正文里追加
  `[Output truncated. Continue reading with offset: N]`：
  read.ts L393、L409。模型不需要猜下一页从哪里开始。
- `packages/core/src/tool/plugin/grep.ts` L17–38：`pattern`、`path`、
  `include`、`literal`、`caseSensitive`、`limit` 都有默认值和语义；
  L44–60 的输出是“文件分组 + 行号”，空结果是 `No matches found`，
  截断时单独标记，不把空结果和截断混在一起。

### 2.2 DSH 的工具契约

- `docs/subsystems/tools.md` L11–17：`ToolDefinition` 把
  **模型可见 schema** 与 `execute`、输出校验、timeout、并发安全、UI 展示分开；
  `schemas()` 只白名单导出 name/description/parameters，执行回调永远不会
  泄漏到模型请求。
- 同文件 L161：注册时强制 `output` schema；参数错误抛 `INVALID_ARGS`，
  输出错误抛 `INVALID_TOOL_OUTPUT`，都走正常工具错误路径。
- 同文件 L180–206：工具可以带 `when` 条件，AgentLoop 每个 step 解析一次；
  条件不满足的工具在该 step 不出现、也不能执行。
- 同文件 L165–178：scope 限制会与继承的全局工具集相交；子代理自己的注册
  不受父级限制影响。

### 2.3 Codex 的工具发现描述

- `codex-rs/core/src/tools/handlers/tool_search_spec.rs` L80–90 的描述直接告诉模型：
  “有些工具没有预先提供给你，需要时用 `tool_search` 搜索；MCP 工具发现也用
  这个工具，不要用 `list_mcp_resources`。”
- 这不是“多一个工具”，而是把**工具不可见**这件事变成模型可操作的状态。

### 2.4 对 Study Agent 的直接含义

- 读取结果已经有 `read_id` 和 `preview`，但还应像 OpenCode 一样给出
  **明确继续方式**：例如 `[preview 6000/20000 chars; full body: research_recall(read_id=R03)]`。
  当前 `recall_hint` 已是这个方向，下一步可把“剩余多少、如何分页”写得更具体。
- 搜索结果的 `site_key`、语言、时间范围应写在参数描述里，而不是只靠模型猜。
- 工具输出格式（文件分组、行号、空结果）应在代码里固定，提示词只解释语义。

## 3. 动态工具加载：什么时候值得做

### 3.1 三家做法

- **Codex**：deferred tools + BM25 索引。
  `tool_search_spec.rs` 描述“搜索 deferred tool metadata，命中工具在下次模型调用暴露”；
  `codex-rs/core/src/tools/handlers/tool_search.rs` L343–355 用
  `search_entries(query).take(limit).map(to_loadable_spec)` 返回可加载定义；
  L183–200 构建索引。增量定义/移除的措辞在
  `codex-rs/prompts/src/model_messages/incremental_tools.rs` L30–55。
- **OpenCode**：按模型和模式隐藏工具。
  `packages/core/src/tool/model-policy.ts` L1–33：
  Code Mode 下隐藏 `glob/grep/webfetch`（程序里用 shell/fetch 代替）；
  GPT-5+ 用 `patch`，其他模型用 `edit/write`；未启用 websearch 时隐藏它。
- **DSH**：按 step 激活 + scope 限制。
  `when` 条件每个 step 解析一次；同名替换或限制会阻止尚未开始的调用；
  一个 batch 结束后释放该 step 的工具集（tools.md L180–206）。

### 3.2 Study Agent 是否现在做

现在不建议做完整动态加载。当前工具数量有限，收益低于复杂度。触发条件应是：

- 工具数量或平台专用工具继续增长，导致系统提示词/工具定义本身占用明显上下文；
- 或不同任务需要完全不同的工具集（例如 GitHub 深度分析 vs 视频研究）。

到那时，最小实现不是插件框架，而是：

1. 给工具元数据加 `deferred` 标记和简短描述；
2. 增加一个本地 `tool_search`（关键词/BM25 均可），命中后把定义放进下一轮；
3. 保持系统提示词与固定工具前缀稳定，避免破坏缓存。

## 4. 多级压缩：保留“决策与待办”，不是保留“更多文字”

### 4.1 Codex 的 handoff summary

`codex-rs/prompts/templates/compact/prompt.md` 只要求四类内容：

- 当前进度与关键决策；
- 重要上下文、约束、用户偏好；
- 还剩什么（明确的下一步）；
- 继续工作所需的关键数据、例子、引用。

`summary_prefix.md` 明确告诉下一个模型：这是另一个模型的工作摘要，
应在此基础上继续，不要重复已完成工作。

### 4.2 OpenCode 的结构化 checkpoint

`packages/core/src/session/compaction.ts` L175–206 的模板固定为：

`Objective / Requirements / Decisions / Work State（Completed / Active / Blocked）/
Next Move / Relevant Files / Important Context`。

L208–214 的规则更关键：

- 保留精确路径、符号、命令、错误字符串、URL、标识符；
- 只携带仍未回答或仍需行动的用戶请求；
- 保留“未提交 / 已提交 / 已推送 / 评审中 / 已合并”这类工作流状态；
- 不要提“上下文被压缩了”。

这比“总结一下对话”更能让下一个模型继续工作。

### 4.3 已研究过的压缩机制

Codex 的后台压缩与版本校验、OpenCode 的五级 transcript 降级与 keepID、
DSH 的 tool-result 裁剪 + 锁 + 配对边界，已在
`AGENT_TASK_CONTINUITY_SOURCE_STUDY_20261129.md` §2.3/§3.3/§4.3 记录，此处不重复。

### 4.4 对 Study Agent 的直接含义

研究任务的 checkpoint 应至少保留：

- 原始问题与用户约束（平台、版本、语言、时间范围）；
- 已确认的事实与对应 `S##/R##`；
- 仍未解决的问题 / 冲突 / 反例；
- 下一步具体动作；
- 不要保留“研究过程叙述”。

这与现有 `research_tasks` 账本可以合并：账本负责“做什么”，checkpoint 负责
“已知什么、还缺什么”。不需要新存储。

## 5. Prompt Cache：稳定前缀比“更聪明的压缩”更重要

### 5.1 三家做法

- **Codex**：`prompt_cache_key` 有 `SessionDerived / Custom / Omit` 三种策略，
  跨 turn 稳定；子代理继承同一策略（`codex-rs/core/tests/suite/prompt_cache_key.rs`
  L37–80、L100 起）。后台压缩候选还会校验 history/model/auth 版本，
  避免压缩完成时前缀已变（`async_compaction.rs` L156–199）。
- **OpenCode**：自动在最后一个工具定义、system 段末尾、会话尾部放
  ephemeral 断点，总预算 4 个；手写断点优先；provider 差异显式编码
  （`packages/ai/src/cache-policy.ts` L1–12、L105–160、L231–245）。
  压缩摘要先“持有”不替换，避免每次预计算都改写前缀
  （`session/compaction.ts` L349–420）。
- **DSH**：动态上下文作为持久 user 快照跟在历史之后，只在变化时写入；
  压缩摘要复用会话的 system prompt、工具定义和前缀消息
  （`docs/subsystems/system-prompt.md` L90–101；
  `compaction-basic/src/summarizer.ts` L31–90）。

### 5.2 对 Study Agent 的直接含义

- 不要每轮重写 system prompt；`research_state` 已经是独立 user 消息，这是对的。
- 任务账本、续跑提示也应作为独立消息追加，不要插进 system 开头。
- 如果要做缓存观测，只读 provider 返回的 cached token 字段；没有该字段就
  明确说“不可观测”，不要估算成事实。
- 不要为了缓存命中而延迟压缩到上下文溢出；缓存是成本优化，不是正确性条件。

## 6. 主动验证：独立上下文，还是确定性检查优先

### 6.1 Codex Guardian

- `codex-rs/core/src/guardian/review.rs` L259–270：Guardian 在
  “locked-down reusable review session”中运行，使用稳定的 prompt-cache key；
  主 trunk 忙时在独立 session 运行。
- `guardian/prompt.rs` L49–60：reviewer 拿到固定 policy 和
  “planned action + 父 transcript 证据”，不是让主模型自评。
- `review.rs` L195–230：review 输入是“准备好的动作 + 作为证据的父 transcript”；
  输出是结构化 assessment；失败有 deadline/retry。
- 它不是每步都跑：只有策略要求、或高风险动作才升级到同步 review。

### 6.2 OpenCode Plan mode

`packages/core/src/plugin/plan.ts` L10–30：Plan 是独立只读 agent，
edit 权限默认拒绝，只能写 plan 目录；用户要求实现时必须切换 agent。
这把“计划”和“执行”分开，避免边计划边改。

### 6.3 DSH 子代理结果

`packages/subagent/subagent/src/continuation-messages.ts` L100–160：
子代理结束给父会话一条带精确 `stopReason` 的通知；父会话拿不到完整 transcript，
只有最终答案与证据。验证型子代理因此不会把噪声倒回主上下文。

### 6.4 对 Study Agent 的直接含义

- 默认不要增加第二个模型调用。先做确定性检查：引用是否属于已读 `R##`、
  URL 是否在来源表、是否引用了未读来源、是否把候选当证据。
- 现有发布门禁已经覆盖大部分；缺的是“模型自己承认不确定性”的提示词约束。
- 只有在高价值、无法确定性判断的结论上，才考虑一次有界 self-review；
  如果未来加独立 reviewer，也应使用独立上下文与稳定前缀，而不是主对话。

## 7. 子代理：并行不是默认答案

- **Codex**：`multi_agent_instructions.rs` L98–102 明确“有多少并发槽，
  最多多少个 agent 同时活动”；L20–22 建议 `wait_agent` 用较长等待，
  避免忙轮询；`followup_task` 以新 turn 触发目标代理，而不是往旧 turn 塞消息。
- **OpenCode**：默认不委托；只有用户或 `AGENTS.md`/skill 明确要求才用子代理
  （gpt-6.2.txt L65–69）。压缩时单独快照运行中/空闲子代理，避免主上下文被
  子代理细节占满（`compaction-subagents.ts` L12–80）。
- **DSH**：委派深度是**单调**的：持久 session header 的深度只能被运行时加深，
  不能被恢复后的新 options 降低（`subagent/src/depth.ts` L20–40）；
  子代理需要 session persistence + query 才能冷恢复（`manager.ts` L1360–1370）。

对 Study Agent：继续暂缓。若未来启用，最小约束应是：

1. 只在用户明确要求“并行/委托”时启动；
2. 深度上限 1，只读探索，不共享可变研究状态；
3. 子代理返回“结论 + 证据 id”，不返回完整 transcript；
4. 不把子代理的未读候选当主任务的证据。

## 8. 对 Study Agent 的优先级建议

| 优先级 | 改动 | 依据 | 成本 |
| --- | --- | --- | --- |
| P0 | 研究提示词加入“做完/承认缺口/不发明规则” | Codex default L123–127、OpenCode L10–14/L40–42 | 低 |
| P0 | checkpoint/账本采用 Objective/Constraints/Decisions/Blocked/Next/Read ids 结构 | OpenCode compaction L175–214、Codex compact prompt | 低 |
| P1 | 读取结果给出明确继续方式（preview + read_id + 剩余字符） | OpenCode read L31–42/L393 | 低 |
| P1 | 观测 provider cached token；没有就标“不可观测” | Codex prompt_cache_key、OpenCode cache-policy | 中 |
| P2 | 工具数量增长后再做 `tool_search` 式延迟加载 | Codex tool_search、OpenCode modelTools、DSH `when` | 中 |
| P2 | 仅在必要时做独立 self-review | Codex Guardian、OpenCode Plan | 高 |
| P3 | 明确授权后再做只读并行子代理 | Codex concurrency、DSH depth | 高 |

## 9. 证据与限制

- 只读源码，未运行 Codex / OpenCode / DSH 本体，也未执行其测试；行号对应固定 commit。
- 没有做真实模型 A/B；本文的“更有效”是机制判断，不是实测结论。
- Claude Code 恢复源码无许可证，继续只读、不复制。
- 无付费模型调用；预算账本未变化。
