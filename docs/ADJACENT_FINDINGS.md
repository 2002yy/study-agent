# Adjacent findings ledger

> 目的：让 AI 发现的**当前切片之外的问题**有持久账本，不再只在聊天里提一句。
> 规则：任何非阻塞的邻近发现，都必须新增/更新一条可追踪记录（编号、优先级、位置、建议、状态）；修复时更新状态并保留历史。无发现时在本文件记一行 `none`。

## Open

| ID | 优先级 | 位置 | 发现 | 建议 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AF-013 | P3 | `frontend/src/features/answer-ui/InteractiveDocument.tsx` 页脚 | 首次状态保存响应到达后渲染「恢复上次状态」按钮，窄屏页脚换行引起页面 reflow（CI trace 中第二次播放点击因此落空；e2e 已在 PR #903 同步等待稳定） | 评估预留按钮空间/固定页脚布局或延后挂载，避免交互过程中的布局抖动 | open |
| AF-003 | P2 | `D:\AgentGamePipeline\repos\3Dgame-p12-canonical\AGENTS.md`、`D:\AgentGamePipeline\repos\VectorBreach-godot\AGENTS.md` | 项目本地 AGENTS 未包含新增的“信任与守护 / 邻近发现必须记账”条款；全局 OpenCode/Codex/WorkBuddy 规则已覆盖 | 等项目工作树干净且授权后，把这两条加入项目本地契约；VectorBreach 当前有无关脏工作区，不触碰 | open |
| AF-005 | P3 | `/wechat/opening` 及其他工作流动作端点 | 这些接口仍是 `POST /动作` 风格（流式/状态机动作例外） | 保持动作语义，确保幂等键与状态码；新接口遵循 `docs/API_STYLE.md` | accepted exception |
| AF-006 | P2 | `C:\Users\Zhang\.agent-rules\GLOBAL_CORE.md` / `CODEX_CORE.md` 等全局规则 | 规则同步只能证明文本一致，不能证明模型实际遵守 | 用真实任务观察 + PR 检查“邻近发现”栏是否填写；发现遗漏时继续改规则 | open |
| AF-009 | P2 | `frontend/e2e/acceptance/controlledThree.spec.ts`、`frontend/e2e/real-stack*.spec.ts`（CI browser job） | 旧 head 的浏览器门禁出现与本次切片无关的失败：Slice 3 run `51799470342` 的 real-stack 两例（个人记忆显示计数、视频笔记点击超时）、Slice 4 run `51799838696` 的 `controlledThree` 振荡器暂停断言超时（artifact 日志证实）；疑似状态串扰或环境抖动 | rebase 后复核；若复发，按用例隔离共享状态/超时或像素容差，并区分真实回归与 flake。本地复核：slice2/slice3 desktop real-stack 各 31 passed、`controlledThree` 6 passed；#895 head `252a8ded` run `51810962134` 的 real-stack desktop 再次在 `real-stack-deep-journey.spec.ts:458`（video notes）超时（61 passed），本地 desktop+mobile 各 31 passed 且该用例 `--repeat-each=2` 4/4 passed；已对同 head rerun，attempt 2 run `51810962134` 全绿。video notes 根因已确认：新会话快照到达前打开“对话设置”，`sessionId` effect 重置 `roleSettingsOpen` 导致角色按钮 detach 并重试到 75s 超时；本分支在该处等待 `article.message.user` 归零后再点击，本地 desktop/mobile `--repeat-each=3` 6/6 passed。`controlledThree` 根因已由 artifact trace 确认：暂停后 800ms 首次状态保存响应在第二次播放点击的命中检测与派发之间渲染「恢复上次状态」按钮，页脚 reflow 使点击落空（video 显示按钮仍为「播放」，trace 显示 click 已派发但无后续 PUT，断言在 `spec.ts:98` 超时）；PR #903 在暂停后等待暂停态保存及恢复按钮可见再点击，并等待第二次暂停保存时间前进；本地 desktop `--repeat-each=3` 18 passed（部分 suite 的 global teardown 缺全量 golden 证据报错与本次改动无关） | open（修复 PR #903 待合并） |

## Resolved

| ID | 位置 | 发现与处理 | 状态 |
| --- | --- | --- | --- |
| AF-001 | `src/api/routes/*.py`、`src/application/document_reading.py`、`src/api/errors.py` | 固定状态码路由已由 #898/#899 迁到 helper；剩余 7 处动态透传/499 由 `ReadingUnavailable.category` + `reading_unavailable(exc)` 和 `client_closed(detail)` 统一收敛，路由不再直接 `raise HTTPException` | resolved 2026-12-26 |
| AF-007 | `C:\Users\Zhang\.agent-rules\GLOBAL_CORE.md` 与 OpenCode/WorkBuddy 目标 | 目标里存在 `D:\video` 规则段而源文件缺失，第一次同步会删除该段；已把该段补回源文件并重新同步，三端哈希核对一致 | resolved 2026-12-25 |
| AF-008 | `C:\Users\Zhang\AgentRules\sync-agent-rules.ps1` 同步备份 | 同步会在同目录生成时间戳目标备份；本次另在 `.agent-rules` 同目录为 `GLOBAL_CORE.md`、`CODEX_CORE.md` 生成 `.bak-20261225-221931/222015/223256` | resolved / backup retained |
| AF-010 | `frontend/e2e/g12-acceptance.spec.ts:242`、`frontend/e2e/real-stack.spec.ts:580+`、`tools/studyctl_live.py`、`tests/test_api_auth_required.py` | E2E 与脚本仍调用 deprecated 兼容别名；PR #893 `0fc82eab` 迁到 `POST /sessions`、`PATCH /memory/personal`，并补充新路径鉴权覆盖；别名仍由路由测试覆盖，本地 g12 D 用例与 real-stack 记忆/恢复用例通过 | resolved 2026-12-25 |
| AF-011 | `tools/real_stack_research_test_server.py` `_ResearchChatService.stream_async` | 覆盖方法缺少 `on_reasoning` 参数，实测研究聊天流式抛出 `TypeError`、真栈多条用例失败；PR #890 `dae1a89f` 透传回调并加 AST 回归；本地 real-stack desktop 31 passed | resolved 2026-12-25 |
| AF-012 | `frontend/src/features/settings/SettingsPanel.tsx` 思考存储错误提示 | `storageError` 使用 `role="alert"`，锁定工作区保存令牌后残留 alert 导致 `api-token-required` 失败；PR #890 `3f9fe97d` 改为 `role="status"` 并加单测；本地该 spec 3 passed | resolved 2026-12-25 |
| AF-002 | `docs/API_REST_OPTIMIZATION.md` | Slice 1–4 全部合并后已回填状态列与规范路径清单（PR #891/#893/#894/#895），本台账同步；`docs/API_STYLE.md` 固定风格与新接口自检 | resolved 2026-12-25 |
| AF-004 | `feat/api-rest-slice1`…`feat/api-rest-slice4`、`feat/adjacent-findings-contract` | 按 #892 → #891 → #893 → #890 → #894 → #895 顺序合并；后续分支逐个 rebase 并处理冲突（#894 wechat_routes 搜索块；#895 session_routes 装饰器与 wechat_routes helper/错误映射），每个 PR 在 rebase 后新 head CI 全绿再合并；#895 头 `252a8ded` tree 与本地集成验证树一致 `0e4c1ac7` | resolved 2026-12-25 |
