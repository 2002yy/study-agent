# Adjacent findings ledger

> 目的：让 AI 发现的**当前切片之外的问题**有持久账本，不再只在聊天里提一句。
> 规则：任何非阻塞的邻近发现，都必须新增/更新一条可追踪记录（编号、优先级、位置、建议、状态）；修复时更新状态并保留历史。无发现时在本文件记一行 `none`。

## Open

| ID | 优先级 | 位置 | 发现 | 建议 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AF-043 | P3 | src/web/browse_search.py 的 _execute_admitted | 早先逐次替换脚本标记，GitHub 仓库名含 TIMEOUT_MS 时详情跳错地址，RESULT_SELECTOR 会破坏脚本。经 #927 评审确认影响当前功能 | 仅对原模板做一次替换，插入值不再展开 | 已修，tests/test_browse_search.py 的 test_browser_template_expands_only_original_tokens 修前失败修后通过。103 项影响集通过 |
| AF-032 | P2 | src/wechat_generator.py 的本地资料判断 | 资料正文引用英文空结果提示时，微信生成分支可能整块丢掉有效资料。主聊天已改为完整匹配 | 复用空结果判定，加混合正文与真正空结果对照 | open，静态检查，未跑微信 |
| AF-038 | P2 | Windows 本机 Playwright Firefox 及 frontend/e2e/golden-journeys.spec.ts | 导航、元素操作或关闭上下文时有超时，缺少 Firefox 成功截图。基线生产构建也能复现卡顿。偶见 WorkspacePersistence.flush 在关闭时抛出 NS_ERROR_ABORT，不能据此认定根因 | 对比 CI 与本机独立 Firefox 进程的加载、实机存储与退出时间线，保留原断言 | open，见 glass-0dbc08a8 的 official、base-tests 和 final-check 记录 |
| AF-039 | P2 | frontend/e2e/draft-completion.spec.ts、composer-layout.spec.ts 和 frontend/src/features/single-chat | 扩展浏览器矩阵中 Firefox 合成输入期间曾见补全按钮，WebKit 关来源面板后焦点未返回。旧版也能复现。另有 Firefox 运行中模拟高对比切换后旧样式短暂或持续保留的现象 | 用实机输入法、键盘及系统偏好变更分别验证事件顺序和焦点回归，区分模拟器限制和真实使用影响 | open，首两项有基线对照，预设高对比已单测 |
| AF-041 | P2 | src/web/browse_search.py 的通用站内搜索脚本 | 一律跳过长度不足 12 的标题，可能漏掉 B 站等站点的短标题视频 | 在有可靠结果选择器和 URL 校验时评估按站点放宽，保留导航链接负例 | open，见 B 站播放列表切片的一跳复查 |
| AF-042 | P3 | src/web/media_interrupt.py 的 SIGKILL、killpg 类型检查 | Windows 原生 mypy 比 Linux 目标多报两处平台符号，妨碍本机判断新增错误 | 将 Unix 分支隔离到类型检查器能识别的平台判断，分别验证两端 | open，既有问题，见 bili-02152d71 的 mypy.log、mypy-linux.log |
| AF-040 | P3 | frontend 构建的主入口和 Three.js 分块 | Vite 提示单块超过 500 kB，主入口约 930 kB，基线同样触发。弱网首次启动可能受影响 | 按初始加载与按需功能分析依赖，实测后拆分，保留原告警阈值 | open，基线与候选构建记录 |
| AF-037 | P3 | tests/test_research_finalization_deadline.py 的异步流绝对期限测试 | Windows 上两次观察到 100ms 内首段未交付，空列表与期望 prefix 不符。测量重试时启动记录耗时约 15ms，未证实首次延迟来自哪里 | 将启动耗时与流中超时分别观测，增加可控时钟用例，保留真实期限与迟到片段保护 | open，独立诊断通过，未修改生产超时和断言 |
| AF-034 | P3 | src/application/chat_service.py 的 _delivery_sources | 核实失败时的来源展示仍取前 8 个公开网址。常规回答已可引用后排来源，草稿展示可能遗漏实际引用页 | 保留紧凑展示，按回答实际引用优先并支持展开，继续排除私有网址 | open，静态检查，仅降级展示 |
| AF-028 | P2 | 研究终答与通用复测题，见 PROJECT_STATUS §0 | SQLite 将 journal_size_limit 写成无条件文件上界，Python 给了插入后索引表却没直接写出新区间，可能误导运维或漏答 | 独立复核有条件保证和多问覆盖，加入跨题型回归，避免写死站点答案 | 离线部分修复。草稿与终答增加多问检查和条件约束，严格核实拒绝截掉条件的引文与翻转数值边界的直接引文。普通模式不做逐句语义核实，待独立真实任务复测 |
| AF-026 | P2 | src/web/safe_http.py、src/news/article_fetcher.py 和检索状态页 | TUN 占位地址或解析失败只显示 unsafe_or_empty_url，用户难区分安全拒绝和网络故障。本机 DoH 仍偶发超时 | 仅提供脱敏诊断，区分解析超时、非公网地址和人机验证，不放行内网或静默更换 DNS | 本机启用应用级 DoH，产品诊断待改 |
| AF-027 | P2 | src/tools/research_budget.py、src/tools/persistent_web_agent.py | SQLite 原配置 69 次读取仅 3 次可用，48 轮研究调用后才结束，耗时 621 秒 | 失败时提示模型换来源或说明缺口，继续验证重复读取能否转向新证据 | 部分修复。单轮次数限制已取消，8 个独立失败路径不会强停。同读法近期连续两次失败后暂停 30 秒，可换来源和读法。首次重复即提示目录与已读材料。旧 SQLite 共 56 次工具调用仅留前 20 条诊断，无法确认尾段是否属于同类失败。现保留首尾，待动态复测 |
| AF-024 | P2 | tools/manage-searxng.ps1 的 retained 容器 | 回滚容器使用 unless-stopped，与主容器同时运行，采样额外占用约 124 MiB | 在保留旧实例时显式禁止自动重启，验证 Docker 重启和回滚 | 本机两实例已停止并保留，管理脚本未改 |
| AF-022 | P2 | frontend/src/features/answer-ui/AnswerMedia.tsx | 原回答内媒体控件仍设置 anonymous，可能拒绝不带 CORS 头的直链，右栏已验证可播 | 单独验证音频与视频的外站凭据告知、授权、加载和时间点行为后统一 | open |
| AF-021 | P2 | frontend/vite.config.ts 的 /assets 代理 | vite preview 把构建的入口 JS、CSS 转发到后端，后端关闭时 ECONNREFUSED 并白屏，阻碍独立预览。相同构建由静态服务托管时 6 项通过 | 单独限定 preview.proxy 的后端资源前缀，验证角色图片与构建资源均可读取 | open |
| AF-017 | P2 | useDraftCompletion.ts localSuffix | ac238225 按上下文优先推荐，区间示例截图相关性由 1 到 4 分，单次模拟不能推断整体采纳率 | 用跨任务盲测排查误匹配及低价值推荐 | 部分修复，待扩大验证 |
| AF-018 | P3 | ChatRoleSettings.tsx | 截图体验仍不确定草稿刷新后是否保留、角色是否影响预测，可能误判设置范围 | 核实草稿恢复行为后测试分组或短说明 | 6ee330d0 分页，待验证理解程度 |
| AF-019 | P2 | frontend/e2e/api-fixture.ts | 按钮遍历两端各 12 条路径遇到未模拟请求，保存标题、角色详情、资料、记忆、整理和微信操作可能只验证到点击 | 增加成功回读和失败不误报、不重复提交的断言 | 部分覆盖，33724009 补标题和标记已读，待补其余操作 |
| AF-020 | P3 | frontend/e2e/fixtures/interactive-document.ts 库存样例 | Go Flash 认为可售量条与锁定滑块同色但变化相反，可能混淆。仅单个合成样例 | 分色并标明变化方向，对不同题材再盲测 | open |
| AF-014 | P3 | `src/web/media_interrupt.py:72` | Windows 原生 mypy 对 Unix 分支的 killpg 和 SIGKILL 报两处属性错误，干扰本地基线判断，既有交接已提及 | 使平台判断可由类型检查器收窄，保留 Windows 进程树清理及 Unix 进程组清理，分别核验 | open，当前按 CI 的 Linux 目标检查 |
| AF-005 | P3 | `/wechat/opening` 及其他工作流动作端点 | 这些接口仍是 `POST /动作` 风格（流式/状态机动作例外） | 保持动作语义，确保幂等键与状态码；新接口遵循 `docs/API_STYLE.md` | accepted exception |

## Resolved

| ID | 位置 | 发现与处理 | 状态 |
| --- | --- | --- | --- |
| AF-036 | frontend/src/features/single-chat/DraftPreview.tsx 与 reading/glassControls.css | P3 预测字在白底对比度由约 3.62∶1 调至 5.97∶1，预测文字下方使用稳定浅色背景，强制色用点线区分后缀 | 本地已修。含零输入、部分输入、窄屏回退、强制色与减少透明度的浏览器样本，未做实机验收 |
| AF-035 | src/tools/research_budget.py 与 persistent_web_agent.py | P3 旧摘要只列最先 20 个来源，恢复提示只列最先 12 个。现按问题、缺口、未解决引用及近期读取组织导航。全部已存正文保留，目录分页可调，精确编号回读不再错配章节和旧问题 | 本地离线已修。40 来源、80 次读取中 R23 与 R80 进入恢复提示，未列出的 R05 可回读 |
| AF-033 | src/application/chat_research_publication.py 与 src/application/answer_claim_binder.py | P2 前 8 条和前 12000 字符导致已读引用被标成未读。保留所有已准入行，严格核实按批选择证据，完整正文只用于本地核对。9、27、32 号来源、末尾条件、同批 16 条引用及跨任务负例通过 | 本地离线已修。原 SQLite 七份正文回放定位到偏移 15089 的参数名，未重新问模型 |
| AF-029 | src/application/chat_research_publication.py | P2 普通聊天无验证方案时误关思考。现在沿用提供方默认值，研究阻断策略单独保留 | 本地离线已修，未对比真实思考效果与费用 |
| AF-030 | src/tools/persistent_web_agent.py 与 src/application/chat_service.py、policy_chat_service.py | P2 草稿的 24000/48000 截断与正式路径遗漏。实时工作记录按可用空间传给终答，注明待核实，保存副本仍有界。35000 字符后的条件进入写作请求，未当作校验证据 | 本地离线已修，未证明影响此前三题 |
| AF-031 | src/application/chat_service.py、session_attachment_service.py 与 web_lookup_service.py | P2 直接拼接 4 份各 4004 字符时第 4 份缺席。正常上传原有均分，但只留开头，恢复另有前 4 份限制和键名错位。现按问题和容量分配各份节选，恢复测试覆盖 10 份、空选择及跨会话和消息隔离 | 本地离线已修，超长文件仍是节选，未新增按页读取 |
| AF-025 | src/application/chat_service.py 与 src/llm_client.py | P1 原 8192 token 导致 SQLite 迁移步骤与 Python 引用截断。Flash 改用提供方窗口并按输入和剩余额度缩放。两题在相同应用 DNS 下均正常结束，保留引用。 | 本地已修，待 CI |
| AF-023 | README.md、tools/start-study-agent.ps1 | P2 旧默认启动在搜索未就绪时中止，与说明矛盾。默认改为不调用 Docker，增强模式需 -StartSearXNG。移除 PATH 中的 Docker 且 8080 无监听，桌面启动、授权请求与设置页通过 | 本地已修 |
| AF-015 | ChatRoleSettings.tsx | P2 入口难找且误读为默认外发。ac238225 增加预测设置入口、区分本地与动态，截图复测正确识别 | 本地已修 |
| AF-016 | DraftPreview.tsx | P2 手机点灰字无效。ac238225 支持触屏点空输入预览，保留已有草稿编辑，手机模拟验证填入未发送 | 本地已修 |
| AF-003 | `D:\AgentGamePipeline\repos\3Dgame-p12-canonical\AGENTS.md`、`D:\AgentGamePipeline\repos\VectorBreach-godot\AGENTS.md` | 2026-12-26 用户授权后写入 “Trust and user care” 与 “Adjacent findings” 两节（引用项目根 `docs/ADJACENT_FINDINGS.md` 并保留无关脏改动/显式暂存规则）。canonical `main` 本地提交 `52912e6`、文件 SHA256 `F5E6331AC8CB050AAB671B37CAB0406EB781CC0960E69E62D6A43247B32B85CD`；VectorBreach `fix/objective-owner-lifetime` 本地提交 `caf64ee`、文件 SHA256 `E8E3CEFDE9A13C1CB6F634A9E5B43ED50149624678446C69ED80E180FDBBE168`，原有 `.import` 修改和未跟踪 `.gd.uid` 保留未动。两仓均只本地提交、未推送远端 | resolved 2026-12-26（本地提交） |
| AF-006 | `C:\Users\Zhang\.agent-rules\GLOBAL_CORE.md` / `CODEX_CORE.md` 等全局规则 | 用户 2026-12-26 确认已试过成立、不需要再试；本会话未新增动态证据或重跑真实任务 | resolved 2026-12-26（用户确认） |
| AF-013 | `frontend/src/features/answer-ui/interactiveDocument.css`、`frontend/e2e/acceptance/controlledThree.spec.ts` | 首次状态保存响应到达后渲染「恢复上次状态」按钮，窄屏页脚换行引起页面 reflow；PR #905 把页脚提示/更多按钮的窄容器断点从 335px 提前到 420px，窄屏页脚固定为两行布局、恢复按钮出现不再改变高度；`controlledThree` 增加保存前后页脚高度差 ≤1px 断言。本地 desktop `--repeat-each=3` 18 passed、`InteractiveDocument.test.tsx` 18 passed、`tsc -b` 通过 | resolved 2026-12-26 |
| AF-009 | `frontend/e2e/acceptance/controlledThree.spec.ts`、`frontend/e2e/real-stack*.spec.ts`（CI browser job） | video notes 竞态由 PR #897 `3569330e` 修复（等新会话快照后再打开对话设置）；`controlledThree` 偶发超时由 PR #903 `ef00e1c6` 修复：artifact trace/video 证实暂停后 800ms 首次状态保存响应在第二次播放点击命中检测与派发之间渲染「恢复上次状态」按钮，页脚 reflow 导致点击落空（按钮仍为「播放」、无后续 PUT、`spec.ts:98` 超时）；测试改为等待暂停态保存与恢复按钮可见后再点击，并等待第二次暂停保存时间前进。本地 desktop `--repeat-each=3` 18 passed，PR CI run `51828247536` 全绿（browser 17m42s pass）；剩余产品侧页脚 reflow 另记 AF-013 | resolved 2026-12-26 |
| AF-001 | `src/api/routes/*.py`、`src/application/document_reading.py`、`src/api/errors.py` | 固定状态码路由已由 #898/#899 迁到 helper；剩余 7 处动态透传/499 由 `ReadingUnavailable.category` + `reading_unavailable(exc)` 和 `client_closed(detail)` 统一收敛，路由不再直接 `raise HTTPException` | resolved 2026-12-26 |
| AF-007 | `C:\Users\Zhang\.agent-rules\GLOBAL_CORE.md` 与 OpenCode/WorkBuddy 目标 | 目标里存在 `D:\video` 规则段而源文件缺失，第一次同步会删除该段；已把该段补回源文件并重新同步，三端哈希核对一致 | resolved 2026-12-25 |
| AF-008 | `C:\Users\Zhang\AgentRules\sync-agent-rules.ps1` 同步备份 | 同步会在同目录生成时间戳目标备份；本次另在 `.agent-rules` 同目录为 `GLOBAL_CORE.md`、`CODEX_CORE.md` 生成 `.bak-20261225-221931/222015/223256` | resolved / backup retained |
| AF-010 | `frontend/e2e/g12-acceptance.spec.ts:242`、`frontend/e2e/real-stack.spec.ts:580+`、`tools/studyctl_live.py`、`tests/test_api_auth_required.py` | E2E 与脚本仍调用 deprecated 兼容别名；PR #893 `0fc82eab` 迁到 `POST /sessions`、`PATCH /memory/personal`，并补充新路径鉴权覆盖；别名仍由路由测试覆盖，本地 g12 D 用例与 real-stack 记忆/恢复用例通过 | resolved 2026-12-25 |
| AF-011 | `tools/real_stack_research_test_server.py` `_ResearchChatService.stream_async` | 覆盖方法缺少 `on_reasoning` 参数，实测研究聊天流式抛出 `TypeError`、真栈多条用例失败；PR #890 `dae1a89f` 透传回调并加 AST 回归；本地 real-stack desktop 31 passed | resolved 2026-12-25 |
| AF-012 | `frontend/src/features/settings/SettingsPanel.tsx` 思考存储错误提示 | `storageError` 使用 `role="alert"`，锁定工作区保存令牌后残留 alert 导致 `api-token-required` 失败；PR #890 `3f9fe97d` 改为 `role="status"` 并加单测；本地该 spec 3 passed | resolved 2026-12-25 |
| AF-002 | `docs/API_REST_OPTIMIZATION.md` | Slice 1–4 全部合并后已回填状态列与规范路径清单（PR #891/#893/#894/#895），本台账同步；`docs/API_STYLE.md` 固定风格与新接口自检 | resolved 2026-12-25 |
| AF-004 | `feat/api-rest-slice1`…`feat/api-rest-slice4`、`feat/adjacent-findings-contract` | 按 #892 → #891 → #893 → #890 → #894 → #895 顺序合并；后续分支逐个 rebase 并处理冲突（#894 wechat_routes 搜索块；#895 session_routes 装饰器与 wechat_routes helper/错误映射），每个 PR 在 rebase 后新 head CI 全绿再合并；#895 头 `252a8ded` tree 与本地集成验证树一致 `0e4c1ac7` | resolved 2026-12-25 |
