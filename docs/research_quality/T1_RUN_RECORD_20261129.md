# T1 首次真实运行记录（2026-11-29，未完成）

状态：研究完成、答案未生成。根因已定位（电脑休眠 + PDF 解析无截止），修复见 PR #730。
本文件只记录事实、证据与下一轮预算，不把未完成的一轮算作质量样本。

## 1. 运行参数

| 项 | 值 |
| --- | --- |
| 代码 | 分支 `fix/deep-research-usage@b9d124af`（PR #728，随后合并为 `65591d29`） |
| 提示词 | `请深度研究：` + T1 固定问题（百万单位战争模拟器） |
| 模型 | `deepseek-flash`（规划）、`deepseek-v4-pro`（最终答案） |
| 搜索 | DeepSeek Search（14/14 候选 `source=DeepSeek Search`）；SearXNG 未启动 |
| 浏览器 | `browse` relay 在线，但 Chrome 未启动 → 扩展 `paired-offline`，浏览器读取不可用 |
| 预算 | `LLM_SPEND_CAP_CNY=10`，单价按 DeepSeek 官方峰时价（输入 2 元/M、输出 8 元/M） |

## 2. 时间线（本地 UTC+8）

| 时间 | 事件 |
| --- | --- |
| 20:39:47 | turn `turn_daa6da56…` 开始；run `web_lookup_21ad219e…` 创建 |
| 20:39:51 | 计划生成（3 个子问题）；第 1/12 轮开始 |
| 20:40:21–20:47:39 | 8 次读取（mdpi、GitHub、Unity 讨论等） |
| 20:47:39–21:07:17 | 专利 PDF 读取，耗时 **1178 秒** |
| 21:07:34 | run 完成：`stop_reason=sources_partially_read`，`provider_status=partial` |
| **21:07:47** | **系统进入待机** |
| 21:24:47 | 客户端 45 分钟超时，进程被终止；答案仍未返回 |
| 21:31:23 | 系统唤醒 |
| 21:35 起 | turn 仍为 `streaming`；重开仓库后转 `interrupted` |

## 3. 结果

- 研究侧：`source_block=28073` 字符、9 条笔记（9 个不同 URL）、`memo=3032` 字符、
  `round_index=1`；计划 3 项，2 项 `done`、1 项 `pending`
  （`open source GPU crowd simulation million agents benchmarks failure modes`）。
- 答案侧：`assistant_message` 为空，turn 卡在 `streaming`，进程被杀后才由恢复逻辑转 `interrupted`。
- 用量：记录到 2 次 `deep_planner` 调用（输入 2111 / 输出 1270 / reasoning 1149 tokens，
  上界 0.014 元）；搜索与读取按次计费，不进 token 账本；最终答案调用未完成、无 usage。
- 账户余额：7.96 元（本次实际花费未单独记账，必然低于 10 元上限）。

## 4. 根因

1. **答案为空：电脑休眠。** 研究结束后 13 秒进入待机，答案生成横跨 21:07:47–21:31:23
   的待机窗口；进程在唤醒前已被客户端超时终止。
2. **1178 秒读取：程序缺陷。** 下载有 socket 超时，`raw_content.pdf_text` 的 pypdf
   解析没有任何截止；密集专利页逐页提取，20 页远超 60 秒读取预算。修复见 PR #730。
3. **浏览器不可用：环境。** Chrome 未启动导致扩展离线；启动后 `browse` 恢复 `connected`。
4. **重试会重复付费：程序缺陷。** 原实现没有“只生成答案”路径，重试会重跑研究。
   修复见 PR #730 的 `answer_only`。
5. **研究成果没有丢失：恢复机制有效。** 进程被杀后，run 的 plan/notes/memo/source_block
   全部可读，turn 可恢复为 `interrupted`。

## 5. 修复与验证（PR #730，无付费调用）

- 单次读取：`pdf_text(deadline=)` 每页前检查截止、达字数上限即停并保留已解析内容；
  `fetch_article_read_result(deadline=)`、`tool_gateway.read` 传递同一个绝对截止；
  解析超时记 `pdf_parse_timeout`，研究继续下一份资料。
- 只生成答案：`answer_only=true` + `web_context_run_id` 时跳过搜索/读取/规划，
  只调用回答模型；缺 run id 或证据为空直接拒绝。
- 测试：`tests/test_read_deadline.py`、`tests/test_answer_only_reuse.py`，
  以及 chat/search-gating/external-policy/article-reader 相关定向测试全部通过；
  Ruff 干净；mypy baseline 112/125。

## 6. 下一轮实验（待授权）

顺序（每一步单独结算，不自动续跑）：

1. **只生成答案**：复用现有 28073 字符证据，一次回答调用。
   预计输入 ≈ 15–25k tokens、输出 ≤ 8k；按 pro 峰时价约 0.5–1.0 元（闲时减半）。
2. **质量评审**：按 T1 评分表打分，标出未研究清楚的问题。
3. **继续研究**：在同一 run 上续跑第 3 个子问题（复用 plan/notes/memo/读取记录，
   不重复已读 9 个 URL）；预计 3–6 次规划调用 + 若干搜索/读取，约 1–2 元。
4. **增量对照**：比较补充研究前后的答案质量与花费。

预算建议：本轮余额 7.96 元；建议把下一轮硬上限设为 **5 元**（覆盖 1+3 两步），
以余额差核对实际花费，超出即停。仍需电脑插电、关闭自动睡眠（插电睡眠已设为“从不”，
电池仍为 5 分钟）。

## 7. 评价修正

先前把“答案为空”列为程序缺陷，现修正为系统环境问题（休眠）加上“答案阶段没有独立
重试能力”这一程序缺陷；研究成果丢失不成立，恢复机制通过了真实异常验证。
