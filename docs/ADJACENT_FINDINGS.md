# Adjacent findings ledger

> 目的：让 AI 发现的**当前切片之外的问题**有持久账本，不再只在聊天里提一句。
> 规则：任何非阻塞的邻近发现，都必须新增/更新一条可追踪记录（编号、优先级、位置、建议、状态）；修复时更新状态并保留历史。无发现时在本文件记一行 `none`。

## Open

| ID | 优先级 | 位置 | 发现 | 建议 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AF-001 | P2 | `src/api/routes/*.py` 历史路由 | 仍有多处直接 `raise HTTPException`，未统一使用 `src/api/errors.py` 语义 helper（Slice 4 只覆盖涉及路由） | 新接口必须使用 helper；触碰旧路由时顺带迁移并保持状态码测试 | open |
| AF-002 | P3 | `docs/API_REST_OPTIMIZATION.md` | Slice 2–4 完成状态列尚未回填（该文件在 Slice 1 PR #891 分支） | 合并 Slice 1 后统一更新状态与本台账 | open |
| AF-003 | P2 | `D:\AgentGamePipeline\repos\3Dgame-p12-canonical\AGENTS.md`、`D:\AgentGamePipeline\repos\VectorBreach-godot\AGENTS.md` | 项目本地 AGENTS 未包含新增的“信任与守护 / 邻近发现必须记账”条款；全局 OpenCode/Codex/WorkBuddy 规则已覆盖 | 等项目工作树干净且授权后，把这两条加入项目本地契约；VectorBreach 当前有无关脏工作区，不触碰 | open |
| AF-004 | P1 | `feat/api-rest-slice1`…`feat/api-rest-slice4`、`feat/adjacent-findings-contract` | 五个 PR 均基于 `main` 独立分支，后合并者需 rebase；`session_routes.py`、`memory_routes.py`、`wechat_routes.py`、`frontend/src/api.ts` 可能冲突 | 按契约 → Slice 1 → Slice 2 → Slice 3 → Slice 4 顺序合并并在每次合并后 rebase 下一分支 | open |
| AF-005 | P3 | `/wechat/opening` 及其他工作流动作端点 | 这些接口仍是 `POST /动作` 风格（流式/状态机动作例外） | 保持动作语义，确保幂等键与状态码；新接口遵循 `docs/API_STYLE.md` | accepted exception |
| AF-006 | P2 | `C:\Users\Zhang\.agent-rules\GLOBAL_CORE.md` / `CODEX_CORE.md` 等全局规则 | 规则同步只能证明文本一致，不能证明模型实际遵守 | 用真实任务观察 + PR 检查“邻近发现”栏是否填写；发现遗漏时继续改规则 | open |
| AF-009 | P2 | `frontend/e2e/acceptance/controlledThree.spec.ts`、`frontend/e2e/real-stack*.spec.ts`（CI browser job） | 旧 head 的浏览器门禁出现与本次切片无关的失败：Slice 3 run `51799470342` 的 real-stack 两例（个人记忆显示计数、视频笔记点击超时）、Slice 4 run `51799838696` 的 `controlledThree` 像素/WebGL 用例；疑似状态串扰或环境抖动 | rebase 后复核；若复发，按用例隔离共享状态/超时或像素容差，并区分真实回归与 flake | open |
| AF-010 | P3 | `frontend/e2e/g12-acceptance.spec.ts:242`、`frontend/e2e/real-stack.spec.ts:580+` | 浏览器 E2E 仍直接调用已标记 deprecated 的兼容别名 `POST /sessions/new` 与 `POST /memory/personal` | 后续把 E2E 调用方迁到 `POST /sessions`、`PATCH /memory/personal`；别名继续由路由测试覆盖 | open |

## Resolved

| ID | 位置 | 发现与处理 | 状态 |
| --- | --- | --- | --- |
| AF-007 | `C:\Users\Zhang\.agent-rules\GLOBAL_CORE.md` 与 OpenCode/WorkBuddy 目标 | 目标里存在 `D:\video` 规则段而源文件缺失，第一次同步会删除该段；已把该段补回源文件并重新同步，三端哈希核对一致 | resolved 2026-12-25 |
| AF-008 | `C:\Users\Zhang\AgentRules\sync-agent-rules.ps1` 同步备份 | 同步会在同目录生成时间戳目标备份；本次另在 `.agent-rules` 同目录为 `GLOBAL_CORE.md`、`CODEX_CORE.md` 生成 `.bak-20261225-221931/222015/223256` | resolved / backup retained |
