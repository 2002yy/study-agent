# T1 研究质量归因（2026-11-30，只读核查）

对象：`web_lookup_21ad219e113f4ab19d82b77e919ade60`（首次 20:39–21:07）与同一 run 的
续跑（第 2–4 轮）。数据来自 `logs/runtime/study_agent.db` 与 turn 的 `rag_snapshot`；
导出脚本与摘要见 `_evidence/t1/attribution/`（原始 750KB JSON 只留在本机）。
本轮不产生付费调用，不改研究循环。

## 0. 事实基线

| 项 | 值 |
| --- | --- |
| 工具调用 | 29 次：`web_search` 7、`web_read` 22 |
| 搜索词 | 7 条（见 §2） |
| 计划 | 9 个子问题；`revision_events` 20 条；`steering` 0 条 |
| 读取 | 44 次尝试，26 次成功；每条笔记只保留前 **1200 字符** |
| 候选 | 以论文/PDF 为主（mdpi、dumas、uvic、aalto、ethz、siggraph、tuni、专利、hal） |
| 引用 | 允许 8 条，移除 7 条 |
| 语言痕迹 | 全记录 `godot`=0、`bevy`=0、`battle`=0、`max_per_cell`=0 |

## 1. 全部搜索词

1. `GPU compute million unit simulation spatial hash grid architecture`
2. `GPU flow field pathfinding million agents performance`
3. `open source GPU crowd simulation million agents benchmarks failure modes`
4. `Unity DOTS flow field compute shader 100k agents benchmark performance`
5. `GPU spatial hash grid vs uniform grid crowd simulation performance comparison benchmark`
6. `open source GPU crowd simulation million agents compute shader github indirect draw`
7. `github open source GPU crowd simulation compute shader million agents indirect draw`

## 2. 为什么没找到 compute_battle_sim / Explosion Squad

**结论：搜索执行了计划，但计划从来没有要求找“战争模拟器”或 Godot 项目。**

- 7 条查询全部围绕 `GPU / crowd simulation / flow field / million agents`；
  只有第 6、7 条带 `github`，没有任何一条包含 `battle`、`war`、`RTS`、`combat`、
  `godot`、`bevy`、`demo`、`game`。
- 9 个子问题同样是 GPU/crowd 语义——说明在**规划阶段**“百万单位战争模拟器”
  就被归并成了“GPU crowd simulation”，而不是“战争/战斗模拟游戏”。
- `deep_planner._PLAN_INSTRUCTION` 要求“short focused search query”，并写明
  `no site: unless the publisher is certain`，限制了站内定向检索。
- RQCE Deep 路径只有 `gateway.search` + `gateway.read`；没有 `site_key`、
  没有 `github_search`（工具在自主路径里存在，本路径不调用）。
- 第 4 轮确实搜到了 GitHub 仓库（cosmos-engine、NativeFlowField、abmgpu、
  ae3d、gpu-flock），但都是 crowd/flow 主题——查询词决定了结果。

判断：不是搜索引擎“找不到”，而是**查询词汇与目标类别不匹配**。
`Biped-Potato/compute_battle_sim`、`godotmancer/Explosion-Squad` 这类项目要用
“godot/bevy + compute shader + battle/units”才能命中。

## 3. 工具是否用全

| 能力 | 本轮 | 说明 |
| --- | --- | --- |
| 通用网页搜索 | 用（7） | DeepSeek Search |
| 页面读取 | 用（22） | 含 PDF、GitHub 页面、论坛 |
| 站点定向搜索 `site_key` | **0 次** | 参数存在，未被调用 |
| GitHub 代码/仓库检索 | **0 次** | `github_search` 不在本路径 |
| 视频 / ASR / OCR | **0 次** | 无视频类候选 |
| 评论/讨论模式 | **0 次** | — |
| B 站 / YouTube | 0 | 候选域名里没有 |

所以“YouTube/B 站是否被充分利用”在本轮无从谈起：它们**根本不在**这条路径的调用集合里。

## 4. 为什么漏掉 `MAX_PER_CELL=32`

- 读取本身成功（iodiot 页面在 notes 里），但笔记只保留读取正文的前 **1200 字符**
  （`_DEEP_NOTE_FACTS_CHARS = 1_200`，memo 上限 8 000 字符）。
- 全记录检索 `max_per_cell` = 0：这个常量在 1200 字符之后，**从未进入模型上下文**。
- 结论：不是模型忽略了前提，而是**证据在进入模型前被截断**；系统也没有
  “按章节重读 / 定点提取”的动作。

同类风险：Chalmers 的硬件条件、Unity boids 的 FPS 数据也都在摘要/表格里，
同样可能被 1200 字符截掉。

## 5. 用户工程约束（Godot 优先）是否传到规划

**没有。**

- 请求未携带 `conversation_instruction`（thread settings 为空），也没有 `chat_history`。
- `DeepPlanner.plan_with_opening` 的 payload 只有 `question`（≤600 字符）与附件文件名；
  修订 payload 带 original/effective query、remaining、steering、note titles、memo 摘要，
  仍不含用户偏好、历史结论或工程约束。
- `steering` = 0 条；全记录 `godot` = 0。
- 结论：本次约束根本没进入研究链路；Unity 路线是**来源导致的**（NativeFlowField、
  Unity 论坛），不是用户偏好。

## 6. 为什么移除 7 处引用、且没利用已读来源

- 允许集合来自 `answer_validation["evidence_rows"]`（绑定到 claim 的证据行），
  **不是**“本轮读过的页面”。
- 被移除的 7 个 URL 是：iodiot、Chalmers×2、sbc.org.br、desarius、gamedev、
  ae3d——它们**全都读过**（notes 有正文），只是没有进入 `evidence_rows`。
- 披露文案却写成“未读取来源”，与事实不符（真实原因：未成为证据行）。
- 移除策略是“删除链接 + 顶部披露 + 保留结论”，没有回填、重新绑定或让模型修正；
  同时允许集合里反而包含 mdpi/dumas/uvic 这些被反爬或只取到第 1 页的 PDF。
- 结果：报告最强的三个来源（Chalmers、WebGPU 教程、Desarius）被删掉引用，
  留下的是可读性更差的 PDF。

## 7. 答案 usage 丢失：根因与修复

**根因**：SSE 路由对每个 token 新建一个 task：

```python
next_token = asyncio.create_task(_next_stream_token(stream))
```

`push_scope()` 设置的 ContextVar 不会被后续 task 复制；生成器挂起后再次恢复时，
scope 已不在当前上下文，`record_usage()` 于是把这次调用记到了 `global`。
实测（离线假模型）：不传 run id → `keys=['global']`；传 run id → `key=turn-x`。

**修复**（本批）：

- `stream_chat` / `async_stream_chat` 新增 `usage_run_id`，记录时显式使用；
- `ChatService` 传入 `prepared.turn.id`（仅在传输层接受该参数时）；
- 完成 turn 时把 `answer_usage` 写入 `rag_snapshot`，进程退出后仍可审计；
- 顺带修正 `by_task.usage_calls` 恒为 0 的统计缺陷。

## 8. RQCE Deep 与自主 Deep 不能混为一谈

本次 run：`run_kind=deep_research`、`research_mode=deep`，产物是 plan/notes/memo，
调用只有 `web_search` + `web_read`——这是 **RQCE/G18 Deep**。

自主路径（`_resolve_autonomous`）才会使用 `WEB_TOOLS` 工具集：
`site_key` 站点检索、`github_search`/`github_structure`、视频/ASR/OCR 读取，
以及 `research_tasks` / `research_recall` 任务账本与按 read id 取回。
本轮 `research_tasks` 为空，这些能力**一次都没跑过**。

因此：本轮结果不能用来评价自主探索、Todo、Recall、站点检索或代码搜索；
它也解释了为什么“工具很多但没用上”。

## 9. 结论与优先级建议（不新增门禁）

1. **计划生成缺领域词**（P1）：把用户问题里的实体/品类词保留进子问题，而不是归并成
   学术类别；允许 `site:github.com` 这类定向查询。
2. **证据截断**（P1）：笔记 1200 字符上限 + 无定点重读，直接导致关键前提丢失。
3. **工具路径错配**（P1）：真实的“找项目”任务应走自主路径或至少允许 `site_key`。
4. **引用治理口径错误**（P2）：“允许集合”应覆盖已读且正文可用的来源；披露文案必须
   区分“未读”和“未成为证据行”。
5. **约束传递**（P2）：用户工程偏好需要有进入规划的通道（instruction 或 profile）。

以上 1–3 是“研究是否把时间花在有价值资料上”的直接原因；4–5 影响报告可用性。
