# Study Agent 当前状态

> **唯一冷启动/交接入口。** 本文保留已核实的现状、开放阻断和下一执行片；细节证据在 [2026-11-17 收口记录](research_quality/RETRIEVAL_LEAN_EXECUTION_20261117.md)、对应 PR、精确提交 CI 和 Git 历史。稳定规则以 [AGENTS.md](../AGENTS.md)、[产品迭代规则](PRODUCT_ITERATION_POLICY.md) 为准。
>
> **产品目标**：体验接近 ChatGPT 的通用聊天与研究 Agent，覆盖自然聊天、自主研究、持续交互、智能 UI、多模态和工具执行；教学是专业场景。**部署仍限可信环境的单用户**；多用户身份/数据/费用隔离未实现。

## 0. Current Handoff（2026-11-30，冷启动）

### 2026-12-30 合并 #926，修复 #927 测试数据

- #926 在 `c14af07495e82c6c541e05656e661d4b063f6f81` 复审无新增问题，三条讨论已解决，pull_request 52523130671 五项通过。已从 `2beba05f7036795b86d9fb4b5b3361fd0f4c8375` 合并至 main `ef56fb1c020331a6a24a934741ea066420e81b7e`，双亲和文件树已比对，包含 #916 至 #925。
- #927 已改为面向上述 main。分支 `feat/site-readers` 的 `00196a1b44fb589c77f42aad37d170d01edf10df` 复审无新增问题，原讨论已解决。pull_request 52523673284 后端 5419 通过、14 跳过，mypy 基线 82/125 通过，但密钥扫描拦下前后端两处相同的模拟笔记 ID。本次只改测试数据，仍使用 24 位小写十六进制，未调整扫描、生产逻辑或校验。detect-secrets 1.5.0 修前两处、修后同规则扫描零处。Ruff、差异检查、后端 48 项通过。初选 22 项漏选生成全局验收清单的用例，补齐后 Playwright 39 项通过。无新增付费调用、实机验证或部署。未修的邻近发现无新增，AF-040 至 AF-042 见 [台账](ADJACENT_FINDINGS.md)。
- 下一步按最终提交复核 #927 评审、CI 和实际 main，核实包含关系后清理本批本地分支。本机交接和清理凭据在 `logs/merge-926-927-20261229/`。保留历史验证区、备份和证据。

### 2026-12-29 合并与工作区清理

- 用户授权合并 main，并选择性清理历史验证区。main 基线 `2beba05f7036795b86d9fb4b5b3361fd0f4c8375`。#926 的 `7e66cbe2` CI 52515179832 五项通过，但复审复现同页远处支持句遗漏。已在 `integration/paired-reading-main` 的 `c14af07495e82c6c541e05656e661d4b063f6f81` 优先选取各锚点完整句，影响集 153 项通过，pull_request 52523130671 首查运行中，已请求复审。
- #927 的 `2baf7eea` 评审发现仓库名包含 TIMEOUT_MS 时错跳。已在 `feat/site-readers` 的 `ab76c54dcba23ae8616ff3d52ffed368a1bbd3bb` 修复 AF-043。仅替换原脚本标记，插入值不再被重写，回归修前失败修后通过，影响集 103 项通过。已合入 #926 修订至 `915cd54a1f3b7cf658453e33b49a09aed536d704`。两组 Ruff、diff、Linux mypy 82/125 通过。无新增模型或实机测试。未修的邻近发现无新增，AF-040 至 AF-042 见 [台账](ADJACENT_FINDINGS.md)。
- 工作区干净。已将原未跟踪 run_export.json 归档至项目本机 `logs/merge-926-927-20261229/`，核对 SHA256 一致。清除 7 条失效登记，仅移除 4 个已进 main、无独有内容的历史工作树。未删除保留的历史证据、备份或其余 18 个工作树。另删十个 mypy 缓存被自动审批拒绝，原文件仍在。新验证记录使用项目本机目录，精确交接 HEAD、PR、CI 及清理清单见该目录 RESULT.md 和日志。
- 下一步核对两条 PR 的最新复审与必需 CI。先保留提交合并 #926，核对实际 main，再将 #927 改为基于 main，复核并合并。合并后同步本地 main，按提交包含关系收起本批分支。未完成前不删除依赖分支或宣称部署。

### 2026-12-29 右栏跨站浏览与登录

- UI 和配对浏览器适配。分支 `feat/site-readers` 基于 #926 的 `7e66cbe294a42aff61fd3fc1faa48008846e8eac`，功能提交 `48fc371f062c1f4e1757467ca8af8a7892cc9d71`。跟踪文件干净，保留未跟踪的 `_evidence/t1/attribution/run_export.json`。交接 HEAD、PR 与首次 CI 见本机 `D:/study-agent-validation/platforms-7e66cbe2/RESULT.md`。未合并、未部署。
- 原有 B 站、知乎外，新增掘金文章、公开 GitHub README、小红书笔记和 YouTube 播放。输入「换成 GitHub」可沿用当前右栏关键词。搜索、读取分开授权，按需选段入草稿。登录从应用进入配对浏览器官网，用户手动操作，登录结果由站点管理。只接受最近搜索中的规范 ID，不转发签名参数。站点布局、访问限制或登录要求可能影响读取，长文最多显示 24000 字。
- 本机真实配对浏览器经隔离聊天夹具和真实路由联通。掘金 Vue 19 条，首篇 16844 字。GitHub vuejs 10 条，最初只识别 Public，修复后 Public archive 与 Public 仓库分别读到 3298 和 2777 字。YouTube 等待动态卡片后可在右侧起播、切换，引用仅限页面信息。小红书实际出现 403、登录和重试，未验证登录后笔记或真实账号。未调用付费模型、未做实机和 ChatGPT 对比。
- 静态验证通过。后端影响集 97，归档标签修复后相关 47 复测。前端构建、Vitest 963、四宽度 Chromium 152，补充同主题切站后相关 72 复测。计数有重叠。Ruff、差异检查和 Linux 目标 mypy 82/125 通过。未修的邻近发现无新增，已有 AF-040 至 AF-043 见 [台账](ADJACENT_FINDINGS.md)。
- 合并顺序先 #926。旧提交 `5ece563528a67001dc12ee4fd4fe642521988bee` 的 pull_request 52506229026 通过，评审指出严格核验预算和证据截句问题。在 `7e66cbe2` 已预留一次核验调用、保留完整句与锚点，影响集 130 通过。pull_request 52515179832 首查运行中。下一步核对该修订评审和必需 CI，满足后保留提交合并 main，随后将四站 PR 的基线切到 main，分别复核最终提交和实际 main。

### 2026-12-29 合并 main 的集成候选

- 用户已授权完成后合并。main `2beba05f7036795b86d9fb4b5b3361fd0f4c8375` → #916 至 #925 的连续提交链，末端 `85ca25d72b282dc3f2e43a99d3c7d2fb2a1b7bae` → 独立分支 `integration/paired-reading-main` 修复到 `1bdb20cbb7023b35aa048e76ad862d0d21c83ba5`。保留各原分支、已有未跟踪 `_evidence/t1/attribution/run_export.json`，跟踪文件干净。交接 HEAD、PR 与运行 ID 见本机 `D:/study-agent-validation/main-85ca25d7/RESULT.md`。未合并、未部署。
- 十个 PR 旧 HEAD 的 CI 均失败。#925 运行 52491576285 的三个后端失败和四个桌面角色宽度失败已在本地复现并修复。GitHub 发布页不再被通用 15 秒 HTTP 窗口截短，慢浏览器失败后按剩余总预算启动 HTTP。只提示实际启用的配额，授权历史按 #918 保持单份并校验原问题。去掉欢迎页独有的宽度限制，首次回复前后保持输入区宽度。
- 对照 #916–919 的七个历史评审点。除了上述超时修复，Flash 估算传入原生图片模型，结算链按剩余逻辑额度、完整请求与尝试次数定上限。#920 已让草稿证据扣除基础输入、工具与终答预留，本轮补余额回归。保留逐批独立验证，最终证据 ID 取并集，区分 Markdown 强调与运算符。未放松鉴权、支出或发布保护。
- Ruff、差异检查、Linux 目标 mypy 82/125、后端影响集 187、191、86（有重叠），构建、前端 962、四宽度 Chromium 128 项通过。无新增付费实验、实机或登录验收。CI 路径分类 full，后端按全量执行，合并前核对当前评审和全套检查，合并后另查实际 main SHA。
- 未修的邻近发现无新增，先前 AF-040 至 AF-043 仍见 [台账](ADJACENT_FINDINGS.md)。下一项是核对集成候选的评审与 CI。若通过，保留原始提交合并，避免重复合并堆叠 PR。

### 2026-12-29 知乎边读边聊与网站登录

- UI 与配对浏览器。分支 `feat/zhihu-side-reader` 基于 #924 的 `dce7a1321a3775423cc8ccec5ef876d75dd11bcd`，功能提交 `b826fbee90cca01f50c4b43cfa3668e16f882fc0`。跟踪文件干净，保留已有未跟踪 `_evidence/t1/attribution/run_export.json`。交接 HEAD、草稿 PR 和 CI 见本机 `D:/study-agent-validation/zhihu-dce7a132/RESULT.md`，未合并部署。
- 输入「大肥鱼，打开知乎刷一下程序员转行」可翻看回答摘要，按需读取与回答永久链接匹配的可见正文、作者与赞同数。选段或摘要引用加入草稿，不自动发送。普通网页预览的沙箱不变。受站点权限、结果卡结构和首批数量限制。未做跨回答自动分析。
- 「设置 → 外发数据与联网 → 网站登录 · 配对浏览器」支持知乎、B 站、掘金和 GitHub，前两者也有阅读区入口。仅主动点击后交给配对浏览器在官网操作，五分钟交接，返回后手动重试。无凭据采集和登录成功断言。接口见 API_REST_OPTIMIZATION.md。掘金和 GitHub 尚未接入刷内容指令。
- 专项实测：前端固定其他业务，真实 API TestClient、插件和知乎检索返回 13 条，首条摘要 111 字、可见正文 752 字，选段草稿、换下一条通过。四站均通过插件打开官网检查，跳过交互并关闭测试标签，未做真实账号登录、付费动态比较、实体手机或全部署栈验收。Ruff、差异检查、Linux 目标 mypy 82/125、后端 83、构建、前端 962 通过。Chromium 四宽度先跑 88 项，补切换竞态与取消选择后重跑知乎、B 站和阅读 48 项通过。见 final.log、zchecks、zfinal。
- 下一项为本人手动验证官网登录后重试，确认配对登录态沿用。未修的邻近发现 [AF-043](ADJACENT_FINDINGS.md)（P3，browse_search.py）通用脚本多次替换可能破坏含标记字面量的查询，建议单次替换。既有 AF-040 构建大块提示仍在。

### 2026-12-29 B 站播放声音与平台可行性

- UI。草稿 #924 `feat/bilibili-side-feed` 仍基于 #923。增量 `b1bdf5e459147a9083c6869198d384850d7f23cb...7a28d2fb7b2bb20a430cfbdfa0d6ef91b9345663`。跟踪文件干净，保留原有未跟踪 `_evidence/t1/attribution/run_export.json`。交接 HEAD、CI、截图与日志见本机 `D:/study-agent-validation/sound-b1bdf5e4/` 的 RESULT.md 等文件。未合并部署。
- 列表不再逐片强制静音，提交前提示可能有声。官方扬声器可原地开关。实测播放器宽 410 时隐藏、420 时显示，宽度小于 420 提供开声或静音重播，选择沿用至本列表换片。浏览器可能要求手动点播放，未改系统音量、账号、普通视频链接或原有嵌入权限。
- 两个指定公开 BV 的真实播放器配固定搜索列表。Chromium 桌面静音前后 1.07 → 1.67 秒，换片仍静音，开声 0.78 → 1.38 秒，返回仍有声。320 宽触屏模拟重播切换和前后换片均通过。只验证媒体时间、静音与音量状态，未验实体扬声器或手机。Ruff、差异检查、构建、前端 952 项、四宽度浏览器 72 项通过。无付费调用、动态对比或后端改动。
- 独立匿名嵌入探测，未接入新平台。知乎搜索跳转后的页面及 GitHub Issues 样本拒绝嵌入，掘金搜索与一篇正文在允许脚本的隔离测试中可显示。通用网页预览仍禁脚本。候选下一项为知乎配对搜索和可读摘录列表，尊重登录和原站访问限制。
- 未修的邻近发现无新增。既有 [AF-041、AF-042](ADJACENT_FINDINGS.md) 分别建议为可靠站点校正通用搜索短标题漏选（P2，browse_search.py），隔离 Windows 原生类型检查中的 Unix 符号误报（P3，media_interrupt.py）。

### 2026-12-29 B 站边看边聊

- `feat/bilibili-side-feed` 基于 #923 的 `02152d71aaa8f59ea53199828fb4c20064534678`，功能提交 `e4fac2ed299a0239518dc7c8912bc5c96aaa347a`。跟踪文件干净，保留原有未跟踪 `_evidence/t1/attribution/run_export.json`。交接提交、草稿 PR、CI 见本机 `D:/study-agent-validation/bili-02152d71/RESULT.md`，未合并部署。
- UI 与检索。普通聊天输入「大肥鱼，你打开b站刷二分查找」，提交后通过鉴权 POST /runtime/bilibili-searches 只搜索主题，右栏用官方播放器尝试静音播放。列表、上一条、下一条、换批、独立换片指令。联网关闭保留草稿，询问模式确认后启动。无模型调用、无自动播放结束切换、无视频内容读取。需配对浏览器，受站点验证和浏览器自动播放限制。
- 真实链路专项。普通 HTTP 取搜索页 412，复用配对浏览器。Chromium 前端使用其他业务固定数据，B 站请求经 FastAPI TestClient 走真实搜索与外链播放器。初测角色详情未设桩，补充后选中大肥鱼复测通过，15 条结果，输入下一条，两个 BV 号不同，播放时间分别从 0.67 到 1.78、1.20 到 2.32 秒。实拍见 final-0.png 和 final-1.png。非完整部署栈或账号、实机验收。
- 修正直接构造 HTTP 异常后 Ruff、差异检查、后端影响集 87、Linux 目标 mypy 82/125、前端 951、构建与四种宽度 Chromium 固定数据 104 项通过。未运行付费动态测试。未修的邻近发现 [AF-041、AF-042](ADJACENT_FINDINGS.md) 涵盖短标题过滤与既有 Windows 平台类型告警。下一项检查新增 PR 的精确 HEAD 评审和 CI，待 #923 集成后复验。

### 2026-12-29 工作区左下角

- 草稿 #923 `feat/workspace-theme-preview`（基于 #922 `d1a8647e14cdd9f61d078df64217c7bafc8ff7d1`），本轮 `97f1b4550f3510899ea0af1b58bafac6533efa30` → `71d728baa540d612312bbe4c2db05719ee6c1d2e`。跟踪文件干净，未动原有未跟踪 `_evidence/t1/attribution/run_export.json`。交接提交和 CI 见本机 `D:/study-agent-validation/footer-97f1b455/RESULT.md`，未合并部署。
- UI 将整理与上传并排，新增设置直达按钮，折叠态保留原菜单。费用与预算弹层加宽，计费逻辑不变。1440×900 固定会话底部由 170 降至 127 像素。上轮主题对比页保留原样，本轮截图在上述目录。
- Ruff、差异检查、构建、935 项 Vitest 通过。Chromium 四种宽度初跑 90 通过、3 个非桌面跳过折叠用例、3 个会话导航误入桌面断言。临时配置未使用该用例识别的 mobile-chromium 项目名，按原宽度和正确名称重测 3 项全通过，合计 93 项通过。验证了设置焦点归还、草稿保留、文件选择、折叠导航和展开预算。无付费、实机或跨浏览器验收。
- 未修的邻近发现无新增，保留 [AF-038 至 AF-040](ADJACENT_FINDINGS.md) 既有浏览器和包体限制。下一项为核对 #923 最新 CI 和评审，待 #922 完成后复核集成基线。

### 2026-12-29 默认蓝白与浏览器主题偏好

- 在草稿 PR #923（`feat/workspace-theme-preview`，基于 #922 `d1a8647e14cdd9f61d078df64217c7bafc8ff7d1`）上继续，增量基线 `016091c7042c87ea23cd3b74bf798ca834e7760d`，功能提交 `6d7252c506a30c1bf431a3c50219d6ee3e229d26`。已核对跟踪文件干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未动。交接提交推送后，准确 HEAD 和 CI 记录在本机证据目录 RESULT.md，尚未合并部署。
- UI 默认改为蓝白。设置和更多对话操作共用「界面主题」，支持深色、翡翠、跟随系统。只保存同源浏览器偏好，不沿用临时预览存储。同步其他标签页，写入失败提示仅本页生效。同步调整设置、资料、工作区菜单、会话与阅读控件。修复手机色标拉伸和深色资料空态、菜单、设置字段对比过低。未改模型、接口、媒体内容和第三方网页。
- 生产构建、935 项 Vitest、Ruff、差异检查通过。Chromium 固定示例 320、390、768、1440 宽共 72 项通过，含系统模式变化、跨标签页、草稿保护、阅读、设置、字体。复核手机深色菜单和设置截图，离线对比页 `D:/study-agent-validation/theme-016091c7/compare.html` 的 60 张截图、放大与切换检查通过。未做付费或动态比较、实机或全引擎验收。
- 未修的邻近发现无新增。保留 [AF-038 至 AF-040](ADJACENT_FINDINGS.md) 既有浏览器与包体限制。下一项检查 #923 新提交的 CI 与评审，并在上游 #922 完成后核对集成基线。

### 2026-12-29 工作区主题预览

- `feat/workspace-theme-preview` 基于 #922 的 `feat/glass-controls`（`d1a8647e14cdd9f61d078df64217c7bafc8ff7d1`），功能提交 `182e74ad02697c947ca6147608fe3264bd49065f`。已核对跟踪文件干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未动。交接提交后再记录远端 PR 和 CI 至本机证据目录。未合并部署。
- UI 预览入口为右上角「更多对话操作 → 主题预览」。翡翠保持默认。蓝白和深色预览覆盖新对话、聊天、侧栏与文章阅读，保留当前草稿和资料。仅在当前标签页记忆，存储不可写时仍能切换，设置页等未铺开。蓝紫书页图标走 asset-ai 的 vector_ui 测试和发布校验，生产构建 PNG 哈希与产物一致。
- 本机 `D:/study-agent-validation/theme-d1a8647e/compare.html` 可离线对照 36 张截图。Ruff、生产构建、935 项 Vitest 通过。Chromium 固定数据在 320、390、768、1440 宽下共通过 52 项（主题 8、输入框与补全及阅读 44）。已复核深色图标和边框修改，核验离线对比页 36 张原图可用。未调用付费模型，未作动态比较、跨浏览器或实机验收。
- 未修的邻近发现无新增。既有主包体积告警仍见 [AF-040](ADJACENT_FINDINGS.md)。下一项根据预览反馈确定默认主题和推广范围，保留上一批浏览器限制。

### 2026-12-29 输入框、阅读控件与草稿保护

- `feat/glass-controls` 基于 #921 `fix/research-resume-context` / `0dbc08a83898a7fd02aee224c42ab9abff145d18`，草稿修复 `8a610e95f6eb0d6d41563f9ddd833d5ed9b270b5`，界面与浏览器回归 `4c537be24897cd07807db522108fc8667694ffeb`。交接另提交，保留原有未跟踪证据。拟开草稿 PR，等待对应 CI 与评审，未合并部署。
- UI 层以本机管线产出的深绿色高光、渐变边框和按压反馈表现局部玻璃质感。正文和视频保持原样。精细指针设备仅在阅读选项浮层使用背景模糊，触屏去掉原有整条模糊。支持减少动效、减少透明度、高对比与强制色，修复 AF-036。未使用实时折射着色器，未按硬件跑分。源稿、管线清单、验证和截图在 `D:/study-agent-validation/glass-0dbc08a8`，asset-ai 的 plan、publish、validate、test 均 PASS，PNG 与构建产物 SHA256 `ae45e45d96c681c2bb770c766230314c20c5854dd3805cdfb6fdb2fa9a5a3afb`。Web 使用 PNG，不涉及引擎交付。
- 旧版 WebKit 拖放测试发现输入为空。人为延迟恢复且不拖文件，Chromium 同样复现。会话恢复完成时无条件清空用户刚写的字。现区分启动恢复、后台刷新和主动切换，保留前两者输入，主动切换仍清空。会话作用域与发送逻辑不变。
- 935 项 Vitest、生产构建、Ruff 与差异检查通过。最终样式下 Chromium 分别模拟 320、390、768、1440 宽共 52 项通过，覆盖预测、文章/视频、交互回答、拖放与启动恢复。复查桌面和手机截图通过。后续仅调整动效测试等待浏览器偏好生效的顺序。生产包三引擎扩展检查 11/12 通过，含三个引擎全部新增场景。Firefox 拖放在 dispatchEvent 超时。较早的标准矩阵 31/35 通过，Firefox 四个流程超时导致截图汇总不全。旧版也有 Firefox 超时。没有付费调用、实机验收或动态模型比较。
- 未修的邻近发现见 [AF-038 至 AF-040](ADJACENT_FINDINGS.md)。P2 排查 Windows Firefox 导航和关闭超时、合成选词与 WebKit 焦点归还，需核实运行中高对比切换。P3 跟踪现有主包体积告警。下一项是独立验证 Firefox 的启动、输入和退出，不能将本轮结果视作跨浏览器全绿。

### 2026-12-28 长研究恢复与按需目录

- `fix/research-resume-context` 叠在 #920 `fix/lean-research-input` / `897c6987476da2cae2809ab04676ffccb5907c1a`，功能提交 `1c6725301fda9a9d55bd8aca6cf27b3c92893538`，本交接单独提交。保留未跟踪的既有证据。待新 HEAD 的远程 CI 与评审，未合并部署。
- 编排层解决 AF-035。恢复时按未解决引用、缺口、问题和近期读取排序，只在提示里列少量入口。完整目录和已存原文仍可筛选、全文定位和分页。精确回读只附所选记录的信息，链接匹配章节，无效或矛盾编号不返回其他正文。当前读取优先于同编号旧问题线索，旧线索不进入实时缓存。分配附件和对话空间时已计入恢复提示。
- 自主研究保留全部平台键与访问方法，详细标签和主题经 research_catalog 的 platforms 视图按需读，其他调用沿用完整目录。默认 12 行，模型可要求更多，按 Flash 可用上下文、经费和终答预留估算，完整行与 next_offset 衔接。无容量估计时保留 30 行回退。最终发送检查、网络与登录权限不变。不保证首次抓取未获得的内容可回读。
- 离线证据 `D:/study-agent-validation/resume-input-897c6987`。40 来源、80 次读取的固定样本里，系统与用户消息序列化字符数 20342 → 13647（−32.9%），恢复用户消息 973 → 770。此前不可见的 R23 和 R80 进入提示，未展示的 R05 仍可回读。R80 回读回复 3090 → 611（−80.2%）。平台 158 行、156 个键，空间充足可一次取全，37 行预算下正确续页。消息计量不含工具定义，不代表真实 token、费用或耗时。未付费调用、未对比 ChatGPT。
- 首版 42 文件 739 通过、2 失败。补回恢复提示旧签名默认值，异步流 100ms 测试独立诊断通过。最终 25 文件 418 通过，含两个失败项、工具目录与跨问题控制，范围重叠。Ruff、mypy 82/125、差异检查通过。
- 未修的邻近发现见 [AF-036、AF-037](ADJACENT_FINDINGS.md)。P3 预测灰字在半透明背景可能难辨，建议稳定浅底与边缘高光，界面方案仅做色值分析。P3 异步超时测试偶发收不到首段，建议区分启动和流中耗时。下一步在新的授权预算下用相同问题验证 Flash 的来源选择、输入用量及答案正确性。

### 2026-12-28 研究输入减负与原文按需回读

- 分支 `fix/lean-research-input` 叠在 #919 `fix/research-evidence-and-coverage` / `ab8d229706565904ed8008a829dec57749ce0ec3`，功能提交 `5c0ccc7d89ce51333ba1c6686ed108d8470f4294`。交接另行提交，保留原未跟踪证据。提交时尚未合并部署，待提交对应的远程 CI 和评审。
- 用户方向是让模型在自身能力与余额之内决定读多少。编排层默认只发最新进度，移除搜索排序轨迹和与候选完全相同的网址列表。相同 URL、读取编号和正文的重复结果保留最近一份。草稿汇总已经包含同一读取的完整片段时，仅在当前请求中用引用替代重复正文。来源、请求和工具回复顺序、原始证据、错误及未显示片段保留。按助手轮次匹配工具编号，避免复用编号导致错配。
- 首次与缓存读取默认均为 6000 字符预览，回读默认 8000。Flash 可要求更大范围，按已读原文、模型空间和费用余量提供连续片段，以 next_offset 衔接。修复缓存先截在 30000 的问题，42004 字符离线用例验证末段可恢复。网页首次抓取仍有各适配器的边界，不能回读未取得的部分。保留终答费用、显式上限、工具权限、时间与最终发送前检查。小预算证据装配现给正文标签留出空间，避免超长时丢弃最后整页。
- 本机证据 `D:/study-agent-validation/lean-input-ab8d2297`。用上轮 SQLite 存档的 3 次搜索与 7 次读取重建 11 个离线请求，每次一条工具结果，最后追加汇总。消息序列化字符总数 514857 → 412105，减少 19.96%。末轮 171172 → 120257，减少 29.74%。汇总始终包含 7 份证据，序列化长度 90025。仅计消息，非实际分词、账单、用时或原始 56 次工具调用。未做付费调用、真实模型质量或 ChatGPT 对比。
- 3 个初始反例转绿。首轮 464 通过、1 失败，复用工具编号时未识别重复。修正后 26 文件 466 通过，最后缓存预览修复后 8 文件 223 通过，范围有重叠。Ruff、mypy 82/125、差异检查通过。
- 未修的邻近发现见 [AF-035](ADJACENT_FINDINGS.md)。P3 长任务恢复摘要只保留前 20 个来源，建议检查第 21 个来源的回读和定位。下一步获新预算后复测原题的实际输入用量、证据覆盖和答案正确性，沿用 AF-027、AF-028 的动态判据。

### 2026-12-28 后排引用、重复检索与多问覆盖

- 分支 `fix/research-evidence-and-coverage` 叠在 #918 `fix/model-context-headroom` / `0de3fc6c846d6ef47d83473ba9591c3c4ee33d3d`，功能提交 `a258f9c9c5121013f730d198e245e76a0441962c`。交接另行提交，保留原未跟踪证据。提交时未合并、部署、更新本机服务，待交接提交的精确 CI 与评审。
- AF-033 编排层。普通模式曾把读过的第 9 和第 27 条误判为未读并删除引用。现在链接检查使用本轮全部准入来源，恢复只接纳本轮获准且非跨任务的历史。严格模式在已有分批预算内按引用和语句挑选段落，保留本地原文核对，单批仍最多 24 个来源、16000 字符证据提示。旧 SQLite 七份已读正文离线回放，三份超过 12000 字符，`wal.html` 偏移 15089 的 `journal_size_limit` 进入首位候选节选。旧回答无超范围链接，不代表每项结论正确。
- AF-027 检索编排。相同读法在 30 秒内连续失败两次，距上次失败 30 秒内不再重复联网。换来源、读法、章节可继续。首次无进展提醒查阅已有正文和未读候选。旧 SQLite 56 次工具调用仅保留前 20 条诊断，不能断言最终停滞原因。长记录仍最多 20 条，保留首尾与读页尝试，新增末段不记录原始参数、错误原文或正文。
- AF-028 写作与校验。研究草稿及终答提示逐项给出结果和限制条件。严格模式拒绝转述引文删去原句条件或补造短句，逐字核对保留正负号、比较符、小数、百分比和区间端点。普通模式仍仅核对来源范围，未启用付费语义核实。
- 离线验证在 `D:/study-agent-validation/research-coverage-0de3fc6c`。4 个原始反例转绿，53 文件集成 869 通过，随后含密集引用和诊断的 19 文件 398 通过，末次数值修复后引用专项 121 通过，范围重叠。Ruff、mypy 82/125、差异检查通过。未调用真实模型或对比 ChatGPT。AF-027/028 动态效果仍未知，下一步获新预算后复测 SQLite、Python、Vue 及不同题型，核对重复路径、条件保证和漏答。
- 未修的邻近发现见 [AF-034](ADJACENT_FINDINGS.md)，P3 核实失败后的来源展示仍取前 8 个，建议优先展示实际引用并支持展开。AF-026、AF-032 继续积压。

### 2026-12-28 第一批上下文与内部上限盘点

- 分支 `fix/model-context-headroom` 基于 #917 `fix/research-completion-and-retries` / `fc391f6a184f2de41f6fa91a0e9298ea67ff6e2c`。功能提交 `5bccf738e761fb0d71079c9b7e5610c25a1c5949`，本次交接另行提交。保留原未跟踪证据。提交时尚未合并、部署或更新本机服务，PR 与 CI 以交接提交的精确 SHA 为准。
- 归属为编排与输入准备。使用 [Flash 官方上下文规格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 和已有输出上限做保守估算，按序列化长度、传输余量及剩余额度调整。字符估算不等于准确分词，发送时仍由原子费用预留和提供方裁决。没有增加后台调用或自动续费。

| 路径 | 本批变化 | 仍保留的边界 |
| --- | --- | --- |
| 研究工作上下文和网页正文 | Flash 默认不再固定在 60000 / 30000 字符，逐轮检查可用空间。显式配置优先，压缩时按来源重新分配 | 最近工具轮次、恢复与审计预览、单次网页读取仍有界。保留取消、超时、无进展和最终费用保护 |
| 附件与恢复 | 正常上传原来已均分，第四份丢失仅在直接拼接样本复现。现先保障各份，余量再分配。长文保留开头、问题附近与结尾，标注节选。修正恢复读写字段错位 | 仅限已选文件和已提取文本，未新增全文翻页。恢复快照共 16000 字符、每份最多 4000、最多 10 份，核对会话和消息归属，明确空选择不回填 |
| 工作草稿和续写 | 正式聊天将本轮研究草稿作为待核实资料交给终答，与引用证据隔离。续写保留实际停笔位置，历史未授权不自行补取服务端旧回答 | 研究恢复不把旧草稿当证据。保存草稿仍限 24000 / 48000 字符。研究查询辅助历史仍取最近 6 条各 500 字符，普通历史沿用原授权和条数 |
| 思考与回答 | 无验证方案的普通聊天沿用提供方默认，消除误关思考。输出与检索次数沿用 #917 | 明确阻断的研究仍使用受限策略，引用验证的 8 条与正文定位上限另见 AF-033 |

- 静态证据见本机 `D:/study-agent-validation/context-headroom-fc391f6a`。初始 6 个失败样本转绿。59 文件集成 896 通过，覆盖检索、恢复、文档、权限与费用。后续加固续写授权和零余额行为，先复现仅当前问题时自动补入历史，修复后负例通过。零余额测试最初缺模拟单价，补齐后 86 项和 240 项重叠专项均通过。Ruff、mypy 基线 82/125 与差异检查通过。未使用已结算额度，未做动态模型或 ChatGPT 对比，无法据此判断准确率、真实时延或费用变化。
- 未修的邻近发现见 [积压清单](ADJACENT_FINDINGS.md)。AF-032 P2 微信资料误判空结果，建议完整匹配。AF-033 P2 终答引用校验只取前 8 条，建议按主张选择获准正文并分批核实。AF-026 至 AF-028 继续跟踪。下一步先离线复现第 9 条独有证据和长文末段的核实问题，保持准入和费用保护。

### 2026-12-28 交给模型判断检索充分性和回答篇幅

- 用户要求由模型能力决定上限。分支 `fix/research-completion-and-retries` 叠在 #916 的 `feat/docker-optional-startup` / `171b834fa9a450ecdf3fcf45331b33e0ed16c5f3`，进程额度结算 `51b27fe3`，功能提交 `43e41ebac577504f7a52d5404dd00a678515eac9`。本交接为后续文档提交。保留原未跟踪证据。提交交接时尚未开 PR、合并或更新运行中的服务。
- 编排层移除自主研究默认轮次、调用、搜索、读页和工具次数配额，支持显式配置。普通和深度研究仍受 1200/3600 秒、预留答题费用、取消、安全检查及连续 6 轮重复无进展保护。连续失败给模型提示，允许换来源。Flash 自主研究与同步、两种流式终答按[官方上限](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion) 393216 和实际可用预算计算，传输层仍在发送前预留，保持原有思考策略、续写入口和内部结构化任务限制。没有自动追加付费续写。
- 进程额度原先会一直占用最大输出预留。仅在单次官方 Flash 请求、价格匹配、回执完整时按峰时用量释放差额。重放、已重置的旧回执、重试和中断不退回预留，发现超出上界则阻止继续发送。持久实验账本保持原结算逻辑。系统、代理和用户配置未改。
- 动态验证用合成公开问题、隔离数据、真实 /chat 和联网检索。实验 `research-completion-20261228-v1` 已结束，95 笔均有 measured_usage，按[官方峰时价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)合计 1.493275 / 2 元。包含方向调整前 1 次试验和调整后 5 次复测。本机 `D:/study-agent-validation/research-completion-20261228-v1/RESULT.md`。非 UI、账号权限或 ChatGPT 横评。最后的进程结算和预留边界调整只做离线验证。
- Python 48.39 秒，读到 2/2，给出正确插入后顺序。Vue 分题预算下没读到社区正文，撤去分题上限后用同一剩余额度查到掘金正文和官方文档，81.22 秒、4/5。SQLite 101.34 秒、7/9，触发重复无进展保护。三题终答均 stop，保留引用。速度样本不可外推。SQLite 对 journal_size_limit 的保证过强。
- 验证分批且有重叠。Ruff 全量通过，mypy Linux 兼容基线 82/125。初次影响集 600 通过、1 跳过，检索、恢复、费用集成 604 通过。新增进程结算后的费用及调用边界回归 410 个唯一用例，混合路径重复收集，唯一失败为离线桩未设置 timeout 导致请求读取 API Key。桩显式设置超时后相关 85 项通过。待该分支确切提交 CI、L3 和评审，下一步按结果处理，未授权继续付费。
- 未修的邻近发现见 [AF-026 至 AF-029](ADJACENT_FINDINGS.md)。P2 解析错误诊断、重复读取、答案覆盖与条件保证，以及普通对话思考策略。AF-025 已本地修复。

### 2026-12-28 免 Docker 复杂问题实测

- 本机 `feat/docker-optional-startup` / #916，基线 `2beba05f`，实测提交 `171b834fa9a450ecdf3fcf45331b33e0ed16c5f3`。未更新远端代码或重查 CI，上次 pull_request 52129604199 运行中。工作区只追加本交接和邻近台账，原未跟踪证据保留。
- 真实 /chat 隔离数据，3 题共 5 次，仅 deepseek-flash，关闭另收费的检索工具。实验 `daily-browser-20261228-171b834f` 165 笔回执全部 measured_usage，2 元授权按峰时上界占用 1.597440 元，已结束。报告、原答、对照与账本在本机 `D:/study-agent-validation/daily-browser-20261228-171b834f/`，入口 RESULT.md。无 ChatGPT 对照或真实登录态验收。
- TUN 占位地址触发安全拒读。仅本机备份后启用项目已有 SAFE_HTTP_DOH_URL，系统、代理和产品默认值未改。SQLite 可用读取 3→6，获官方正文，Vue 0→4，修复回调模拟通过但无指定社区正文。Python 代码实跑输出相符。SQLite 与 Python 终答遇输出上限。冷缓存 DNS 有超时。桌面入口重启后已验证授权和拒绝，网络安全测试 26 项通过。
- 未修的邻近发现见 [AF-025 至 AF-027](ADJACENT_FINDINGS.md)，涉及终答截断、解析诊断和重复读取。下一步优先用脱敏离线用例验证长推理时的终答完整性与引用保留。

### 日常免 Docker 启动和已配对浏览器时间预算

- `feat/docker-optional-startup` 基线 main `2beba05f`（#912–915 已合并），实现 `dc225416`。默认桌面与仓库入口跳过托管的本机 SearXNG，保留外部配置和原检索策略。增强启动用 `-StartSearXNG`，既有要求 Docker 的专用验收仍严格执行。设置页通过已有状态接口显示 browse 工具配置，未查用户登录态。无新端点，GET 只读、显式探针仍用 POST。
- 编排层将浏览器检索与 HTTP 超时分离。浏览器搜索上限 24 秒、浏览器辅助读取 35 秒、默认检索链 36 秒，站点池 48 秒另留 4 秒回退，补查共用策略预算且受总期限约束。未增加付费额度。旧 6 秒窗口出现超时，停用付费工具和 SearXNG 后，已配对浏览器 12.48 秒搜到 3 条 Python 官方文档。正文返回 browse_challenge，未取得正文，不代表真实登录站点通过。无付费模型或 ChatGPT 对照。
- 定向 Ruff、diff 检查、pytest 418、Vitest 71、tsc、Vite 构建、Linux 目标 mypy 基线通过。Windows 原生 mypy 仍有 AF-014。Chromium 桌面和移动模拟真实栈 4 项验证聊天恢复及 Markdown 上传（模拟模型）。本机停止两个搜索容器并保留，PATH 无 Docker 且 8080 无监听，桌面启动成功。修复本机缺失访问令牌后，未授权 401、授权状态与探针 200，1440 和 390 宽设置页检测通过。未跑 L3 或实体手机。未跟踪证据保留，交接后跟踪文件干净。下一步核对 PR 提交、CI 与当前评审，未确认前不合并。
- 未修的邻近发现见 [台账](ADJACENT_FINDINGS.md)。P2 AF-024，回滚容器可能重新占用内存，建议管理器保留时禁用自动重启。P3 AF-014，Windows mypy 对 Unix 信号报错，建议收窄平台判断。

### 边看边聊与回答预览

- #915 集成修复，`feat/embedded-reading-media` 续 `cbeb6123`。移除右栏视频仅播放时不必要的跨域读取要求，确认前说明可能携带站点 Cookie。无 CORS 头的合成直链在桌面和手机模拟实播通过。52100182978 运行至 353/359 时触达 12 分钟上限并遗留 5173 服务，后续真实栈无法启动。浏览器首段限时改为 16 分钟，保留全部用例与失败判定。CI 路由测试 152、Vitest 90、阅读面板 6、tsc、构建和定向 Ruff 通过。下一步核对新提交 CI、评审及前置 #912–914。未修的邻近发现 [AF-022](ADJACENT_FINDINGS.md) P2，回答卡媒体可能拒绝无 CORS 直链，建议补齐授权与播放测试再统一。

- `feat/embedded-reading-media` 接 #914 的 `03184ad2`，功能 `e32aa0dd`。UI 层在侧栏和更多对话操作增加「边看边聊」。复用可调右栏和移动端资料/对话页签，支持粘贴文章、资料库、本地视频和确认后加载的网页、视频直链及 B 站/YouTube 播放器。保留已保存网页的原文定位。选段和本地/直链视频时间追加到草稿，不代发，不自动上传视频，切换会话清空临时阅读。聊天图片、SVG、视频预览限宽 480px，HTML、图表、地图卡片限宽 640px，放大或展开独立处理。
- 定向 Ruff、tsc、Vite、git diff --check、Vitest 396 通过。修复分隔条与面板重复 key，最终 Chromium 桌面和手机模拟 18 项阅读/布局、18 项图片/交互、4 项 SVG/HTML 通过。实播本地合成 WebM 并引用 0:01。网页和 B 站用拦截响应，YouTube 用 URL 单测，不代表真实站点可播。无真机、付费模型对比或 L3。跟踪文件提交后干净，原未跟踪证据保留。下一项核对前置 PR、当前提交 CI 与评审。
- 未修的邻近发现：无新增。

### PR #914 紧凑示意图与按需语言包

- `feat/multilingual-typography` 续 `c92da28b`，功能提交 `81ce4bf1`。回答内 SVG 居中，最大宽度 480px，独立放大保持原行为。中英文及代码字体按字形加载，日、韩、阿拉伯、希伯来、天城文、泰文样式在文字出现或输入时单独加载。可选资源仍由同站托管。入口 CSS gzip 从 256.61 降到 172.32 KB。
- 定向 Ruff、tsc、Vite、差异检查、Vitest 310 通过。桌面与手机模拟 6 项通过，同一构建以静态服务再验 6 项通过。中文首页字体分别为 623852、445896 字节，无六组可选字体定义。未做真机、实时对话或 L3。跟踪文件提交后干净，保留既有未跟踪证据。下一步核对更新后的 PR 评审和 CI。
- 未修的邻近发现 [AF-021](ADJACENT_FINDINGS.md) P2，Vite 预览代理拦截入口资源导致白屏，建议限定预览代理匹配范围。

### 全站多语言字体与阅读试样

- 分支 `feat/multilingual-typography` 接 #913 的 `e0536516`，功能提交 `e545a00c`。UI 层统一界面、阅读、代码字体，随应用分片提供 Inter、Source Serif 4、JetBrains Mono 及 Noto 系列。保留六种阅读偏好，可直接对照短句与切换十种语言试读。正文按假名和谚文选择地区字形，自动判断段落方向。交互 HTML 沿用禁止下载字体的沙箱策略，使用本机后备字体。
- 定向 Ruff、tsc、Vite、差异检查、Vitest 377 通过。Chromium 布局与阅读 44、交互示例 14、补全 12、设置复测 8 通过（含 2 项重复）。桌面与手机模拟实查试读所用字体、文字方向、无外站字体请求。字体文件共 33.5 MB，中文首页本地夹具实测分别加载约 624、446 KB。Go Flash 图片评审未获得有效结果，文字建议经本地截图复核后将单字改为混排短句。无付费对话、ChatGPT 对照、真机或 L3。
- 跟踪文件提交后干净，保留原未跟踪证据。下一项核对本分支 PR 的准确提交 CI 及评审，待前置 PR 集成。未修的邻近发现：无新增。

### PR #913 星环回声剧情简介

- 集成复查 `feat/advanced-interactive-lessons` 续 `e0536516`。CI 52080510237 真实栈失败。浏览器记录显示第二轮流式请求尚未结束就提交拒绝联想的第三轮，实际只有两个聊天请求。测试按已完成回答的引用按钮数等待再继续，保留全部原隐私断言。桌面、手机模拟各连续 3 次通过，定向 Ruff 与差异检查通过。下一步核对新提交的 CI 与评审。未修的邻近发现：无新增。

- feat/advanced-interactive-lessons 接 3422bd4e，功能 8c136913。封面后加无剧透搜救剧情和 SVG 航线，网页与 PPTX 同步六页，结局按场景名绑定。影视提示在有依据时先交代剧情。
- 桌面和手机模拟影视用例 2 通过，Vitest 224、tsc、Vite、定向 Ruff、差异检查通过。最后调大航线标注后复测两端影视并在 PowerPoint 检查六页。无实时模型、真机或 L3。跟踪文件提交后干净，原未跟踪证据保留。下一项核对新提交评审及 CI。
- 未修的邻近发现：无新增。

### PR #913 交互范例换题

- feat/advanced-interactive-lessons 接 47f135ed，功能 b3b78551。范例中的弹簧改为 CPU 缓存直接映射与两路组相联 LRU 回放，攻略改为浮空王城分支，影视改为星环回声 SVG 五页分镜，结局随选择同步导出。仅改本地范例，保留普通对话的物理能力。未接生图服务。
- 浏览器 desktop/mobile 10、Vitest 224、tsc、Vite、定向 Ruff、差异检查通过。PowerPoint 打开五页并查看。跟踪文件提交后干净，保留原未跟踪证据。未跑 L3、真机或实时生成。下一项等待增量评审和当前提交 CI。
- 未修的邻近发现：无新增。

### 2026-12-27 复杂交互范例

- feat/advanced-interactive-lessons 基于 #912 feat/composer-ux-trial 7b774941，独立增量 ca51fac6。交互范例及输入提示支持同屏中国象棋、分支游戏攻略、SVG 影视解读。状态只进入追问草稿。选择解读后按需加载 pptxgenjs 4.0.1 本地导出，使用内联 SVG 转 PNG，未接入 Agnes 或外部图片。模型只增加场景提示，未证明实时生成质量。切换或关闭会重置，未实现棋力引擎、长将长捉裁决和任意模型答案导出。
- Playwright exampleGallery 桌面和手机模拟 10 通过，独立棋盘前三层走法数 44、1920、79666，独立攻略回放全员撤离。Go Flash 截图评审发现选中与吃子同色，已区分蓝绿。PowerPoint 打开导出件并逐页查看 5 页。Vitest 首次系统内存不足，限制堆并用单线程池重跑 224 通过。tsc、Vite、定向 Ruff、差异检查通过。未跑 L3、付费模型或真机。跟踪文件提交后干净，原未跟踪证据保留。分支待评审及 CI，#912 合并后将增量迁至 main 并重新验证。
- 未修的邻近发现：无新增。下一项使用陌生问题验证模型实际选择媒介和分支状态的能力，付费调用须独立授权。

### 2026-12-26 保存回读与智能 UI 体验复测

- feat/composer-ux-trial，基线 e5eb334c，PR #912 接 d0a33e9d。33724009 修复双击标记已读发两次、保存期间仍能改标题、成功后 1.5 秒缓存返回旧列表。离线 503 后重试、回读及刷新四视口共 8 通过。79d01285 明示交互卡追问和修复只填草稿。Go Flash V4.1 订阅内读合成截图，首次不能判断是否发送，提示后读懂并正确识别 SVG 首次命中与左界。非真人或模型自主操作。证据 %LOCALAPPDATA%/StudyAgent/ux-trials/ui-d0a33e9d 和同名 -fixed 目录。
- 浏览器 interactive-document 6 通过，M4 离线 controlledThree、visualExplanations、visualGuidance、repairFeedback、repairPublication、exampleGallery 17 通过。Vitest 127 通过，最终会话及群聊复测 23 通过，tsc、定向 Ruff、后端交互输出/修复/预算/Three 70 通过。未运行 L3、实时生成或 ChatGPT 对照。M4-D 局部修改和 M4-G 真实选型质量未验证。原未跟踪证据保留，跟踪文件提交后干净。新头待 CI 与评审。
- 未修的邻近发现见 docs/ADJACENT_FINDINGS.md。AF-019 P2 其余模拟写入未覆盖，下一项补资料保存失败及刷新回读。AF-020 P3 库存样例颜色含义可能混淆，建议分色盲测。

### 2026-12-26 控件遍历与修复

- PR #912 feat/composer-ux-trial，基线 e5eb334c，接 facac337，代码 6ee330d0。HTTP 非安全上下文缺少 randomUUID 导致发送和搜索抛错，改用安全随机字节兜底。重命名时隐藏遮挡取消键的归档按钮。角色与预测设置分页，恢复角色面板高度约束。测试夹具只在顶层初始化存储。
- frontend 下先运行 npx vite build --outDir test-results/sweep-build，再运行 npx playwright test --config=playwright.buttons.config.ts。隔离浏览器五种起点按控件标签和样式去重。桌面 131、手机模拟 118 条路径通过，未见未捕获异常或横向溢出。手机取消重命名应保留历史抽屉，已修正测试。未启用项各 11、12，未验证真实写入或真机。明细 %LOCALAPPDATA%/StudyAgent/ux-trials/button-sweep-facac337/buttons.csv。
- Ruff 定向、tsc、构建、Vitest 261 通过，新增取消改名后会话组 18 通过。浏览器 80 通过、14 跳过、2 超时单独复测通过，预测组 12 通过。Go Flash 只评审合成交互摘要并提出负例，非实操。无付费产品对比、L3 或合并。保留原未跟踪证据，提交交接后核对新头 CI 与评审。
- 未修的邻近发现见 docs/ADJACENT_FINDINGS.md，AF-017 P2 候选误配待盲测，AF-018 P3 分页后仍需验证草稿恢复理解，AF-019 P2 模拟接口缺口可能掩盖保存失败，下一项补保存后回读与失败对照。

### 2026-12-26 预测体验修复与回放

- 已推送 PR #912，pull_request run 51951937850 对应 facac337032e1caa880911b8fa9c2844fdc604bb，首次列表为空，按提交检查确认运行中。仅代表旧提交。

- feat/composer-ux-trial 基线 e5eb334c，接 aae9b2df，功能 ac238225。仅前端与离线回放。UI 增加直接入口、外发和刷新说明，触屏空输入可点灰字，填入不发送。本地按最近问题和回答选固定候选，覆盖区间、排错、比较、证据，未改变模型调用策略。
- Vitest 156、tsc、浏览器 12、独立回放 2 项通过。Go Flash 读合成截图，首次复测仍疑惑是否发出，补充“不发送”后正确识别操作与隐私范围。最终手机截图易懂性和相关性各 4/5。单场景、不同轮次提示，不代表真人采纳或产品实时模型。证据 %LOCALAPPDATA%/StudyAgent/ux-trials/911-fixed。未跑 L3。提交后跟踪文件干净，原未跟踪证据保留。下一项核对本批 PR 检查与评审。
- 未修的邻近发现见 docs/ADJACENT_FINDINGS.md。AF-017 P2 localSuffix 仍有跨任务误配风险，建议盲测。AF-018 P3 ChatRoleSettings 中角色、草稿恢复范围仍可能引起误解，建议核实后分组测试。

### 2026-12-26 输入预测截图体验

- #911 已按 5aee85e4730c656d80a7c0d3ce2a342298625355 保护合并，pull_request run 51942798344 五项成功。main e5eb334cad33e71fbc1c85cced9304b3314cdea5 的 push run 51948993415 首查 in_progress。体验分支 feat/composer-ux-trial 基于该 main，本地实现 bf9f9612，尚未推送，无体验 PR/CI。跟踪文件待本段提交，原未跟踪证据保留。
- 用户指定 OpenCode Go DeepSeek V4.1 Flash 做体验。Go 订阅内，仅审查后的合成输入框截图和任务。原助手脚本仅支持文本，本机临时副本保留额度与模型检查并按哈希限制图片。首次请求漏图已纠正，一次输出不完整已丢弃。模型读图选动作，人审后本机回放。独立离线工具不接模型，不执行返回代码。未做真人、真机、Study Agent 付费生成或 ChatGPT 对照。
- frontend 下设置 UX_STEPS=tab,settings,toggle,focus,clear,reload,type 和 UX_TOUCH_STEPS=preview,accept,settings,toggle,focus,clear,reload,type 后运行 npx playwright test --config=playwright.ux-trial.config.ts --project=desktop --project=mobile。2 条回放完成，17 个状态含起点，未触发聊天和动态预测请求。证据在 %LOCALAPPDATA%/StudyAgent/ux-trials/911-visual。Tab 和点按钮可采纳，点灰字无效。给出入口提示后才选对总开关。关闭刷新有效。文字与截图评分分别为相关性 4/5 和 1/5，仅作线索。
- 未修的邻近发现见 docs/ADJACENT_FINDINGS.md。P2 AF-015 ChatRoleSettings 开关外发范围易误读，补充本地说明；P2 AF-016 DraftPreview 手机 Tab 易误导，明确点按；P2 AF-017 localSuffix 泛化提示可能低效，分任务对照。下一项优先验证 AF-015 的隐私理解。

### 2026-12-26 输入预测开关与 PR #911（已合并）

- 用户要求可关闭并推进合并。分支 `feat/composer-prediction-v23`，基线 `bb0f73f9`，从 `01bf5557` 补齐开关至 `5aee85e4730c656d80a7c0d3ce2a342298625355`。设置「输入与发送」与「对话设置」共用浏览器偏好，默认仅本地。关闭清除动态授权，重开需重新选择动态补全。
- Vitest 189、Playwright 12（四种尺寸，含关闭、刷新、重开）、tsc、Ruff、diff 检查、L3 预检通过。后端沿用下节证据。未跑付费或真机。无新增邻近项。推送时跟踪文件干净，保留原未跟踪证据，本段为本地待收口记录。
- PR 与合并状态见上节。

### 2026-12-26 空输入预测（本地候选）

- `feat/composer-prediction-v23` 从 `6cace791` 继续，实现 `eff13af5`。普通单聊最近一轮已完成时，空输入框预览一整句，Tab 或点按接受，Enter 不发送灰字，Esc 隐藏本轮空输入预测。打字从第一字开始匹配，未增加回答下方按钮。
- 默认本地按话题与常用措辞组合。开启本次会话动态补全后，当前完成轮空输入也会向 Flash 发送近期上下文（包括打开开关后回到空输入框）。沿用下节共享预算和服务端授权。原 POST 路径、鉴权、状态码及旧请求保持兼容。仅显式 `zero_prefix=true`、空草稿和 request_id=1 允许整句预测，新增响应 candidates，提示要求 3–5 条，过滤后可为零。与打字补全合计每轮最多两次，超时或无结果保留本地能力。
- 后端影响集 38、Vitest 157、Playwright conversation 配置桌面/手机/320px/平板 8 项通过，TypeScript、Ruff、Linux 目标 mypy 82/125、差异检查通过。仅模拟模型及浏览器设备，未跑 L3、付费或 ChatGPT 对照。无新增邻近项。跟踪文件提交后干净，原未跟踪证据保留，未推送、无 PR/CI。
- 下一项在单独取得授权及共享限额后验证真实整句采纳、延迟与费用。

### 2026-12-26 输入框补全 V2/V3（本地候选）

- 用户只要 V2/V3。分支 `feat/composer-prediction-v23`，基线 `bb0f73f9`，实现 `07575a02`。未推送、未开 PR、无远端 CI。跟踪文件提交后干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 保留。
- 普通单聊有回答后，输入至少两字可匹配本地短语，按当前话题与最近 12 条消息中的常用开头组合。灰字由 Tab 或点击接受，Esc 取消，Enter 沿用发送设置。无回答下方推荐、跨会话画像或自动发送。
- 对话设置内动态补全默认关闭，切换会话重置。开启后本地未命中、4–160 字、停顿 600 ms 才请求。会发送未提交草稿与当前会话有限上下文，敏感模式过滤不保证识别所有隐私。仅在明确授权的环境将 `STUDY_DRAFT_EXPERIMENT` 设为同一 `LLM_SPEND_EXPERIMENT_ID`，要求已迁移的共享账本、有效定价与正预算，仅 Flash。此批未改环境。前端超时 1.5 秒，取消仅丢弃结果，已发请求仍可能计费。
- `POST /chat/turns/{turn_id}/draft-completions` 新增资源，Pydantic 输入输出，不写对话。仅最近完成轮，按实验、轮次和 request_id（1/2）原子预留，重放 409，查无轮次 404，字段错误 422，上游超时 504，禁用或预算不足返回 available=false。无旧接口变化。
- 离线验证覆盖后端 98 项（影响集 97 通过，1 项把 SDK 配置次数误当发送次数，修正断言后该文件 6 通过），Vitest 156、TypeScript、Ruff、Linux 目标 mypy 82/125、差异检查通过。Playwright conversation 配置桌面、390/320 手机模拟及平板共 4 通过。首次手机工具栏挡住按钮，移到独立行后验收通过。模拟传输配真实临时账本验证预算和幂等。未跑 L3、付费模型、ChatGPT 对照或真机。邻近项 AF-014。
- 下一项在取得独立付费授权和共享上限后验证真实补全采纳率、节省字数、延迟和费用。

### 2026-12-26 #886 重做（视觉跳过批次提醒/提示词精简）与旧 draft 处置

- 按用户“按推荐做”处置旧 open draft：关闭 #887（评论 + close，superseded，comment `8087915758`）；关闭 #886（comment `8087919214`，由本 PR #909 重做替代）；#655 保持实验 draft 不合并（预注册明确实验分支不并入 main）；#889 已合并（见下节）。
- 新 PR #909 合并 `5e7b4bc7`（候选 head `a1e9f3ee`）：按当前 main 重做 #886 独立价值——`VisualWorkspace` 对未记录跳过批次保留一份图片提醒并在空闲轮重放一次（`_unnoted`/`_reminder`/`_noted`，晚到有效 note 取消提醒，不重新下载）；`visual_tool_message` 精简规划器 wire 的逐帧元数据而证据 admission 仍使用完整 frames；`answer_evidence` 按 view/crop 分组列出采样时间；`chat_service` 将停止原因映射为中文并保留当前 main 视觉指引。
- 验证（静态，无付费/动态对照）：相关后端影响集 167 passed、补充 `test_chat_service`/`test_persistent_web_agent`/`test_autonomous_research`/`test_research_visual_read` 132 passed；Ruff、`git diff --check` 通过；PR CI run `51917277592` 全绿（backend 8m19s、browser 16m6s、frontend 52s、classify 9s、test 9s）。此前 #889/#908 合并后的 `main 99387794` push CI run `51915621701` 已 **success**；#909 合并后的新 `main` push CI 需查一次。
- 邻近发现/台账：AF-005 仍是唯一 open（accepted exception）；#887/#886 已关闭，分支保留供追溯；#655 仍是 open draft。外部仓库 AGENTS 本地提交仍未推送（见下节）。
- 下一项：查一次 #909 合并后 `main 5e7b4bc7` push CI；没有进行中的 PR。

### 2026-12-26 AF-003 完成与 4 个既有 open draft PR 归属/评审

- **AF-003 完成（已授权）**：两个外部仓库的 `AGENTS.md` 均加入 “Trust and user care” 与 “Adjacent findings” 两节。canonical `main` 本地提交 `52912e6`（文件 SHA256 `F5E6331AC8CB050AAB671B37CAB0406EB781CC0960E69E62D6A43247B32B85CD`；远端 `origin/main` 后继 `#111` 更新非 AGENTS 文件，本地当前 ahead 1/behind 4，未推送/未 rebase）；VectorBreach 提交 `caf64ee` 在其当前 `fix/objective-owner-lifetime` 分支（文件 SHA256 `E8E3CEFDE9A13C1CB6F634A9E5B43ED50149624678446C69ED80E180FDBBE168`），原有 4 个 `.import` 修改与未跟踪 `.gd.uid` 保留未动。两仓仅本地提交，未推送远端。#906 合并后的 `main` `01e0e03d` push CI run `51836552622` 已确认 **success**。AF-006 按用户 2026-12-26 确认已试过成立，不再重试，移入 Resolved。
- **4 个既有 open draft PR 归属**：4 个均为同一 GitHub 账号 `2002yy` 创建；#889 有独立干净工作树 `D:/study-agent-validation/learning-resume-20261221`（head 与 PR 一致），#887/#886/#655 仅有本地与远端同名分支、无活动工作树。
- **#889 接手并合并**：旧 head `b61e102b` 重放到 `main 01e0e03d` 得到 `cb415af5`（4 commits），仅 `docs/PROJECT_STATUS.md` 冲突，保留新版交接并补记 2026-12-21/26 历史；代码/测试与旧 head 相同（`useLearningSessionRuntime.ts` 9 行、real-stack 用例 18 行）。本地证据：前端全量 Vitest 911 passed、6 个相关边界套件 28 passed、`npx tsc -b`、`git diff --check` 通过；PR CI run `51912757823` 全绿（browser 20m20s pass），改 ready 后合并为 `1562805b`。合并后 `main` push CI run `51915287937` 初始 queued 待查。文档收口 PR #907 `ff3cedb9` 的 push CI run `51913104415` 已 **success**。
- **#887 评审建议关闭（superseded）**：基线 `dbb0e89a`，10 个文件与当前 main 冲突；其预算核验/峰时计价目标已由 main 的 `dcc42dae`（`llm_flash_receipt` + 预算/结算测试）和后继 `86780945` 等覆盖，分支无独有剩余能力证据；不建议盲目 rebase。
- **#886 评审建议重做而非直接合并**：基线 `dbb0e89a`，4 个文件冲突（`chat_service.py`、`llm_client.py`、`research_visual.py`、`docs/PROJECT_STATUS.md`）；当前 main 的视觉工作区已重构（`_observed`/`previous_observation`、视觉回答指引、恢复/去重逻辑），分支的跳过批次提醒、帧元数据精简、停止原因中文化仍属未覆盖价值，但旧测试断言与当前行为契约不同，需作为新切片在当前 main 上重写。
- **#655 评审建议保持 draft/不合并**：A/B/C 实验能力门控与预注册（`src/web/experiment_arm.py`、预注册文档），文档明确“草案，尚未运行，实验分支不并入 main”；基线 `dbf02efe`（2026-11-25）较旧且有 `web_agent.py`/`tool_gateway.py` 冲突，需新一轮付费实验授权而非直接合并。
- 受跟踪工作树仅本文件与 `docs/ADJACENT_FINDINGS.md` 变更；无 L3、无新增付费模型或 ChatGPT 对照。当前 open 仅剩 #887/#886/#655（均为 draft，未改动），台账只保留 AF-005（accepted exception）为 open。下一步：查 #889 合并后的 `main` push CI run `51915287937`；按用户决定关闭/重做 #887/#886/#655，或经授权推送/整合两个外部仓库的 AGENTS 本地提交。

### 2026-12-26 AF-013 收口（InteractiveDocument 页脚 reflow）

- 结果：`interactiveDocument.css` 把页脚提示/更多按钮的窄容器断点从 `335px` 提前到 `420px`，窄屏页脚固定为两行，首次保存后「恢复上次状态」按钮出现不再改变页脚高度；`controlledThree` 增加保存前后页脚高度差 ≤1px 回归断言。
- 合并：PR #905 `bc168223`（候选 head `db11b946`）；PR CI run `51833609787` 全绿（browser 17m51s pass）。此前 #904 合并后的 `main` `b0ab6604` push CI run `51831010654` 已确认 **success**；受跟踪工作树干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未触碰。
- 验证（静态，无付费模型）：本地 `controlledThree.spec.ts` desktop `--repeat-each=3` 18 passed（部分 suite global teardown 缺全量 golden 证据报错与本次无关）、`InteractiveDocument.test.tsx` 18 passed、`tsc -b` 与 `git diff --check` 通过；未跑 L3/真实模型/ChatGPT 对照。#905 合并后的新 `main` push CI 需查一次。
- AF-003 只读核查（未改动）：`3Dgame-p12-canonical` 在 `main` 干净；`VectorBreach-godot` 在 `fix/objective-owner-lifetime` 有无关 `.import` 修改与未跟踪 `.gd.uid`；跨项目契约改动需用户明确授权。邻近台账：AF-013 resolved；AF-003（待授权）/AF-005（accepted exception）/AF-006 继续 open。
- 下一项：查一次最新 `main` push CI；按 `docs/PRODUCT_ITERATION_POLICY.md` 优先级选择下一产品能力切片，或获得授权后处理 AF-003。

### 2026-12-26 AF-009 收口（controlledThree 偶发点击落空）

- 根因：下载 run `51799838696` artifact trace/video 后确认 `controlledThree.spec.ts:98` 失败不是动画或 WebGL 问题，而是暂停后 800ms 首次状态保存响应在第二次「播放」点击的命中检测与派发之间渲染「恢复上次状态」按钮，页脚 reflow 使点击落空（失败时按钮仍为「播放」，trace 显示 click 已派发但之后没有新的 PUT，saved state 仍为暂停态）。
- 修复：PR #903 `ef00e1c6` 只在 e2e 测试中同步真实 UI 状态——暂停后等待暂停态保存落盘及「恢复上次状态」按钮可见，再点击恢复播放；并等待第二次暂停保存的时间前进后再收尾。产品侧页脚 reflow 作为 P3 邻近距离记录为 AF-013（未改产品代码）。
- 验证：本地 `npx playwright test e2e/acceptance/controlledThree.spec.ts --project=desktop-chromium --repeat-each=3` 18 passed（1.0m；部分 suite 的 global teardown 因缺全量 golden/narrow 证据报错，与本次改动无关）；`npx tsc -b`、`git diff --check` 通过；PR CI run `51828247536` 全绿（browser 17m42s pass）。#901/#902 合并后的 `main` `d70e7d1a` push CI run `51826815912` 已确认 **success**；#903 合并后的新 `main` push CI 需查一次。未跑 L3、付费模型或 ChatGPT 对照。
- 邻近发现：AF-009 resolved；AF-003 / AF-005（accepted exception）/ AF-006 / AF-013（InteractiveDocument 页脚 reflow）继续 open。下一步：查一次最新 `main` push CI；按 `docs/PRODUCT_ITERATION_POLICY.md` 优先级选择下一产品能力切片，或经授权处理 AF-003/AF-013。

### 2026-12-26 AF-001 收口（路由错误 helper 全部迁移）

- 结果：`ReadingUnavailable` 增加语义 `category`（404/409/413/422），`src/api/errors.py` 新增 `reading_unavailable(exc)` 与 `client_closed(detail)`（499 客户端在途取消）；rag/attachment/reading/chat 路由剩余 7 处直接 `HTTPException` 全部迁移，状态码与 detail 不变。`src/api/routes/*.py` 已无 `HTTPException(` 构造，契约测试禁止回归。`docs/API_STYLE.md` 补充 499 与领域异常映射，`docs/ADJACENT_FINDINGS.md` 将 AF-001 移入 Resolved。
- 合并：PR #901 `b55ebb56`（候选 head `5460b6f4`）；PR CI run `51824062999` 全绿后合并。此前 #900 合并后的 `main` `49ce469b` push CI run `51823329036` 已确认 **success**。受跟踪工作树干净；原有未跟踪 `_evidence/t1/attribution/run_export.json` 未触碰。
- 验证（静态，非动态对照/无付费模型）：相关后端影响集 107 passed（style contract、document/original reading、chat pedagogy、turn cancellation、API），新增路由直接构造检查后 style contract 5 passed；Ruff、`git diff --check` 通过。未跑 L3、真实模型或 ChatGPT 对照；#901 合并后的新 `main` push CI 需查一次。
- 邻近发现：AF-001 resolved；AF-003 / AF-005（accepted exception）/ AF-006 / AF-009（video notes 已修，`controlledThree` 观察中）继续在台账跟踪。
- 下一项：查一次最新 `main` push CI；继续定位 AF-009 的 `controlledThree` 振荡器偶发失败，或按 `docs/PRODUCT_ITERATION_POLICY.md` 优先级选择下一产品能力切片（需先确定切片并遵循静态/动态证据规则）。

### 2026-12-25 思考过程展示、REST 切片与信任/邻近发现契约

- 结果：默认关闭的 OpenCode 风格思考折叠栏（单聊/群聊，流式/非流式）随回答落 SQLite（v34 `chat_turns` / `group_messages` 增加 `reasoning` / `reasoning_ms`），会话恢复可展开；设置页显示占用、保留期（永久/7/30/90 天）与一键清除，只清思考不清回答/引用；修复 `/runtime/settings` PATCH 丢失 `enter_to_send`、`attachment_vision_enabled`。REST 优化 Slice 1–4 落地并保留旧路径兼容别名；项目与 OpenCode/Codex/WorkBuddy 全局规则加入信任/守护核心条款、邻近发现强制记账、接口检查清单与 PR 模板字段。
- 合并：PR #892 契约与台账 `7ed5bbfe`；#891 Slice 1 `e1ad2b77`；#893 Slice 2 `b75e8d6a`；#890 思考展示/落库/保留期 `43d2423d`；#894 Slice 3 `3b8c7eb1`；#895 Slice 4 `312d60d9`；随后文档/台账更新 PR #896（`docs/post-merge-status`，只改 docs）。受跟踪文件干净；原有未跟踪 `_evidence/t1/attribution/run_export.json` 未触碰。
- 修复样本：Slice 1 浏览器 API fixture 未覆盖 `POST /health/providers/probe`、思考设置页未覆盖 `GET/DELETE /runtime/reasoning-storage`、研究测试替身 `_ResearchChatService.stream_async` 未接受 `on_reasoning`（`dae1a89f`，真实栈研究测试 `TypeError`）、思考存储错误使用 `role="alert"` 遮蔽工作区提示（`3f9fe97d`）；均已补回归/夹具并在原 PR 内修复。Slice 2 同时迁移 E2E/studyctl 到规范路径（`0fc82eab`）。
- 验证（静态，非动态对照/无付费模型）：合并后等价集成树（`tmp-slice4d` 与 #895 头树相同 `0e4c1ac7`）后端 145 passed、Ruff/策略检查通过；前端 123 文件 911 passed、`tsc -b`、Vite 构建通过（已知大包提示）；本地 real-stack 桌面与移动各 31 passed；默认浏览器门禁 desktop 157 passed/7 skipped、mobile 117 passed/47 skipped、其余 11 passed、`controlledThree` 6 passed；#895 首次 real-stack 门禁在 `real-stack-deep-journey.spec.ts:458` 超时（known flake），同 head rerun attempt 2 `51810962134` 全绿（browser 15m59，backend/frontend/test 通过）。各 PR exact-head PR CI 全绿后合并（#892 run 51800493562、#891 51802765426、#893 51805744206、#890 51804985920、#894 51808189186、#895 51810962134）。未跑 L3、真实模型或 ChatGPT 对照。
- 风险/限制：Slice 4 仅迁移本次涉及路由的 `HTTPException`（其余留在 AF-001），动作/SSE 端点仍为 POST 例外（AF-005）；本地 `real-stack` 需给 PATH 加上仓库 `.venv\Scripts`（配置默认 `python` 未装 uvicorn）；CI 的 `real-stack-deep-journey.spec.ts:458` 出现一次超时 flake（本地 desktop/mobile 各 31 passed、该用例 `--repeat-each=2` 4/4 passed，同 head 重跑）。邻近发现：`docs/ADJACENT_FINDINGS.md` 中 AF-001/AF-003/AF-005/AF-006/AF-009 仍开放或为例外；AF-002/AF-004/AF-007/AF-008/AF-010/AF-011/AF-012 已解决。
- 下一项：合并文档/台账 PR 后确认 main CI；按 `docs/API_STYLE.md` 与 AF-001/AF-003 继续迁移和项目本地契约同步，新的产品切片按优先级选择。

### 2026-12-25 后续：video notes 竞态修复与 AF-001 路由错误迁移

- #897 `3569330e`：修复 `real-stack-deep-journey.spec.ts` video notes 用例竞态（新会话快照到达前打开对话设置，`sessionId` effect 关闭角色面板导致按钮 detach）；先等待 `article.message.user` 归零再点击，本地 desktop/mobile `--repeat-each=3` 6/6 passed，PR CI run `51818425697` 全绿后合并。AF-009 的 video notes 部分关闭，`controlledThree` 抖动仍 open。
- #898 `7653da6b`：`wechat_routes.py`、`memory_routes.py`、`session_routes.py` 剩余 30 处 400/404/409 `HTTPException` 迁到语义 helper，相关后端 178 passed，PR CI run `51818866215` 全绿后合并。
- #899 `6f95864e`：AF-001 第二批迁移，`src/api/errors.py` 扩展 408/410/413/422/502 helper（详表同步 `docs/API_STYLE.md`），迁移 rag/news/chat/附件/tool/interactive/GitHub/github-review/web-lookup/learning-closure/conversation-events/skill 路由的固定状态 `HTTPException`；相关后端 151 passed，PR CI run `51820475716` 全绿后合并。保留 7 处动态状态透传/499 特例：rag 1、attachment 1、reading 4、chat 499 1。
- 未跑 L3、付费模型或 ChatGPT 对照；`docs/ADJACENT_FINDINGS.md` 的 AF-001 剩余计数已回填。下一步让领域异常带语义分类收敛剩余 7 处，再按产品优先级选择下一能力切片。

### 2026-12-21 #888 已合并，后续修复学习状态刷新时机

- [#888](https://github.com/2002yy/study-agent/pull/888) 以 `fabd02d84578f946634f748f873d248b7cfc5501` 合并到 `main ea430f5ae6337733786d3ed99a4d38c3f4933325`。复核了修复增量，合并前 GitHub 无独立评审或待处理线程，[PR CI 50791962671](https://github.com/2002yy/study-agent/actions/runs/50791962671) 5 个检查全部成功。修复后本地普通浏览器套件 285 通过、54 跳过。已核对合并树与候选完全相同。本地 main 与 origin/main 同步，原有未跟踪证据未动。[主线 push CI 50795415153](https://github.com/2002yy/study-agent/actions/runs/50795415153) 首次查询运行中，尚未验收。
- P2 前端。分支 `codex/learning-resume-20261221` 基于上述 main，工作树 `D:/study-agent-validation/learning-resume-20261221`，实现 `9cceb211`、`bc095cc1`，交接单独提交。独立工作树提交后干净。此前 `99b556b7` 的补丁已重放，测试完成时的 `13d8bc53` 和 `bc095cc1` 树一致。推送后 PR 与 CI 状态见该工作树 `logs/validation/combined-local/ci.json`。
- 从缓存恢复时，缺少轮次编号的 undefined 与 null 触发了两次学习状态读取，回答保存后又缺少刷新。统一空值，用找回的已提交回答编号触发更新，发送中暂无轮次编号时暂缓读取。沿用原有切换会话取消与手动刷新。会话详情和队列仍在恢复和保存后各取一次，未缓存共享用户内容。
- 桌面和手机的真实栈负对照均失败，恢复时多读一次，首轮修复后追问仍会在编号暂时清空时多读一次。最终两端追踪中同一流程学习状态请求 6→4（相对于首轮修复），提交后的恢复和追问各刷新一次。Vitest 899、构建、研究与恢复 32 项、Ruff、差异检查通过，浏览器使用模拟模型与外部服务。无付费、无 ChatGPT 对照。未改后端，不借用 #888 的全量结果。首轮失败断言曾让测试库重置与未写完的模拟研究重叠，已将检查移到回答完成后。
- 下一项在收到 CI 结果后核对上述 main 与独立学习状态修复的准确 HEAD，按需处理失败。
- 2026-12-26 接手复核：分支重放到 `main 01e0e03d`，仅 `docs/PROJECT_STATUS.md` 冲突（保留新版交接与本节历史）；前端全量 Vitest 911 passed、6 个相关边界套件 28 passed、`npx tsc -b`、`git diff --check` 通过。新 head 待推送后查 PR CI；未重跑本地真实栈浏览器，未改后端/模型。

### 2026-12-21 #888 合并前复核与两处 CI 修复

- P0 测试凭据误报、P2 前端字体。分支 `codex/save-discussion-20261219`，基线 `main dbb0e89a`，原候选 `6c97a938`，修复 `8b006dc7`，交接单独提交。[#888](https://github.com/2002yy/study-agent/pull/888) 的最终状态以远端 PR 为准。受跟踪文件干净，原有未跟踪证据保留。合并验证目录 `logs/validation/merge-888-20261221/`，单次 CI 查询见 `ci.json`。
- 复核了费用回执、记忆授权、已读来源归属、HTML 隔离、断线写入、操作过期和数据库迁移。原候选 L3 在干净独立工作树通过预检后 5,263 通过，7 跳过（系统隔离运行时 6，Windows 符号链接权限 1），未产生默认库。原 PR CI 50782343508 失败，后端 pytest 5,256 通过、14 跳过，拦截项为测试样例中的虚构凭据网址。浏览器失败为桌面和移动 SVG 用例标题未遵循“黑体正文 · 宋体标题”。
- 修复保留原 SVG 宋体断言，恢复使用标题字体变量并增加正文和切换预设检查。私有网址通过 URL 属性构造，保留拒绝检查。直接运行 BasicAuthDetector 旧样例命中第 16 行，新样例无命中。按 CI 范围扫描并运行原有校验过滤后无剩余发现。Vitest 899、构建、包含完整成功清单的浏览器 23 项、Ruff 和差异检查通过。未改后端或 CI 规则，未新增模型调用。
- 下一项核对修复后准确 HEAD 的必需检查与评审，合并后查实际 main SHA。独立工作树 `D:/study-agent-validation/learning-resume-20261221` 已有后续学习状态刷新修复 `99b556b7`，不混入这次合并。

### 2026-12-21 后台标签页暂停研究和回答恢复轮询

- P2 前端。分支 `codex/save-discussion-20261219`，基线 `9f2a8d3a`，实现 `a4397739ff5700228d75b58b1a6ae955ab25eb9f`，交接单独提交。受跟踪文件干净，原有未跟踪证据未动。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并，准确推送 HEAD 与单次 CI 查询见本地 `logs/validation/research-tabs-20261221/ci.json`。
- 研究状态和已保存回答原来各自调度，后台仍反复读取。两者共用 `pollStatus`，保留首次读取，隐藏后不再安排被动轮询和联网重试，返回时立即核对，已有请求仍可完成。停止确认继续原有频率。没有改写流式生成、排队提交、研究权限或服务器。两个都可见的窗口仍独立读取。
- Playwright 两页同一运行，真实前后端与 SQLite，外部模型和网络使用替身。显式模拟第二页 visibilitychange，从隐藏到前台出现答案，前台 4 次回答状态和 2 次研究状态保持不变，后台由同样 6 次降为 0。两次复测切回至答案和已读资料可见为 78、68 ms，保留草稿，提问只提交一次。首次复测复用旧浏览器存储配合已清空的测试库，旧研究 ID 返回 404，改用独立浏览器会话。见 before.log、after-fresh.log、after-repeat.log。不外推设备休眠或模型速度。
- 新回归在旧实现上 2 项失败，最终 Vitest 899 通过，生产构建通过（已有大包提示）。真实栈研究与恢复 32 项，停止和归档 18 项通过。桌面、窄横屏、手机停止反馈 146、154、95 ms。Ruff 和差异检查通过。未改后端，不重跑 L3。无付费模型和 ChatGPT 对照。
- 下一项核对完成研究时同一页面的会话详情、资料和队列是否重复拉取，优先复用同一次已确认归属的读取，保留跨会话和版本检查。

### 2026-12-21 研究归属索引、未变化响应和运行库隔离

- 分支 `codex/save-discussion-20261219`，基线 `39f30a1c`。证据去重 `dcc3eceb`，SQLite 和轮询 `d6abaeb6`，测试隔离 `133660ad`，工厂缓存修复及最终实现 `b2e18f8655b34191518af1b9a4cfa2f7ed1fcb82`。交接单独提交。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。受跟踪文件干净，原有未跟踪证据未动。本地证据 `logs/validation/research-load-20261221/`，推送后单次查询的准确 HEAD 和 CI 见 `ci.json`。
- P2 存储与编排。v32 给合法 JSON 的轮次归属和创建时间加索引，兼容旧归属字段不全的记录。已升级库重复初始化不再抢写锁，待升级仍在锁内复核。3,000 条约 8 KiB 上下文的合成库，命中、已见、未命中查询中位分别由 21.44、22.38、21.71 ms 降至 0.75、0.70、0.66 ms。索引活跃页增加 72 KiB，同库内存副本模拟心跳更新每行 0.0102→0.0121 ms，不含磁盘提交。升级中断回滚、重开和并发写入回归通过。
- GET 研究状态接受可选 `observed_version`，同一运行、版本未变、操作有效且无排队字段时返回 204。原客户端、状态变化、队列、超时和终态仍走完整读取。模拟请求正文 10170→0→10200 字节。桌面和移动重载轨迹各观察到 2 个 204，队列恢复无 204。研究恢复摘要只算一次，追问只合并逐字一致的整块证据。合成请求 9859→6467 字符，来源有异或仅实时证据长度不变。不代表实际 token、费用或模型效果。
- P0 测试隔离。首轮测试误升级本机默认库至 v32，立即停止原全量测试。在临时工作树拦截直连，5 个外部数据策略用例绕过 FastAPI 替身，经附件工厂请求默认库，原 641 项即使被拦截也通过。原库完整性和外键正常，按用户决定保留 v32、迁移后备份和反向生成的 v31 兼容副本，45 张表除版本及迁移记录外核对一致。旧程序不能直接读 v32。测试收集和用例使用临时库，清理环境变量时也指向用例库。中间版本清理缓存遇到被替换的附件工厂报错，已改为 38 个工厂创建时登记原缓存的清理方法，避免遗漏和替身干扰。
- 最终实现通过 Ruff、差异检查、Linux 目标 mypy 增量门 86/125（Windows 原生另报未改动的 media_interrupt.py 两处 Unix 符号）。隔离审计 78 项通过，默认库连接尝试 0 次。L3 预检通过，隔离工作树全量后端 5,263 通过、7 跳过（系统隔离运行时 6、Windows 符号链接权限 1），未生成默认库。前端 896 项与构建通过，最终本地真实栈桌面及移动 62 项通过，另有 4 项网络轨迹复核。外部模型和网络使用替身，无付费或 ChatGPT 对照。
- 下一项量化同一研究在两个标签页时的重复读取量，优先检查后台标签页的空闲轮询和重新聚焦时的恢复，保留队列交付与停止语义。

### 2026-12-21 研究事件、聊天准备和恢复状态减少重复读取

- P2 研究和对话编排。分支 `codex/save-discussion-20261219`，基线 `f3027088`，实现 `4c7fbad1`，随后单独交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现后受跟踪文件干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未动。证据目录 `logs/validation/research-poll-20261221/`，推送后的准确 HEAD 与单次 CI 记录见 `ci.json`。
- 研究步骤 SSE 在工作线程只取状态、版本和变化的步骤，沿用原游标和心跳。聊天准备按轮次先选最新研究，再过滤已见版本，准备结束立即补读一次。空闲数据库读取间隔最多 400 ms，断线检查仍为 50 ms。状态接口只读恢复字段，归档标记存在时仍走原子核验。前端已有退避，未改。生产代码净增 33 行，未加常驻缓存、索引或依赖。
- 模拟时钟、真实 SQLite、单个步骤事件订阅，2 秒空闲 82→9 次 SELECT，12 秒 482→34 次，12 秒完整记录读取 241→0，断线检查均 240 次，事件正文逐字相等（observer.log）。此结果只代表事件接口，不能外推整页 CPU 或回答速度。空闲后下一条中间进度可能延后约 400 ms，不限制研究执行时间或调用次数。
- 后端 52 文件 582 通过、1 跳过（Windows 符号链接权限），补充末次进度回归后相关 4 文件 29 通过。真实栈模拟模型的研究与恢复 32 项，停止和归档 18 项通过。桌面、窄横屏、手机停止反馈 87、91、116 ms，慢检索注入下持久化结束 2899、2857、2815 ms。Ruff、差异检查、mypy 增量门 86/125 通过。未跑 L3、付费模型或 ChatGPT 对照。
- 下一项按大历史库实测轮次归属查询。`owner-plan.log` 显示按 JSON 内的 turn_id 找最新研究仍扫描 web_lookup_runs 并临时排序。先核对缺少 owner_thread_id 的旧记录、同轮多次研究及跨会话隔离，再决定能否复用已有索引。多标签页仍各自读取。

### 2026-12-21 批量读取研究统计，会话恢复跳过无用统计

- P2 研究记录读取与会话恢复。分支 `codex/save-discussion-20261219`，基线 `232c4980`，实现 `6c8a3f1d`，随后单独提交交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现后受跟踪文件干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未动。验证目录 `logs/validation/lineage-batch-20261221/`，推送后的准确 HEAD 与单次 CI 记录见 `ci.json`。
- 原先每条记录都重新连接数据库、读取整组研究历史。现在列表与详情在同一只读快照中按根研究去重，复用现有索引，一次查询纳入页外亲属。保留逐条时区换算、耗时截断、独立统计字典和追问数量检查。恢复进度无需整组统计，直接跳过。生产代码净减 9 行，无迁移、常驻缓存或新依赖。
- 三个查询次数反例在旧版失败。相同 SQLite 模拟数据、100 个独立根、每个约 8 KiB 上下文、无待发问题，20 条列表 21→2 次查询，100 条列表 101→2，50 条会话历史 51→2，100 条会话恢复 102→2。预热后 3 次本地中位数，100 条列表 101.64→7.11 ms，恢复 101.47→6.04 ms。只测本机接口函数，含待确认问题时另有一次批量核验。WAL 并发样例中，旧版同页出现 1 条搜索记录却统计 2 次，新版首次均为 1，刷新均为 2。详见 baseline、batch、snapshot 日志。
- 后端 33 文件 406 通过、1 跳过，补充并发回归后重跑相关 3 文件 51 通过、1 跳过（Windows 无符号链接权限）。桌面和手机真实栈配模拟模型 16 项通过。Ruff、差异检查、mypy 增量门 86/125 通过。未跑 L3、付费模型或 ChatGPT 对照。
- 下一项先测研究进度 SSE 空闲轮询。当前每 50 ms 经 service.get 读取完整研究及整组统计，核对是否可只取状态和步骤，并保持断线游标、心跳和停止行为。

### 2026-12-21 研究详情、列表与对话恢复统一核对已保存回答

- P1 对话与研究恢复。分支 `codex/save-discussion-20261219`，基线 `07e94973`，实现 `5803b97d`，随后单独提交交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现后受跟踪文件干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未动。验证目录 `logs/validation/queue-state-20261221/`，推送后准确 HEAD 和单次 CI 记录见 `ci.json`。
- 原问题可复现。两次确认均未抵达时，队列已排除答完的问题，研究详情却返回 pending。现在按会话、轮次及重试链批量查找回答，核对文字和附件绑定，只更新返回副本。数据库原始回执仍可为 pending，迟到的确认仍能正常入库。读取不改变研究版本、检查点或 SSE 轮询。客户端两次临时确认失败后仅补一次不走缓存的详情读取，研究、队列项、完成轮次全部一致才确认成功。读取失败保留原提示，不重新生成。
- 回归覆盖跨会话同 ID 同文隔离、错误附件、迟到确认。桌面和手机共 14 项真实栈浏览器测试通过，使用本地模拟模型。两个标签页的全部确认被拦截时，合计一次生成请求，回答保留两个附件编号，草稿保留，版本不变，列表和详情一致。后端 28 文件 402 项、Vitest 895 项、Ruff、差异检查、mypy 增量门 86/125、TypeScript、Vite 通过。仍有大包提示，未跑 L3、付费模型或 ChatGPT 对照。
- 下一项针对研究列表与恢复入口重复读取研究统计。SQLite 只读追踪 `trace-final.log` 显示 1、10、20 条记录的队列核验均为 1 次查询，已有 lineage_summary 分别执行 1、10、20 次。优先按根研究批量读取，并验证同一根下跨页的搜索数、阅读数、时长与子任务数保持一致。

### 2026-12-21 排队回答已保存时只补确认

- P1 对话交付与恢复。分支 `codex/save-discussion-20261219`，基线 `eecfb036`，实现 `b8978890`，随后单独提交交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现提交后受跟踪文件干净，原有未跟踪 `_evidence/t1/attribution/run_export.json` 未动。验证目录 `logs/validation/queue-ack-20261221/`，推送后的准确 HEAD 和一次 CI 查询见 `ci.json`。
- 修复前复现多层重试后重新入队、同文无关回答误确认、重复确认递增版本。另一个反例表明，重试已答完时还能从旧的中断轮次继续生成。现在队列恢复、确认和轮次状态共用现有会话内的父子关系查找已保存回答，核对排队问题及附件 ID 和内容哈希。重试和继续拿到会话执行权后再核验，主动新发的同文问题不受影响。无新表、后台轮询或模型调用。
- 网络失败或 5xx 只补一次确认，重复确认不写库。另一页点击旧队列项时取回已保存的回答，保留输入草稿。真后端、SQLite 和离线模型的桌面与手机测试故意丢掉首次确认响应，核实两页合计一次聊天提交，两个附件编号均出现在回答里，确认版本不变，刷新后无待发项。连续对话 4 项，真实栈研究和恢复 12 项通过。补充继续入口保护后重跑相关 6 项通过。最终后端 23 文件 371 项、Vitest 893 项、Ruff、差异检查、mypy 增量门 86/125、TypeScript 和 Vite 通过。仍有大包提示，未跑 L3、付费模型或 ChatGPT 对照。
- 限制与下一项。若两次确认均未到服务器，刷新会按已保存回答排除待发项，原研究记录内仍可能留有 pending 标记。下一步核对研究详情和恢复入口对该状态的解释，优先复用同一份判定，避免额外后台同步。

### 2026-12-21 会话切换、停止与排队共用轮次核验

- P1 对话状态与取消编排。分支 `codex/save-discussion-20261219`，基线 `2378dcbe`，实现 `16ea4f41`，随后单独提交交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现提交后受跟踪文件干净，保留原有未跟踪 `_evidence/t1/attribution/run_export.json`。本机证据 `logs/validation/turn-status-20261221/`，推送后的准确 HEAD 与单次 CI 查询见 `ci.json`。
- 修复前 4 个反例复现了旧会话覆盖新会话、旧停止回执中止新请求、错轮次状态误确认队列。停止和断流恢复共用单请求轮询，按轮次与已知执行编号核验，排队与重生成走相同读取入口。停止回调与队列确认绑定发起请求。会话加载与新建按发起顺序丢弃迟到响应。React 严格模式重放初始化曾误丢合法恢复，已用根级严格模式单测和浏览器复测修正。4 个生产文件净减 49 行。
- 真实栈发现附件检索取消在数据库写为 cancelled，SSE 却发 error。两条聊天路径现在统一转换检索取消为携带原轮次、执行编号和阶段的 TurnCancelled。G12 预热改用可中断样例，等待上轮停止再重置测试库，补充核对附件检索取消时的界面和数据库。桌面、窄横屏、手机 18 项通过，按钮反馈分别 103、80、72 毫秒，注入 3 秒检索延迟后持久化结束耗时 2828–2888 毫秒。
- 离线后端影响集 194 + 153 项通过，Vitest 888 项、连续对话 4 项通过。真实后端与离线模型的桌面和手机研究与恢复共覆盖 28 项。初跑中修正严格模式问题，原先失败的 6 项在桌面复测通过，延迟加载原会话与保留新草稿在两端复测通过。Ruff、差异检查、mypy 增量门 86/125、TypeScript、Vite 通过，仍有大包提示。未跑 L3、付费模型或 ChatGPT 对照。
- 范围限当前页面和服务器已有轮次。下一项核对排队问题的回答已保存、确认回执丢失时，刷新或另一页重试是否只补确认、保留附件且不重复调用模型。

### 2026-12-21 后端重启后从已读资料恢复原回答

- P1 聊天编排与页面恢复。分支 `codex/save-discussion-20261219`，基线 `12ae0fc9`，实现 `fce3f867`，随后单独提交交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现提交后受跟踪文件干净，保留原有未跟踪 `_evidence/t1/attribution/run_export.json`。本机记录在 `logs/validation/restart-answer-20261221/`，推送后的准确 HEAD 和单次 CI 查询见 `ci.json`。
- 旧版启动时只回收超过 300 秒的操作，进程刚退出时重开仍显示生成中。现在新深度研究在已有轮次快照中记录本机写入进程，启动时按进程存活状态和操作归属回收，旧记录或无法判定时沿用原超时。只对末轮中断且无回答、原任务已完成并有正文的深度研究显示“用已读资料生成回答”。刷新只读，点击才生成。沿用原会话、轮次、联网权限、附件绑定、引用校验和写入互斥。保留已执行补充要求、原研究用量和停止原因，不取客户端证据、未发布草稿或旧进程截止时间。
- 基础与策略聊天共用联网决策、工具记录和引用校验计划，去掉三处纯转发。研究前缀移至轻量契约，恢复与首次生成共用追加要求转换。无新增数据库表、队列或后台服务。
- 子进程分别在资料保存后和回答写入前强制退出，新进程恢复同一轮且检索调用为零。后端离线影响集 152、153、86 项通过，补齐原用量后复测 127 项通过（有重叠）。首次取消测试 0.5 秒等待超时，原文件 13 项与整组重跑均通过。Vitest 876 项、真实后端离线模型桌面与手机深度研究 20 项通过，最后恢复专项两端 2 项通过，含另一标签页只读已保存答案和草稿保留。Ruff、差异检查、mypy 增量门 86/125、TypeScript、Vite 通过，仍有大包提示。未跑 L3、付费模型或 ChatGPT 对照。
- 限于单机可信环境，进程存活无法识别卡死或 PID 复用。重生成可能再次消耗模型额度。下一项优先合并页面内已有的轮次状态读取逻辑，在切换会话、停止、排队和断流恢复时共用身份核验，验证迟到事件不改写当前对话。

### 2026-12-21 深度研究断开后保存回答，重连只读原轮次

- P1 聊天编排与页面恢复。分支 `codex/save-discussion-20261219`，基线 `226448ac`，实现 `960e4af5`，随后补交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。受跟踪文件提交后干净，仅原有 `_evidence/t1/attribution/run_export.json` 未跟踪。本机验证目录 `logs/validation/research-final-20261220/`，推送后单次查询见 `ci.json`。
- 原版在研究首条进度后刷新，20 秒后仍为 0 条回答。原 SSE 断开会中断生成，页面又只跟进资料。本轮网页单人“请深度研究：”请求显式启用 `finish_on_disconnect`。同一个任务继续准备、生成、引用校验、保存，不重放请求。普通聊天和未选择该行为的调用方仍按原规则断开。取消与准备写入竞争时也结清轮次。临时界面上下文会包装场景字段，须先拆出实际场景。
- 刷新后以及已收到研究进度时连接断开，页面核对会话、轮次和执行编号，读取轮次状态，结束后读已保存会话。保留未发草稿、排队消息与手动选用资料的入口。双标签页共用原答案，切换会话后丢弃迟到响应。恢复补充回复时移除了 React 更新函数中的二次写入。
- 后端离线影响集 140 项、相邻策略与取消等 153 项通过，补充默认断开边界后相关 18 项通过（有重叠）。Vitest 876 项、真实后端与离线模型的桌面/手机深度研究 18 项通过，前端修正后重点复测 8 项通过，含主动截断 SSE、刷新后只有一条原回答、停止后无草稿。Ruff、差异检查、mypy 增量门 86/125、TypeScript 和 Vite 构建通过，仍有大包提示。未跑 L3、真实模型或 ChatGPT 对照，零新增费用。
- 浏览器关闭后原请求仍按原预算执行，主动停止需点击停止。进程内任务无法跨服务重启，未承诺外部请求恰好计费一次。下一项验证服务重启后，已读资料已保存、原回答未提交时，能否由用户明确选择只依据已读证据恢复回答，并保留原校验和防重保护。

### 2026-12-20 长研究保留执行权，失联后沿用原任务接手

- P1 自主研究编排与恢复。分支 `codex/save-discussion-20261219`，基线 `6e3d6167`，实现 `0de8fde0`，随后补交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并，受跟踪文件提交后干净，保留原有未跟踪 `_evidence/t1/attribution/run_export.json`。本机验证目录 `logs/validation/research-lease-20261220/`，推送后单次查询记录在 `ci.json`。
- 原逻辑只看启动时间，超过 120 秒就允许接手并拒收补充。旧循环把执行权检查异常视为可以继续，只有轮次编号时还可能另开任务。现有 SQLite 事务仍负责唯一接手，运行循环每 30 秒在原 operation 内续期，旧记录回退到启动时间。心跳推进版本以防过期快照覆盖，不改业务更新时间。停止、退出或达到原研究时限后停止续期。仍活跃的任务拒绝重试和恢复（HTTP 409），失联满 120 秒可手动接手。失权后阻止后续调用及旧结果进入回答。
- 离线跨进程实测 `live2.log`。阻塞 125 秒期间续期 4 次，另一进程不能抢占，补充可保存。强制退出后仍保留宽限期，第 246 秒接手成功，保留补充并拒绝旧编号续期。首次脚本清理遇 Windows 文件占用，显式关闭心跳连接并修正脚本后完整重跑通过。未改数据库表、游标、费用或模型策略。
- 两个初始负例均复现。扩大影响集 454 通过、1 跳过、1 失败，视频恢复夹具把新开连接视作旧进程失联。补齐活跃拒绝和过期恢复两段验证，并加强原任务编号、画面复用检查。最终相关集 137 通过、1 跳过（Windows 符号链接权限），含真实工具循环配离线响应、双人竞争接手和取消冲突。桌面及移动真实后端离线浏览器 8 通过。Ruff、差异检查、mypy 增量门 86/125 通过。未跑 L3、真实模型、外站或 ChatGPT 对照，零新增费用。
- 限制是已发出的网络请求无法撤回，进程存活但读取卡死时仍依赖既有执行期限。下一项核对聊天断流后的最终回答恢复，优先复用已经保存的研究证据，防止用户刷新后重新搜索或重复生成。

### 2026-12-20 刷新后继续调整研究、排队与停止

- P1 研究执行与浏览器恢复。分支 `codex/save-discussion-20261219`，基线 `ef7b8ba5`，实现 `68f424a2`，随后补交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。受跟踪文件提交后干净，仅原有 `_evidence/t1/attribution/run_export.json` 未跟踪。推送后单次 CI 查询保存在本机 `logs/validation/restore-controls-20261220/ci.json`。
- 原先刷新的浏览器只能查看，两个控制用例均失败。自主研究也没有消费追加条件的路径。新建的会话深度研究现在按原执行编号接收文字补充，每次已有的研究请求读取当前任务要求，收到响应后记录交付，综合回答可区分已交付和太晚的要求。要求不得成为来源，交付不能证明覆盖。未升级的历史任务不开放中途调整。含附件的补充走下一轮队列，文字补充按序列化总长 16,000 字符限制重复上下文，保留原有的单条上限。未增加模型调用步骤、费用额度或存储表。
- 同次执行的相同补充或排队内容与附件使用稳定请求编号，执行权更换后拒绝旧页面写入。离线期间只重试读取，恢复网络后立即核对原任务。双标签各提交一次，SQLite 留下一条，离线执行器下一轮搜索携带新增条件。停止后刷新仍为已停止，队列无自动发送。浏览器回放还发现第一轮保存时欢迎语重现，重建消息并收起来源，已修复并增加展开状态断言。
- 离线验证通过。后端影响集 390 项，修正类型收窄后相关 104 项，最后调整文字总长后相关 83 项，覆盖重叠不累加。Vitest 297 项，连续对话浏览器 4 项，真实后端与离线模型的桌面和手机深度研究复测 16 项。Ruff、差异检查、TypeScript、Vite 构建、mypy 增量门 86/125 通过。构建仍有大包提醒。未跑 L3、外站、真实模型或 ChatGPT 对照，零新增费用。
- 下一项核对长时间运行时执行权的过期判断。当前沿用仓库的超时规则，尚未验证仍在读取的长任务能否与已失联的执行器可靠区分。页面断开后原聊天回答仍可能中断，研究资料可找回，不自动重发。

### 2026-12-20 浏览器刷新后跟进原研究，按需复用资料

- P1 研究编排与前端恢复。分支 `codex/save-discussion-20261219`，基线 `0d5a9d85`，实现 `50355975`，随后补本交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。实现提交后受跟踪文件干净，仅保留原有未跟踪的 `_evidence/t1/attribution/run_export.json`。推送后单次 CI 查询存于本机 `logs/validation/browser-resume-20261220/ci.json`。
- 在首条研究进度后、会话事件前刷新，旧页面停在新对话和零来源，后台已完成两次搜索和两次阅读。现在进度携带所属会话，断开后只读跟进原任务，后端按任务状态和执行权判断能否续跑。切换时废弃旧请求。找回资料后折叠显示真实已读链接，用户可选择下次使用或取消。显式“请深度研究：”新任务不带上一题的资料块。未改数据库、模型或预算。
- Edge 手测及 SQLite 回读核对了同一任务的两个网址和追问引用。原回答仍为中断，追问另行保存。桌面与手机自动化验证刷新未重复发起研究，第二题保留自己的任务编号。普通断点续写测试曾重复开头，离线服务把后续系统指令误读为已输出文本，已改为用助手历史核对边界。320 像素下单附件研究输入区由 196 降至 161 像素。
- 离线验证通过。后端影响集 66 项、Vitest 296 项、真实后端浏览器 46 项、追加与排队等浏览器用例 40 项。最后的窄屏调整仅在宽度不超过 380 像素时生效，复跑了含 320 像素的 40 项。Ruff、差异检查、TypeScript、Vite 构建、mypy 增量门 86/125 通过。构建仍提示大包。截图在本机 `output/playwright/resume-20261220/`。未跑 L3、真实模型、外站或 ChatGPT 对照，无新增费用。
- 边界与下一项。已恢复研究资料和原问题，仍需用户明确发起追问。下一步在同一任务上验证刷新后的中途补充和停止，覆盖多标签同时打开、执行权过期与断网重连，防止重复提交。

### 2026-12-20 研究恢复时复用同任务观察，隔离已换题的证据

- P1 研究编排与回答证据传递。分支 `codex/save-discussion-20261219`，基线 `cc38fed9`，实现 `497cee81`，随后补本交接。草稿 [#888](https://github.com/2002yy/study-agent/pull/888) 未合并。受跟踪文件提交后干净，仅原有 `_evidence/t1/attribution/run_export.json` 未跟踪。推送后单次查询见本机 `logs/validation/research-resume-20261220/ci.json`。
- 复现了两种恢复偏差。时间轴曾找回第九轮 12 批观察，但取帧工具会重读全部 12 批。换题后再恢复时，旧记录的跨任务标记被覆盖，12 条观察重新进入回答证据。修复后同题复用 12 批，新增读取 0 次，换题再恢复时旧观察进入时间轴和回答证据均为 0 条。
- 先按问题和历史标记区分聊天快照、研究检查点，再合并调用。取帧去重与时间轴只恢复经交付记录核对的原生视觉观察，保留分 P、时点、视图、裁剪及哈希约束。未交付、未记录、换区域时可重新读取。旧记录不能授权模型重写观察。单凭任务 ID 重试也能加载原检查点。回答校验按当前读取优先，只补入本次执行已接纳且重新核对过的历史资料，不改存储格式、工具接口和预算。
- 静态验收。临时 SQLite 重新打开后验证中断恢复与失败重试，覆盖恢复后没有新读取仍能取得回答校验证据。9 组已保存的真实记录独立离线回放，109 批已观察画面复用，9 组均有校验资料。阶段影响集 505 通过，最后改动相关 164 通过，范围重叠不累加。Ruff、差异检查及 mypy 增量门 86/125 通过。未跑 L3、浏览器、动态模型或 ChatGPT 对照，无新增费用。仅证明本地工程行为。
- 下一项用离线浏览器与真实后端联测刷新、继续和换题的完整流程，核对用户看到的引用、恢复状态及重复计数是否与保存记录一致。

### 2026-12-20 调整重点，优先解决架构问题

- 用户希望减少对单个模型能力的反复调试。先看证据是否采到、保存、可找回并送进正确的请求。若这些环节正常，个别识别或措辞错误保留为回归样本，避免围绕一道题反复付费或追加特例。安全、费用和数据完整性问题仍优先处理。
- 基线 `da8a691a`，在 `codex/save-discussion-20261219` 离线回放第九轮。用原始工具记录重建 `VideoTimeline`，单点查询 5.15 秒命中 3 条视觉观察，5.16 秒命中 0 条。末轮写作请求也包含 5.15 秒。该例的“采样空档”误述发生在生成阶段，未发现时间轴或传递丢失。未追加调用。
- 下一项是研究中断后的证据复用。先用同一任务中断重启、跨任务隔离两组离线用例，检查 `seed_catalog` 恢复的时间轴与取帧去重状态是否一致。已记录的观察应可找回，未成功交付或尚未记录观察的画面应允许重读。先复现再修复，沿用现有存储和工具接口。

### 2026-12-20 公开游戏视频盲测与历史文件整理

- 草稿 [#888](https://github.com/2002yy/study-agent/pull/888)，`codex/save-discussion-20261219`，本批从 `bbb202e1` 到实现 `5377bc81`，后接本交接与索引提交。未合并。推送后仅查一次，按本机 `logs/validation/video-challenge-20261220/ci.json` 的 head_sha 和事件核对，未完成的 CI 不算通过。
- [B 站原视频](https://www.bilibili.com/video/BV1Va4y167wd?p=1&t=4) 前 12 秒，问题只问怎样进入角色选择。用大肥鱼自动模式、空会话、关闭记忆，真实聊天后端自主研究并回读终答。先以独立抽帧作参照，不向模型透露控件和目标时点。末轮找到详情页左下圆形四格，约 4.8 秒指针在右上方，约 4.9 秒靠近，随后图标发亮，约 5.2–5.6 秒菜单和头像网格出现。点击是推断，不能确认实体按键。
- **实用指引通过单例，时间精度和稳定性未通过。** 首轮 49 次模型调用，24 批图仅 11 批不同，同一批连看 14 次直到 max_rounds。编排层把新措辞算作新进展。现在只复用本轮成功送达且记录观察的同视频、分 P、视图、裁剪和时间点。混入新时间、换区域、未记笔记仍可重看。重复请求计工具次数，不再解码或计新读取。提示模型比较高亮之前的局部，区分光标、特效和物理输入。跨区域固定时点的中间时刻建议有离线覆盖，末轮未触发。
- 中间版本出现猜返回键、误认黄色光斑、反复换区域和重复请求停机。末轮 27 次调用，12 批图均不同，正常完成并保存，区分光斑和箭头。但回答把 5.1–5.2 秒说成采样空档，实际三个批次含 5.15 秒，且回放位置不等于原始事件精度。0–4 秒的附带概括也与详情页早已出现的样本不符。九轮期间有修正，不计算固定版本成功率。未做 ChatGPT 网页对照、浏览器验收或全视频连续动作验收。
- 本轮独立授权 5 元含复测，已结束。只用官方 deepseek-flash。实验 `video-challenge-20261220-flash-peak` 261 次预留和 261 条 measured_usage 回执逐笔核对，峰时占用 2.954307 元，余 2.045693 元。按[分时及缓存价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)估算 1.47708980 元，以平台账单为准。滚动累计预留 56.579187 元不可当作费用。本机同目录 `review.md`、`verified.json`、`video-flash.db` 保存比对、回执汇总和账本，旧账本未改。
- Ruff、差异检查和 mypy 增量门通过（86/125）。分阶段影响集 785、224、117、162 项通过，最后调整取样建议后 225 项通过，范围重叠，不累加。未跑 L3。受跟踪改动按路径提交。用户指定的 5 个脚本、4 张截图与预览目录共 28 个文件移入本机归档，逐个 SHA256 通过。仅原有 `_evidence/t1/attribution/run_export.json` 仍未跟踪。未动历史验证区、工作树、用户数据和备份。见 [工作区索引](WORKSPACE_INDEX.md)。
- 5.15 秒反例的回放结果见上。原[视频规划](research_quality/VIDEO_RESEARCH_SEMANTIC_ACCEPTANCE_20261216.md)中的采访原话与连续动作仍待独立验收。

### 2026-12-20 新 Flash 实验按可信用量释放预留差额

- P0 预算与 P1 研究连续性。用户批准新实验采用峰时用量上界，旧账本不动，本轮无付费授权或调用。草稿 #888 `codex/save-discussion-20261219`，基线 a06f59e5。dcc42dae 预算与展示、86780945 移动端预算遮挡、a6ee336d 测试环境隔离，后接本文。受跟踪文件干净，原 11 个未跟踪项未动，未合并。推送后单次 CI 查询见本机 `D:/study-agent-validation/flash-peak-20261220/ci.json`。
- 旧规则导致 13 次请求即使返回了完整用量也一直占用最大输入、输出。新规则见 CL_M3_CAPABILITY_CONTRACT §12.8.1。只对新建、按 2/8 元每百万配置的实验、官方 Flash 直连单次发送生效。终态和回执一致后，按缓存命中 0.04、未命中 2、输出 8 元每百万向上取整。跨进程按同一 SQLite 事务核验。旧预算、纯进程预算、重试不明、缺失回执、断流、预授权链及修补调用仍全额占用。峰谷估算单独显示。
- 原视频实验账本只读，SHA256 未变。用 `replay.py` 把 13 组实际预留与响应在新库配对，累计预留 1.950554 元，峰时占用 0.122921 元，释放 1.827633 元，剩余 1.877079 元。另用 `sdk.py` 断网回放研究循环与单聊，重建上下文的累计预留不同，13 条回执仍得出同一占用。时段费用估算 0.06145672 元，均非账单。不恢复旧实验授权，不证明视频任务已通过。
- Ruff、差异检查、mypy Linux 86/125、预算相关 474 项及后续 54 项、前端单测 55、构建通过，零预算真实 API 路由在 SDK 前拒绝。手机空历史时费用完全移出屏幕，修复后桌面与手机浏览器 10 项通过，截图 budget-1280.png、mobile-final.png。首次 L3 有 173 个 Git 初始化错误、1 个 Git 读取失败及 1 个超时断言失败。复现 Windows 上 patch.dict 整体恢复环境导致 GIT_CONFIG_VALUE_0 空值丢失，改为逐键恢复，超时测试未改。a6ee336dd595a92db3ac8dd4ee021a69d54d1845 干净预检后全量 5193 通过、7 跳过（6 个系统隔离、1 个 Windows 符号链接），无失败，见 l3-final.log。
- 下一项经新授权后，在新实验中复测同一段视频的自主补帧、光标定位、终答和预算，禁止复用旧授权。未做真实模型或 ChatGPT 对照。

### 2026-12-20 Flash 自主复查游戏视频，普通单聊入口与逐批观察

- 草稿 #888，分支 `codex/save-discussion-20261219`。前次远端已确认 ce6736ec，首次 CI 查询为空且当时 PR 仍指向 92da76a6。本次增量 ce6736ec..e70649db，后接交接。受跟踪文件干净，原 11 个未跟踪项未动，未合并。本地证据 `D:/study-agent-validation/video-recheck-20261220`，推送后一次 CI 查询见 flash-ci.json。
- P1 单聊路由与研究工具编排。固定问题见 probe-q.json，BV1Va4y167wd P1 前 12 秒如何切到角色选择，未提示按钮或时间。原自动模式误判 quick_answer，零调用。显式研究 explicit1 先粗扫再缩到 4.8–7.2 秒，10 次模型请求中 9 次带图，反复抽帧却没记观察，预算预留触发停止，仅保存兜底。现识别带 B 站完整链接的看画面请求，保留显式意图与禁网限制。带图轮仅提供记录观察工具，按本轮工具计预留，下一轮恢复完整规划工具。
- 修复后同题自动模式 auto2，真实大肥鱼单聊服务、独立 SQLite 与 SDK。为本轮实验限定终答 1400 token，剩余预算中为终答留 0.105 元，未改产品默认。3 次调用，Flash 自选 6 帧，记录观察并保存回答。正确辨认 4.8 秒属性页到 7.2 秒选择页，未再补帧即到预留线。漏看画面边缘指针，猜测顶部头像，未正确给出操作。重取 6 帧 SHA256 全匹配，4.8 秒左下可见指针，结合人工细查更支持左下四格入口。最后补充观察边缘、按光标缩小时间窗和避免猜按钮的提示，仅离线验证。
- 独立授权含复测 2 元，已结束。只用 deepseek-flash，共用 video-flash.db 实验 study-video-autoframes-20261220-flash，13 次累计预留 1.950554 元，余 0.049446 元。按返回用量及[官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)估算 0.06145672 元，非账单。未做 ChatGPT 对照、付费浏览器或 L3。任务未通过完整验收。
- Ruff、差异、mypy Linux 基线 86/125 通过，影响集 370 通过，末次提示调整后相关 85 通过。compare.html 以 Edge 1024 和 390 宽度验证 30 帧、切换与回答展开。下一项在有新授权后从干净会话留足多轮规划余量，验证能否自主补拍并辨认小控件，不能把人工答案发给模型。

### 2026-12-20 从画面变化往前找操作

- 草稿 #888 `codex/save-discussion-20261219` 增量 `92da76a6..72e4328d`，后接交接。实现提交后受跟踪文件干净，原 11 个未跟踪项未动，未合并。证据在 `D:/study-agent-validation/video-recheck-20261220`，本地逐帧页 review.html，推送后一次 CI 查询见 lead-ci.json。
- P2 单聊摘记和研究视觉请求。用项目 read_frames 对 BV1Va4y167wd P1 实际做四轮抽样，6 张概览、6 张加密概览、12 张左下角细节。原来 5 秒和 12 秒两个点漏掉了触发动作。人工判读约 4.8 秒指针接近四格图标，4.93 秒重叠，5.03 秒图标亮起，5.25 秒头像开始出现，5.55 秒网格展开。只能推断入口，无法确认物理按键和精确 PTS。采样帧的回看链接和复查草稿现从首点整秒再前移一秒，保留原观测时间。字幕等起点不变。视觉请求提示按需向前找触发动作、缩小范围和裁剪，不自动加调用。
- 后端 90、前端 297、桌面和手机真实栈测试模型 2 项通过，Ruff、构建、差异与 mypy Linux 基线通过。逐帧页 1024 和 390 宽度验证 24 张图片解码、切换和按键。无 L3。未调用付费模型，未做 ChatGPT 对照。选帧为助手操作，未证明 Flash 会主动补帧。下一项经独立授权后，对同一问题使用真实 Flash 查看是否自主发现左下角入口和说明证据局限，勿把人工答案放进请求。

### 2026-12-20 跨会话接着研究 B 站视频片段

- 草稿 #888 `codex/save-discussion-20261219` 增量 `8b323ba2..60af0c19`，后接本交接。实现提交后受跟踪文件干净，11 个原未跟踪项未动。未合并。本地证据 `D:/study-agent-validation/video-continuation-20261220`，推送后一次查询见 video-ci.json。
- P2 资料与研究交互。旧摘记只保留回答和引用链接。现在按会话归属只读研究记录中的 evidence_calls，以 VideoTimeline 投影最多 12 条 B 站时间线索，分清字幕、转写、屏幕文字和画面采样，保留视觉不确定性。保存时用户可选 0–3 条写入 Markdown，不保存原片、不改个人记忆。跨会话打开后可跳原片或点“复查这段”，大肥鱼开场也能选片段和批注。复查草稿保留分集和时间点，旧线索标明待核实，不自动复制旧回答。已有草稿时保护原输入，发送后走现有深度研究和联网权限。未更改研究权限或存储结构。
- L1 后端 152、前端 296、浏览器桌面及手机本地栈 6 通过，新增草稿保护和多条切换后复测前端 296 和浏览器相关 4 项。手机首次断言在隐藏资料页找链接失败，现实际切换两页。测试模型和网关配生产 FastAPI、SQLite 与 React，保存、刷新、新会话、改变问题、发送后新研究 ID 及再次读取同一分集通过。Ruff、构建、差异和 mypy Linux 基线通过。未跑 L3。
- 真实缓存回放 BV1Va4y167wd 第 1 集前 30 秒返回 2 条 ASR、10 条 OCR、0 画面观察。另以人工查看的 5 秒和 12 秒缓存帧做离线参考，时间线 7–11 秒视觉命中 0。非真实 Flash 的画面判断。未调用付费模型，未做 ChatGPT 对照、第三方播放器实际跳转或自然跨日验收。仅工程通过，不能推断模型是否主动补帧。下一项用同一片段检查 Flash 能否主动补看中间过程、保留时间与证据边界，真实调用另需授权。

### 2026-12-20 共同记忆的分寸与近况纠正

- 草稿 #888 `codex/save-discussion-20261219` 增量 `ebafc39b..e34fecc8`，后接本交接。实现提交后受跟踪文件干净，11 个原未跟踪项未动。未合并。证据 `D:/study-agent-validation/memory-tact-20261220`，对话节选 dialogues.md，推送后一次查询见 tact-ci.json。
- P2 单聊上下文与模型表达。负例复现“终于又跑崩了”触发报喜、跨句拼接镜头与银河误带旧笔记。现在联想要求同句线索，短句诉苦无求助时跳过共同记忆，明确任务优先。把旧笔记放在获准发送的近期对话前，优先用户新纠正，仅根据实际进入请求的上一句问号提醒别连问。仍用有限中文规则，不自动改写记忆或增加模型调用。
- 仅大肥鱼 DeepSeek Flash，虚构记忆，单聊服务与隔离 SQLite。实验 study-memory-tact-20261220-flash 总授权 0.5 元，role.db 共 10 次完成并核对保存，预留 0.481073 元。输入 25180（缓存 17792）、输出 274，按时段及缓存价估算 0.00883984 元，未核账单。复测诉苦从“崩了就崩了”到不再索要报错，但仍劝休息。周末改版仍预设提速，改口每天五分钟后算对 24 天却多加“工作日”。后续加强提示与区分“帮我省了”和“帮我看看”，仅离线回放。无 ChatGPT 对照，实验已结束。
- 本地权限与提示 31 通过，周边后端影响集 329 通过，桌面及移动端本地栈测试模型 8 通过。最后一处“帮我”识别微调后复跑 31 项与单聊离线请求。Ruff、差异检查、mypy --platform linux 基线通过，未跑 L3。仅工程通过，未确认模型稳定性。
- 产品定位建议为有性格的个人探索与实践搭档，支持从随口一问到查证、动手、留存和继续。未改品牌或产品契约。下一项用同一问题验证隔天续聊时，能否找回用户认可的材料并保留最新纠正，避免默认写入私人记忆。

### 2026-12-20 大肥鱼的共同记忆联想与接话

- 草稿 #888 `codex/save-discussion-20261219` 增量 `e62fd4c9..61ae9a8e`，后接交接。实现提交后受跟踪文件干净，11 个原未跟踪项未动。未合并。证据目录 `D:/study-agent-validation/memory-association-20261220`，本地对话节选 dialogues.md，推送后一次查询见 association-ci.json。
- 单聊上下文与角色表达。旧版遇到“那个亏本的小工具”没有带上已确认的自动化脚本，Flash 却声称记得。新增“设置 → 外发数据与联网 → 记忆联想”，默认关闭，未改用户设置。保留原记忆、外发、上下文权限，原词优先。可选联想只对带回指的短句进行本地话题拆分或八组主题和细节匹配，仅带唯一命中的一条。拒绝或转话题时跳过共同记忆读取，不会抹掉已有对话上下文。无自动改写、额外推理或通用语义检索。按报喜、继续、收尾、无匹配等情况调整提示。
- 动态实验仅用虚构背景、大肥鱼、DeepSeek Flash，走单聊服务与隔离 SQLite，迭代前后共 22 次完成并核对保存。共用 study-memory-association-20261220-flash 账本，上限 1 元，预留 0.981525 元，返回输入 49661（缓存 34688）、输出 527，按配置时段与缓存价估算 0.01777476 元，未核供应商账单。能认出每天省两秒的脚本，改口五分钟后答 24 天回本。先猜用户代码、安慰时重复拒绝的话题，经复测改为提及最左边的 5、安静回应且不再给建议。仍有生硬追问和将未匹配说成从未保存的样本。各轮提示不同，末次修改后仅离线回放 10 轮，未重跑所有付费样本、ChatGPT 对照或 L3。
- 静态验收。后端影响集 422 通过，最后细调后重跑相关 27 通过。前端 378 通过，构建通过。桌面及移动端真实栈配测试模型 8 通过，增加等待回答完成后重载或退出，复测未再出现流式中断日志。Ruff、差异、mypy --platform linux 基线通过。下一项用未覆盖的话题与相近的多条笔记验证误触发，关注用户纠正与长期保存的差异，不自动覆盖原记忆。此实验已结束。

### 2026-12-20 共同记忆与跨会话授权

- 草稿 #888 `codex/save-discussion-20261219` 增量 `56ca7102..7c20c706`，后接交接。提交后受跟踪文件干净，原 11 个未跟踪项未动。未合并。证据 `D:/study-agent-validation/shared-memory-20261220`，推送后一次查询见 `memory-ci.json`。
- 单聊可从本人消息“记住这句话”或“更多对话操作 → 共同记忆”添加、核对、改写和移除。通过现有安全写入器维护单独的本地 Markdown 文件 `memory/conversation_notes.md`，工作区串行写锁和内容版本防止旧窗口误覆盖。只改现行记忆，已有聊天、已发送请求和本地备份保留。无 SQLite 迁移。实机配置仍是 preview，在“设置 → 外发数据与联网 → 记忆写入”可主动改为确认后写入，影响共同记忆和学习成果，安全/锁定模式不提供该切换。
- 权限和上下文组装。原设置 PATCH 丢掉 memory_policy，ChatRequest 丢掉 memory_consent，未开学习成果时前端把懒加载的空状态当成无记忆。现已接通，询问前仅查文件是否存在且非空，支持按会话撤销。单元测试最初通过但浏览器未带入记忆，重放请求发现附带 UI 信息的 scene 是封装字符串，已按协议解包。仅在允许本地上下文、记忆授权和 light/deep/archive 范围下使用。匹配当前提问的话题原词，优先更具体的词，最多 2 条，通用于各角色的单聊。以用户资料进入回答请求，审计仅附数量。无自动画像、历史批量扫描、额外模型请求。
- 静态验收。后端 405 + 11，前端 378，浏览器 79，本地 React/FastAPI/SQLite 测试模型 14，覆盖桌面与移动端、只预览、拒绝/同意/撤销、两秒改五秒后移除、旧窗口冲突、原学习整理及分支。Ruff、构建、差异与 mypy --platform linux 基线通过。Windows 原生 mypy 在未改的 src/web/media_interrupt.py:72 独立复现 killpg 和 SIGKILL 两项既有错误。无 L3、付费调用、ChatGPT 对照或真实模型表达验收。
- 下一项评估相关话题的不同说法及误触发，保留明确授权边界。真实 Flash 自然度对照需另行批准。

### 2026-12-20 引用、编辑分支与大肥鱼跨轮接话

- 前端，草稿 #888 `codex/save-discussion-20261219` 增量 `82b161a0..1273c615`，后接本交接。实现提交后受跟踪文件干净，保留原有 11 个未跟踪项。未合并。证据目录 `D:/study-agent-validation/quote-branch-20261220`，推送后一次 CI 查询见 `branch-ci.json`。
- 已完成问答可引用正文，最长 4000 个 Unicode 码点并提示截取，预览、取消均保留草稿。显式发送的引用作为提问的一部分保存，可折叠，回引不递归。局部划选追问仍沿用原入口。编辑会创建独立会话，只复制问题正文，原引用或之前的回答按需附上，保留当前选角，不复制整条历史或旧附件。离开未发送的分支会去掉导航入口，不删除服务端会话。分支快捷往返和开场索引仅保留在当前页面内，刷新后通过历史查找已发送对话。
- 旧 Flash 回放中，脚本梗保留了十分钟却没有保留每天两秒。四条预写开场在短回复且缺少前提时可本地提示，最多检查前三轮。开场仍仅随首轮自动进入历史一次，后续需手动点选并发送。未改跨会话记忆或云端权限，无新增付费调用、ChatGPT 对照或模型质量结论。
- 真实本地前后端、SQLite 与测试模型 6 项，含编辑、取消、刷新、原记录不变与往返切换。最初读到了延迟写入前的旧会话 ID，改为等待其变化再比对两端记录。连续研究验收发现单附件使手机输入区高 198px，已收进工具行并通过原 <170px 要求。两条桌面头像断言同步到上轮已采用的 42px 外框。构建、Ruff、差异检查及前端 327 项通过。模拟浏览器 73 项通过后补充分支预览与退出，最终复测相关 12 项和上述本地栈 6 项均通过，未跑 L3。
- 下一项验证长对话中如何从原问题快速找回分支及关联资料，尤其刷新后的定位。保存跨刷新关联前先确认存储范围与清理策略。

### 2026-12-20 对话、输入、角色与伴读精修

- 草稿 #888 `codex/save-discussion-20261219` 增量 `7772ff6b..745572f3`，后接本交接。实现提交后受跟踪文件干净，原有 11 个未跟踪项保留，未合并。证据目录 `D:/study-agent-validation/chat-polish-20261220`，推送时一次 CI 查询见 `conversation-ci.json`。
- 前端。调整长回答行距、标题和引用，统一首轮前后输入框宽度。手动换行后工具移到底部。五角色单行切换并保留当前头像，390px 同一草稿开菜单时输入区从约 458px 降到 298px。会话按本地日期分出昨天，折叠资料列表时仍显示当前阅读项。阅读进度仅限已加载窗口。大肥鱼从摘记发问时按预写话题显示表情，区分铺垫与问题。
- 上传图片在当前会话本地预览，不保存预览链接，不代替视觉识别。联测发现 Vite 漏代理 /attachments/，桌面和手机移除均 404（remove404.zip），补代理后验证后端列表清空且保留草稿。构建、Ruff、差异检查、前端 347、浏览器 55、真实前后端配测试模型 6 项通过。看过桌面、窄屏及手机截图，对比页 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/study-conversation-polish.html`。无新增付费调用、真实移动设备、ChatGPT 对照或 L3。
- 下一项用已有 Flash 离线样本检查短回复跨轮指代，尤其缺少物件与数字的情形，不扩大发送范围。

### 2026-12-20 大肥鱼从摘记续聊、个人工作区与阅读排版

- 草稿 #888 `codex/save-discussion-20261219` 增量 `898a01cd..80f88855..fe8e7903`，后接本交接。两次实现提交后受跟踪文件干净，原有 11 个未跟踪项保留。未合并。证据目录 `D:/study-agent-validation/fish-interests-20261220`，推送时一次 CI 查询见 `interests-ci.json`。
- 前端交互。原版刷新后要先进入资料栏才能发现摘记，旧代码跨会话测试找不到新入口（negative.log）。大肥鱼开场点“从摘记找话题”按需刷新目录，按当前话题和有效摘记标题排序，选中后按原文档、版本和路径打开。只从当前窗口提问与批注取句，有限本地规则给出新问题，未命中时可把原句和开放式追问放进草稿。“先放一放”保留草稿，关闭阅读后短回复不会误带其他开场。无自动发送、后台画像或额外模型调用。
- 视觉。工作区复用 Lucide 人像与状态文本，调整字号、焦点和菜单间距。摘记二级标题此前被通用阅读样式放大到约 19px，改成默认 14px、正文 17px，保留字号选项及行定位。已看同一测试摘记的放大前后对比、菜单和手机截图，本地可切换 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/workspace-reader-compare.html`。
- 最终构建、Ruff、差异检查、前端 286、模拟浏览器 55、真实本地前后端配测试模型的保存与重开 2 项通过，含 320/390/768/1024/1440px。无付费、ChatGPT 对照或 L3。下一项用已有离线对话回放验证简短回复跨轮指代，尤其首答省略对象或数字时，不扩大发送上下文。

### 2026-12-20 大肥鱼开场直接接话

- 草稿 #888 `codex/save-discussion-20261219` 增量 `9fe2ef62..eb76f226`，后接本交接。实现提交后受跟踪文件干净，原有 11 个未跟踪项保留，未合并。证据目录 `D:/study-agent-validation/fish-openers-20261220`，首次推送 CI 查询见 `openers-ci.json`。
- 前端与角色提示词。大肥鱼普通新对话的四条开场白可直接接短回复，输入框上方显示可展开、移除的提示。只把当前可见开场放入该请求的助手历史，保留用户原文。当前页面中断后重试可复用索引，刷新后不恢复开场。不会写成独立消息、长期指令或下一轮的额外历史。仅问题模式、网页共读、附件、搜索、已有对话不自动加。轻量规则可能漏判，仍可用“聊聊这个”生成完整草稿。后续依赖对话自己的内容，若首次回答过于含糊仍可能丢话题。
- 实测仅用独立授权 2 元。核对 [官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)，共用 `role.db` 的 `study-openers-20261220-flash`，39 次 deepseek-flash 预留 1.935003 元，按用量估计 0.03366716 元，非实扣。已停止。用隔离会话、真实策略服务与 SDK，关闭搜索、检索和思考，输出上限 320。最初按外层实验编号取用量为空，已按真实轮次的 rag_snapshot.answer_usage 汇总到 `verified.json`，39 次均完成并逐条核对问题和回复。旧版四个首回合、两轮各 15 次及最终 5 次（摸鱼三轮、电影和药水首句）。开场未带入时模型反问“我就是”指什么，第一次调整后电影追问添加无依据剧情。收紧接话与收尾提示，改写摸鱼开场。小样本，未做 ChatGPT 同题对照、全栈付费浏览器或 L3。题目、指令和回复见本机各轮 JSON。
- 前端 256、后端 259、构建、Ruff、差异与 Linux 目标 mypy 基线通过。初次桌面和手机测试发现提示条挤走发送按钮，修复换行与高度。刷新断言曾同时命中标题和消息，改为限定用户消息。最终模拟浏览器 39 通过。已看桌面与手机截图。离线原文回放 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/dafeiyu-openers.html` 已在 320、390、768、1440px 检查。下一项用回放检验简短回复跨轮时的指代，尤其首答省略了物件或数字的情形，不默认延长开场文案的发送范围。

### 2026-12-20 大肥鱼的发现表情

- 草稿 #888 `codex/save-discussion-20261219` 增量 `9659ac4e..4e47bbcb`，后接本交接。受跟踪文件干净，原有 11 个未跟踪项未动。未合并。证据目录 `D:/study-agent-validation/fish-discovery-20261220`，推送时一次 CI 查询见 `discovery-ci.json`。
- 仅展示层。用同轮问题和回答开头判断玩笑里的反差、意外发现。单个“咦”不再足够，疑问、猜测和坏消息尽量保持原头像。初版新增场景有 11 项在旧规则失败。离线回放上一轮 88 条 Flash 回复，只有拍照、交卷两条从普通变成星星眼。两条同时用作回归样本，不能推算新题命中率。不改提示词或回答，无新增付费调用、ChatGPT 对照或 L3。
- Ruff、差异检查、前端构建与 204 项测试通过。浏览器首轮 34 通过，Firefox 恢复首条消息后关闭上下文出现协议错误，保留 `first-firefox-close.zip`。未改代码，单独复跑浏览器 35 通过。看过桌面和手机模拟对话截图。离线 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/dafeiyu-discovery.html` 用同一组原文切换新旧规则，检查 320、390、768、1440px。
- 下一步回到开场短回复承接，先验证直接回复预写话题时能否保留必要上下文，不把预写文案默默存入历史。

### 2026-12-20 大肥鱼的接话与表情实测

- 草稿 #888 `codex/save-discussion-20261219` 从 `c06dad41` 到实现 `e6a772d8`，后接本交接。受跟踪文件干净，原 11 个未跟踪项保留，未合并。证据目录 `D:/study-agent-validation/fish-voice-20261220`，一次推送 CI 查询见 `voice-ci.json`，按其中的提交和事件判定。
- 提示词和展示层。大肥鱼只在上文实际进入模型时收到接话偏好，自己提过线索且对方确认、夸奖时才偶尔邀功。短评曾带出“短评｜”，仅在共用短评分支剥离该内部标签，保留各角色视角。头像看同轮问题和回复开头，识别改口、先肯定对方再邀功，抑制代写和严肃情形。仅本地规则，无额外调用。
- 单独授权 5 元，`role.db` 实验 `study-fish-voice-20261220-flash`。先初始化独立 RuntimeDatabase，核对 [官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 按峰时未命中预留。通过实际 build_messages、教学计划和 SDK 完成 88 次 deepseek-flash，预留 4.379053 元，按返回用量估计 0.11279328 元，非账户扣款。停止付费实验。脚本 `run.py`，输入、原文和用量见 before/after/final/extra 各 JSON，最后采用 extra 版本。20 条基线、两轮各 20 条、最后 20 条复测加 8 条新题。人工设题和部分预置上文，连续对话各自沿用上一轮实际回复，无实时搜索、网页全栈实测或 ChatGPT 对照。
- 十轮中排除脚本求助的一轮，其他九条回复的字数中位数从 179 到 48。最终 28 条回放，新规则 4 次心虚、2 次得意，旧规则仅 1 次心虚。未自然触发发现表情，仍有电影解读过度、把假设讲成事实的风险。仅为小样本观察。离线回放 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/dafeiyu-voice.html` 通过 320、390、768、1440px 文本和表情检查。
- Ruff、差异检查、Linux 目标 mypy 基线、构建、后端 238 和前端 183 通过。模拟聊天浏览器 33 通过，未跑 L3。下一步用新的日常发现和反例检验何时该换星星眼，避免给普通疑问和坏消息加表情。

### 2026-12-20 大肥鱼的四种对话表情

- 草稿 #888 `codex/save-discussion-20261219` 增量 `0fee1d10..d430720e`，后接本交接。实现提交后受跟踪文件干净，原 11 个未跟踪项保留，未合并。证据目录 `D:/study-agent-validation/fish-moods-20261220`，推送时一次 CI 查询记录在 `mood-ci.json`，以其中的 SHA 和事件为准。
- 仅前端。新对话点大肥鱼 Q 版可看立绘、四种表情和预写短句，不发消息。进行中的研究只在当轮显示眼镜头像，完成后按回复开头的少数明确措辞显示得意、心虚或发现新鲜事。取消、失败、部分结果和不确定时使用普通头像。没有为选表情改动模型请求或历史。词句匹配可能漏判或误判，未实测 Flash 自然触发频率。
- 沿用原头像生成非官方同人图。经本机 asset-ai.cmd test 输出与入库 PNG 的 SHA-256 均为 `08b200e2c70c025f6cfba2157ef6f670776f9aa445cf7cf222bfcd08a59641e6`。消费端为浏览器。构建初次发现目标环境不支持 replaceAll，改用正则后通过。Ruff、差异检查、前端 20 文件 161 测试及浏览器 33 用例通过。已看桌面和手机截图，320×568 立绘弹窗无溢出。离线文件 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/dafeiyu-moods.html` 在 320、768、1024、1440px 验证四个表情可切换。模拟聊天，未运行付费对照或 L3。
- 下一步沿用下节的开场短回复承接验证，同时关注自然回复中表情是否合适。

### 2026-12-20 大肥鱼单聊与共读试用

- 草稿 #888 `codex/save-discussion-20261219` 从 `d7197ef3` 到实现 `bfd18b00`，受跟踪文件干净，原 11 个未跟踪项未动，未合并。本轮证据目录 `D:/study-agent-validation/fish-20261220`，推送首次 CI 查询见 `fish-ci.json`。
- 用户点选第五位伙伴。单聊使用现有角色编译、短评和接话逻辑，继续只用 Flash。自动模式不主动选大肥鱼，明确保持上一角色时可以延续。群聊仍保留四位。开场用四条预写话题，已有资料可打开讨论摘记或从阅读窗口按行选摘。摘记仅选“我的批注”“我的提问”，不冒认旧回答。引用与聊话题都只生成草稿，无自动发送、后台浏览、自动发帖或新记忆库。
- 视觉参考[社区设定图与立绘](https://iphsiibl.github.io/deepseek-whale-girl-gallery/)及[吃白饭表情包](https://linux.do/t/topic/2878430)。首稿的调查员外套和鲸尾马尾偏离常见造型，改用长卷发、独立鲸尾和蓝白女仆装。三张均为本轮生成的同人图，未直接使用社区图文件，非官方素材，未核实对外商用授权。Krita 工作区 `D:/Krita Work/studyfish-20261220`，初次导入路径不在允许目录，改用已有允许目录，未调整本机配置。通过 asset-ai.cmd test 的三张 PNG 与仓库副本 SHA-256 一致，头像 `939dcd8c`、Q 版 `e3f19969`、立绘 `75b1ca6b`（前八位）。消费端为浏览器，未做 Godot 项目验收。
- 后端离线 320 通过，含两轮 SDK 请求检查。前端原有角色列表测试预期四位，更新后 134 通过。构建、Ruff、Linux 目标 mypy 基线、浏览器 31 和本地真实栈摘记 2（模拟模型）通过。已检查手机和桌面截图。无新付费模型实验、无 ChatGPT 对照、未跑 L3。离线入口 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/dafeiyu.html`，320、768、1024、1440px 断网可换话题、看立绘、试草稿。
- 下一步先验证直接键入简短回复时如何承接预写话题。当前请先点“聊聊这个”，开场文案不会偷偷塞进聊天历史。

### 2026-12-20 固定 Flash 与四角色短评

- 草稿 #888 `codex/save-discussion-20261219`，基线 `c606310b`，短评 `88fc5806`，固定模型 `8def3418`。受跟踪文件干净，原 11 个未跟踪项保留。未合并。推送后的首次 CI 查询记录在 `D:/study-agent-validation/flash-20261220/flash-ci.json`，以其中的提交为准。
- 用户决定已写入 AGENTS.md。新版 Pro 发布后再评估，不定时解锁。设置、旧会话、自动路由、学习总结、群聊新闻和研究统一使用 Flash。SDK、图像描述和回放防止指定其他模型。保留历史费用与离线模拟。桌面验收只允许 deepseek-flash，以峰时未命中价每百万输入 2 元、输出 8 元预留。未改个人 .env、账本或历史数据。
- 编排与提示词改动让普通短评从场景细节切入，保留引用和剧透边界。初版误把“我只想吐槽”当作短评，已修复，相关复测 135 通过。2 元单独授权在 `D:/study-agent-validation/flash-20261220/role.db` 共计 56 次 deepseek-flash，预留 1.940636 元，按返回用量估计 0.05348356 元，非账单。没有继续使用剩余额度。
- 使用产品提示词和固定虚构材料，电影、游戏和新闻三题逐题匿名打乱，由本轮开发者猜角色。四轮同题分别 8/12、6/12、8/12、8/12，另两轮防剧透题各 4/4。末轮不再将待拆误读为已拆，新闻仍有推断过头和句尾不完整。没有证据说明辨识度整体提高。未做实时联网或 ChatGPT 对照。盲看页 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/flash-comments.html` 离线 390 / 1024px 可揭晓。
- 后端首轮 697 通过，13 项旧选择与服务商预期失败，修订后覆盖失败项的复测 111 通过，最终路由与回放等 157 通过（有重叠）。Ruff、差异检查、Linux 目标 mypy 基线通过，原生 Windows 仍有未改的 media_interrupt.py 两处 POSIX 类型差异。前端构建、108 项单测与 25 项浏览器测试通过。未跑 L3，未触发付费回放。
- 下一步只做离线新闻短评核查，区分“末班车早于闭馆”和“乘公交的人都无法受益”，检查引文与句子是否完整。

### 2026-12-20 从角色讲解到交互观察

- 草稿 #888 `codex/save-discussion-20261219`，从 `97ea692b` 到实现 `1f53a813`。受跟踪文件干净，原 11 个未跟踪项保留，未合并。
- 前端临时提示引导角色用具体观察引出画布。更新了代码算式和弹簧图形参考，比较 60° 与 300° 的等位移反向运动。追问时，简短单一观察转成引用式草稿。控件自动记录曾导致退回 JSON，现仅在观察逐项含有同名数值时精简。复杂状态、未覆盖的读数与报错保留原始数据。普通追问不再默认要求修改界面。
- Ruff、构建、差异检查、前端 382 通过。浏览器 50 通过、9 个矩阵跳过，另有 5 种宽度 15 通过、归档回放 4 通过。7 条请求离线核对，代码和物理问题的临时提示分别为 7955 与 9300 字符，比上版长，普通问候仍为 31 字符。没有新增模型调用。台词为手写回放，真实生成效果待验证。
- 截图 `D:/study-agent-validation/astra-20261219/role-motion-phone.png`。独立预览 `C:/Users/Zhang/.codex/visualizations/2026/12/13/01a26ff7-adb9-7101-8962-de9a61a2cc5f/study-dialogue.html` 使用产品组件，断网测试 1024、390、320px 可切换两题并起草追问。下一步核对 #888 当前提交的 CI 和评审，首次查询在 `D:/study-agent-validation/astra-20261219/dialogue-ci.json`。

### 2026-12-19 交互回答区精修

- 草稿 #888 `codex/save-discussion-20261219`，从 `d6b4d1b4` 到实现 `d6b41401`。受跟踪文件干净，原 11 个未跟踪项保留，未合并。
- 前端把常用控制放进标题行，保留追问入口和错误、恢复提示，版本、源码、排版检查收进更多操作。参考片段加入代码行号与数值变化、弹簧固定端与位移标尺。桌面放大检查发现 SVG 和刻度标签限宽不一致，已共用宽度并回归 3 个刻度中心偏差小于 1 CSS px。
- Ruff、构建、差异检查、前端 381 通过。离线浏览器交互 30 通过、12 个矩阵跳过。刻度修复后 1.5 倍像素密度下五种宽度 15 通过、归档回放 4 通过、浏览器旅程与内容 33 通过。7 条提示传输检查通过，代码与弹簧提示分别比上一版增加 373、343 字符。无新付费模型或 ChatGPT 对照，范例回放未验证真实模型的设计能力。
- 截图位于 `D:/study-agent-validation/astra-20261219/art-steps-card.png`、`art-motion-card.png`、`art-motion-phone.png`。下一步核对 #888 最新提交的 CI 和评审，首次查询保存在同目录 `art-ci.json`。

### 2026-12-19 按当轮问题选择呈现参考

- 草稿 #888 `codex/save-discussion-20261219`，上次推送 `c08a984c`，本次实现 `a9c6fa94`，受跟踪文件干净，原 11 个未跟踪项保留。未合并。
- 前端按实际发送的问题组装临时提示。独立问候和明确纯文字要求缩短说明，其他请求保留组件目录。静态图补排版提示，代码步进和物理操作可附短 HTML 范例，长度不足优先舍弃范例。隔离画布提供可选样式，未改权限。模型仍决定最终形式。修正“逐行演示排序速度”误带弹簧以及混合要求“只要文字和图片”误被当作纯文字。
- 离线检查 7 条请求从前端到后端模型输入与会话设置，未写入持久指令。无课程时“晚安”的界面提示从 6058 字符减到 31，普通问题仍为 6058。Ruff、构建、差异检查、前端 381、后端 125 通过。浏览器回归 35 通过，归档 Java 和 Canvas 回放 4 通过，最后补充混合要求后对 1440、390、320px 三种宽度以 1.5 倍像素密度复测 9 通过。手机竖排，小屏需滚动。
- 截图在 `D:/study-agent-validation/astra-20261219/guide-steps-desktop.png` 和 `guide-motion-phone-zoom.png`。测试提供方回传提示中的原样片段，验证了交互和追问草稿。未调用付费模型或做新 ChatGPT 对照，未验证模型能否迁移到新题。下一步核对 #888 最新提交的 CI 和评审，首次查询记录在同目录 `guide-ci.json`。

### 2026-12-19 可运行的 Java 和物理范例

- 草稿 #888 `codex/save-discussion-20261219` 基于 `e057e6c9`，实现 `c7077bb9`。受跟踪文件干净，原 11 个未跟踪项保留，未合并。
- 在更多对话操作中打开交互范例。两份手写 HTML 可单独打开，在应用里按需加载到现有隔离画布。交换 Java 操作顺序或拖动弹簧与曲线后，可将当前观察以中文追加到草稿。无自动发送、无模型调用、无范例进度持久化。未将完整范例注入模型。
- 用 JDK 21.0.7 实际运行两种赋值顺序，打印 2 和 1。独立文件在 240、320、390、1140px 实测输出与物理读数。应用内修复关闭焦点丢失、加载时选项位置移动。Ruff、构建、差异检查及前端单测 438 通过。浏览器初测 52 通过、3 个配置跳过。最终复测桌面和模拟移动端 15 通过、3 个矩阵跳过，另在五种宽度、1.5 倍像素密度下 10 通过。初测 Firefox 会话恢复时曾记录 `WorkspacePersistence.flush` 异常，对应旅程通过，未查明原因。
- 截图在本机 `D:/study-agent-validation/astra-20261219/lesson-java-desk.png`、`lesson-spring-phone.png`。下一步核对 #888 最新提交的 CI 与评审，首次查询保存在同目录 `example-ci.json`。

### 2026-12-19 回答字体、SVG 阅读与 HTML 交互

- 草稿 #888 `codex/save-discussion-20261219` 在 `dc0f244d` 上增加 `410d0cf4`。实现提交后受跟踪文件干净，原 11 项未跟踪内容保留，未合并。
- 界面与呈现提示。正文小标题重新遵循字体预设。SVG 继续只渲染通过检查的静态图片，支持 100%–400% 放大、滚动和键盘退出。明确索取 HTML 源码时显示可复制的代码，交互使用原隔离画布。源码和状态检查按需展开，查看源码保留演示状态。普通围栏不自动执行。
- Ruff、差异检查、构建、前端 438 项通过。浏览器 56 通过、3 项按项目配置跳过，另用 1.5 倍像素密度在 320、390、768、1024、1440px 验证静态图和分步演示共 10 项。复制用测试剪贴板。旧模型生成的对象引用和弹簧振子回放 4 项通过，弹簧画布内既有标注在窄屏上偏小。无新付费调用或新版模型对照。
- 本机 `D:/study-agent-validation/astra-20261219/` 中 `inline-desk.png`、`demo-phone.png` 和 `first-five.html` 为手写二分查找示例，独立 HTML 已验前进、回退和 320px 窄屏。旧生成的截图在 `visual-replay/`。下一步核对 #888 新提交的 CI 和评审，首次查询保存在 `visual-ci.json`。

### 2026-12-19 中间对话、选句追问与角色接话

- 草稿 #888 `codex/save-discussion-20261219` 基于 `dbb0e89a`，本轮从 `4c28f488` 到角色 `16a833c3` 和界面 `1cf79280`。实现提交后受跟踪文件干净，原 11 项未跟踪内容保留。未合并。
- 角色与提示词。早期薄荷盲测中有角色给出了养护建议。明确闲聊时去掉 1911 字符的通用教学指南，保留教学计划、证据和显式讲解要求。仅在单人对话实际保留助手回复后加入对应角色的接话提示，区分改口、补充条件、报喜与换题。未增加模型调用。效果还需真实盲测。
- 界面。头像与名字单列一行，正文通宽，复制、保存、已核验引用置于文末。选中单条回答正文可引用至原草稿，最多 4000 字符，不自动发送。学习状态放入顶栏，修复 WebKit 点击内部按钮失焦导致的提前关闭。
- Ruff、差异检查、构建、后端聚焦 201、前端单测 327、浏览器 77、真实后端 12 项通过。收紧手机间距后重跑构建及 1440、390、320px 两种像素密度 6 项和独立鼠标拖选 1 项。Linux 目标 mypy 基线通过，Windows 原生仍报告 `media_interrupt.py:72` 两项平台属性错误，与原提交对照的 88 条错误无差异。
- 本机 `D:/study-agent-validation/astra-20261219/` 中 `dialogue-before-phone.png`、`dialogue-phone.png`、`dialogue-detail.png`、`drag-quote-desktop.png` 为固定示例实拍，手机为浏览器模拟。未付费，未跑新版模型或 ChatGPT 对照。下一步核对 #888 新提交的 CI 和评审，首次查询存入同目录 `dialogue-ci.json`。

### 2026-12-19 右侧阅读器按需显示工具

- 草稿 #888 `codex/save-discussion-20261219` 基于 `dbb0e89a`，前端增量 `274afb1f...f96fb246`。实现提交后受跟踪文件干净，原 11 项未跟踪文件保留。推送前无评审，未合并。
- 普通短文移除常驻行号、无效翻页和禁用的选段按钮。资料归属与文件名移入标题栏，行号开关和精确跳转放入阅读选项。长文保留当前范围和前后翻段。选段后显示提问操作，网页跟随与整篇摘记入口保留。后台引用仍携带版本及行号。
- 本机 `D:/study-agent-validation/astra-20261219/` 的 `nav-desktop.png` 与 `paper-desk.png` 为同一示例改前和改后，桌面正文可滚动区现高 808px。另见 `paper-phone.png`、`reading-tools-small.png`、`paper-selected.png`。150% 浏览器鼠标拖选第 4 行，原草稿保留，版本和行号进入草稿，未发聊天请求。
- Ruff、构建、差异检查、前端单测 327 通过。浏览器 45、真实后端 4 项通过，最终选段文案修改后在 1440、390、320px 做 6 项复测及独立拖选检查。固定示例和离线模型，无付费或 ChatGPT 动态对照，手机为浏览器模拟。
- 下一步核对 #888 本轮 HEAD 的 CI 和评审。推送后首次查询保存在同目录 `paper-ci.json`。

### 2026-12-19 中文排版、历史列表与开合动效

- 草稿 #888 `codex/save-discussion-20261219` 基于 `dbb0e89a`，本轮实现 `354fcf99...9ea3e43c`。另将摘记验收截图固定在动效结束状态。受跟踪文件在提交后干净，原 11 项未跟踪文件保留。推送前无评审，未合并。
- UI 改进中英混排与换行。历史列表在宽度充足时显示任务图标，日期分组和同名会话摘要分层，悬停操作不再改变标题宽度。折叠按钮触发 190ms 过渡，拖动和键盘调宽保持即时，减少动态效果设置生效。
- 本机 `D:/study-agent-validation/astra-20261219/`，150% 同组示例对照 `nav-{before,motion}-hover.png`，1440×900 桌面图 `nav-desktop.png`，手机 `nav-notes-mobile.png`。侧栏同屏完整显示的示例由 6 条增至 8 条。快速反向切换实测 216→64→216px，草稿保留、横向溢出 0，见 `fold-probe.log`。
- Ruff、差异检查、构建、前端单测 326、浏览器 72、真实后端 8 项通过。真实栈与常规测试共用 5173，首次启动冲突后串行通过。摘记截图最初截在淡入中途，修正取图方式后桌面与手机 2 项复测通过。固定数据和离线模型，未做付费或 ChatGPT 动态对照。
- 下一步核对 #888 新 HEAD 的 CI 和评审，推送后首次 CI 查询存于本机同目录 `nav-ci.json`。

### 2026-12-19 分屏导航与阅读细节

- 草稿 #888 `codex/save-discussion-20261219` 基于 `dbb0e89a`，前端增量 `6b340b2f...400ee5f5`。实现提交后受跟踪文件干净，原 11 项未跟踪文件保留。推送后的 CI 记录见本机 `D:/study-agent-validation/astra-20261219/balanced-ci.json`，待新 HEAD 检查及评审，未合并。
- 左栏可临时折到 64px，恢复原宽度，个人工作区显示服务状态。分屏收起学习状态、减小头像，阅读区改白色内页、浅蓝来源图标和默认 17px 正文。真实栈截图暴露空会话重复显示“伴读对话”、摘记标题被前缀挤掉，已修复并增加回归断言。
- Ruff、差异检查、构建、前端 326 项通过。初测工具区旧单行尺寸断言失败，已区分普通操作与两行个人区。浏览器 47 项通过，最后一次空态与标题调整后相关 37 项复测通过，真实后端上传和摘记恢复 4 项通过。截图同目录 `balanced-{desktop,compact,mobile,notes-desktop,notes-mobile}.png`。使用固定例题及离线模型，未做付费或 ChatGPT 动态对照。
- 外站单标签页实验仅在本机临时浏览器使用隔离测试页验证按需读取、导航撤销、停止清空（同目录 `tab-test.log`）。未装入用户浏览器，未接入此 PR。下一步核对 #888 本次提交的检查和评审反馈。

### 2026-12-19 阅读区与按需跟随

- #888 `codex/save-discussion-20261219`，基于 `dbb0e89a`，本次增量 `d7110356...c4720c4a`。受跟踪文件干净，原 11 项未跟踪文件保留。待推送后新提交 CI 与评审，不合并。
- UI 将整片浅绿改为白纸和浅灰工具栏，字号、目录与切换资料收进阅读选项。已保存网页可开启“跟随阅读”，初始关闭。桌面在发送时才取可见文字，移动端切回对话前取当前屏幕。每次最多 4000 个 UTF-16 单位，关闭阅读、切换资料或手动固定摘录即解除。不会后台跟踪外站。
- Ruff、差异检查、构建、前端 247、浏览器 31、真实后端 4 通过。字号用例初次按整段标签文本查找超时，浏览器树确认为同名下拉框，改用角色定位后通过。验证滚动不发送、发送仅附当前片段和关页后不恢复。固定页面与离线模型，无付费实验，截图在本机 `D:/study-agent-validation/astra-20261219/reader-{desktop,mobile}.png`。
- 下一步单独验证浏览器单标签页授权和撤销，不将站内阅读验收扩大为外站验证。

### 2026-12-19 讨论摘记与网页分屏

- 分支 `codex/save-discussion-20261219` 独立基于 main `dbb0e89a`，实现 `fa12a195`。受跟踪文件干净，保留原 11 个未跟踪项。预算 #887 独立评审，无合并。待本分支草稿评审与精确提交 CI。
- 归属为前端交互。过去网页正文入口藏在证据轨迹里，正文链接默认走外站预览。现在已读网页可直接边读边聊，沿用当前会话与研究记录校验。点击“问这一屏”时本地定位可见文字，选段优先，最多 4000 个 UTF-16 单位，发送前可检查或移除。普通滚动不调模型。已保存网页正文与实时外站不同，不能观察外站滚动、点击或视频画面。
- 已完成回答可预览后另存 Markdown 到已有资料库，按轮次区分用户提问、批注、助手回答及服务端已标引用的网页，不自动写入记忆。保存遵循原资料策略，后续可被检索。支持按标题找回、阅读与继续讨论。刷新会恢复原会话，测试显式新建会话后重新找到摘记，保留原草稿。
- Ruff、构建、前端 247、原文阅读与资料后端 32、浏览器 25、真实后端离线浏览器 6 通过。桌面与手机截图和测试日志位于本机 `D:/study-agent-validation/astra-20261219/`。网页使用固定长文，验证滚动后仅带入中间可见片段。没有付费模型调用或新 ChatGPT 对照，未做合并级全量验收。
- 下一步验证单标签页按需取文，先用离线动态站点检查切页、隐私范围与授权撤销，未授权不读取外站。

### 2026-12-17 阶段切换：剩余 PR 处理与产品体验阶段起点

- **已合并基线**：#879 `c453df0c`、#881 `1e4c3f8a`、#876 `8f1001a0`、#880 `a56ae0fe`（最终 main CI 已验收）；#884 已合并 `1303601e`（基于 `a56ae0fe` 集成后的 Head `8cd40f1b`）。#884 的本地影响集（来源依赖、自主研究、续跑循环、完成/状态块）**118 passed**，Ruff 与 `git diff --check` 通过；合并前后精确提交 CI 以远端 run 为准。
- **#884 定向评审**：新增 `src/tools/research_source_dependence.py` 只对已准入 `web_read` 正文做有界观察（最多 48 条读取、12 条提示；区分 URL/主机计数、相同正文、长段重合、单向/双向链接），文案明确只是观察不是独立性/真实性判决；仅注入 draft review 的现有上下文，不新增模型调用、不改证据准入/预算/硬来源数量。测试 4 项覆盖相同正文、多窗口、长段重合、双向链接、短引用、候选与不可用排除、范围上限；本地合并 main 后通过。
- **#882、#883 处理**：两者不被 #884 覆盖（分别改变研究停滞终止为额外策略复核、以及用信息增量签名替代路线变化签名）；CI 均在 `tests/test_llm_tool_loop_continuation.py` 的 3 项既有研究停止契约测试失败，且分支早于 #876/#880。按基础设施冻结与真实使用驱动阶段原则，已关闭归档并保留远端分支/提交，待真实使用证据证明存在提前停滞问题再评估重启。
- **剩余开放 PR**：仅 #655（A/B/C 能力对照实验草稿，保留）。
- **下一阶段方向**：不再扩大调度/基础设施机制；以 #880 集成后的 `main` 为验证基线，聚焦真实使用体验差距（研究自主性与多源验证、视频/多模态理解、语言人格、UI/交互、本地模型与媒体/浏览器协同）。进入动态验收前必须取得单独付费授权并绑定共享持久预算；在此之前只做离线静态验证与无付费真实读取。未产生付费调用。
- **原交接记录**：以下保留 #876/#880/#881/#846/#877/#878 的完整收口证据。

### 2026-12-17 基础设施收口：#876 已合并，#880 最终集成

- #876 已合并 `8f1001a0`，精确 Head `65da9f92` 的 CI `49832651530` 成功。#880 原 Head `5934ffcb` 的 CI `49833959702` 成功；与 #876 合并后仅本交接文档冲突，业务文件无重叠。保留双方历史记录，重新执行集成 CI 后再合并 #880。
- #880 同步 #879 后的本地交互回归 153 passed；#876 同步 #879 后影响集 129 passed（据本地交接报告）。#881 已合并 `1e4c3f8a`；#846、#877、#878 已关闭归档。未进行付费调用。下一阶段以真实体验和研究质量为主，暂停扩大基础设施改造。

### 2026-12-16 续四：三 PR 收口与最新 main 集成（P0/P1/P2）

- **远程合并**：#881 已合并 `1e4c3f8a`（离线 benchmark 资产），历史 PR #846 已关闭；#879 已合并 `c453df0c`（资源感知延迟调度、完成日志与恢复），取代 #877/#878（随后关闭并归档）。#876、#880 精确提交 CI 均已通过，现各自合并最新 `origin/main`（含 #879）后重新做影响集验证。
- **#876 集成**：分支 `refactor/paid-tool-guard-hermetic-tests-20261216` 合并 `origin/main`（含 `.env.example` 自动合并与 handoff 冲突解决）；保持启动隔离、默认断网、确定性 DNS mock、显式付费 Search/Fetch 授权审计不变，重新跑隔离/付费工具/读取器与 #879 deferred 相关影响集后再推 CI。
- **#880 集成重点**：分支 `refactor/provider-busy-recoverable-20261216` 需与 #879 对 `src/tools/persistent_web_agent.py` 的改动合并，重点验证 `providers_busy` 可恢复文案/状态与异步读取、延迟完成日志、自主研究提示的交互。
- **收尾原则**：本轮基础设施改造冻结；下一阶段以真实使用问题驱动研究质量、视频理解、性能、人格、UI 与本地模型协同，不再开启大规模架构重构。仍不执行任何付费模型/Search/Fetch 调用。

### 2026-12-16 续三：测试启动隔离、默认断网与 Search/Fetch 显式授权审计（P0，离线候选）

- 分支 `refactor/paid-tool-guard-hermetic-tests-20261216`，基线 `main` `b9fa99604cd000801d571fc87dfe5b5c744c4790`（已合入 `origin/main` `fada6935`，含 #875 异步读取集成；#860、#861、#870、#875 已合并）。提交 `6a9d592b`（测试导入隔离/网络护栏）、`81b80cae`（付费 Search/Fetch 授权与审计）、`c5cd119e`（确定性 DNS mock 与环境凭据清理）；PR **#876**（`https://github.com/2002yy/study-agent/pull/876`），exact-head CI 以 PR 最新提交为准。
- **测试启动隔离**：`tests/conftest.py` 在导入任何业务模块前执行 `isolate_test_startup()` 与 `install_network_guard()`；`tests/support/import_isolation.py` 在收集前清除环境中的真实凭据/付费开关/LLM spend/runtime 路径，设置 `STUDY_AGENT_DISABLE_DOTENV=1` 并把 `dotenv.load_dotenv` 替换为测试期 no-op；`src/llm_client._load_project_dotenv()` 识别该开关（正常应用启动仍加载 `.env`）。不再只依赖测试执行期 autouse fixture 清理。
- **#876 CI 修复（16 项失败）**：失败根因是 reader 测试依赖真实域名解析而被新 DNS 护栏拦截；新增 `tests/support/dns.py` 在 `test_raw_content_read`、`test_read_size_policy`、`test_read_deadline`、`test_lookup_tier_qualification` 中确定性 mock 公共 DNS 解析，**未放宽网络护栏或生产 URL 安全校验**。合并 #875 后本地 deferred/autonomous/recovery 相关 **84 passed**；API auth **6 passed**；修复后完整影响集（26 文件）**384 passed**。
- **默认禁止外网**：`tests/support/network_guard.py` 包装 `socket.socket.connect/connect_ex`、`socket.create_connection`、`socket.getaddrinfo`；非回环主机/IP/DNS 在创建外部连接前抛 `OutboundNetworkBlocked`；localhost、127/8、::1 及 IPv4-mapped loopback 放行供本地测试服务使用；显式 `STUDY_AGENT_ALLOW_TEST_NETWORK=1` 才允许外网且每测试前清空。
- **付费 Search/Fetch 授权与调用记录**：新增 `src/web/paid_tool_guard.py`；调用除原有 enabled/key/MAX_REQUESTS 外还必须提供非空可打印 `WEB_DEEPSEEK_{SEARCH,FETCH}_AUTHORIZATION_ID`；每次允许的调用在发网络前向追加式 JSONL `WEB_PAID_TOOL_AUDIT_LOG`（默认 runtime DB 同目录 `paid_tool_calls.jsonl`，测试期指向 tmp）写 `admitted`，结束后写 `completed`（call_id、authorization_id、kind、request_digest、cap 状态、outcome、duration），不含 API key、query 原文或完整 URL；审计日志不可写时以 `audit_log_unavailable` 在发网络前拒绝且不占用 cap。更新 `.env.example` 与 `DEEPSEEK_WEB_TOOLS_INTEGRATION_20261117.md`。
- **验证**：`test_test_isolation` + `test_deepseek_web_tools` **24 passed**；隔离/网络/网关/浏览器/HTTP/读取器/studyctl/spend/API 影响集（22 文件）**319 passed**；`test_original_reading` + `test_python_isolation` **13 passed, 6 skipped**；改动文件 Ruff 与 `git diff --check` 通过；改动文件 focused mypy 无新增错误。全量 mypy 本地因 main 既有 Windows-only `media_interrupt.py`（`SIGKILL`/`killpg`）报 2 项平台差异，非本批文件。无 L3、无付费调用。
- **#862 审查**：当前 main 已包含 `b7caf359` 的浏览器独立候选保留逻辑（fast 优先、满额时保留最多约 1/3 独立浏览器候选，仅显式双通道路径）及回归 `test_full_fast_channel_preserves_distinct_browser_candidate`；#862 其余提供方准入/诊断与已合入 #861 重复且分支冲突，不建议整体合并。本批未改 #862。
- **未做/下一片**：`provider_busy` 目前仍是单次调用内短暂等待后跳过并返回 `providers_busy` 诊断，模型尚无“稍后重试/换提供方/换检索方式”的显式临时资源信号，留待搜索调度后续切片；P1 异步读取集成 #875 已合并 `fada6935`，待关闭重复历史 PR #871–874；#846 的 benchmark 资产与无付费调度性能基线待后续。原有未跟踪文件保持未动。

### 2026-12-16 临时资源竞争：provider_busy 可恢复状态（P1，已合并 main 重新验证）

- 分支 `refactor/provider-busy-recoverable-20261216`，基线 `main` `fada6935950360d43f45e3a5887c3660122768ee`（含 #875 异步读取集成）；提交 `9948fecb`；PR **#880**（`https://github.com/2002yy/study-agent/pull/880`），已并入最新 `origin/main`（含 #879），exact-head CI 以合并后提交为准。
- `GeneralWebGateway.search_exact` / `search_detailed` 在无结果且观察到 `provider_busy` 时返回 `recoverable: true` 与 `recovery_hint`；不再把提供方暂时繁忙等同于普通空结果或永久失败。
- 研究进度块把对应查询显示为 `-> busy` 并增加 `search_busy` 说明；`research_completion_gap` 使用可恢复资源竞争文案，明确可选稍后重试、换提供方/站点或换查询/路线；自主研究提示与 `web_search` 工具说明同步解释 `recoverable=true / providers_busy`。不加入固定次数自动重试；现有搜索配额与墙钟仍只作上界。
- **验证**：定向搜索/状态/完成/自主提示测试 **66 passed**；改动文件 Ruff 与 `git diff --check` 通过；无付费调用、无真实外网请求。
- **关联收口**：已合并的 #875（`fada6935`）取代异步读取历史 PR #871–874，已关闭这些重复历史 PR；#862 已由 #861/#863 取代并关闭。PR #876 的 16 项 DNS 相关失败已在分支补齐确定性 DNS mock（不放宽网络护栏）并清理环境凭据，exact-head CI 以 #876 为准。
- **下一片**：已并入 #881 合并收口；随后进入研究质量与异步执行效率验收。

### 2026-12-16 历史资产收口：迁移 #846 离线 benchmark 资产（P2，已合并）

- 分支 `chore/migrate-offline-search-benchmarks-20261216`，基线 `main` `fada6935950360d43f45e3a5887c3660122768ee`；提交 `db5b5c80`；PR **#881**（`https://github.com/2002yy/study-agent/pull/881`）。
- 从 #846 只迁移仍有价值的离线资产：`tools/benchmark_tool_dispatch.py`（适配当前 dispatcher 的 `copy_context` 依赖）、`tools/research_benchmark_pairs.py`、`docs/research_quality/R63P6_DISPATCH_BENCHMARK.md`（明确标注历史基准、不衡量当前 main）及对应测试；不恢复旧调度实现。
- 旧 paid live research runner/资格协议固定于旧提交且需付费执行，本批不迁移；相关历史 PR #862、#871–874 已关闭，异步读取集成 #875 已合并 `fada6935`。
- **验证**：`test_benchmark_tool_dispatch` + `test_research_benchmark_pairs` **6 passed**；离线 loopback smoke `--repeats 1` 每 trial 16/16 valid；改动文件 Ruff 与 `git diff --check` 通过；无付费调用、无外网请求。
- **下一片**：已并入 #881 合并收口；随后进入研究质量与异步执行效率验收。

### 2026-12-16 续二：交付 PR #860、ASR 单点、健康诊断与语义验收边界（P1/P2）

- **远程交付**：#858 已合并 `f2607d41`；#859 retarget 到 `main` 后合并 `bed28b8d`。Skill 两个提交 `6f02a45`、`ecc0782` 已推送到 `2002yy/z-skills` `fork/main`，本地原有 11 个已修改文件与 5 个未跟踪文件仍未提交、未动。Study Agent 分支 `refactor/video-skill-media-execution-20261216` 已合入 `origin/main`（`bed28b8d`），提交 ASR 单点/健康诊断 `7cf7d149`、合并提交 `ee2a0565`，推送并创建 PR **#860**（`https://github.com/2002yy/study-agent/pull/860`）。首次 CI 查询 run `49747704718` head `ee2a0565` 进行中，未轮询。
- **P1 ASR 单点**：`video_skill.asr_transcript()` 接管 SenseVoice 运行时、参数、结果解析与时间平移；`video_read._transcribe_media` 只保留共享计算槽预算后转调，删除 `video_read._run`。`src` 已无直接 yt-dlp/FFmpeg 调用。
- **P2 `/health`**：新增脱敏 `video_skill` 能力字段（不暴露本机路径），前端类型同步；`test_api` 新增覆盖。
- **P1 人工字幕 / YouTube / 语义验收**：
  - YouTube `aircAruvnKk` 真实 metadata 40 秒超时，直接连接 `www.youtube.com:443` `ConnectTimeout`，无代理；阻塞于网络。
  - Bilibili 热门 30 条 + 5 条搜索候选公开 `x/player/v2` 均无字幕轨；Skill 文档确认公开元数据无独立字幕轨/需登录态；未用 cookie、未绕过。
  - 语义验收未执行：本机无本地视觉服务配置，未获付费模型调用授权；验收场景、自主行为判据与阻塞记录在 [VIDEO_RESEARCH_SEMANTIC_ACCEPTANCE_20261216.md](research_quality/VIDEO_RESEARCH_SEMANTIC_ACCEPTANCE_20261216.md)。没有把确定性编排测试当作语义验收。
- **验证**：`test_video_skill`、`test_video_read`、`test_video_frames`、`test_audio_read`、`test_media_cache_concurrency`、`test_media_resource_admission`、`test_research_visual_acceptance`、`test_api`、`test_api_auth_required` → **129 passed**；Ruff 通过；无 L3、无付费调用。历史 Skill 测试 16/8、三文件 42 passed 保留有效。
- **#846 复审**：`6291e767` + `73a078c8` 的搜索提供方并发准入与 browser lane 单槽/提前取消/诊断在当前 main 仍无对应实现，具有独立价值；R63P6 benchmark 资产依赖旧架构需另审。建议从当前 main 新建小分支只迁移这两笔并发改动，不合并旧分支。本批未改 #846。
- **下一片**：取得明确模型与预算授权后，先用人物采访 + 一个动作教学视频执行真实语义验收；YouTube/人工字幕真实路径需网络或登录态安排；PR #860 等待 exact-head CI 结果。

### 2026-12-16 续：保存重构、合并 #858/#859、OCR 接口与真实视频验收（P2，离线候选）

- **分支与提交**：Study Agent 分支 `refactor/video-skill-media-execution-20261216`，基线 `main`/`origin/main` = `18f7764d`。`b6a1186a` 第一轮执行层收回；`af4240de` 合并 `origin/chatgpt/research-acceptance-media-20261216`（含 #858、#859）；`12af6e06` 接口版本检测、OCR 独立 JSON 入口、#859 测试适配层迁移。原有未跟踪文件未动。Skill 仓库 `main` 提交 `6f02a45`、`ecc0782`（仅本批新增/修改 4 文件）；原有 11 个已修改和 5 个未跟踪文件保持未提交；部署副本对应脚本/测试哈希一致。
- **远程兼容**：#858 批次完成判定与验收测试进入分支并通过；#859 语音/OCR 独立失败语义完整保留（`speech_error`、`allow_ocr_only`、空语音不拼接 `[语音转写]`），其测试从已移除的 `video_read._run` 边界改为 mock `video_skill.metadata`，避免绕过适配层/触网。
- **新增能力**：Skill `clip_media.py` 增加 `describe`（`clip-media/1` v1，列出 6 个操作）与 `ocr` 独立 JSON 操作，脱离 `--mock-analysis --skip-transcribe`；适配层 `media_skill_status` 启动/调用前探测并显式报 `video_skill_unavailable`/`video_skill_incompatible`（含 `missing_operations`，无旧实现回退），`src/api/app.py` lifespan 记录 warning。`asr_sensevoice.py` 识别 canonical 16k mono wav 并跳过二次 FFmpeg 提取（`audio_extracted` 统计）。
- **真实无付费验收**：BV1Va4y167wd 30 秒窗口：`read_video` 18.1 秒成功，SenseVoice 2 段 187 字 + RapidOCR 10 段、完整性 11/11；`read_frames` overview 2 帧 640×361 与 detail 裁剪 1 帧 960×540 均成功；裁剪 wav 交 ASR 真实返回 `audio_extracted: false`。证据在 `D:/study-agent-validation/video-skill-acceptance-20261216/`（`video-read-report.json`、`frames-report.json`、`frames/`）。未调用付费模型。
- **验证**：Skill 新/改测试 `test_clip_media.py` 16 + `test_asr_sensevoice.py` 8；三文件合集 42 passed。Study Agent 影响集（含 `test_video_skill`、`test_video_read`、`test_video_frames`、`test_audio_read`、`test_media_cache_concurrency`、`test_media_resource_admission`、`test_research_visual_acceptance`、`test_research_video_timeline`、`test_read_budget`、`test_tool_gateway_read_codes`、`test_browse_read`）**124 passed**；Ruff 通过；无 L3。详见 [VIDEO_SKILL_AUDIT_20261216.md](research_quality/VIDEO_SKILL_AUDIT_20261216.md)。
- **去重核查**：`src` 已无直接 yt-dlp/FFmpeg 调用；#858/#859 未新增媒体执行代码；唯一剩余直接 Skill 脚本调用为 `video_read._transcribe_media` 调 `asr_sensevoice.py`（适配层封装，非重复实现）。下一片：可选把 ASR 调用并入 `video_skill` 单点；再补一条带人工字幕视频的无付费验收；按需把接口诊断加入 `/health`。

### 2026-12-16 本地 Video Study Skill 审计与媒体执行层收回（P2，离线候选）

- **基线**：`origin/main` = `18f7764d3318d726eb1dd54965562fc00fee4bb4`；本地 `main` 已快进到该提交。工作区保留原有未跟踪文件，新增本批未提交改动，未 push、未建 PR。
- **审计结论**：本地 `video-study` Skill 实际只接受本地视频文件；URL 下载被文档明确交给 `z-video-downloader`（整段/播放列表，非限时分段 JSON）。Skill 已有 ASR、OCR、均匀抽帧/联系表/裁剪页面区，但没有跨运行媒体缓存；Study Agent 的读取结果缓存携带 `max_chars/scope/OCR 升级` 等证据语义，留在适配层。证据时间线/自主调查本来就不是媒体执行，保留在 Study Agent。详见 [VIDEO_SKILL_AUDIT_20261216.md](research_quality/VIDEO_SKILL_AUDIT_20261216.md)。
- **改动**：在本地 Skill 规范副本与部署副本新增 `scripts/clip_media.py`（`metadata/subtitles/download/frames/trim-audio` JSON 协议）和 `tests/test_clip_media.py`；Study Agent `video_skill.py` 成为统一适配入口，`video_read.py` 删除 yt-dlp 直接调用，`video_frames.py` 删除采样分组/裁剪/FFmpeg 实现，`audio_read.py` 删除 FFmpeg 裁剪。规范 Skill 仓库原有未提交改动与部署副本 5 个漂移文件未触碰（`win_ocr.ps1` 部署副本较新，其余 4 个规范副本较新），未运行全量同步。
- **验证**：Skill 新测试 `14 passed`；Study Agent 影响集（`test_video_skill/test_video_read/test_video_frames/test_media_cache_concurrency/test_media_resource_admission/test_audio_read/test_research_video_timeline/test_read_budget/test_tool_gateway_read_codes/test_browse_read`）`114 passed`；Ruff 通过；`git diff --check` 无空白错误。未做真实 Bilibili 联网验收，未跑 L3，无付费调用。
- **已知限制 / 下一片**：OCR 仍通过 `video_study.py --mock-analysis --skip-transcribe --ocr-subtitles` prep 入口；`asr_sensevoice.py` 仍会对已裁剪 wav 再提取一次音频；真实视频链路验收未跑。下一片优先用一条公开短 Bilibili 视频做无付费真实链路验收，再补 OCR 专用 JSON 入口。

### 2026-12-16 搜索调度层：提供方并发准入与浏览器单槽（P1/P2，离线候选）

- 分支 `refactor/search-scheduling-admission-20261216`，基线 `main` `bed28b8d61c26698346262154e3126724ddb15ff`；与媒体重构 PR #860 分支解耦，未改媒体执行层。旧 R63P6 benchmark 资产未迁移，#846 分支保持未动。
- 从 #846 迁移搜索调度与诊断：新增 `src/web/search_admission.py`，`HttpAdmission` 支持按 host/provider 独立上限；通用搜索提供方默认全局 8，单提供方按服务分别配置（SearXNG 4、Bing RSS 3、DuckDuckGo HTML 1、DeepSeek Search 4），均可用环境变量调整（`WEB_SEARCH_GLOBAL_MAX_CALLS`、`WEB_SEARCH_<PROVIDER>_MAX_CALLS`）；忙等 0.25 秒后跳过并记录 `provider_busy`，保留回退、空响应与预算耗尽诊断。浏览器 `browse`/`browse_sites` 不重复占用该准入。
- 浏览器可选 lane 使用进程级单槽，忙时返回 `browser_lane_busy`（exact/detailed 可见），异常与超时使用 `cancel_futures`/future 完成回调释放槽位；引擎来源标签按实际配置引擎记录。**已按用户意见移除“fast 结果填满 limit 即取消浏览器 lane”**：普通结果数量不代表证据质量，lane 不再仅因结果数提前取消。
- **验证事故**：首次本地影响集运行时，收集阶段 `src/llm_client.py` 的 `load_dotenv()` 读入仓库 `.env`（`WEB_DEEPSEEK_SEARCH_ENABLED=true`、cap=20），使未 mock 的 `test_browse_search` 两个用例实际返回 DeepSeek Search 结果（至少 1 次成功付费 Search 请求；进程 cap 20，无持久账本，确切次数未知）。本批未获付费授权，这是本地测试环境隔离缺陷导致的事故；未改 `.env`。已在 `tests/conftest.py` 的 autouse hermetic fixture 清理搜索/抓取开关、API key 与 `LLM_SPEND_*` 环境变量，防止 `.env` 让测试发起付费/外网调用；相关 67 项测试（browse + llm loop + web tool agent + query normalizer）复跑通过。
- 验证：Ruff、`git diff --check`、mypy 基线门禁（current=86, baseline=125, resolved=39）通过；本地离线影响集：25 文件 406 项通过 + `test_deepseek_web_tools.py` 12 项通过（该文件因本机有 `browse` CLI，按既有离线方式用 `WEB_BROWSE_READ_ENABLED=0` 运行；不影响 CI 语义）。无 L3；远端 CI 以 PR 准确提交为准。
- 交付：已推送独立分支并创建 PR **#861**（`https://github.com/2002yy/study-agent/pull/861`）；代码提交 `ebcd25a3`（测试环境隔离）、`7611df5f`（搜索调度）。本交接记录为后续文档提交；exact-head CI 以 PR 最新提交为准。搜索调度层与媒体重构层分别评审。

### 2026-12-15 社区搜索访问状态保真（P2，离线候选）

- 基线 `be1d9c1`。主动补查社区复用站内浏览器，但只有显式指定平台保留
  `login_required` / `human_action_required`；主动路径将两者误报为
  `provider_error`。现在两条路径保留同一原因；零结果仍是 `no_results`。
  不改变是否走浏览器、原有回退、权限、预算或证据门禁。
- `priority=P2`、`loop=static`、`owner=retrieval/gateway`、
  `dynamic_evidence=not_run`、`budget_authorization=unchanged`、
  `decision=engineering-only`。旧版对照 2 失败、4 通过；修后影响集 186 通过，
  Ruff 和差异检查通过；同一代码补丁在 #846 `418c918` 的 6 个访问状态用例也通过。
  草稿候选；远端 CI 以 PR 的准确提交为准。
- 此切片只修复访问状态，并不证明模型会自主决定站内搜索。社区专项下一步：
  在独立授权的原预算内，用不点名站点的真实题做盲测。区分未选择社区、访问受阻、
  已搜索但未读到原帖、有合格正文但未在回答中使用；记录实际停止原因，不用搜索次数代替证据质量。

### 2026-12-14 工作区、用量与角色表达（P2，PR #847 增量）

- **正式将角色沟通与思考视角列为产品主线**，与视觉交互和研究能力并行。分支 `codex/astra-experience-20261214`，main 基线 `741201d65c71e28f00fd1923837d712506091ae6`，前一版 `daf9047e9b9b643a49603daabab8ae362df6b5c5`。计费观测 `12fc63cd`，工作区 `d42f14d4211bb2f848de435d08955528733e6f89`，角色 `7c8d670d7a6faf1a06f4d39047189991417ce1a1`。提交后跟踪文件干净，29 个原有未跟踪文件不动。草稿未合并，最终交接提交与 CI 见 PR 和本机 D:/study-agent-validation/astra-20261213/polish-ci.json。
- **费用**。上限与预留曾占据费用显示，后者包含保守的字符上界、最大输出和重试。现在单独汇总本次服务已观察到的模型响应，直接 DeepSeek 按模型、输入命中/未命中与输出、北京时间峰谷和已发布的 2026–2027 假期估算。未覆盖的响应不当成零元。重启清空进程统计，历史不会自动回填，非完整账单。未改预留、结算或放行。价格见 [官方说明](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)。本地 pricing-replay.py 按回答和研究各计一次，三轮分别有 48/49、45/45、28/28 份用量对应预留，估算 0.455787、0.544121、0.220699 元。第一轮缺一份，不能据此推断账户总额。
- **工作区**。统一站点、侧栏、欢迎页标志，历史标题保留手动名称、简化自动前缀和视频链接，同名增加预览。输入区拖放复用会话上传和可读选择，搜索显式显示联网。个人工作区折叠限额、Esc 与外部点击关闭。修复手机菜单落在视口外。Edge 回放历史回答，将 28 份旧用量的重算汇总作为展示样本，截图 polish-*.png。没有用测试数据填充生产界面。
- **角色**。原有单聊、模式、教学编译几处将角色限于语气。四个角色文件新增讨论视角，按现有模式、教学动作、资料和用户问题挑选提示，放在上下文之后，不恢复旧教学流程，不增加改写调用。共同遵守证据、格式、隐私和教学计划。继续只用获准提供的历史与记忆，未扩展持久记忆写入。单聊和策略服务共用消息构造，引用约束保留。未替换独立的研究规划器、群聊或程序化兜底。
- **独立角色实验**。新授权 10 元分配 Flash 8.5、Pro 1.5 元，两个独立上限共 140 笔预留 7.799493 元，模型用量估算约 0.183060 元，不占旧研究额度。role-trial.py 等本机脚本直接使用项目消息构造和受限模型客户端，每组匿名打乱后先猜再对照。Flash 四人五题从 13/20 到 13/20 再到 16/20，带教学计划的新题 17/20，研究题仅 1/4。针对虚构薄荷症状和把 90 分钟放宽为一两小时的错误，补充事实边界，重测两套闲聊与资料题 16/16 可辨认。仍有猜测车厢环境的回复。四组十轮对话、同题 Pro 项目各辨认 4/4，其中一组没复述半小时限制。均为单人四选一小样本，不能推出稳定准确率。非真实联网盲测，研究题固定材料，未新跑 ChatGPT。Study-Agent-Blind-Test.html 本地离线 17 组，长对话与 Pro 在末次局部修正前完成。
- **验证**。前端 tsc、728 项单测、51 项浏览器专项通过。计费与邻近测试 157 项，teaching_voice 加研究/记忆 334 项，最后局部提示修正后 114 项通过。Ruff（src/tests/tools）、mypy 基线 86/125、差异检查通过。未跑 L3。临时浏览器后端已关闭。**下一片**用 E03 蔚蓝 19.80–20.52 秒同一证据窗口检查连续帧，再把相同来源用于研究口吻对照。独立验证动作与结论，避免凭口吻掩盖证据不足。

### 2026-12-15 一手证据缺口定向补查（P2，离线候选）

- 基线 `be1d9c1`；与社区访问状态修复分开。自主研究提示要求按问题选择来源，
  手册和通用结果能回答时不加搜索；需要现场数据、真实项目证据时可主动找原帖。
- 中途已有可读正文但模型拟结束并明确承认未取得所需的一手材料时，若尚未尝试
  针对性社区检索，在现有预算内给一次补查建议。优先已有原帖候选或合规的
  `site_key`；不放宽用户来源范围、权限、配额或证据门禁，不自动开浏览器。
- 旧版离线重放在第 3 次响应结束，只读了说明；新版脚本模型走定向搜索、读取原帖，
  新正文进入回答上下文。已覆盖官方限定、预算不足、已经走过社区、模型拒绝补查。
  定向 115 项，Ruff 与差异检查通过；两项补丁叠在 #846 上的邻近用例 76 项通过。
  未跑全量回归；远端 CI 以 PR 的准确提交为准。
- `priority=P2`、`loop=static`、`owner=orchestration`、`dynamic_evidence=not_run`、
  `budget_authorization=unchanged`、`decision=engineering-only`。下一步用未点名站点
  的真实题，按现有上限观察模型能否主动选择相关社区、读到原帖并在回答里使用；
  离线脚本不能证明真实选站质量。

### 2026-12-14 连续研究与个人工作区（E01、UI，草稿 PR #847）

- 分支 `codex/astra-experience-20261214`，基线 main `741201d65c71e28f00fd1923837d712506091ae6`。增量自 `4b87d9f3de11473d63aa97b5341a2d978c1ac6ac`，研究修复 `2809016cc0a8a30b7ac3d8565c02874070fa6574`，产品提交 `66e64ac51bec0b9f0d7cf34d320323cd10da7ac2`。跟踪文件已清，原有未跟踪文件保留。交接提交与新 CI 以 PR、D:/study-agent-validation/astra-20261213/e01-ci.json 为准。未合并。
- 旧 CI 49259169741 的四处失败属于 UI 定位。资料仍在折叠的研究过程内，桌面和手机改为验证初始折叠、主动展开、原链接及刷新恢复。另有独立的连续性问题，旧样本研究已结束但回答仍为 streaming 且为空。现在排队发送前核对关联的上一轮状态，尚在写入、未知或查询失败时保留问题。旧队列没有关联 ID 时仍走兼容流程。未证明历史空回答可以自动修复。
- 普通会话显示话题和可得的模型、联网信息，保留实际学习任务的状态入口。图表外框、选点差额、明确的短假设和当前会话分别轻着色，表格去竖线。个人工作区打开时刷新服务和预算快照，复用只读汇总，不改预算扣减或结算。后续 [OpenCode 精修说明](../design-demos/experience-20261101/opencode-polish-20261214.md)。
- 通过 tsc、前端 725 项、桌面和手机体验浏览器 26 项、真实栈 deep journey 4 项、学习资料复核与刷新 4 项、设置与鉴权 11 项、Ruff（src/tests/tools）、mypy 基线和差异检查。未做 L3。Edge 回看真实会话，1280/390/320 宽均无页面横向溢出。证据目录同上，personal.png、ui-live-*.png、review.db、cost.db 保留在本地，临时验证服务已关闭。
- 追加 10 元的独立实验 astra-20261214-review 有 28 次预留、6.032161 元、余 3.967839 元。无服务商实际结算凭据，未动前两轮额度。浏览器调用 DeepSeek Flash 8 轮均保存完成。第 15 题加条件后自行选双线图，90% 处 122.4 与 111.6 元，差额 +10.8 元。Cherry Studio 主问题与排队追问分别保存 3369、2029 字符，复用了 Linux.do 链接，V2EX 镜像真实性未独立核实。新增发送保护后再测访谈与排队追问均保存。本轮未新跑 ChatGPT 同题对照。
- 视频访谈一次拿到 OCR 和转写，缩小窗口后只拿到转写。蔚蓝 BV1DitxeHEhs 第 8 分 P 的 19.80–20.52 秒未取得连续画面，回答明确无法确认动作。**下一片只做 E03 的这个短窗口**，先独立标记画面可见变化，再验证模型能否取得同一时间段的连续证据，保留取帧失败对照。E02 社区原帖核实与 E08 工具发现仍待后续。

### 2026-12-14 截图对照后的回答交互（P2，UI 与模型提示，静态验证）

- 草稿 PR #847，分支 `codex/astra-experience-20261214`，已合入 main `741201d65c71e28f00fd1923837d712506091ae6`。本次增量 `351171ab65406bcb877b7d75f7b7334943953b27...48a339d60b1376ba5fc0d206ce6b7ab333e769b5`，跟踪文件干净，保留已有未跟踪样本。旧版 PR 运行 49249021510 不能代表新提交。推送后的 CI 记录见 PR 与本地证据目录 review-ui-ci.json。
- 第 15 题旧回答只有一条曲线，输入区常驻重复按钮。现将搜索改为单键切换、字号与导出收入顶部更多菜单。双线比较逐点校验，悬停预览、选点追问、复制和大图共享数据。Markdown 表格可排序、符合条件的数值列可绘图。图片可放大，媒体文件按 URL 确认后加载，带时间点追问。普通视频网页不当成文件播放。
- 前端 117 文件 722 项、tsc、桌面及移动端 36 项 Playwright 通过。修复窄屏末端裁切、重绘丢失图片弹窗和跳转失败无反馈。Edge 用本地 WebM 回放并跳至 0.40 秒，浏览器测试使用支持 Range 的 WAV 样本。Ruff 跟踪的 849 个 Python 文件通过，仓库根目录直接检查另有 7 个原有未跟踪脚本报错，未改。未运行 L3。
- D:/study-agent-validation/astra-20261213/ 下 new.cjs 将两轮旧数据按标签配对，new1280.png、new390.png、menu320.png 为界面回放。没有新增费用或动态复测，尚不能确认 DeepSeek 自主选对组件。媒体播放不代表理解，外站还受 CORS、格式与分段读取限制。
- 下一步仅回放第 6 题研究终态与排队发送交界。随后按任务选择视频证据，与 Astra 独立观察对照，再针对可复现缺口提出计算、制图、文档和媒体工具接入建议。

### 2026-12-14 真实网页对照与回答交互（P1/P2，未验收）

- 本地 `codex/astra-experience-20261214` 从 main `d20fa103a11f0f3375b83d1bac1f757c3351bdd5` 切出。路由与视频 `471ff906`，准备期断流 `31b98769`，回答交互 `9234cccf`。跟踪文件干净，保留原有未跟踪样本。未 push、未建 PR、无 CI。
- 真实 Study Agent / ChatGPT 各提交 20 道主问题，5 组计划追问，Study Agent 未完整跑通全部追问。多轮之间改过代码，不能当作同一 SHA 的成功率。D:/study-agent-validation/astra-20261213/ 下 comparison.html 对照原文，tasks.json、runtime.db、round2.db、cost.db 留本地，禁止提交会话及原始诊断。两个实验分别预留 11.950059/12 与 9.881100/10 元，非账单，未清账。未授权进一步费用。
- 搜索按钮原先被判 quick_answer。蔚蓝题修后 13 次读取但无最终答案。Cherry Studio 复测 14 次读取，上一轮仍 streaming 时手动发送排队问题失败。Godot 9 次读取后 interrupted。离线复现了准备期取消遗留占用并修复，不能据此断定三例根因相同。自主研究仅能暂存，不能中途改方向。SQLite 和费用题能跟随新假设，但前者追问无新读取。
- 视觉证据仍有边界。雷军访谈 BV1LT421r7vn 可核对 OCR 与转写。纯标点缓存不再作为有效语音，下载器 stderr 不再透传。蔚蓝 BV1DitxeHEhs 第 8 分 P 浏览器见 19.80/20.52 秒画面，模型端未读到连续帧。现有 motion_probe.py 可按时间窗抽帧，尚未接入受预算控制的视觉理解。
- 回答按目的选文字、原图、静态 SVG、位置、数列或可操作模拟。保留外部资源加载确认，来源侧栏沙箱不保证任意网站可嵌入。技术警告与摘录折叠，字号可调，代码浅底。图表选点、地图选起点和缺脚本模拟器可生成下一轮草稿。未实现通用自动工具发现。已有 deterministic_compute 可处理统计；isolated_python 本机探测不可用，禁止回退宿主机。文档题需受控 DOCX 导出及回读验证，地点题需有路线证据才能比较路程。
- Ruff、diff 检查、mypy 基线 86/125 通过。后端按影响分组 114、45、73 项通过，前端 25 文件 220 项及 tsc 通过。Edge 在 320/390/1280 宽度测排版及模拟网页预览，core.cjs 回放第 15、17、18、20 题真实回答。未运行 L3，未对最终提示做付费模型验收。
- 下一步唯一切分：用第 6 题本地证据回放长研究结束与排队发送的交界，验证上一轮确实保存终态且释放会话后才能发送，再对照追问是否复用来源。真实模型复测需新授权。

### 2026-12-06 研究工作上下文压缩保真度（P2）

- **问题**：压缩后的旧工具结果只保留 `ok/url/title/method/chars/error` 等字段，丢失
  `source_id` / `read_id` / `kind` / `read_usable` / `answer_eligible` 与页完整度；
  后续轮次无法复用引用身份，也可能把视频、音频或 PDF 读取当成普通网页。
- **修订**：`_SUMMARY_KEYS` 增加身份、可用性与完整度字段；目录读取保留前 5 个
  `entries` 与 `entries_total`，检索结果继续保留前 5 个 URL 与总数；即使进入
  “只留元数据”的第二趟压缩，`source_id` 等身份字段仍保留。
- 删除从未被使用的 `COMPRESSED_NOTE` 常量，避免死契约。
- **测试**：`test_tool_loop_working_context.py` 新增 2 项并强化 metadata-only 用例；
  定向 **87 passed**；Ruff 干净；mypy **110/125**（新增 0）；无付费调用。
- `priority=P2`、`loop=static`、`owner=research/context`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=working_context_identity_fidelity`.

### 2026-12-06 PDF 第二解析路径（P1）

- **根因**：PDF 只有 pypdf plain 一趟解析，失败或空页直接归为 `pdf_unreadable`；既不能恢复，
  也分不清“扫描件没有文本层”“文件损坏”“加密”还是“解析器缺依赖”。
- **第二解析**：新增 `raw_content.extract_pdf_text`。plain 解析不足 200 字或出现页级异常时，
  只对未产出文本的页用 layout 模式重试一次；两趟共用同一个 deadline，预算耗尽就停止，
  不会在恢复阶段超时。
- **正文完整度**：结果携带 `total_pages` / `pages_with_text` / `pages_failed` / `pages_empty` /
  `truncated`；正文头写 `extracted N/limit`、失败页数、无文本层页数与 max_pages 截断。
- **错误归因**：`pdf_invalid` / `pdf_encrypted` / `pdf_no_pages` / `pdf_no_text_layer` /
  `pdf_parse_error` / `pdf_parse_timeout` / `pdf_parser_unavailable`；`pdf_text` 保留为兼容包装。
- `ArticleReadResult` 与 `web_read` 响应新增 `content_truncated` / `page_count` /
  `pages_with_text`，缓存命中同样保留；`tool_gateway` 映射新的 error code。
- **验证**：读取相关定向 **128 passed**（新增 7 项：layout 恢复、空页恢复、共享 deadline、
  错误归因、页级异常、页数截断、缓存完整度）；4 份真实 PDF 夹具解析正常；
  Ruff 干净；mypy **110/125**（新增 0）；无付费调用。
- `priority=P1`、`loop=static`、`owner=research/read+pdf`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=pdf_second_parse_path`.

### 2026-12-01 研究状态与完成判定统一到读取语义（P1）

- `build_research_state` 与 `research_completion_gap` 不再用 `ok is True` 判断“读到可用正文”，
  统一改用 `classify_read_outcome`：失败、空正文、JS/反爬壳页、显式不合格才算不可用。
- 模型状态块新增 `read_unusable: <domain> (<reason>)`；短正文仍列在 `read_ok` 并标 `(short)`；
  已尝试但失败的 URL 不再重复出现在 `seen_unread`。
- 完成判定：空正文/壳页要求继续（`extraction failure`），短正文仍可正常结束；
  有未读候选时提示改读候选。原先按 `ok` 收集后判断 blocked shapes 的死分支已删除。
- 测试：`test_research_state_block.py`、`test_research_completion.py` 新增 6 项；
  定向 **155 passed**（23 + 132）；Ruff 干净；mypy **110/125**（新增 0）；无付费调用。
- `priority=P1`、`loop=static`、`owner=research/state+completion`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=model_side_read_semantics_unified`.

### 2026-12-01 研究观测：导出结构审计工具（只读、与运行时同口径）

- 新增 `tools/audit_research_run.py`：读一份 run export，汇总搜索/site_key、读取
  失败/不可用/可用/短正文、来源状态、警告分类、用量与未完成任务；`--json` 输出结构化结果。
  不联网、不调模型、不读写账本，也不是门禁。
- 判定直接调用共享的 `classify_read_outcome`：`attempts = failed + unusable + usable`；
  `short` 是 `usable` 子集，`empty` 是 `unusable` 子集；`body_chars` 是返回正文总量。
- 用真实旧导出与真实自主引擎导出各验证一次：旧导出 22 次读取中 6 条短正文；
  自主导出 `web_lookup_014cb7...` 为 2 次可用短读取、0 失败。审计工具能消费两种结构。
- 测试 `tests/test_audit_research_run.py` **5 passed**。
- `priority=P1`、`loop=static`、`owner=research/observation`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=research_run_audit_tool_shared_semantics`.

### 2026-12-01 读取语义修订（P0）：短正文不再因长度失去证据资格

- **真实栈根因**：`real_stack_research_test_server` 的模拟正文约 100 字，低于 800 字阈值；
  2j 把“充分性不足”进一步标成 `answer_eligible=False`，证据被拒，浏览器套件 20 passed / 6 failed。
- **修订**：新增 `classify_read_outcome`，只拒绝读取失败、空正文、JS/反爬壳页和显式
  `answer_eligible=False`；`short_doc` 仍是“建议继续读”的提示，不是证据门禁。
  闸门、`seed_from_calls`、缓存统一使用该判定；`research_completion_gap` 只对壳页要求继续，
  短正文可以正常结束。
- **运行时统计**：`WebToolTrace.to_dict()` 改为互斥口径
  `attempts = failed + unusable + usable`；`short` 是 `usable` 的子集，`body_chars` 是调用返回正文总量。
- **真实栈定向复测**：`real-stack-deep-journey.spec.ts` 与 `real-stack-research.spec.ts`
  × desktop/mobile **4/4 passed**（本地，未修改模拟正文）。
- 定向 Python **267 passed**；Ruff 干净；mypy **110/125**（新增 0）；无付费调用。
- `priority=P0`、`loop=static`、`owner=research/read+evidence`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=short_reads_remain_evidence`.

### 2026-12-01 研究读取批次 2l：`/pdf` 端点不再被 2 MiB HTML 上限拒绝

- 导出警告 `security_refused:response_too_large` 指向 MDPI 的 `.../27/pdf`：共享读取器只把
  `.pdf` 或包含 `/pdf/` 的 URL 当作 PDF，`/pdf` 结尾被当成 HTML 探测，拿到
  `application/pdf` 后回退又沿用 **2 MiB HTML 上限**，3–10 MB 的论文因此被判超大。
- 修复：新增 `_looks_like_pdf_url`（`.pdf` / 结尾 `/pdf` / 路径含 `/pdf/`），PDF 分支与
  回退都使用 12,000,000 字节二进制上限；`/pdfs/` 不会误判。
- 测试：`test_read_size_policy.py` 覆盖 `/pdf` 端点、HTML 探测后识别 PDF、检测器边界；
  读取相关套件 **158 passed**。
- 边界：HTML 上限与安全拒绝不变；真正超过 12 MB 的 PDF 仍会被拒绝。
- `priority=P2`、`loop=static`、`owner=research/read`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=pdf_endpoint_binary_cap`.

### 2026-12-01 研究读取批次 2k：GitHub 仓库根总有可用正文

- 导出审计里 4 条 GitHub 读取是 0 字（旧引擎、`method=-`，不能直接归因）。顺着这个线索
  检查共享 GitHub 读取器，发现一个**可复现**缺口：没有 README 的仓库根返回
  `ok=True`，但 `content` 与 `readme` 都为空，质量门与证据采纳都把它当作空读取。
- 修复：`_read_repository` 生成有界正文（仓库名、描述、语言、许可证、顶层条目、README），
  同时保留原有 `readme` / `entries` 字段；有 README 的仓库也走同一正文路径。
- 测试：`test_github_research_tools.py` 覆盖“有 README”和“无 README 但有描述/树”两种情况；
  github / read / evidence 相关 **709 passed**。
- 边界：这不是 T1 质量结论；旧导出的 0 字读取仍可能来自旧引擎的其它路径。
- `priority=P2`、`loop=static`、`owner=research/read`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=github_repo_root_text_body`.

### 2026-11-30 研究执行批次 2j：不可用读取不再进入答案证据

- **真实导出审计**：`_evidence/t1/attribution/run_export.json`（旧 Deep 引擎、同题）22 条
  trace 读取里有 6 条正文 <800 字仍被当作成功证据（93/168/213/222/433/571 字）。
- **缺陷**：自主闸门此前只把这类读取排除出来源表（`read_usable=False`），但证据采纳
  （`admit_tool_evidence` / `evidence_tool_calls`）仍会收下，答案可能引用一个从未进入
  来源表的短壳页。
- **修复**：闸门对不可用读取同时标 `answer_eligible=False`；采纳层已有的
  `answer_eligible is False` 检查立即生效。拒绝原因从误导性的 `source_not_established`
  改为 `not_answer_eligible`。
- **测试**：`test_autonomous_execution_contract.py` 端到端验证“短读取只进探索记录、
  `used=False`、`evidence_calls` 为空”；`test_persistent_web_agent.py` 验证 agent 路径；
  `test_evidence_admission.py` 更新拒绝原因断言。
- 验证：定向 **43 passed**；影响集 **139 passed**；Ruff 干净；mypy **110/125**（新增 0）；
  无付费调用。
- 这不是新引擎的 T1 质量结论：导出属于已退役的旧引擎；本批修的是共享采纳层。
- `priority=P2`、`loop=static`、`owner=research/evidence`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=inadequate_reads_not_answer_evidence`.

### 2026-11-30 研究执行精简批次 2i：检索调度与预算上限独立成模块

- 新增 `src/tools/research_budget.py`：`AutonomousBudget`、`autonomous_budget`、
  `autonomous_deep_enabled`、答案预留、`AutonomousToolBudget`（配额、去重、读身份、
  缓存、来源表、任务清单）。
- `persistent_web_agent.py` 缩到约 1340 行，只保留执行上下文、恢复解析、提示词组装与
  持久化适配；原符号继续从该模块导出，测试与调用方导入路径不变。
- 行为不变：影响集 **181 passed**；Ruff 干净；mypy **110/125**（新增 0）；无付费调用。
- `priority=P1`、`loop=static`、`owner=research/engine`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=retrieval_budget_module_split`.

### 2026-11-30 研究执行精简批次 2h：提示词组装分离，测试场景去重

- `_research_messages` 承接系统/用户提示词组装（预算行、日期、问题、会话约束、附件、
  续跑块）；`_resolve_autonomous` 415 → 276 → **245 行**，只留组装与结算。
- 测试支撑 `tests/support/autonomous.py` 增加 `latest`；`test_persistent_web_agent` 的
  内联 service 与 `_ResumeService` 全部迁移；`test_d1_r0_d2_fixes` 删除无人使用的
  `DeterministicResearchService` 和已失效的 `WEB_DEEP_BACKEND=legacy` autouse fixture。
- 保留有测试意图的差异 fake：六次超时的唯一 run id、拒绝 legacy Deep 的 `execute` 守卫、
  各文件自带的 gateway stub。
- 验证：影响集 **181 passed**；定向 **78 passed**；Ruff 干净；mypy **110/125**（新增 0）；
  无付费调用。契约文档 §5 已标记五批全部完成（第 5 批为第一轮）。
- 下一批：真实研究质量验收（T1，需单独预算授权）。
- `priority=P1`、`loop=static`、`owner=research/engine`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=autonomous_prompt_and_test_harness_split`.

### 2026-11-30 研究执行精简批次 2g：冻结恢复/检查点/预算契约，显式执行上下文

- **冻结文档**：`docs/research_quality/AUTONOMOUS_EXECUTION_CONTRACT.md` 固定五类职责归属、
  恢复状态三层与优先级、检查点顺序、预算结算、`_resolve_autonomous` 可变状态清单、
  分批顺序和每条契约的守卫测试。
- **契约测试**：`tests/test_autonomous_execution_contract.py`（7 项）在重构前（revert 生产
  代码）与重构后都通过：恢复标注 `resumed`/`cross_task`、续跑状态不含正文、取消只有单一终态、
  循环抛异常仍写终态、`spend_scope` 同时绑定 run 与 operation、答案写作窗口独立于检索窗口。
- **执行上下文**：`_resolve_autonomous` 415 → 276 行；`continuity_snapshot` / `state_provider` /
  `should_cancel` / `persist_round` 收进 `_AutonomousExecution`（字段就是契约里的状态表），
  恢复合并提成纯函数 `_resume_plan`，续跑提示提成 `_continuation_block`。
  顺序、归属、错误优先级与停止原因映射保持不变。
- **测试去重**：新增 `tests/support/autonomous.py`（FakeService / FakeRunLoop /
  autonomous_agent），5 个专项测试改为只声明差异，不再跨测试模块导入场景搭建。
- 验证：影响集 **181 passed**；定向 **56 passed**；Ruff 干净；mypy **110/125**（新增 0）；
  无付费调用。全量与浏览器套件交给 CI。
- 顺手修复早期 here-string 写入留下的控制字符损坏（本文件、退役审计、browse 探针、
  A/B 结果文档、`shadow_isolation.py` 注释）。
- 下一批（2h）：提示词组装拆分；`test_persistent_web_agent` 的内联 service 收敛；
  随后进入真实研究质量验收（T1 仍需单独预算授权）。
- `priority=P1`、`loop=static`、`owner=research/engine`、`dynamic_evidence=none`、
  `budget_authorization=unchanged`、`decision=autonomous_execution_contract_frozen`.

### 2026-11-30 研究引擎单一化收口：一套自主执行入口，五万行旧栈退役

- 已合并：#735（1a）、#736（1b）、#737（2a）、#738（2b）、#739（2c）、
  #740（2d，main@9e3425d8），累计净删除约 **5.4 万行**。
- **唯一研究执行入口**：/chat → resolve_web_tools → _resolve_autonomous（standard/deep 预算）。
  旧 /research-runs/{id}/search、claim engine、active runtime、Deep/Standard 升级链全部删除。
- **普通研究默认自主**：生产组合根显式装配 run_loop；WEB_AUTONOMOUS_RESEARCH 关闭时
  不再回退旧语义链（2e 删除 _resolve_semantic 及其测试），只剩共享 web 工具路径。
- **附件能力恢复**：自主研究提示词接收已解析的附件正文（有界、标注“非联网证据”）；
  续跑复用 run 上已存材料，不新增解析/视觉/付费调用。
- **旧 run 只读**：GET/list/events 与 answer_only 保留；retry/resume 仅接受 autonomous run。
- 完整入口/共享能力/历史兼容清单见
  docs/research_quality/RESEARCH_ENGINE_RETIREMENT_AUDIT_20261130.md §6。
- 下一批（P1）：研究中追加问题改为“确认停止并以新要求继续（保留已读资料）”或“保留输入”，
  不再返回 409；随后进入真实研究质量验收（T1 需单独预算授权）。
- priority=P0/P1、loop=static、owner=research/engine、dynamic_evidence=none、
  budget_authorization=unchanged、decision=research_engine_single_entry_merged。

### 2026-11-30 研究引擎单一化批次 1：自主引擎接管，旧 G18/RQCE Deep 执行器已删除

- 前置已合入：`#734`（默认自主 Deep，`main@9c30ddfb`）、`#733`（T1 归因与退役审计文档，`2cc390c3`）、`#735`（重试同一 run + trace 进度 + 浏览器夹具迁移，`main@ae53fa00`）。
- **旧执行器已删**：`WebLookupService._execute_deep`（约 1030 行）、G18 深研辅助/常量、`src/web/research/deep_planner.py`（350 行）、`PersistentWebToolAgent._resolve_deep_research`（162 行）、`WEB_DEEP_BACKEND` 回退开关与 `planner` 注入参数。
- **不再静默回退**：显式深度请求或旧 run 续跑在自主引擎不可用时返回明确错误（“旧深度研究引擎已退役…”）；对 `research_mode="deep"` 的旧 run 执行直接拒绝，不把它当标准研究重跑。
- **自动升级链仍只读**：`deep_trigger`/`deep_continuation`/`deep_execution`（Deep-1/2/3）未删；其唯一执行入口（旧 deep 执行器）已不存在，触发条件（`lookup_terminal=ESCALATE_STANDARD` + `standard_continuation`）在现有数据中从未出现（本地库 70 轮 0 次）。留待批次 2 决定迁移或删除。
- **研究中途转向**：自主 run 的 `steer` 现在明确返回 409（“请先停止，再用继续研究”），不再写入一个引擎不会消费的 steering 回执；旧 run 的 steering 记录保持可读。
- **停止原因契约**：`deadline` 只由已删旧执行器写入，现列为只读 legacy 原因（`LEGACY_RESEARCH_STOP_REASONS`）；新写入仍校验可写集合，前端标签保持不变。
- **测试**：删除 9 个旧深测模块（约 2200 行）与 3 个 planner 专属模块；`test_spend_production_wiring` 的 planner 计费用例改写为真实 `llm_client.chat` 链路；新增 `test_research_steer_autonomous.py`。受影响集合**146 passed**，真实栈浏览器**26 passed**，Ruff 干净，mypy baseline **111/125**。
- **已知缺口（批次 2）**：① 后台自动升级到深度研究目前无执行器；② 自主深度研究尚未消费附件材料/重算（原多模态离线验收随旧引擎删除）；③ `steering_plan` 等旧转向辅助仍留在代码中未调用。真实付费实验仍需单独预算授权。
- `priority=P1`、`loop=static`、`owner=research/engine`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=legacy_deep_executor_deleted`。

### 2026-11-29 崩溃恢复不依赖聊天快照、真实用量观测

- 已合入 `main@352f5da0`（PR #727，CI run `46260406884` 五项全绿；backend **7052 passed / 17 skipped**）。
- **首轮崩溃也能恢复**：`resume_requested=True` 时按 `owner_turn_id` 读取该 turn 最新的 run checkpoint，不再要求 turn 快照已经提交。真实子进程在写完 checkpoint 后 `os._exit(9)`，父进程重开 SQLite，通过 `resolve(..., resume_requested=True, owner_turn_id=...)` 取回 `R01` 正文与任务账本（`tests/test_research_process_recovery.py`，不是进程内模拟）。
- **恢复列表不再截断**：`WebToolTrace.to_dict()["resume_calls"]` 删除残留的 80 条上限；恢复列表按 read id / 请求身份去重。
- **用量观测**：新增 `src/llm_usage.py`，只记录 provider 真正返回的字段（prompt/completion/cached/miss/reasoning/total、耗时、按 task 汇总）；`llm_client` 的 `chat/stream_chat/async_stream_chat/run_tool_loop` 在响应后记账；没有 usage 字段时 `usage_source=unavailable`、`cost_cny_upper=null`，不写 0、不估算缓存折扣。
- **成本口径**：`llm_spend_guard.usage_cost_cny()` 按已配置输入/输出价算上界；缓存价未配置，`cost_note` 明确说明未打折。
- **观测缺口**：#727 只覆盖自主研究循环。Deep（「请深度研究：」）与语义路径的 trace `usage` 为空、`research_seconds=0`，而两条路径其实都有真实 usage —— 由 PR #728 补齐（待合并）。
- 真实付费观测仍未做：三类任务 A/B 方案见 `docs/research_quality/REAL_TASK_AB_PLAN_20261129.md`，需用户预算授权后才执行。
- 验证：#727 影响集 **162 passed**；Ruff 干净；mypy baseline **112/125**；CI backend **7052 passed / 17 skipped**；无付费调用。
- 已知限制：若进程在**首个** checkpoint 写入之前被杀，仍只能从头开始（未做逐工具调用落盘）；跨会话复用、动态工具加载、独立 reviewer、子代理仍按用户要求暂停。
- `priority=P0/P1`、`loop=static`、`owner=research/continuity`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=crash_recovery_and_usage_observation_merged`。

### 2026-11-29 恢复可靠性、工具预览与研究效率

- 已合入 `main@14aa296c`（PR #724，CI run `46180171807` 五项全绿；backend **7046 passed / 17 skipped**）。前置：`f7471c7a`（PR #723，CI run `46178559240`）、`538c918e`（PR #725，源码专题）。
- **恢复编号稳定**：`_record_read` 支持保留原 `read_id`；恢复时不再重排 `R##`。去重以 read id 为准；旧 trace 无 id 时按“有效请求 + max_chars + 正文摘要”区分，浅读与深读不会互相覆盖。
- **不再静默截断**：`merge_calls` 删除 80 条上限；恢复列表按 read id / 请求身份去重，不丢有效正文。连续三次恢复测试保持 R01–R04 稳定。
- **逐轮 checkpoint 完整**：每轮保存“继承旧读取 + 本轮新增读取”，不再只存本轮 rows；恢复时优先读取同一 turn 的最新 run checkpoint，即使上一次恢复在提交 turn 快照前崩溃，也能找回正文。
- **任务边界核查**：trace 携带原始问题；恢复时比较 canonical query，不同问题时旧读取只作 recall 线索、不进入本轮证据；续跑提示列出上一轮 platform `site_key` 范围。
- **工具结果预览**：`web_read` 返回给模型的正文默认截到 `WEB_TOOL_PREVIEW_CHARS=6000`（1000–12000 可配），带 `preview/full_chars/recall_hint`；完整正文仍写入读取记录，逐轮 checkpoint 与最终 trace 在持久化前用 `hydrate_calls` 回填，不影响答案证据。
- **提示词与缺口**：自主研究提示词要求“做完/承认缺口/不发明规则”；`WebToolTrace.continuity_gap` 持久化可观察缺口，续跑提示带 `Last unresolved gap`。
- **效率源码专题**：`docs/research_quality/AGENT_EFFECTIVENESS_SOURCE_STUDY_20261129.md`（系统提示词、工具描述、动态工具加载、压缩模板、Prompt Cache、主动验证、子代理）。
- 验证：#723 影响集 **101 passed**；#724 **53 passed**；Ruff 干净；mypy baseline **112/125**；无付费调用。
- 已知限制：连续恢复是进程内/单元级验证，未做真实进程 kill；跨会话仍未开放；cached token 观测、`tool_search` 式动态加载、独立 reviewer、子代理均未实现，按优先级暂缓。
- `priority=P0/P1`、`loop=static`、`owner=research/continuity`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=resume_identity_preview_and_prompt_merged`。

### 2026-11-29 研究连续性：读取记录、任务账本与同任务续跑

- 已合入 `main@f3edcb57`（PR #721，CI run `46174716184` 五项全绿；backend **7037 passed / 17 skipped**）。同批前置：`ef952f37`（PR #719，读取记录与 Deep 窗口）、`533527b2`（PR #720，源码对照）。
- **来源/读取分离**：一个来源 `S01` 持有多次读取 `R01/R02…`；章节、视频段、OCR、评论页各有独立正文与身份。`research_recall` 支持 `read_id`，关键词检索遍历该来源的全部读取，不再只看最近一次正文。`research_state` 显示 `S01 R01 domain N chars`。
- **无效正文不入来源表**：`web_page` 只有 adequate 正文才创建来源/读取记录；短壳/JS/反爬页 `read_usable=false`，不缓存、不可 recall，可 `mode="browse"` 重试。`snapshot()["unusable_reads"]` 与 recall 的 `skipped` 记录保留尝试事实。
- **Deep 全局窗口下传**：`_execute_deep` 的搜索拿到绝对截止，阅读拿到 `min(剩余, WEB_RESEARCH_DEEP_READ_TIMEOUT_SECONDS=60)`，规划/修订模型调用拿到 `min(120s, 剩余)`；单次请求不再越过 1800 秒硬窗口。
- **任务账本**：本地工具 `research_tasks`，模型整表替换，状态 `pending/in_progress/completed/cancelled`，最多 12 条；只作进度提示，不耗搜索/阅读额度、不作发布门禁、不进入证据。每轮写入 `research_context["continuity"]` 与 turn 的 `rag_snapshot.web_tools.research_tasks`。
- **同任务续跑**：`continuation_of_turn_id` 或同一对话内的 `继续/再查查` 会复用上一 turn 的 trace；自主路径从旧 trace 重建 `S##/R##` 与读取缓存，新读取接续编号；旧读取仍作为本轮答案证据，但不计入“本轮新增读取数”。显式 Deep 续跑直接 `execute(prior_run_id)`，复用 plan/notes/memo/rounds。
- 连续两次续跑不会丢第一层来源：恢复的读取以 `resume_calls` 随 trace 传递，并按 read id 去重。
- 验证：#721 本地影响集 **200 passed**；Ruff 干净；mypy baseline **112/125**；CI backend **7037 passed / 17 skipped**。无付费调用，账本未变化。
- 已知限制：来源与任务只在同一对话内恢复；跨会话（不同 thread）仍未开放。恢复只重建“有效读取”，不重新判定旧读取的证据资格；旧读取仍受本轮发布门禁的引用检查。Deep 续跑要求 prior run 仍可执行，completed+found 会回退为新 run。
- 源码对照：`docs/research_quality/AGENT_TASK_CONTINUITY_SOURCE_STUDY_20261129.md`（Codex `065e18b0` / OpenCode `eeeeaa0d` / DSH `4b399c39`）。
- `priority=P0/P1`、`loop=static`、`owner=research/continuity`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=continuity_and_task_ledger_merged`。

### 2026-11-28 已读来源按编号取回，实际 Deep 入口对齐

- 已合入 `main@d032f33f`（PR #717，CI run `46157751352` 五项全绿；backend **7022 passed / 17 skipped**）。
- **缓存先于阅读额度**：缓存命中不再检查 `read_quota`，但仍受 wall clock 和工具总次数约束；`web_page` 只有 `classify_reader_result` 判定 adequate 才缓存，短壳页/JS 壳/反爬页不缓存，仍可 `mode="browse"` 重试。
- **不虚增计数**：`WebToolTrace.read_count` 排除 `cached: true`；`admit_tool_evidence` 在原始未缓存读取存在时丢弃同 URL 缓存重复项。缓存命中只增加工具调用次数，不增加成功读取数或独立来源数。
- **实际 Deep 入口**：显式 Deep 经 `WebLookupService._execute_deep` 时，此前仍是 4 轮/16 reads/100k；现为 12 轮/60 reads/240k chars/1800 秒硬上限，和 rqce `deep-v2` 外部资源对齐。新增 `deadline` 停止原因并同步后端/前端目录。
- **已读来源按编号取回**：成功读取分配稳定 `source_id`（S01、S02…），`research_state` 显示 `S01 domain N chars`；自主路径新增本地 `research_recall`，支持按 `source_id` / URL / 章节 / 关键词取回正文，不联网、不消耗阅读额度、不创建新来源。`source_id` 随结果写入 trace。
- 验证：聚焦测试 **97 passed / 1 skipped**；Ruff 干净；mypy baseline 112/125 通过；无付费调用。
- 已知限制：recall 的来源表目前在同一 autonomous turn 内；跨轮/跨会话重建、轻量研究任务账本、中断续跑尚未实现，按顺序放在下一批。
- `priority=P0/P1`、`loop=static`、`owner=research/continuity`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=recall_and_deep_entry_merged`。

### 2026-11-28 RQCE Deep v2：与自主 Deep 对齐外部资源

- 已合入 `main@9fc81b0c`（PR #714，CI run `46146538589` 五项全绿；backend **7016 passed / 17 skipped**）。
- 新运行使用 `deep-v2`：120 candidates / 60 reads / 1200s soft / 1800s hard / 240k chars。旧 `deep-v1`（40/12/450s/600s/80k）保留。
- `build_execution_envelope` 默认新 profile；`validate_execution_envelope` 按 envelope 自己记录的 `budget_profile` 校验 deadline，不要求旧记录升级；`RESEARCH_DEEP_BUDGET_PROFILE=deep-v1` 可回旧 profile。
- 验证：深研相关 5 个测试文件 **160 passed**；Ruff 干净；无付费调用。
- `priority=P0`、`loop=static`、`owner=research/budget`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=rqce_deep_v2_merged`。

### 2026-11-28 Claude Code 恢复源码研究

- 已合入 `main@d787bd48`（PR #713，CI run `46145048647`）与 `main@4ac87b2d`（PR #715，CI run `46148312192`）；只读研究，无付费调用。
- 固定 `PM-Shawn/claude-code-source@ae56bff`（2026-03-31 npm v2.1.88 source map 恢复源码）与 5 个第三方分析/研究仓库：Query Loop、token budget、工具结果落盘/微压缩、Todo、Explore/Plan、sidechain 恢复、prompt cache。
- 关键结论：Claude Code 的核心循环很薄，真正支撑长任务的是工具结果持久化 + 预览、多级压缩、Todo/Task、只读子代理、sidechain 恢复和缓存观测。Study Agent 最值得补的是“持久化工具结果 + 按 id 重新取回”，可同时解决压缩、重复读取与恢复。
- 明确不采用：完整子代理、Todo 硬门禁、Anthropic cache_edits/TTL、固定 min queries、复制专有源码。报告见 `docs/research_quality/CLAUDE_CODE_SOURCE_STUDY_20261128.md`。
- 限制：恢复源码仓库无许可证、属于 Anthropic 专有代码；未逐文件核对 source map 完整性，未运行 Claude Code 本体。

### 2026-11-28 读取身份、缓存正文与续跑真实性

- 已合入 `main@d33fb6c2`（PR #712，CI run `46142354897` 五项全绿；backend **7014 passed / 17 skipped**）。
- **读取身份**：重复判断不再只看 URL；包含章节锚点、mode、`start_seconds`、`video_seconds`、`include_ocr`、`comment_page`、`include_discussion`、`max_comments`、`audio_seconds`、`max_chars`。同 URL 的不同章节/视频段/OCR/评论页/更深正文都可以再次读取。
- **缓存正文**：同一有效读取请求返回 `cached: true` 的完整结果，不再只给 `duplicate_read` 错误；更深的 `max_chars` 允许重读，较浅的返回缓存。
- **费用顺序**：先压缩工作上下文，再估算下一轮费用，避免压缩前误触发 `spend_reserve`。
- **续跑真实性**：删除 `model_calls + 1 < max_model_calls` 的重复预留；有缺口但不能续跑时记录 `continuation_limit` / `model_call_budget` / `deadline`，不再统一写 `completed`。
- 验证：本轮 40 个聚焦测试通过；Ruff 干净；无付费调用。

### 2026-11-28 研究预算契约：放宽决策次数，保留费用硬边界

- 已合入 `main@6ee6a7e8`（PR #710，CI run `46137691134` 五项全绿；backend **7010 passed / 17 skipped**）。
- **根因**：研究模型调用 4/5 次 + 全 turn 6 次硬编码 + 180/600 秒，多层上限同时卡住同一个决策；600 秒 Deep 只能做 5 轮决策。费用账本本来已是硬边界，次数上限属于重复限制。
- **自主研究新额度**：普通 12 调用/12 轮/12 搜索/20 阅读/40 工具/300 秒；Deep 30/30/30/60/120/1800 秒；env 上限同步放宽到 60/60/60/80/200/3600。规划输出 1600→4096；最终答案仍 8k/16k。
- **全 turn 上限**：删除 `research + generation > 6` 硬编码，改为 `RESEARCH_TURN_MAX_MODEL_CALLS` 默认 **64**（8–256）的失控护栏；普通约 15、Deep 约 33，均低于 64。
- **最终答案预留**：时间预留 60→180 秒；费用余量阈值普通 ¥0.10、Deep ¥0.30（可配置），研究循环在剩余费用低于“阈值 + 下一次调用最坏成本”时以 `spend_reserve` 停止。它是停止阈值，不是预扣款；实际扣款仍由 `reserve_call()` 逐次预留。
- **防止放宽后乱烧**：重复相同查询（含 site_key）返回 `duplicate_query`，不消耗搜索额度；已充分读取的同一 URL 返回 `duplicate_read`，复用正文；失败/短壳页允许一次 `mode="browse"` 重试。完成判断仍按可观察缺口续跑，有足够读取就接受。
- **普通语义 Standard**：180s/5 reads/4 queries → 300s/20 reads（8 基础 + 12 恢复）/12 queries/48k chars；Lookup 保持 60s。
- **当时的未同步项**：RQCE 当时仍为 600s/12 reads/80k；随后 #714 以 `deep-v2` 对齐（旧 `deep-v1` 保留）。通用 web tool fallback 仍 120s/3 轮。
- 对照：Codex `065e18b0` 上下文压缩后继续；OpenCode `eeeeaa0d` 可配置 steps + 强制收尾；DSH `4b399c39` 核心循环与外层预算分离；Claude Code 官方未公开核心源码；v2.1.88 恢复源码的专项研究见 `CLAUDE_CODE_SOURCE_STUDY_20261128.md`。详见 `docs/research_quality/BUDGET_CONTRACT_20261128.md`。
- 验证：影响集 **231 passed**；Ruff 干净；mypy baseline **112/125 passed**；旧 6 次 `research_model_call_budget_exhausted` 不再触发。无付费调用，账本未变化。
- 已知限制：数值是建议安全上限，不是实测最优；RQCE/通用 fallback 未同步；费用余量依赖账本 pricing，无 cap 时只做调用/时间预留；重复保护是精确匹配，同义改写仍消耗搜索额度。
- `priority=P0`、`loop=static`、`owner=research/budget`、`dynamic_evidence=none`、`budget_authorization=unchanged`、`decision=budget_contract_merged`。

### 2026-11-28 研究完成判断与失败恢复：停止调用工具 ≠ 研究完成

- 已合入 `main@a3321909`（PR #708，CI run `46126218628` 五项全绿；backend **7001 passed / 17 skipped**）。
- **根因**：`run_tool_loop` 在模型不返回工具调用时直接 `mark_stop("completed")`，把“模型停手”当成“研究完成”。现在 text-only 只是候选完成，由 `completion_check` 判断是否有可观察的未完成动作。
- **有界续跑**：自主路径接入 `research_completion_gap`；最多 2 次续跑，始终为最终回答保留 1 次模型调用，剩余 <5s 不续跑，检查异常不终止研究。只对零工具、零结果搜索、零正文、全部读取失败、模型称资料不足但有未读候选、JS 壳/反爬页/短导航这些可观察情况续跑；有至少一篇充分读取就接受回答，不设固定来源数。
- **失败恢复**：JS 壳/反爬页即使未开 `WEB_BROWSE_READ_ENABLED` 也自动尝试一次 paired browser；普通短页仍不自动开浏览器。HTTP 读取失败→浏览器、视频无字幕→ASR 原本已有。
- **提示词**：自主提示词从“读取失败就说明”改为“先 `mode=browse`/换源再说明失败原因”。
- **三路径审查**：普通语义研究已有 `gap_fill` 阶段（`research_recovery.py` L779/L1200）；RQCE 用 `_ordered_gaps` + `completed_wave_stop_signal` 按缺口/饱和/gate 停止；只有自主路径存在“模型停手即完成”的缺陷。`coverage_stop_assessment` 仍是 advisory，未变成硬门禁。
- **源码对照**（固定 commit）：Codex `065e18b0` Stop hook 无可执行 prompt 不得 block；Claude Code `stop_hook_active` + 8 次续跑上限 + `StopFailure`；OpenCode `eeeeaa0d` 最大步数强制文本收尾；DSH `4b399c39` tool results 回收 + 中断内容保留 + `max-tokens` sticky。详见 `docs/research_quality/RESEARCH_COMPLETION_AND_RECOVERY_20261128.md`。
- 验证：影响集 **203 passed**；Ruff 干净；免费回放 Round 1 A 组真实 trace（14 调用/10 成功读取）返回 `None`，不会强制增加读取。无付费调用，账本未变化。
- 已知限制：只识别可观察缺口，不判断语义覆盖；读两篇充分资料后自信结束仍会接受；资料矛盾/过时版本/反例仍主要靠提示词与 RQCE conflict gap；视频无语音不自动跑 OCR。本机存在 `browse` 时 `test_deepseek_web_tools` 的一个搜索回退断言会因浏览器先返回结果而失败（环境差异，CI 通过）。
- `priority=P0`、`loop=static`、`owner=research/loop`、`dynamic_evidence=free_replay`、`budget_authorization=exhausted`、`decision=completion_recovery_merged`。

### 2026-11-28 研究交付容错：门禁失败不再清空答案

- 已合入 `main@b161ef05`（PR #705，CI run `46121128518` 五项全绿；backend **6985 passed / 17 skipped**）。
- **产品原则**：已经完成的读取、证据和生成结果，不因后续质量/预算/运行时检查失败而整轮消失；安全边界仍严格拦截。新增 `src/application/research_delivery.py`，把交付结果分为 `draft` / `verified_subset` / `no_answer` / `partial`。
- **逐路径修复**：核验预算耗尽、证据简报缺失、模型无正文、未读引用无法安全删除、逐条核验全部扣留、一致性检查失败、binder 拒绝/不可用、门禁异常、输出截断，均改为局部扣留或带标签交付，不再返回固定拒绝文案。
- **标签**：`【部分结论尚未核实】`（部分/删除后仍可发布）、`【未完整核实的研究草稿】`（整份草稿）、`【研究未完成，已保留已读来源】`（无正文，只交付来源）。结构化 `research_delivery` 始终 `verified: false`，`answer_claim_snapshot.status` 仍为 `rejected`。
- **候选保留**：门禁前完整候选写入 `rag_snapshot["answer_gate_candidate"]`（120k 字符上限，含 sha256/chars/truncated），解决 A2 候选原文无法回放的问题；这是 turn 提交时保留，不是崩溃前独立事务落盘。
- **来源交付**：从 evidence rows、`used_sources`、成功 tool calls 合并，全部经 `_public_url` 过滤私网/凭证 URL，最多 8 条。
- **四项目源码对照**（固定 commit，详见 `docs/research_quality/DELIVERY_FAILURE_AUDIT_20261128.md`）：Codex `065e18b0` Stop hook 无可执行 prompt 时不得 block；Claude Code 官方 Hooks 文档 `stop_hook_active` + 8 次续跑上限 + `StopFailure`；OpenCode `eeeeaa0d` 最大步数强制文本收尾 + 输出上限 3 次判定；DSH `4b399c39` sticky `max-tokens`、中断内容持久化、tool results 回收、turn 结束原因结构化。未引入框架或额外模型调用。
- 免费回放：B2 16k 实际答案 11,341 字符、3 个唯一链接全部属于已读来源（outside=0）；A2 两个原始未读 URL 的等价合成答案被删除且 outside=0；A2 候选原文未持久化，不是逐字回放。
- **第二批 DSH DeepSeek 适配**：对照 `llm-deepseek/src/translate.ts` / `serialize.ts`，thinking 线格式一致；工具参数解析失败已有 `invalid_tool_arguments` 等价容错；截断语义已采用；流中断保留与 session 重建不迁移。详见审计文档 §4.5。
- 验证：影响集 8 文件 **151 passed**；Ruff 干净；mypy baseline **112/125 passed**；无付费调用，账本未变化。
- 已知限制：只识别 URL 引用；strict 模式语义改为带标签草稿；一致性检查默认关闭，开启时按 claim 文本/拒绝短语块级删除；known-source 显式“只要已核实”的 abstention 未改。
- `priority=P0/P1`、`loop=static`、`owner=research/publication`、`dynamic_evidence=free_replay`、`budget_authorization=exhausted`、`decision=delivery_fallback_merged`。

### 2026-11-28 研究交付可靠性：Deep 16k、发布局部修正、版本提示

- 已合入 `main@6733b650`（PR #702，CI run `46049472438` 五项全绿）。
- **Deep 回答上限**：`chat_max_tokens("deep")` = 16,384；fast/standard 保持 8,192。显式 `请深度研究：` 前缀即使 runtime mode 仍是默认，也取 16k。仍是上限，不是目标；账本按 max_tokens 预留。
- **发布门禁局部修正**：答案引用未读取页面时，删除该引用、保留结论；只要发生删除，报告开头标"【部分结论尚未核实】"并附删除说明；没有剩余已读引用时降级为"【未完整核实的研究草稿】"。一条合法引用不替其他被删引用的结论背书。无法安全删除的畸形链接按块扣留，不能定位时只交付已读来源（#705 起）。`answer_citation_scope` 记录 `outside/removed/policy/downgraded`。严格 binder 的结构化状态仍为 rejected，但失败时发布带标签草稿（#705 起）。
- **版本准确性**：自主提示词要求记录 URL 中的版本/分支/commit 并按该版本表述；答案证据块标题声明不得把旧版本限制说成当前版本。这是提示词约束，不是自动事实核对。
- **thinking 适配**：沿用 #699（规划轮关闭 thinking）；B 的真实运行用该配置完成 4 次搜索 + 3 次读取。
- 验证：新增 Deep 16k、显式前缀、局部删除/降级、保留有效引用、裸链删除、流式同样修正等测试；影响集 266 项通过；全量 CI backend 6974 passed / 17 skipped；Ruff 干净；mypy 112/125；无付费调用。
- 已知限制：局部修正只识别 URL 链接，纯文本提到未读来源不会被识别；A2 的候选答案原文未持久化，免费验证使用等价合成答案而非逐字回放。
- `priority=P0/P1`、`loop=static`、`owner=research/publication`、`dynamic_evidence=free_replay`、`budget_authorization=exhausted`、`decision=delivery_fixes_merged`。

### 2026-11-27 研究执行方式首轮对照：自主 Deep vs RQCE Deep

- 已获授权执行 1 题 × 2 路径（Godot + Jolt，¥2 上限，图片关闭）；实际模型费用 **¥0.909 / ¥2**。报告与原始答案：`docs/research_quality/RESEARCH_MODE_AB_RESULTS_20261127.md`、`docs/research_quality/evidence/rab-20261127/`。
- 自主臂完成研究并产出 5,652 字答案；4 次规划调用、4 次工具调用、**只准入 1 个来源**。它实际读到了 18,436 字符的 Godot 官方 Jolt 文档，但搜索给的是 `/ja/4.4/`、它读的是 `/en/latest/`，canonical 不合并语言/版本，被判 `source_not_established` 后丢弃；答案因此主要靠模型知识（它自己明确标注了这一点）。
- RQCE 臂 3 次规划调用、16 次读取尝试（12 成功）、28 个选中来源；来源以 `opendeer.net` / `project-awesome` / 论坛等镜像为主，答案把"扩展不支持线程安全"误当成内置模块限制，并把 4.4 的 SoftBody3D-Area3D 缺失当作当前限制。
- 评分（单评分者、非盲评）：自主 **72** / RQCE **64**（事实 30 / 覆盖 25 / 新发现 15 / 反例 15 / 证据 15）。自主答案更可执行，RQCE 证据可追溯性更好但一手性差。
- **未证明"模型主导更好"**：自主的研究深度不足，且最好的来源被准入规则拒绝；差异混合了架构、来源选择与读取深度。
- 已按"成功读取的公开 URL 直接准入"修正：**#695**（`4e396043`），只放宽自主路径，RQCE 默认仍严格；失败/空正文/非公开/`answer_eligible=false` 仍拒绝，语言与版本身份不合并。
- 免费回放首轮 B 组保存的官方文档：严格模式 `admitted=0`（`source_not_established`），放宽后 `admitted=1`，答案块 18,596 字符，URL 与 `en/latest` 版本保留。
- 过程中修了两个 P1/P0 缺口并合入：自主路径未绑定实验 spend scope（#692）、首轮纯文本提前结束不可诊断（#693）。
- **Round 2（已授权，同账本）没有可评分的一对答案**：
  - A：11 次成功读取、31,238 字符源块，但答案门禁以 `citation_outside_evidence`（引用了未读取的 GitHub 源码/镜像）整轮拒发，只剩 32 字；费用 ¥0.219。
  - B：准入修复生效——成功读取 godot-jolt 官方 README、Godot 文档源镜像、论坛帖共 3 个来源、0 拒绝；但在答案生成前撞上账本上限（研究 ¥0.639，答案还差约 ¥0.177，剩余 ¥0.048）。
  - B 的三次空回复由两处真实缺陷造成：规划 600/1600 token 被 DeepSeek thinking 吃光（`finish_reason=length`）。已修：#697 记录 `finish_reason`、#698 提到 1600、#699 规划轮关闭 thinking。
- **B 的补生成答案**（replay，已授权）：用 B 已保存的 3 个准入来源重建 25,578 字符答案上下文，只调用答案模型。8k 上限被截断（3,546 字，¥0.177）；16k 上限完整（11,341 字，`finish_reason=stop`，¥0.243）。评分 **91/100**（事实 4.5 / 覆盖 5 / 新发现 4.5 / 反例 4.5 / 证据 4），明显高于 A1 64、B1 72。
- B2 的官方资料真正支撑了关节、软限位、冲量、margin、跨 body 幽灵碰撞等条目；caveat 是 replay（非端到端）、claim binder `producer_unavailable` 未执行、文档源为 4.4 快照、单样本非盲评。
- 最终模型费用 **¥2.369**（账本 ¥2.312 + 重置前 ¥0.057），在累计授权约 ¥2.38 以内；账本无余额，不再发起付费调用。
- 结论：准入修复 + 三个可靠性修复后，自主路径在"资料可用"时能产出明显更好的答案；但 A 的发布门禁整轮拒发、replay 未过 claim 门禁、以及单样本限制意味着还不能宣布架构胜出。下一轮需要新预算与 A 门禁修复。
- `priority=P1`、`loop=dynamic`、`owner=research/mode-comparison`、`dynamic_evidence=authorized_run`、`budget_authorization=exhausted_2_369`、`decision=b2_scored_retest_needed`。

### 2026-11-27 自主路径 P2：来源准入补齐、答案证据组装、工作上下文压缩

- 当前 `main@70096299`，工作区干净；自主路径仍默认关闭，RQCE 与普通语义路径未改。
- **边界补齐**（PR #687 → `1a0020e5`，CI run `45988567392` 五项全绿）：
  - 工具组之间取消改走 `cancelled_mid_round` 部分返回路径，不再丢弃已完成批次；默认无部分返回时仍抛异常。
  - `tool_source_items` / `record_tool_trace` 传入 `user_urls`，用户指定 URL 进入 `run.items`。
  - 准入改为按原始调用位置匹配（`_trusted_call_pairs`），同 URL 先失败后成功不再吞掉失败记录；新增 `redirect_unverified` 原因。
  - 新增 `tool_trace.exploration_reads`：成功但未准入的读取也持久化正文，单条 20,000 / 单轮 60,000 字符 / 最多 12 条，记录 `chars`、`stored_chars`、`truncated`、`digest`。**准确表述**：准入读取的完整正文在 `tool_trace.calls`；未准入读取的正文在 `exploration_reads`（有界），不是"所有原始读取均完整保存"。
- **P2-A 答案证据组装**（PR #688 → `70096299`，CI run `45994077364` 五项全绿）：
  - `WebToolTrace.context_block()` 改由 `src/web/answer_evidence.py` 组装，不再对整段拼接做前缀截断。
  - 按来源水填充分配预算：短来源保留全文，长来源共享剩余额度；来源内复用 `question_terms` + `prose_blocks` 选问题相关段落，页首与页尾必留。
  - sha256 相同的正文只占一次预算并标注与哪个来源重复；不同版本照常保留。
  - 上限仍是 `WEB_TOOL_CONTEXT_MAX_CHARS`（默认 30,000）；`tool_trace.calls` 继续保存完整正文。
  - 已知行为变化：来源块现在是多行 `article_excerpt` 证据单元；在 `bounded_units` 披露级别会进入 private-only 块（仍在模型上下文里），不再按 `search_excerpt` 被选中两条。
- **P2-B 工作上下文压缩**（PR #689 → `1e383cd8`，CI run `45990427736` 五项全绿）：
  - `run_tool_loop(context_budget=...)` 阈值触发（`WEB_TOOL_WORKING_CONTEXT_CHARS`，默认 60,000 字符）。
  - 最近 2 轮工具结果原样保留；更早结果换成稳定摘要（url/status/字符数/700 字符摘录/前 5 条搜索结果）；旧研究状态块折叠为一行；仍超预算时去掉摘录。
  - system 与用户原始请求永不改写；返回的 evidence 与持久化 trace 保持完整正文；压缩异常写入 `stop_state`，不中断研究。
  - 两个研究入口都接入该预算；`stop_state["working_context"]` 记录压缩前后字符数与条数。
- 验证：新增 2 项取消边界、6 项准入/探索读取、2 项持久化、8 项答案组装、5 项工作上下文测试；三批影响集分别 247 / 197 / 73 项通过；三次精确 HEAD CI 全绿；Ruff 干净；mypy 112/125；无付费调用。
- 边界：来源准入不是 claim 级事实校验；答案组装是确定性词面投影，不是语义评分；工作上下文压缩不调用摘要模型。
- 下一步：**冻结功能开发**，准备自主路径与 RQCE 的真实同题对照；真实模型调用仍需用户明确授权，不得自行产生付费调用。
- `priority=P2`、`loop=static`、`owner=research/context-management`、`dynamic_evidence=not_run`、`budget_authorization=not_granted`、`decision=engineering-only`。

### 2026-11-27 自主路径 P1：截止分离、分级读取、来源准入

- 已合入 `main@d0ab83a8f2b4e4589851a02889dcdcb25aef0a41`（PR #685，CI run `45981791729` 五项全绿）；默认仍关闭。
- **回答窗口**：自主研究返回 `answer_deadline = 研究截止 + 60 秒`，复用 `ANSWER_GENERATION_RESERVE_SECONDS`；研究到点后仍能生成答案。
- **读取分级**：自主读取的 `timeout` 取 `min(资料类型预算, 剩余研究时间)`；普通页 15、文档 30、PDF 60、音视频 330，不再被剩余 500 秒覆盖。
- **边界补齐**：并行批次中间取消保留已完成批次；`_build_request_kwargs`（含账本/凭据错误）失败也返回部分 evidence；检查点失败写入 `stop_state` 并进入最终 `error` 诊断。
- **调用额度**：自主模型调用上限最高 5，给最终回答至少留 1 次；普通默认 4、Deep 5。
- **来源准入**：`trusted_tool_calls` / `evidence_tool_calls` 支持用户指定 URL、搜索发现、已读页面 `links` 引用、章节锚点（canonical 去 fragment）。读取仍自由，但 `WebToolTrace.evidence_calls` 只放行可追溯来源；`rejected_evidence` 记录 `source_not_established` / `read_failed` 等原因。
- **持久化**：`record_tool_trace(user_urls=...)` 把同一准入规则用于 `selected_sources`，不是只在内存里过滤。
- 验证：新增 7 项边界测试、6 项来源准入测试、用户 URL 真实 service 持久化测试；相关影响集 300+ 项通过；Ruff 干净；mypy 112/125；无付费调用。
- 边界：这是工具循环的来源准入，不是 RQCE 的 claim 级 Evidence Gate；claim 级 Gate 仍只覆盖确定性路径。上下文压缩已在 P2 完成。
- `priority=P1`、`loop=static`、`owner=research/evidence-admission`、`dynamic_evidence=not_run`、`budget_authorization=not_granted`、`decision=engineering-only`。

### 2026-11-27 自主路径 P0 修正：硬截止、部分保留、统一调用口径

- 已合入 `main@616bfb370539da668e80b046dc1f071497ce5f33`（PR #683，CI run `45970813807` 五项全绿）；仍默认关闭，RQCE 与普通语义路径不变。
- **硬截止**：`run_tool_loop` 新增 `deadline`，到点不再发起模型请求，直接返回已收集证据；用户取消在截止后仍然有效。模型请求的 `timeout` 取 `min(调用方超时, 剩余时间)`；网页读取和搜索也收到剩余时间（读取 timeout、搜索 deadline）。
- **部分保留**：`return_partial_on_error` / `return_partial_on_cancel` 让提供方失败或取消失败时返回已有 evidence，不再抛异常丢掉整轮；`on_round` 每轮把当前工具结果写入现有 `record_tool_trace(final=False)` 检查点，复用同一个 run、operation 与 `repository.checkpoint`。
- **最终失败也保留**：`record_tool_trace` 在 fail 前先 checkpoint 部分来源；语义恢复路径（带 `semantic_episode`）跳过这个额外 checkpoint，避免 episode 版本错位。
- **统一调用口径**：自主预算改为普通 4 次模型调用 / 12 次工具 / 4 搜索 / 6 读取，Deep 5 / 24 / 8 / 12；`WebToolTrace` 记录 `model_calls`、`tool_calls`、`stop_reason`，聊天服务的六次调用检查同时读取 `web_tools.model_calls`，与 `semantics.model_calls` 取较大值。最终回答仍保留在六次总额度内。
- **未变**：spend guard、DeepSeek Search 优先级、Evidence Gate、RQCE、默认开关。没有新增读取器或数据库。
- 验证：新增 10 项工具循环生命周期测试、5 项自主预算/保留测试、1 项真实 service checkpoint 测试；相关影响集 142 项通过；Ruff 干净；mypy 112/125；无付费调用。
- 待办：Evidence Gate 接入（P1）、用户 URL/引用/锚点继承（P1）、上下文压缩（P1）。真实模型对照仍需授权。
- `priority=P0`、`loop=static`、`owner=research/agent-lifecycle`、`dynamic_evidence=not_run`、`budget_authorization=not_granted`、`decision=engineering-only`。

### 2026-11-27 自主研究路径 slice 1：模型选下一步，程序管边界

- 已合入 `main@3de55c7f845d5681564acb75c4cb4424eb211c85`（PR #681，CI run `45951853331` 五项全绿）；默认关闭，RQCE 与普通语义路径不变。
- 源码对照见 `docs/research_quality/AUTONOMOUS_RESEARCH_SOURCE_REVIEW_20261127.md`：Codex 的 turn 循环 / 独立压缩 / abort 契约；OpenCode 的一步内并行工具 / 最大 step 文本收尾 / 阈值压缩。许可证 Apache-2.0 与 MIT；只复现机制，不复制代码。
- 新增 `WEB_AUTONOMOUS_RESEARCH=1`：普通研究改走 `run_tool_loop`，模型自行决定搜索、读取、核查与停止；`PersistentWebToolAgent` 只做路由与持久化。
- 新增 `WEB_AUTONOMOUS_DEEP=1`：显式 Deep 才走同一路径；默认仍由 RQCE 执行。
- 预算包装器 `AutonomousToolBudget`：普通研究 6 轮 / 4 搜索 / 6 读取 / 180 秒；Deep 10 / 8 / 12 / 600 秒；搜索配额用完后仍可读已发现页面，墙钟到点后所有工具拒绝，模型用已有证据收尾。
- 复用：现有搜索/读取网关、平台地图、SSRF/范围检查、研究运行与工具轨迹、研究状态块、并行读取。未新增读取器、证据库、调度器或第二套状态机。
- 验证：新增 8 项自主路径测试；工具循环/持久 Agent/状态块/搜索影响集 63 项通过；Ruff 干净；mypy 112/125；无付费调用。本机 `test_deepseek_web_tools` 有 1 项因 Browse CLI 可用性波动，CI 无该 CLI，与本次改动无关。
- 边界：本批是普通研究 + Deep 路由的骨架，不是完整替代；上下文压缩、子代理、真实模型对照均未做。
- `priority=P0`、`loop=static`、`owner=research/autonomous-loop`、`dynamic_evidence=not_run`、`budget_authorization=not_granted`、`decision=engineering-only`。

### 2026-11-27 冻结快照：读取与时间预算优化收口

- 冻结主线：`main@cf732c7131dc0174075ef6d84b607098f89d1161`，工作区干净。包含 #675 `48ee4054` 尺寸分层、#677 `f7329b7d` 保守去重、#678 `3de4d21d` 并行读取 + 研究状态块、#679 `cf732c71` 时间预算分级。
- 精确 head CI：#678 run `45869346116` 五项全绿；#679 run `45872773763` 五项全绿（backend 13m55s）；均未借用旧 SHA 结果。
- E0 读计划核对：B 组 15 个 `worth_reading=true` 候选全部进入读取尝试，**0 跳过**；A 组 15/15、C 组 11/11 同样 0 跳过。失败在读取执行，不在计划遗漏；B 组 8 成功、7 失败（6 个 `response_too_large` + 1 个 `all_backends_failed`），停止原因 `sources_partially_read`。
- 读取消耗：B 组 `used_chars=36,119`、`consumed_reads=15`；`read_summary.budget` 仍是 Lookup 默认 3 次 / 16k 字符，不是 Deep 的权威预算，后续分析不要拿它当上限。
- 费用：E0 总 **¥1.137 / ¥3**（19 次调用、预留口径，账本无 settlement 行）；B 组修正后重跑 3 次调用、**¥0.204**。
- 明确暂缓：R6 模型阅读建议、RQCE/Deep 并行读取、1800 秒专题档。没有证据前不新增调度机制。
- 下一片：真实研究复验（需授权）。只回答三件事：官方文档是否进入最终答案、关键事实覆盖是否提升、Deep 是否因串行读取/读取次数/模型调用次数提前停止。
- `priority=P1`、`loop=dynamic`、`owner=research/validation`、`dynamic_evidence=authorized_only`、`budget_authorization=not_granted`、`decision=pending_user_authorization`。

### 2026-11-27 E0 读取断点：尺寸、去重、预算、有限并行

- `main@48ee4054` 合入 #675：网页尺寸分层（HTML 2 MiB + 一次 4 MiB 重试，解压后 8 MiB，PDF 12 MiB，音频 4 MiB）。E0 B 组官方页从 `response_too_large` 恢复为 11,630 字符，含 `bias` / `softness` / `ghost`；SSRF、重定向、解压炸弹与 `max_chars` 限制未变。
- #677：`document_identity` 收紧为“同主机、同版本、仅语言不同才合并”。`stable`/`latest`/`next`、具体版本、跨主机与镜像一律不合并，避免把不同项目或不同版本误判成一份证据；E0 的 15 个候选因此仍是 15 个独立身份。
- R3.5：在生产读取链 + 来源投影上免费重放官方页。12.1 秒返回的那次 `chain_ok=True`、`projected_ok=True`、8,000 字符，说明超出单次读取预算的成功结果没有被执行器丢弃；随后 #679 把页面预算放宽到 15 秒、文档页 30 秒。
- #678：工具循环里同轮最多 3 条独立 `web_read` 并行（`WEB_TOOL_MAX_PARALLEL_READS`，默认 3，可设 1 关闭）。结果仍按模型调用顺序入证据；单条失败不影响邻居；搜索、浏览器、视频与音频保持串行。免费实测 3 页同时开始，wall 12.5 秒（串行约 30 秒）。
- 验证：#677 影响集 195 项、#678 工具循环/持久 Agent 40 项通过；Ruff 干净；mypy 112/125；全程无付费模型调用。
- E0 总花费仍为 **¥1.137 / ¥3**，实验 `e0-godot-jolt-20261126`，账本 `e0-results/spend.db`；B 组修正后重跑为 3 次调用、¥0.204（预留口径）。
- E0 读计划核对：B 组 15 个 `worth_reading=true` 候选全部进入读取尝试，**0 跳过**；8 成功、7 失败（6 个 `response_too_large` + 1 个 `all_backends_failed`）。停止原因 `sources_partially_read`。失败在读取执行，不在计划遗漏。A 组同样 15/15、0 跳过；C 组 11/11、0 跳过。
- 待办：R6 模型阅读建议、RQCE/Deep 并行读取、1800 秒专题档均暂缓；先做真实研究复验。R5 已实现但只覆盖工具循环。
- `priority=P1`、`loop=static`、`owner=research/read-pipeline`、`dynamic_evidence=free_probes`、`budget_authorization=free_probes_only`、`decision=engineering-only`。

### 2026-11-27 时间预算分级：先放宽时间，不动付费

- 读取：普通页面 15 秒，文档型页面 30 秒，PDF 60 秒，音视频 330 秒；均被剩余研究窗口截断。文档型判断是通用主机/路径形状（`docs.`、`readthedocs.`、`/docs/`、`/reference/` 等），不是站点白名单。
- 研究窗口：Lookup 30→60 秒，Standard 60→180 秒，Deep 180→600 秒（soft 450 秒）；测试中的截止时间场景同步改为新窗口。
- 搜索与工具：研究搜索总预算 15→30 秒（可配上限 48 秒）；工具循环总预算 45→120 秒；语义链单次读取 8→15 秒、全局墙钟 180→600 秒。
- 分层：生产窗口是 Lookup 60 秒、Standard 180 秒、Deep 600 秒；shadow/measurement 的 tier 表（20/90/120/180）属于观测配置，本轮**不改**，也没有 1800 秒生产调用点。
- 付费不变：模型调用次数、`max_queries` / `max_reads`、DeepSeek Search 请求上限与账本硬限制全部保持；本轮只放宽墙钟。
- 验证：读取预算测试更新；Deep / Standard / Recovery / Active Runtime / 搜索 / 工具循环影响集 320 项通过；Ruff 干净；mypy 112/125；无付费调用。
- 边界：30 秒是上限不是目标；文档判断可能把少数大博客当文档，只是允许它更久，不强制等待。E0 的 11.2 秒页面在新预算下有 30 秒余量。
- 下一步：R4/R5 的覆盖范围仍只在工具循环；普通/Deep 的模型“有限阅读建议”复用现有规划调用，由现有调度器执行，另行评估。
- `priority=P1`、`loop=static`、`owner=research/time-budget`、`dynamic_evidence=free_probes`、`budget_authorization=free_probes_only`、`decision=engineering-only`。

### 2026-11-26 研究决策链接线修复：P0/P1 六项

- `main@4bf2639d` 依次合入：#667 `7e474965` 用户指定 URL 先读；#668 `c3136225` 按类型读取预算；#669 `49181be2` 平台地图 + site_key；#670 `a4892d69` 结构化引用；#671 `13a882e8` 章节锚点与缓存隔离；#672 `4bf2639d` 冲突反例查询。
- 用户指定 URL：消息中的公开 URL 在搜索前读取，不占搜索名额；arXiv `/pdf/` 交给 PDF 全文，不再被元数据摘要抢占；仅含媒体/PDF 时研究窗口升到 standard。
- 预算：页面 10 秒、PDF 30 秒、媒体 330 秒，均被剩余研究窗口截断；语义链 8 秒 provider 上限一并修正；工具循环总预算 12→45 秒。
- 引用：读取结果新增结构化 `links`（正文长度与链接数量独立）；Deep lead 抽取收到窗口外链接（最多 10 条）。
- 锚点：候选身份仍用 canonical，读取地址保留 fragment；章节读取与整页读取不再共用缓存键。
- 冲突：开放冲突时 gap planner 强制一条 counter_evidence 查询（查询总数上限不变）。
- 验证：各 PR 影响集 60–185 项通过；#670 首轮 CI 因测试替身缺 `links` 失败，补齐契约字段后 exact-head 全绿；#672 最终 backend/browser 全绿；全程无付费调用。
- 边界：45 秒工具总预算仍会截断超长媒体；4 MB 音频上限不变；假模型只证明程序允许，不证明模型意愿。
- 下一步：整理 #655 与最新 main 的兼容性，等待付费授权后跑真实研究；不再新增读取器、实验框架或大规模模拟测试。
- `priority=P1`、`loop=static`、`owner=research/decision-chain`、`dynamic_evidence=free_probes`、`budget_authorization=free_probes_only`、`decision=engineering-only`。

### 2026-11-26 横向读取冻结：最后三批 + 独立音频收口

- `main@e0a6552e` 合入 #664；此前 #662 `bf83993a`、#663 `cb759fc3`；#665 音频合入 `1f6e153e`。
- 新能力：页面元数据 / 引用链接 / RSS；DOI、Crossref/DataCite、OpenAlex、arXiv、Zenodo；PDF、目录、章节锚点、SRT/VTT/ASS、播客音频/文字稿链接；独立音频转写（`mode="audio"`，SenseVoice，时间戳，按 URL+窗口缓存）。
- #663 回归：arXiv API 摘要抢在官方元数据解析之前，导致官方字段绑定失败、`audit=abstained`；已修为已知官方源跳过平台 API，并在 `tests/test_official_source_quality.py` 新增回归测试。
- 音频边界：4 MB 传输上限约等于 4 分钟 128 kbps；约 4 分钟音频识别约 12 秒，语义链 8 秒读取预算会返回 `audio_timeout`；音乐/静音返回 `audio_no_speech`；不自动发现播放器，不做说话人分离。
- 验证：音频 13 项 + 读取影响集 170 项通过；#665 exact-head CI 全绿；全程无付费调用。
- 冻结：不再新增平台、读取器、工具或研究架构层。
- 下一片（只读审查）：`research_quality/RESEARCH_DECISION_CHAIN_AUDIT_20261126.md`。已确认断点：长读取与 8–12 秒预算冲突；平台地图与工具入口分属两条链；`[links]` 无消费者且常落在 lead 抽取窗口外；fragment 被 canonical 化丢弃；冲突不生成反例查询；用户直接给的 URL 不保证进读取候选。
- `priority=P1`、`loop=static`、`owner=research/decision-chain`、`dynamic_evidence=free_probes`、`budget_authorization=free_probes_only`、`decision=engineering-only`。

### 2026-11-25 内容读取能力收口：搜索 / 社区 / 视频 / 平台 API 全部进 main

- `main@12f5acc4` 依次合入五条 squash：`051352b7` B站视频 ASR/OCR（#651）、`a6911cf1` OCR 时间戳与元数据预算（#647）、`9b67b4e4` 社区收口与 B站评论（#648）、`190255f9` YouTube 公开字幕（#649）、`12f5acc4` HN / Stack Exchange / Discourse 薄适配（#650）。
- 合并方式：上游 squash 后，下游一律 `rebase --onto main <旧基>` 再改目标分支，**不删上游分支**。四个下游分支改基均无冲突，各自只剩 1 个提交；影响集 #647 33 项、#648 37 项、#649 40 项、#650 25 项通过，Ruff 干净，exact-head CI 全绿后才合并。
- #646 不是代码问题：它的基分支 `feat/browse-read-fallback` 在 #644 squash 合并后被删除，PR 自动关闭；同一批视频代码已重放到 main，即 #651，能力没有丢失。
- 能力边界：B站字幕/ASR/OCR 与字幕区间读取、YouTube 仅公开字幕（原语言优先，区分 manual/auto/translated，无字幕直接 `video_no_subtitles`，不下载音视频）、B站公开评论分页、HN Algolia、Stack Exchange answers API、Discourse `/t/{id}.json` 与分页、OpenReview 仅文本搜索（forum/notes 匿名 403，记录后暂停）。OCR 与 ASR 仍是独立来源，`content` 用带时间戳标签投影 OCR 后再拼语音转写。
- 免费实测（main 代码）：YouTube `aircAruvnKk` 60 s 区间 1093 字 / en / 27.7 s；Discourse `users.rust-lang.org` 三个真实主题 975 / 2941 / 393 字、1–6 条回复；HN、Stack Exchange 通过网关返回 `hn_api` / `stackexchange_api`。V2EX 站内搜索确认会跳到 `/go/search` 版块页：不校验时拿回 5 条无关帖，校验后 0 条并记 `browse:unexpected_search_page`（#640）。
- 本地全量回归没有在单进程内跑完：前 85%（约 5715 项）0 失败后被 40 分钟工具超时终止；剩余 76 个文件 1126 项（1120 passed / 4 failed / 2 skipped）里 4 条失败来自 #644 遗留的过时断言（`read()` 现在会 Browse 兜底并把 `example.com/item` 真读成正文，`ok=True` 是正确行为），用 `mode="http"` 钉住 article 路径后该文件 7/7 通过（#652）。`main@803387cf` 上同一文件同样失败，属既有遗留，不是本轮合并引入。
- 收尾三项均已合并：`7624df8f` 站点覆盖清单带 11-25 注记（#653，取代 #638）、`5928e2aa` V2EX 版块页拒绝（#640，现场实测：不校验时 `/go/search` 返回 5 条无关帖，校验后 0 条并记 `browse:unexpected_search_page`）、`8f4d1691` 读取模式测试契约 + **视频读取预算修复**（#652）。
- #652 里有一个真实 P1：`web_read` 工具层不传 `timeout`，网关默认预算 10 s，而视频读取实际需要 20 s 以上，导致 `mode="video"` 经工具调用**必然** `video_timeout`——刚合入的视频能力在模型入口上原本不可用。现按 `video_seconds + 60` 给视频读取单独预算（上限 660 s），显式 timeout 仍然优先；有两条回归测试锁住。修复后无 timeout 的 YouTube 读取 `ok=True`、3434 字、13 s。
- 证据链验证（main 代码、免费）：`web_search` 发现 → `web_read` 读取 → `tool_evidence_items` 产出 3 条证据，`source` 分别为 `subtitle`（带 `[00:04]` 时间戳）、`hn_api`、`discourse_api`；`trusted_tool_calls` 4 条、`tool_call_errors` 为空。未发现的 URL 仍被正确拒绝，说明发现—读取授权关系没有被弱化。
- 横向扩展冻结：MediaWiki / Hugging Face / Lobsters / OpenAlex / Crossref / deps.dev / GitLab / Gitee / Codeberg / ModelScope / Bluesky / Mastodon 等候选**暂不接入**。下一阶段是真实研究 A/B/C 对照验收（传统搜索 / 社区讨论 / 视频+画面），付费模型调用与视觉图片传输需单独授权。
- `priority=P1`、`loop=static`、`owner=retrieval/content-read`、`dynamic_evidence=free_live_reads`、`budget_authorization=free_probes_only`、`decision=engineering-only`。

### 2026-11-25 应用内 Browse 正文补读与读取模式（P0 切片）

- 基线 `main@b7b3bf1c`（#639/#641/#642 已合并）。动机：`fetch_article_read_result` 对米游社攻略返回 `all_backends_failed`、0 字；同一 URL 用已登录 Edge 的 browse 读到 4152 字。
- 新增 `src/web/browse_read.py`：最终 URL 必须公网有效，否则以 `browse_invalid_final_url` 失败，**不回退成请求 URL**；失败按登录墙、验证墙、超时、无正文、无预算、CLI 缺失分别返回；NGA 等站点的站内广告跳转页跟进一次；预算严格使用调用方剩余时间，不再内部抬到 2 秒。
- `GeneralWebGateway.read(mode=...)` 支持 `auto` / `http` / `browse`：`auto` 默认普通 HTTP、失败时用已登录浏览器补读（`browse` CLI 存在即启用，`WEB_BROWSE_READ_ENABLED=0` 显式关闭）；`browser_first` 部署改为**浏览器先读**，不再先走 HTTP；`mode=browse` 直接浏览器读取，失败原因交给模型。`web_read` 工具新增 `mode` 参数。
- 社区与视频真实探测见 `research_quality/CONTENT_READ_PROBE_20261125.md`：米游社/知乎/NGA/贴吧/V2EX/Reddit 正文可读（NGA 需跳转跟进）；小红书入口落到 404，未取得笔记；B站公开字幕仅弹幕、音频直链可取、评论公开 API 可用（3733 条）；YouTube 本次超时。
- 验证：`tests/test_browse_read.py` 12 项、读取影响集 49 项通过；Ruff 通过；单篇米游社 + 多站免费实测，无残留标签。分支 `feat/browse-read-fallback`，PR #644。
- 限制：评论、回答、分页与楼中楼的抽取尚未实现；视频转写/关键帧未实现。下一批按平台抽取讨论内容，并接本地 ASR。

### 2026-11-24 Study Agent 的 Browse 0.1.5 启动兼容

- 基线 `main@e438b82cdbb3acece5438338ad077c1ccbdd5330`。B 站、米游社等站点已有仓库适配（`8630798b`、`d034d743`）；OpenCode 也注册通用 `browse mcp`。浏览器配对与站点选择各由既有入口负责。
- 实测插件可访问站内搜索，但基线的三个站点由应用入口发起均失败。已安装的 Browse 0.1.5 拒绝旧 `execute --rm`；一次性关闭 stdio 的替代探针在等待页面时也提前结束。修复复用 OpenCode 同一 stdio 工具入口，等待 tools/call 回应再关输入；浏览器用脚本清理自己的标签并维持时间限制、结果 URL 过滤与验证墙处理。
- 精确本地源码的 Study Agent 网站搜索入口实测 B 站、米游社、V2EX 各得 5 个有效结果。浏览器退出后无保留的测试标签。默认检索策略与站点名单沿用现有配置。普通 HTTP 可读取一个 B 站视频公开元信息样本；同一米游社攻略的普通 HTTP 正文为空，浏览器读取约 3402 字。DeepSeek 平台样本按用户本轮要求未额外付费调用。
- 分支 `codex/browse-cli-compat-20261124`。影响集 120 项通过，包括延迟返回的 stdio 负控、验证墙和私有 URL 过滤；Ruff、diff-check、mypy 115/125 通过。 `priority=P1`、`loop=combined`、`owner=retrieval/browser-transport`、`dynamic_evidence=real_site_search_only`、`budget_authorization=free_probes_only`、`decision=engineering-only`。端到端付费答案生成未运行，精确 HEAD CI 和评审仍为合并门禁。

### 2026-11-25 平台检索反馈、续查与正文边界

- 依赖顺序 `#639 → #641 → codex/platform-evidence-feedback`。#639 `d7cbddd7` 的 PR CI 45430114798 通过，#641 `776c27ba` 的 PR CI 45435318332 通过。两者仍为草稿，未合并；本批从 `776c27baef78f29311ef2edb4f781f2ded811cea` 分出。
- 普通研究沿用已有历史尝试记录传回实际检索通道、读取状态与原因。新声明的平台限制进入原有 constraints，普通继续时保留。Deep 把明确平台限制和初始查询同时保存，搜索、种子与后续发现接收相同允许范围；模型自主选站时可切换。Deep 在已启用的现有 Tier-2 机会追加最多两条符合范围的查询，由下一波既有队列执行，沿用原每 claim 一次、研究窗口、策略和发布门禁。已有初始规划与候选评估调用次数不变。指定平台时读取使用能回传最终 URL 的已有 HTTP 读器，最终域越界则丢弃。主动改写范围和真实模型对照仍待验收。
- 免费 Browse 读到米游社攻略、BBC 报道和 Gitee README，同题程序搜索保持如实失败。米游社 HTTP 样本约 99 KB，包含客户端脚本标记，缺少正文锚点，程序现在报告 `rendered_body_unavailable`。BBC 样本正式入口在 bbc.co.uk，已作为地图首选域，旧域仍识别。BBC/Gitee 的本地通用索引给出域外候选，过滤后零条。B 站核实可见标题和约 483 字元描述；约 2074 字程序页面文本现标记为 `video_content_not_available`，不产生字幕或视频内容证据。使用本机配对 Browse 做页面对照。
- 离线影响集 253 项通过。补查、模型约束与读取的最后差异分别复核 50 项、53 项通过；测试范围有重叠。Ruff 和 mypy 基线 115/125 通过。
- 当前配置下每次发送的紧凑地图为 4805 字符、6509 UTF-8 字节，包含原 156 行及两个此前已启用的方向。初始规划与 Deep 已有的续查机会各发送一份，程序没有逐站发起规划调用。未得到真实模型 token 数。免费验收只使用固定计划、模拟模型与免费实际访问。
- `priority=P2`、`loop=combined`、`owner=retrieval/platform-evidence-feedback`、`dynamic_evidence=free_browser_and_http`、`budget_authorization=free_probes_only`、`decision=engineering-only`。下一片保持地图范围不扩大，用同题验收应用能否读取渲染正文，再在获批预算后验证真实模型选站、续查与证据支撑。

### 2026-11-25 平台搜索地图

- 基线 `d7cbddd7`（#639 平台派发），分支 `codex/platform-search-map`。把原审计 156 行变成紧凑运行时地图。普通语义规划与 Deep 活动研究的首次 claim 规划均复用原调用。候选方向按站内 Browse、同域公开索引、已有链接读取标记。通用搜索的通道和结果状态进入普通研究写作提示，下一轮规划可通过已有尝试记录看到状态。
- Deep 的最多两条平台建议进入已有查询游标，和 claim 规划在同一检查点保存。派发走已有网关并受研究截止时间约束，结果沿用已有 provider audit。常规 Deep 证据缺口搜索仍按原策略运行，平台建议目前不是全程独占范围。Deep 后续波次仍由既有搜索和证据策略决定。
- 离线影响集 272 项通过，最后修订后规划与平台派发复核 18 项通过。Ruff、diff-check 和 mypy 基线门禁（115/125）通过。
- 免费实测固定路线普通米游社、Deep B 站各返回 3 个候选；BBC 定向搜索的 SearXNG、Bing RSS、DDG 失败，Gitee 有候选被域名过滤且未留下同域结果。对既有米游社攻略作常规读取得到 provider_failed；B 站视频页面返回 2194 字页面文本，未验证字幕。站点地图证明可选择方向，成功读取、相关性及最终答案仍须单独验收。用户选择只做免费验收，未调用 DeepSeek 模型或独立 Search/Fetch。
- `priority=P2`、`loop=combined`、`owner=retrieval/platform-map`、`dynamic_evidence=free_path_probes`、`budget_authorization=free_probes_only`、`decision=engineering-only`。下一片用同一组题固定通用/原生/同域路径，先补可重复的正文样本和受限站点对照，再决定是否为授权的真实选站实验及 Deep 后续规划扩展范围。

### 2026-11-24 显式平台搜索意图

- 基线 `main@84f654ac3a805016a708b42ad1154339d4fcb8b4`，分支 `codex/study-agent-platform-intent`。普通语义研究在一次现有规划调用中提供站点池中的启用平台，查询可携带 `site_key`。执行层校验站点、复用现有 Browse 入口，指定计划遇验证或登录时停止该站点余下搜索。查找结果与访问限制以运行信息送入写作提示，仍由原正文与发布证据链决定可引用内容。
- 普通语义研究影响集及直接相关的 Browse、站点池、规划、准入、交互和覆盖测试合计 466 项通过。Ruff、diff-check 和 mypy 债务门禁通过（115/125）。离线验收覆盖米游社、B 站、将 B 站作为讨论对象、指定米游社遇验证，以及无效站点、复合范围和旧模型回复兼容。免费真实 Browse 两站各返回 5 个候选，观测约 3.97 秒和 4.75 秒。该轮米游社前两条常规读取未取到正文，B 站取到普通解析内容，未验证视频论述或字幕。
- `priority=P2`、`loop=combined`、`owner=retrieval/platform-intent`、`dynamic_evidence=live_browse_with_fixed_plan`、`budget_authorization=free_probes_only`、`decision=engineering-only`。本片实施普通语义研究的定向派发。后续按同一组题用实际 DeepSeek 检查选站准确度和答案支撑；Deep 活动研究使用独立的执行链。V2EX 搜索可能命中版块页，作为单独的站点结果校验问题。

### 2026-11-23 模型 URL 提案的执行上下文（第七片）

- #635 精确 PR CI 45179110010 通过，以保护 SHA 合入 `main@b273e70c237355f1661cb26796d49bd366071f85`。本片从该主线分出，push CI 45181431713 首次查询在跑。上一主线 `60d8637d` 的 push CI 45177888102 有一项 Deep 桌面浏览器回归超时，未看到“恢复结果已设为下一轮聊天资料。”，该失败的根因待查。
- URL 提案入口直接接收现有 `ActiveRuntimeLiveValues`，一次读取进调用时的游标、状态和波次，再采样一次剩余超时。执行器按原顺序选定 claim 去重列表、开启观测阶段，提案逻辑在模型调用前向该列表追加并按原上限截断。
- 模型调用后从当时的当前上下文记次数；验证读取结束后再获取当前上下文写提案诊断。候选仍按进入该步骤时的游标投影。特性开关、准入判断、超时采样次数、模型派发、验证读取与账本沿用原行为。
- 分支 `codex/research-url-proposal-context-20261123`。7 个影响文件共 165 项离线回归通过，Ruff、diff-check、应用编译与 mypy 115/125 通过。URL 提案测试复用同一运行夹具，覆盖四种短路、正常候选投影、模型与验证读取两次换绑后分别回写，以及恢复上下文保留去重记录。 `priority=P3`、`loop=static`、`owner=orchestration/url-proposal-live-context`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- 下一片核对域名定向入口的同类依赖，保留它独有的库存读取、时限检查和诊断顺序。

### 2026-11-24 V2EX 搜索页校验

- 基线 `main@84f654ac3a805016a708b42ad1154339d4fcb8b4`，分支 `codex/v2ex-search-coverage`。真实 Browse 用 Obsidian 笔记查询复现 V2EX `/search?q=` 跳到 `/go/search`。修复前将 5 个版块链接计为搜索命中；修复后同题返回 0 条并记录 `browse:unexpected_search_page`。
- 仅 V2EX 启用搜索页地址和查询参数验证。离线覆盖版块跳转、关键词丢失以及仍在原搜索页的正例；82 项 Browse、站点池和研究检索相关测试通过。Google、Brave、Bing 的同域 Browse 实测都未取得可用回执，当前没有提高此站召回的证据。
- `priority=P2`、`loop=combined`、`owner=retrieval/browser-page-validation`、`dynamic_evidence=live_browse_negative_control`、`budget_authorization=free_probes_only`、`decision=engineering-only`。下一片先验收一个关键词确实生效的 V2EX 公开发现入口，再决定是否调整路由。

### 2026-11-23 Tier 2 发现漏斗诊断（第六片）

- #634 的精确 PR CI 45174129911 通过，按保护 SHA 合入 `main@60d8637da3e197d1e6cdee5fd46ffec002937da4`。本片从该基线分出，push CI 45177888102 首次查询在跑。
- 将 `discovery_funnel` 的投影和写入归给现有 `ActiveDiscoveryDiagnosticsContext`。每次调用读取执行上下文的当前游标及持久上下文，接收当前证据摘要和共享来源。按原顺序汇总模型提案和域名定向记录、答案相关评估、已完成读取、提取关系及 Gate 可用证据。字段、行顺序、计数与无提案时的原样保留行为不变。
- 执行器仍在常规 gating 和硬预算退出的原位置记录，恢复待结算维持原行为。恢复与检查点继续由其原所有者处理；读取计划和模型准入照旧；摘要由 `ActiveResearchPublisher` 写入；漏斗只改诊断字段。
- 诊断单测复用现有 live 夹具，验证两种发现渠道汇总、上下文和游标换绑、不修改输入及缺失或损坏提案的处理。分支 `codex/research-tier2-funnel-observation-20261123`。10 个影响文件共 190 项通过，Ruff、diff-check、编译和 mypy 115/125 通过。静态比较确认迁移前后的漏斗计算一致。 `priority=P3`、`loop=static`、`owner=diagnostics/tier2-discovery-funnel`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- 下一片从模型 URL 提案入口入手，梳理调用方传入的 claim 去重列表、当前上下文和调用后诊断回写的顺序，再缩小隐式依赖，沿用已有模型派发与预算契约。

### 2026-11-23 停读后剩余候选的选择诊断（第四片）

- 基线为 `main@b1f4a7545485d6fb0a172e333129503942553873`。#631 的 PR CI 45160348601 与 #632 的 PR CI 45162254629 均在精确 HEAD 成功，按顺序合入。主线代码树与上轮试合并树 `7a772a1442357d5a9039aee440f696499a4da497` 一致，push CI 45170301551 首次查询在跑。
- 把收尾诊断放进现有 `ResearchSelectionTraceContext`。执行器提供已算好的停读原因、原计划、该波次已派发候选和当前游标的已完成候选。诊断沿用原查找器和遍历顺序，跳过已派发、已完成和查不到的候选。只有真实发生停读时才标记其余计划项；仍在原处 flush，字段、分类和已有原因优先级沿用现行规则。
- 分支 `codex/research-read-stop-trace-20261123`。参数化回归共用选择追踪场景，覆盖窗口关闭、读取额度耗尽和没有停读。端到端共用窗口关闭测试，分别在证据计划生成前和计划持久化后关闭窗口。后者验证计划非空、零物理读取且只标记计划内应跳过的来源。冻结停止判定、候选计划、取消检查和检查点。原主线两种窗口场景都通过，确认诊断口径已存在。新分支 10 个影响文件共 192 项通过，Ruff、diff-check、应用编译和 mypy 115/125 通过。
- `priority=P3`、`loop=static`、`owner=diagnostics/read-stop-selection-trace`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- 下一片核对恢复待结算、常规 gating、硬预算退出三处证据摘要写入的共同输入，保留各自的 gate 状态更新、检查点和发布顺序。

### 2026-11-23 普通证据读取的重试次数耗尽归档（第三片）

- 基线是 #630 已合入的 `main@ad21ae9b093eac70ad5b4df2205f6edc86a948d8`。#630 的精确 PR CI 45158499821 已通过，合并后的 push CI 45161356948 首次查询在跑。#631 独立审阅和验证。
- 普通证据读取由现有 `ActiveReadAttemptContext` 读取当前游标计算尝试号，并归档次数耗尽的失败和游标结果。失败来源仍由纯投影生成，执行器写入来源、更新读历史、在原处检查点。真实读链沿用两次取消检查及逐后端归档；空链继续只记调度决策。搜索和线索页沿用各自的尝试准入。
- **复现及修复**。在原 `main@880d5ef3` 的运行入口注入候选读取次数耗尽，后续波次再次遇到同一候选时，游标重复写入无后端结果，检查点抛出 `runtime read outcomes must be unique per candidate and backend`。既存游标验证将无后端结果归入 native HTTP 槽位。新代码先归档失败，仅当该槽位为空才追加结果，保留已有读取历史。端到端故障注入验证能以 partial 保存，零后端派发、零读额度，来源和读历史一致。
- 单测复用已有读尝试夹具，覆盖真实中断恢复的第 1、2 次及耗尽、重绑后的运行上下文、重复归档和显式 native 槽位。冻结游标持久格式、预算算法、检查点顺序和读链调度。分支 `codex/research-read-attempt-boundary-20261123`。14 个文件的离线影响集 202 项通过；与 #631 试合并后另跑 14 项，全部通过。Ruff、diff-check、编译、mypy 115/125 通过。 `priority=P1`、`loop=static`、`owner=orchestration/read-attempt-recovery`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- 下一片梳理普通读取循环的停读原因与已派发候选集合，只整理它们如何生成剩余候选的调度诊断，保持停止判断和指标不变。

### 2026-11-23 证据摘要写入与终态发布边界（第五片）

- 分支 `codex/research-evidence-brief-staging-20261123` 从 `main@b1f4a7545485d6fb0a172e333129503942553873` 独立分出。#633 的精确 PR CI 45171532764 成功且无阻断评审，已合入 `main@f5baf15e70eada611632902c49a33e6da6afa9c4`，本分支已重挂到该基线。重挂后摘要、恢复、硬预算和选择诊断的定向复核 30 项通过。主线 push CI 45173749984 首次查询在跑。
- `ActiveResearchPublisher.stage_brief` 根据调用时提供的已有 Gate 决策、当前状态和共享来源缓冲区生成原有摘要，写入调用者提供的当前上下文并返回同一个对象。持久键 `claim_engine_evidence_brief` 保持，执行器原常量导出继续可用。
- 恢复待结算、正常 gating 和硬预算退出均共享摘要写入。正常 gating 先更新 Gate 状态，两条其他路径沿用原状态。各自的检查点、诊断和终态写入位置沿用原流程。通用异常路径继续独立投影条件证据，只用于原有终态格式化。
- 单测验证重绑后使用当前上下文和来源且阶段写入不调用仓储。端到端恢复测试复用提取崩溃夹具，覆盖 gain 检查点前后崩溃，断言恢复后有摘要且不重跑已完成的检索读取。硬预算和波次终止的共用恢复测试核对持久 Gate 与摘要一致。原基线强化后的端到端场景 4 项通过；本片在该基线的 12 个影响文件共 220 项通过。Ruff、diff-check、compileall、mypy 115/125 通过。
- `priority=P3`、`loop=static`、`owner=orchestration/evidence-brief-staging`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。下一片整理 Tier 2 漏斗诊断，保留常规 gating 和硬预算退出的采样位置及恢复待结算的原行为。

### 2026-11-23 主动研究恢复边界（第一片）

- 集成基线为 `main@880d5ef3ac7a9bfe63e8acc4d1848ca878a9734c`。#626 观测、#624 模型政策、#625 预算准入按各自精确 PR HEAD 的成功 CI（45144793550、45144801592、45144791386）合入；主线树与 58 项本地组合回归对应的代码树一致。
- **冻结恢复顺序**。分派层继续提供已加载的 Claim Engine 状态。执行器在取得 operation lease 前先验证 Deep；恢复组件从取得租约后返回的快照复制顶层 context、增加本次运行编号、重新验证 Deep、读取种子、载入可用游标或使用空游标、依次恢复中断模型与外部尝试、脱离快照的结果缓冲区。执行器随后组装各职责的上下文。第一次检查点仍在本次 active 检查后、任何物理模型或检索读取前。持久键、恢复次数和 Deep 墙钟起点沿用原契约。
- **冻结检查点和预算结算**。可选 stage 更新 → 采样已用时间并投影预算 → 写入游标与 Claim Engine 投影 → 绑定内存状态 → 以 operation ID 持久化 → 绑定仓储返回的上下文。投影失败仍保留已生成的内存状态并跳过写入。模型开始保持取消检查 → 预算检查 → inflight → 检查点 → 网关预留与发送；完成写入内存审计，之后由语义结果检查点持久化。检索读取继续使用波次配额和现有 HTTP/Browser envelope；钱与发送次数由模型支出守卫负责。
- **共享状态归属**。`ActiveRuntimeLiveValues` 提供当前状态、游标和上下文；结果缓冲区供读取、证据接纳、检查点和发布共用；候选排名与评估存储归 `ActiveAssessmentResultContext`；读取计数与字符用量共享波次配额；发布归 `ActiveResearchPublisher`；计时与重试观测使用同一运行的 `TimingLedger`。下一片从普通证据读取循环核对标记起止、读结果投影和配额写入的共同依赖，保留检查点和取消检查位置，再处理相邻重复测试夹具。
- **本片**。`codex/research-recovery-boundary-20261123` 将恢复组装归入 `ActiveResearchRecovery`，并通过两种 Deep 损坏场景和检查点顺序回归锁住上述边界。离线影响集共 193 项。主体运行通过 191 项，两项新增用例的模拟网关缺少实例字段，改用真实网关和离线模拟客户端后，与更新后的检查点顺序测试一起复核 30 项通过。Ruff、diff-check、应用编译通过，mypy 115/125，无新增。 `priority=P3`，`loop=static`，`owner=orchestration/recovery`，`dynamic_evidence=not_run`，`budget_authorization=not_applicable`，`decision=engineering-only`。

### 2026-11-22 无生产调用的 Understanding 直接写入口退役（P3 静态候选）

- **业务性质**：`LearningTruthRepository.create_understanding_evidence` 允许独立事务插入掌握度证据，要求目标 ClaimRevision 存在，却未附带 Goal→Revision 关系绑定、ReviewAttempt CAS/replay 或同事务 Goal 导航更新。当前 `commit_review_attempt` 和 `commit_semantic_closure` 才分别承载正式复核与语义闭环的事务边界。
- **调用证据与纠错**：静态测试 `tests/test_learning_mastery_isolation.py::test_create_understanding_evidence_has_no_production_caller` 只证实 `src/` 生产调用为零；第一次提交误称测试仅一处使用，精确 HEAD 的 pytest 随即揭示 `test_full_golden_journey`、`test_learner_model_integration`、`test_learning_mastery_runtime_isolation`、`test_learning_resume`、`test_review_turns` 等测试夹具仍直接调用，造成大量失败。现已逐处迁移，不能将生产无调用误当全仓无依赖。此接口允许绕过 Goal 与 Revision 绑定的业务约束，因此仍应整体退役而非保留兼容假入口。
- **删除与迁移**：删除 `src/repositories/learning_truth_repository.py` 的该 19 行直接写入口；关系归一化测试通过 `commit_revision(goal_id=goal.id)` 绑定，再走 `commit_semantic_closure(goal_id, understanding, results)`。同步迁移 Golden Journey、Learner Model、Learning Resume 与 Review Turns 的真实夹具；M6 负控改为从已绑定的 Goal→Revision 查询合法目标，再由现役原子写入模拟越权写入，不改变“研究/UI 不得改写持久掌握度”的断言。删除旧接口对应的静态零调用测试及白名单，原有流程断言、回滚和 CAS 保护继续保留。
- **刻意保留**：`_validate_understanding_results`、`_insert_understanding`、事务中的写入/回滚、两条现役提交接口、所有其它静态写入隔离和路由负控、SQLite migration/schema 均不动；不引入替代适配层或允许新的写入入口。相关测试文件仍为现役测试，无需改变 `tests/stage_gates.json` 注册。
- **验证**：基于 `main@52636c4` 的独立分支 `cleanup/retire-unowned-understanding-writer-20261122`；新 HEAD pytest/Ruff/CI 结果尚待出炉。没有调用数据库、付费模型或真实用户数据；P3/static/learning-truth/engineering-only。


### 2026-11-23 普通证据读取结果与波次配额（第二片）

- `ReadWaveResultContext` 复用现行读链投影、同一个波次配额和来源缓冲区。顺序为选取可用结果、截断正文、成功时扣一次读取与截断后字符数、写来源并按原条件附加视觉证据、从最新 live state/cursor 投影预算。失败读写入现有失败来源记录，读取数与字符数不增加。
- 执行器继续负责调度及外部读取、两次取消检查（读尝试归档前后）、采用已投影状态、记录读历史及检查点。空链提前退出，Deep 种子和线索页沿各自路径更新同一个波次配额。仓储契约、金额/发送预算、回退链与发布规则沿用现行实现。
- 成功与失败场景复用一个参数化测试，覆盖截断扣费、来源先写、视觉完成后才采样预算时钟及重绑后的状态。分支 `codex/research-read-result-boundary-20261123` 从 `main@880d5ef3ac7a9bfe63e8acc4d1848ca878a9734c` 独立分出。读链、波次配额、读取调度、线索页、Deep 种子、检查点、视觉证据与完整主动研究执行器等 14 个测试文件共 169 passed。Ruff、diff-check 和应用编译通过，mypy 115/125，无新增。恢复 PR #630 自有 CI 和审阅。本片 `priority=P3`、`loop=static`、`owner=retrieval/read-result-accounting`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- 下一片梳理外部尝试编号耗尽分支和正常读链归档所共享的候选、游标与诊断写入，保留耗尽记录和空链跳过的不同语义。

### 2026-11-22 B5 一次性真实 SearXNG Smoke 工具及自测退役（P3 静态候选）

- 旧 `tools/run_research_active_smoke.py` 是 B5 阶段固定一轮真实 SearXNG/模型的手工执行器，带单独的 `_searxng_success` 报告判断；现行运维由 `tools/studyctl.py`/`studyctl_live.py`、现行研究/读取/预算/发布和受控真实任务验证承担，不以旧 B5 工具作为产品入口。
- 定向引用审计：当前 README、AGENTS、docs 索引/当前交接、`.github/workflows/ci.yml`、`studyctl*` 运维入口、主动研究执行器和适配器没有引用旧脚本；`tests/test_active_research_runtime.py` 只有 `test_smoke_searxng_success_requires_ok_results` 加载脚本并验证其自有报告函数，未执行真实检索或正式检索准确性契约。
- 整链删除旧 B5 脚本及其唯一专属自测和测试专属 `pathlib.Path` 导入。不删 `tests/test_active_research_runtime.py` 内真实研究波次/读取/取消/搜索回退回归；不删正式 SearXNG 路由、预算、日志、工具、配置或门禁。本批无需移除整个测试文件在 `tests/stage_gates.json` 的注册，不需要兼容空实现。
- 原 B5 输出仅在历史 Git 和保存记录中可追溯；不以旧 smoke 的通过/失败替代现行动态质量判断。未执行真实搜索或付费模型。分支 `cleanup/retire-b5-active-smoke-20261122` 基于 `main@52636c4`，须通过精确 HEAD 的 Ruff/pytest CI 后才可合并；若更广义调用方在 CI 中出现，先复核使用场景再决定是否退役。
- `priority=P3`、`loop=static`、`owner=orchestration-contract/tooling`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。与 Release Benchmark 退役 #615 独立。


### 2026-11-22 研究执行器旧导出收口候选（P3 静态）

- **范围**：只清理 `src/application/active_research_runtime.py` 的 5 个未由执行器调用的转发符号：`MAX_RESEARCH_MODEL_ATTEMPTS`、`ACTIVE_RESEARCH_WAVE_BASELINE_KEY`、`ACTIVE_RESEARCH_COVERED_CLUSTERS_KEY`、`merge_covered_clusters`、`ACTIVE_RESEARCH_ASSESSMENT_INPUTS_KEY`。真正所有者模块、具体功能与持久化键值不删；`ACTIVE_RESEARCH_ASSESSMENTS_KEY` 仍为正式导出。
- **测试迁移**：`tests/test_active_research_runtime.py` 的波次基线与覆盖率常量改从定义模块直接导入；对应模块自己的契约测试原样保留。没有额外环境开关、适配器或独占测试需要删除。
- **边界与证据**：源文件逐项核实上述 5 个名称只有导入处，无自身执行调用。此变更不调整恢复/检查点顺序、费用、检索读取、模型派发、证据投影或发布。基线为 `main@42329be`；分支 `cleanup/remove-remaining-runtime-aliases-20261122`。当前仅完成范围审计与精确文本替换，尚无本地 pytest/Ruff 或精确提交 CI 通过证据。须待本分支新 HEAD 的 CI/审阅合格才能合并；不可复用 #613 的 CI。
- **决策**：`priority=P3`、`loop=static`、`owner=orchestration-contract/reexport-cleanup`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。下一片若继续删别名，应从真实消费者定位，不以字符串单次出现替代全仓静态/动态引用证明。


### 2026-11-21 Deep 种子投影与来源发布边界（#589 重挂候选）

- Deep 本地种子由 `project_deep_seed_source` 纯投影生成来源记录，再经 `ActiveResearchResultBuffers.upsert_selected_source` 发布；字符预算扣减、状态投影、读取历史和 checkpoint 保持原顺序。来源缓冲区的首匹配覆盖与列表别名语义保持不变。
- 清除旧 `_deep_seed_materialization` 隐式发布方法和无独立调用的 `upsert_source_record` 转发；既有测试覆盖空内容、字符预算、无发布副作用、来源更新别名。新 HEAD 的 CI 通过后才可合并。

### 2026-11-21 旧式隐藏 Wigolo HTTP 升级执行链整组退役（P3 静态减负片）

- **可达性**：正式主动研究已通过显式 `native_http -> wigolo_http` chain executor；对研究/读取生产模块的定向扫描未发现 `escalate_read()` 的模块外生产调用。旧 `EscalationOutcome`、`_resolve_headroom`、`_record_attempt` 与 `_transition` 只支持原隐藏调用和历史 parity 测试，不再承担证据、恢复或计费权威。
- **整链变更**：从 `read_escalation.py` 删除旧隐藏执行函数、结果对象、独占诊断辅助和旧导出，留下现行 `wigolo_http_execution_plan`、`run_envelope_*`、`escalation_mode` 和 browser opt-in；同步改写 `test_wigolo_http_executor.py` 为正式执行器的直接预算/拒绝/超时/失败/计费/链路测试。退役 `test_read_escalation.py` 的历史执行负控，把其仍有效的 HTTP/Browser 并发隔离、mode/adequacy/adapter/真实 backend 限时测试迁到 `test_wigolo_reader_policy.py`，并替换 `tests/stage_gates.json` 两处旧测试文件引用。
- **保留**：ActiveResearchGateway 的真实升级后端工厂与注入 seam、Wigolo正式执行器、读取链退路、SSRF/URL 和预算保护、B-Search Shadow 的入口/开关/遥测/隔离设施不动。保留两个阶段门覆盖，同一旧式 parity 双跑不再作为产品正确性依据；环境变量 `RESEARCH_WIGOLO_ESCALATION` 和相关 budget env 仍有正式消费者，不删除。历史归档文档维持原貌。
- **门禁**：`priority=P3`、`loop=static`、`owner=retrieval/retired-hidden-escalation`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。精确 HEAD CI、审阅及阶段门路径有效性通过后合并；不跑付费模型。

### 2026-11-21 无消费者读取升级状态退役（独立 P3 静态减负片）

- **真实调用与无消费者证据**：active_research_runtime 的 read_once 只向 read_escalation.set_escalation_runtime_context 写入三个标量；read_escalation 的 _RUNTIME_CONTEXT 没有读路径，Wigolo 使用现行显式 hard_seconds_left 与 run_envelope_*。该死字典既不是正式 budget ledger，也不控制读取、发布或恢复。
- **删除范围**：删 _RUNTIME_CONTEXT、setter、__all__ 导出、read_once 写入；同步删除 build_production_gateway_read 只为死 setter 存在的 hard_seconds_left 参数/字段和两处调用方传参，以及重复定义的 tier/模式常量。保留 retrieval_attempt_seq 的真实 metrics 写入，Wigolo/read-site 的 hard_seconds_left 与 B-Search Shadow 全部不动。
- **测试/配置边界**：没有独占该死 setter 的测试、环境变量或阶段门。已有研究执行、读取升级、Wigolo parity、窗口/预算、恢复与发布回归必须保持，不新增兼容重导出。
- **门禁**：priority=P3，loop=static，owner=retrieval/retired-read-context，dynamic_evidence=not_run，budget_authorization=not_applicable，decision=engineering-only；仅凭本次精确 HEAD CI 与审阅决定合并。

### 2026-11-21 并发研究 HTTP/Browser Envelope 账本隔离（P0 静态候选）

- **复现原理**：旧 `read_escalation._RUN_ENVELOPE` 是进程级两键字典；研究 A 的实际读取消耗可能被研究 B 的启动重置清零，研究 B 的耗时亦可能计入研究 A。既有 `reset_run_envelope` 只按 tier 归零、没有 run 标识，因此进程级字典不符合 per-run 契约。
- **最小修复**：采用 `ContextVar` 存储 HTTP/Browser 两项耗时，读/写不再跨并发执行上下文共享；每次扣费以 copy-on-write 更新，避免 asyncio 任务继承同一个可变字典；正式运行起点仍分别重置两 tier。保留冻结 3 秒门槛、原准入/超时、物理扣费时机、checkpoint/恢复和证据发布；B-Search Shadow 原样保留。
- **负控与范围**：在既有 `tests/test_read_escalation.py` 中覆盖两个线程交错重置与扣费、异步同级任务隔离、同一上下文内 HTTP/Browser 分账。既有读取升级、Wigolo legacy/explicit parity 与完整主动研究回归继续保留。此修复针对同一线程/async task 执行一次研究的常规调用链；若未来将单个研究的读取扣费拆到独立线程，必须显式传递运行账本，不可假定 ContextVar 自动跨线程传播。
- **门禁**：`priority=P0`（读取预算完整性）、`loop=static`、`owner=retrieval/envelope-concurrency`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本批须在精确 HEAD 的 GitHub 后端/集成 CI 与审阅合格后才合并，动态付费测试不运行。

### 2026-11-21 旧 HTTP Envelope 包装接口退役（独立 P3 静态减负片）

- **用户决定**：B-Search Shadow 保留，`research_shadow_seam`、三处研究观测入口及与学习状态共享的隔离机制不动。只退役 `read_escalation.py` 的四个 `*_http_envelope` 兼容包装接口。
- **调用关系及迁移**：研究执行器启动时改用 `reset_run_envelope(TIER_HTTP)`；Wigolo HTTP Executor 的单参数扣费回调用 `partial(charge_run_envelope, tier=TIER_HTTP)` 显式绑定 HTTP；旧升级流程直接使用 `run_envelope_remaining_ms(TIER_HTTP)` 和 `charge_run_envelope(latency_ms, TIER_HTTP)`；全部相邻预算/读链测试使用同一正式接口。移除四个只转发的旧函数，不新增兼容重导出。
- **冻结契约**：HTTP 与 Browser tier 的额度隔离、现行成功/异常路径的原有扣费语义、预算准入拒绝、超时上限、恢复/checkpoint 与来源发布行为均不变；不修改模块级 `_RUN_ENVELOPE` 账本。账本没有 `run_id` 键，跨并发 run 隔离属于后续独立正确性核查，不与兼容 API 退役混做。没有因函数删除而失效的环境配置或阶段门文件引用。
- **门禁**：本批 `priority=P3`、`loop=static`、`owner=retrieval/http-envelope-compat`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；影响集包括 `test_read_escalation.py`、`test_wigolo_http_executor.py`、`test_active_research_runtime.py` 及预算/恢复相邻回归。仅在精确 PR HEAD CI 成功并完成审阅后合并。

> **当前收口**：#588 历史 RQCE Shadow 退役以精确 CI `44797083430` 成功合入 `main@13d4e3cda8fc1f2dba3f3d191bbe3b845aadd9c4`；#590 早期 Quality Gates 退役的精确 HEAD `6047ab77ca4aa663ab1ee3be806c7049781264a5` 经 CI `44800303084` 成功、审阅/线程无阻断，以 SHA 保护 squash 合入 `main@9eb9671ff71e5291951a248a11102d29d4c73bb4`。当前独立清理片：News 两条已无独立职责的 Web 适配门面；#586/#587/#589 是其他研究执行开发分支，未经其维护者整合不接管重挂或复用旧 CI。

### 2026-11-21 线索页物理读取生命周期收敛与恢复重试计数修复（独立 P0 静态片）

- **冻结检查点与职责边界**：Deep/普通来源读取、证据提取、线索发现模型调用、发布、持久 schema 与费用模型均不动。新增 `ActiveLeadReadAttemptContext` 统一线索页读取的外部尝试起止、网关异常归档、线索 ID 投影和成功读取额度扣减；执行器仍在原位执行 `start → checkpoint → gateway → finally finish → checkpoint → ensure_active → complete → checkpoint`，所以崩溃前的 inflight 记录、取消检查、成功/失败写入顺序和 `checkpoint_timing.caller=execute` 诊断标签不变。每次完成均读取最新 `ActiveRuntimeLiveValues`，波次额度由调用方现场提供，不缓存游标/状态快照。
- **P0 负控发现与修复**：原 `_attempt_number(cursor, f"lead:{candidate_id}")` 不匹配持久恢复写入的 `research_lead_read:{run_id}:{candidate_id}:attempt:{n}`，连续进程中断会误将第二次仍计为第一次；改为仅匹配原有**完整调用 ID 的稳定前缀**，保留旧 ID/恢复结构，且不混入同候选的证据读取和相似候选 ID。新增两次中断拒绝第三次、跨 checkpoint 重绑、失败仍完成外部尝试但不扣额、取消后不写入线索 ID 的定向负控；端到端线索页场景追加检查点调用者标签约束。原先三项线索相关基线 **3 passed**；新主动研究执行器、线索、读额度、checkpoint、发现诊断、读取尝试、波次与计时影响集 **131 passed / 85.99s**，阶段门契约 **10 passed / 1.03s**；全库 Ruff、应用编译、diff-check 通过，mypy **115 current / 125 allowed，无新增**。
- **交接**：基于 `main@9eb9671ff71e5291951a248a11102d29d4c73bb4`，独立分支 `codex/lead-read-lifecycle-context-20261121`；`priority=P0`（恢复后外部重试额度完整性）、`loop=static`、`owner=research/lead-read-lifecycle`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`，无真实检索或付费模型。**下一片**：推送独立 PR，核对精确 HEAD CI / 审阅和可合并性后再合入；其他开放的 #586/#587/#589/#591/#592 各守原职责，不复用它们的 CI 证明。

### 2026-11-21 News 旧 Web 搜索/正文读取门面退役（独立 P3 静态减负片）

- **调用关系**：`src/web/gateway.py::WebSearchGateway` 与 `src/web/article_reader.py::ArticleReader` 只被 `src/application/news_service.py` 两个默认依赖工厂实例化。二者各自不做业务决策，仅转发给现行 `src/news/rss_fetcher.fetch_news_items`、`src/news/article_fetcher.enrich_news_items_with_article_text`；`WebSearchGateway.warnings()` 没有任何调用方。无 API/CLI、其他生产服务、CI、阶段门、配置或专属测试引用这些类。RSS 警告的真实源函数仍被诊断与负控使用，不能随门面删除。
- **整链删除/边界验证**：删除两个转发模块及 `NewsService` 的旧导入；默认 `NewsDependencies.search/enrich` 直接调用真正新闻实现，保留 `query → query_text`、条数、正文长度和原 `query_text` 参数传递，依赖注入签名不变。新增一个针对真实默认依赖而非已删壳的无网络参数转发负控；保留 NewsRun 阶段、重试/事务、安全模式、RSS 缓存/去重、正文域名安全与读取预算的原始测试。没有需要删改的配置、环境变量或阶段门注册。
- **证据/交接**：原新闻服务/微信/新闻重定向组合 **40 passed / 2.91s**；修改后新闻服务、API、跨层、微信、新闻重定向/正文与读取质量 **97 passed / 8.22s**，相邻订阅源诊断、正文解析、News 读取安全、URL/域名、News 证据/群聊/缓存 **98 passed / 7.76s**，合计不重复 **195 passed**。全仓 Ruff、编译、diff-check 通过，mypy 基线 **115 current / 125 allowed、无新增**。起点 `main@9eb9671ff71e5291951a248a11102d29d4c73bb4`；`priority=P3`、`loop=static`、`owner=news/retired-web-delegates`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。**下一片**：提交独立 PR，凭精确 HEAD CI/审阅后合并；不以单纯没有静态导入为由删除通过配置/前端入口启动的测试服务或历史证据。

### 2026-11-21 晚到候选模型尝试恢复与游标交接收归执行上下文（独立静态片）

- **实际问题/职责**：`_late_admission_tail` 用独立的 `:late` 逻辑调用标识检查重试余额，但正式 `RuntimeCandidateAssessor.assess()` 的实际模型回调及持久审计使用 `:1`；从已中断的尝试恢复时，尾部可能漏算已使用的尝试。另一个隐蔽边界是模型 `started/finished` 回调会更新 live 游标，函数却返回进入时的旧 `cursor`，执行器赋值会覆盖已写入的模型审计。
- **整合与冻结**：尾部评估改用同一个 `ActiveModelAttemptContext` 负责最新游标的尝试号、开始时预算/取消判定与 inflight checkpoint、完成时内存审计；删除尾部单独直调 `_model_attempt_start` 及两枚分散回调参数，使用与正式候选评估实际网关一致的调用标识。返回最新 live 游标供外层保存，避免回写旧快照；不改模型真实执行次数上限（二次尝试）、网关、预算扣费权威、checkpoint 位置/顺序、持久化格式、搜索/读取、Evidence Gate 或发布。
- **负控与边界**：新增在策略检查后游标重绑的恢复负控：中断一次时只准尝试二；已经中断两次时拒绝第三次，且不发起评估。新增真实模型尝试回调模拟：启动先 checkpoint inflight、完成后仅留内存审计，尾部返回保持该审计，不提前做语义完成 checkpoint。原晚到候选场景改共用单一测试构造器并直接绑定现行模型上下文，移除七处重复的空 lambda 事件替身；历史模型计数单测从真正所有者 `src.web.research.runtime` 导入，不保留执行器兼容导出。
- **静态交接**：独立分支 `codex/late-tail-model-attempt-context-20261121`，基线 `main@9eb9671ff71e5291951a248a11102d29d4c73bb4`，与在途 #586/#587/#589 不叠加；直接尾部/模型尝试负控 **28 passed**，完整晚到候选、主动研究执行器、模型尝试/策略、基础恢复游标、预算时钟、波次结算、checkpoint、错误契约和运行时观测影响集 **192 passed / 189.22s**。全仓 Ruff、Python 编译、diff-check 成功，mypy baseline **115 current / 125 allowed（无新增）**。精确 PR HEAD CI/审阅仍须独立完成。`priority=P0`（恢复后第三次模型物理尝试的预算完整性风险）、`loop=static`、`owner=orchestration/model-attempt-recovery`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；未发起真实模型、外部检索或付费实验。**下一片**：以精确 HEAD CI 和无阻断审阅收口本片，再决定是否扩展模型调用/预算其他隐式依赖。

### 2026-11-21 News 旧式读取包装与闲置重定向执行器整链退役（独立 P3 静态减负片）

- **真实调用图**：新闻 RSS 获取现行调用 `resolve_news_link_metadata`，正式正文读取、工具网关与新闻丰富化使用 `fetch_article_read_result`。字符串返回的 `resolve_news_link`、二元组返回的 `fetch_article_text_with_method` 在 `src/`、`tools/`、工作流及配置中均无调用方，只有历史测试在用。`article_fetcher._SafeHTTPRedirectHandler` / `_SAFE_OPENER` 的实际 opener 没有生产调用方；旧测试对这个对象打 monkeypatch 并不触及现行 `safe_fetch_result`。这些旧入口与无效模拟不能当作真实安全保护。
- **成组删除与负控迁移**：删除两条旧包装、闲置 `urllib` 重定向处理器、对应导入和只检查包装转发的模拟测试。将缓存读取、Jina/Firecrawl 启用与顺序、Google News 解析的独特断言改测真实结构化结果，移出混杂于微信状态测试的旧模拟；新增实际 `safe_fetch_result` 返回非公网最终地址时拒绝并且不进入本地/Jina/Firecrawl 的安全负控。保留真实 `_is_fetchable_article_url`、`safe_fetch_result`、`ArticleReadResult`、RSS 元数据、正式获取/去重/发布及所有原预算/域名安全规则。不改服务配置：无过期环境变量、CLI、阶段门或 CI 注册需要删除。
- **静态证据/交接**：修改前直接新闻/链接/读取集 **77 passed**；修改后链接、微信、结构化阅读、真实重定向与新闻服务 **78 passed / 6.47s**，相邻 News 仓储/查询、读取网关、DOH/HTTP 保护及服务流 **81 passed / 7.47s**，合计不重复 **159 passed**。全仓 Ruff、编译、diff-check 成功；mypy 基线 **115 current / 125 allowed，无新增**。初始代码基于已合并 #583 的 `main@56e188642a4fff1dd85d13f5d62fa8c2e56b871e`；#584 课后旧生成器的精确 CI 成功并合入 `main@000f4efb508b792698416e6002c96a8a9b00694e` 后，本片干净重挂到该基线，生产代码零冲突，需重新获取新精确 HEAD CI；`priority=P3`、`loop=static`、`owner=news/retired-read-compat`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。未运行外部搜索/浏览器或付费模型。**下一片**：先按新精确 HEAD CI/审阅合并本片；继续从现有 News/学习后端的真实入口扫描测试专用兼容逻辑，不机械删除数据恢复或安全降级分支。

- **#584 合并后的重挂复核**：`main@000f4efb508b792698416e6002c96a8a9b00694e` 上，News 正式读取、链接、微信、仓储、阅读安全、新闻服务与相邻 WebLookup 组合 **99 passed / 9.47s**；全库 Ruff、编译、diff-check 和 mypy **115/125** 均通过。旧 PR HEAD 的 CI 不会被复用于重挂后新 HEAD。
### 2026-11-21 RQCE 历史 Shadow Runner、停机兼容层及专项测试整链退役（独立 P3 静态减负片）

- **可达性/职责**：`src/evals/research_quality_runner.py` 是 P0-C3 历史录制稿 → 假想 Shadow State 的离线模拟，现行 `src/` 生产执行、`tools/`、API 路由、资格验证命令与 CI 工作流均不调用；消费方只有 `tests/test_research_quality_runner.py` 和 `src/evals/__init__.py` 导出。其 `src/web/research/stop_gate.py` 仅被此模拟及 Shadow 专项测试调用，`evaluate_shadow_stop(legacy_would_stop=...)` 从不控制正式研究终止。三个 `safe_assess_*` 异常吞咽壳以及两个 all-claims 聚合器也只有旧 Shadow Stop 和专属测试消费。
- **整链处理**：删除历史 Runner、Shadow Stop、两份专属测试、三个 fail-soft 壳、两个无实际消费者的全 claim 聚合器，移除 `src/evals` 和 `src/web/research` 的旧公开导出；删除 Claim-Evidence/Conflict/Coverage 测试内 3 个重复的 Shadow 停机组合断言及只验证旧壳/聚合器的用例。同步清除 `tests/stage_gates.json` 六处旧 Runner 专项测试注册，维护阶段门本身的引用校验。历史存档文档保持为当时的证据快照，不伪造新的运行记录。
- **保留的真契约**：正式 `src/application/research_stop_gate.py`、生产 `evaluate_evidence_gate()`、读/检索/模型/预算、Evidence Gate 与发布全部保持不变；`src/evals/research_quality.py` 的冻结语料契约仍被 `release_benchmark_plan` 使用，Claim-Evidence/Conflict/Coverage **单 claim** 真评估器仍被研究摘要、视觉资料和多模态资格验证使用。无需删除现行 release benchmark 任务/配置，也不引入兼容重导出。
- **验证/交接**：修改前该直接影响集 **102 passed / 6.51s**；新代码在 `main@56e188642a4fff1dd85d13f5d62fa8c2e56b871e` 的独立分支 `codex/retire-rqce-shadow-runner-20261121` 上完成 Claim/Conflict/Coverage、Evidence Gate、冻结语料/陷阱、Release Benchmark 计划/注册、多模态资格验证、阶段门、Eval Gate、研究摘要及**完整主动研究执行器**组合 **242 passed / 150.66s**。全库 Ruff、Python 编译、diff-check 成功，mypy 基线 **115 current / 125 allowed，无新增**。本片共 15 文件，净删除约 **1980 行**；`priority=P3`、`loop=static`、`owner=retrieval/retired-shadow-eval`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；不宣称真实用户答案质量改善。**下一片**：提交独立精确 HEAD CI/审阅，与 #584/#585 按当前主线次序整合；不侵入真正持久化、预算和证据发布契约。

- **#584 合并后重挂复核**：已合并课后旧生成器 #584 的 `main@000f4efb508b792698416e6002c96a8a9b00694e` 仅在本 handoff 出现并列新增冲突，双方记录均保留；旧 Shadow 的实现、测试、公开导出和阶段门删除内容没有源代码冲突。重挂后 Claim-Evidence/Conflict/Coverage、Evidence Gate、研究摘要、Release Benchmark、阶段门以及 #584 正式学习收束组合 **109 passed / 8.56s**；全库 Ruff、编译、diff-check 与 mypy **115/125** 通过。旧 #588 HEAD 的 CI 不得借给重挂后新 SHA。

- **#585 合并后最终组合复核**：#585 News 的精确 HEAD `c8db91628aa3b4bc57dea710e0e05dab7595de62` CI `44792588785` 成功且审阅/线程无阻断，SHA 保护 squash 合入 `main@9bb47844b65b4339ce6024c09d7e005fdf894c8e`。本 Shadow 退役片只与新闻交接文档冲突，保留双方完整记录；在该主线上完成 **完整主动研究执行器**、正式 Evidence Gate、Claim/Conflict/Coverage、Release Benchmark、阶段门与 News 安全/服务相关组合 **207 passed / 91.02s**，全仓 Ruff、编译、diff-check 及 mypy **115/125** 继续通过。重挂后新精确 PR HEAD 的 CI 和审阅为唯一合并门禁，先前 CI 全绿不直接转借。

- **#588 最终合并验收**：重挂 #585 后的精确 HEAD `2fb035003008620a6d8a3b426b1ddc2f3faaac21`，PR CI `44797083430` 的分类、前端、完整后端、真实栈浏览器检查全部成功；审阅及未解决线程均为零，合并可行。以 `expected_head_sha` 保护执行 squash，已合入 `main@13d4e3cda8fc1f2dba3f3d191bbe3b845aadd9c4`。这是正式清理的工程证据，不代表真实模型动态质量实验。


### 2026-11-21 旧离线 Quality Gates 评测套件及全部专属场景退役（独立 P3 静态减负片）

- **精确调用关系**：`src/evals/quality_gates.py` 的 `evaluate_answer_grounding_case`、`evaluate_tool_routing_case`、`evaluate_workflow_event_case`、`evaluate_memory_safety_case`、`evaluate_url_safety_case` 和 `evaluate_pedagogy_dialogue_case`，只被两份旧专项测试及 `src/evals/__init__.py` 的兼容重导出引用；没有生产、CLI、发布质量验收或 CI 单独调用方。它使用字符串匹配与自定义工作流状态表再评价已有业务行为，属于早期离线模拟，不能代替真 Evidence Gate、工作流仓储或教学服务测试。
- **成组删除**：移除该 241 行模拟实现、`tests/test_eval_quality_gates.py`、`tests/test_pedagogy_quality_gates.py`、其独占的六份 JSON 伪场景，及 `src/evals` 六个旧导出；同步移除 `teaching_voice` 阶段门对已删专项测试的注册。不保留第二套 eval 判定适配层，也不更改仍有真实调用方的 `src/evals/research_quality.py`、release benchmark、Quality-0 实际离线任务评分和持久化协议。
- **保留真实契约**：教学的 `PedagogyEvaluationService`、真实聊天教学路由、`WorkflowStore` 事件记录、记忆写入权限、`is_public_http_url` 与域名策略、正式 RAG 工具检索与答案发布保护均保留各自直接或端到端负控。删除的是模拟器自己的评估逻辑及其测试，而不是这些正式业务规则。
- **证据/下一片**：删除前旧套件与正式相邻影响集 **108 passed / 15.32s**；删除后正式教学、路由、工作流、记忆、URL/域名、发布与阶段门组合 **129 passed / 14.72s**。全仓 Ruff、Python 编译、diff-check 成功；mypy **115 current / 125 allowed，无新增**。基于已合并 #584 的 `main@000f4efb508b792698416e6002c96a8a9b00694e` 独立分支 `codex/retire-eval-quality-gates-20261121`，删除模块和专属测试/配置 11 文件 721 行（不含本交接）；`priority=P3`、`loop=static`、`owner=learning/retired-quality-harness`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。无付费模型/真实用户动态对比，不宣称学习质量提升。**下一片**：独立精确 HEAD CI/审阅；在 #585/#588 合并后按新主线重挂并复核，旧 CI 不转借。

- **#588 并行候选预组合验证（未推送）**：在已合入 #585 的主线之上，临时把本质量门禁删除与 #588 的 Shadow Runner 删除叠加，`src/evals/__init__.py` 与 `tests/stage_gates.json` 均自动正确合并，唯一手工冲突为并列交接文字。教学/聊天/工作流/记忆/URL 安全/发布、正式 Evidence Gate、Claim/Conflict/Coverage、冻结评测/Release Benchmark 与 Quality-0 共 **235 passed / 24.49s**，Ruff、编译、diff-check、mypy **115/125** 均通过。这仅是本地组合负控，**不是**本 PR 的最终独立远端 HEAD；等 #588 经新 SHA CI 合入 main 后，必须将本片单独重挂和推送，不能将本地叠加的 #588 历史提交直接推到本 PR。

- **#588 合并后独立重挂复核**：#588 按精确 HEAD 门禁合入 `main@13d4e3cda8fc1f2dba3f3d191bbe3b845aadd9c4` 后，仅重放本 #590 的质量门禁清理提交（不携带 #588 历史提交）；重挂自动完成、无冲突，12 个文件，代码与独占测试/场景删除 721 行（不含交接记录），原组合代码树 `6e544458ef14a8935216edd85a03d03ef3608502` 与重挂后复核树逐字节一致。正式教学、聊天、路由、Workflow、MemoryRun、URL/域名、LocalKnowledge、发布、Evidence Gate、Claim/Conflict/Coverage、Release Benchmark、Quality-0 与阶段门 **260 passed / 25.39s**；全库 Ruff、编译、diff-check 通过，mypy **115 current / 125 allowed**。`priority=P3`、`loop=static`、`owner=learning/retired-quality-harness`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。**下一片**：推送本独立 PR 的新精确 HEAD，经 CI 和无阻断审阅后以 SHA 保护合并；不复用旧 HEAD 的绿色结论。

### 2026-11-21 搜索尝试快照与实时计时诊断职责分离（独立 P3 静态片）

- **状态所有权**：`ActiveSearchQueryExecution` 原同时以尝试开始后冻结的 `context` 写搜索来源/发现序号、又以它记录 `phase_seconds.search`，使计时诊断成为唯一未使用 `ActiveRuntimeObservationContext` 的研究阶段。现保留原 `context`/`cursor` 作为本次查询的**冻结归因快照**，只将阶段计时回调改由已存在的实时观测上下文负责；搜索结果/供应商审计、查询线索与 slot 计算仍使用原快照。读取/模型的调用与预算权威不变，不创建第二份状态或 checkpoint。
- **冻结顺序与负控**：保留 `attempt-start checkpoint → search phase begin → gateway.search_detailed → provider audit → search provenance → phase end (finally) → external-attempt finish checkpoint` 的所有操作位置。新增成功和超时异常下的模拟上下文+游标整体重绑负控：搜索诊断留在尝试快照，计时只写最新 live context，异常仍不伪造 provider audit。旧基线搜索/运行时观测 **9 passed**，改后直接负控及基线 **11 passed**。不改检索/模型调用数、额度、deadline、cursor 恢复 schema、Evidence Gate 或发布。
- **静态验证与交接**：基线 `main@56e188642a4fff1dd85d13f5d62fa8c2e56b871e`，分支 `codex/search-attempt-snapshot-live-observation-20261121`。搜索/观测直接负控 **11 passed**；搜索与候选池、取消守卫、运行时读取、模型尝试、完整主动研究、检查点/预算时钟/波次结算及 TimingLedger 影响集 **147 passed / 89.16s**。全库 Ruff、Python 编译、差异检查通过；mypy 基线 **115 current / 125 allowed（无新增）**。`priority=P3`、`loop=static`、`owner=research/search-observability`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；精确 PR HEAD CI/审阅待提交后验证。此批是隔离恢复状态与诊断写入的工程整理，没有真实付费模型或搜索实验。**下一片**：先验收本片 CI 与审阅，再看读取调度中是否有同类快照/实时边界；没有确切重复职责则不机械抽出新模块。

### 2026-11-21 搜索候选池的取消探针归入唯一执行守卫（独立 P3 静态片）

- **职责与范围**：`execute_candidate_pool_batch(..., should_cancel=...)` 原来接收 `ActiveResearchRuntimeExecutor.execute()` 临时构造的仓储查询 lambda，和同一函数使用的 `ActiveResearchExecutionGuard.ensure_active()` 重复读同一个 `run_id/operation_id`。新增 `ActiveResearchExecutionGuard.cancel_requested()` 作为明确的无异常布尔探针，`ensure_active()` 复用它；搜索候选池直接绑定这一方法，不再在执行器捕获 `self`、`run_id`、`operation_id` 构造第二条取消读取入口。原 `CandidatePoolCancelled` 和 `ActiveResearchCancelled` 分层异常保持原位。
- **冻结与负控**：每次检查仍向现有 repository 查询最新取消状态，不缓存标志、不追加一次检查，不改检查位置、物理查询上限、checkpoint、模型/检索调度、恢复、研究预算与结算。直接负控扩展为非抛异常的布尔取消探针与抛 `ActiveResearchCancelled` 的 guard 各自读取最新操作所有权，保留候选池前后检查及其取消异常专项测试。原基线直接测试 **11 passed / 0.86s**；重挂已合并 #582 的 `main@8ed1430` 后，取消守卫、候选池、搜索、主动研究、checkpoint、预算时钟、wave settlement、模型尝试及运行时观测组合 **130 passed / 82.15s**。全库 Ruff、Python 编译、差异检查通过；mypy 基线 **115 current / 125 allowed（无新增）**。
- **交接**：分支 `codex/active-search-cancellation-guard-20261121`，`priority=P3`、`loop=static`、`owner=research/cancellation-orchestration`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；真实付费模型及外部检索均未运行。当前片只减少执行器隐式依赖，**不改变取消行为**；新精确 PR HEAD CI/审阅待提交后验证。**下一片**：收口本 PR，再继续梳理 `ActiveSearchQueryExecution`、read scheduling 与模型尝试在持久 checkpoint 边界的显式快照/实时值职责，禁止将已冻结游标误改为实时读取。
- **#583 精确门禁完成**：HEAD `d238b6d8da3e6bf3b51d456b0ca41dca4f756f1b` 的 CI 运行 `44784047229` 全部成功，无阻断审阅和讨论线程，以 SHA 保护 squash 合入 `main@56e188642a4fff1dd85d13f5d62fa8c2e56b871e`。此前“待 CI”的记录是当时静态交接快照。

### 2026-11-21 旧课后 LLM 生成与角色档案写入整链退役（独立 P3 静态减负片）

- **实际调用关系**：现行学习收束由 `LearningClosureService` 调用 `structured_closure` 生成候选并经 MemoryRun 提交；`src/after_session.py` 中的 `generate_after_session_updates`、JSON 三层兜底解析和 `apply_role_updates` 无生产/API/CLI/工具/CI 调用方，仅旧 `tests/test_after_session.py` 造景与测试使用。`after_session_to_memory_updates` 仍被正式学习收束的旧结果格式分支调用，必须保留，不改其筛选和候选形状。微信侧独立的 `wechat_after_session` 任务不在本片范围内。
- **成组退役**：删除未接线的课后生成 prompt、模型调用与事件回调、手工 JSON 恢复、Markdown 预览、角色文件直接写入及专属测试；同时删除 `llm_client._TASK_DEFAULTS` 旧 `after_session` 任务设置，将模型请求显式选项测试改为未配置任务。原测试文件里两条真实 `safe_writer` 原子替换/追加与备份保护迁到 `test_safe_writer.py`，备份目录改用 `tmp_path` 隔离，测试不再枚举和删除项目真实备份。无阶段门、CI、环境变量或 API 注册需要撤销；归档文档保留历史快照。
- **冻结与证据**：不修改正式结构化课后候选生成、MemoryRun 权限与持久结算、旧格式候选映射、备份实现、会话恢复、费用或模型服务其它任务；无付费/动态调用。定向学习收束、结构化候选、记忆、LLM options、安全写入与事件测试 **64 passed（44 + 20，不重复）**；全仓 Ruff、编译、差异检查通过；mypy 基线 **115/125（无新增）**。基于 `main@8ed1430f92d43fa081ac206cd9cdd64b901add1b`；`priority=P3`、`loop=static`、`owner=learning/retired-after-session-host`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。新候选精确 HEAD CI、审阅与主线整合仍需核验。**下一片**：先按 CI 门禁收口当前清理 PR，再核对其它单一业务功能的旧事件处理器和重复专项测试，不因无静态导入而删 CLI/持久兼容入口。

### 2026-11-21 读取尝试的运行依赖收归显式上下文（独立 P3 静态片）

- **实际边界**：读取调度 `ActiveReadDispatchContext` 和读取执行 `ActiveReadExecutionContext` 已经逐次接收当前 `read_outcomes` / `context`，没有重新拆分它们。剩余隐式拼装位于每次调用 `ActiveReadAttemptContext.record_chain_attempts` 时：运行 `run_id`、UTC 时钟、游标发布回调、研究窗口时钟和 elapsed 时钟每次由外围执行器重传。现将这五项**运行期稳定依赖**绑定到既有 `ActiveReadAttemptContext`，记录时仍显式传入**本次尝试的 cursor、context、候选、真实 chain steps、attempt number、当前 hard timeout**。没有新增可变游标 owner，也没有缓存研究预算。
- **冻结操作顺序**：保留 `begin_external_attempt → live.set_cursor → finish_external_attempt → live.set_cursor → append_outcome → live.set_cursor → observe_step → optional failure → live.set_cursor → escalation signal`；没有增加或删减 checkpoint，未改取消、外部调用数量、计费与发布。测试用运行期绑定的同一 recorder 完成两次尝试，模拟检查点在两次读取之间整体重绑 cursor/context，核实新一次的序号、run ID、游标发布和读耗时诊断全部归属正确；失败的诊断仍不能阻止已产生的 cursor 被发布。两份测试中的构造样板收归共享 test factory。
- **验证与交接**：基线 `main@56e188642a4fff1dd85d13f5d62fa8c2e56b871e`；分支 `codex/read-context-observation-20261121`。改前直接专项 **15 passed**，改后（含重绑负控）**16 passed**；读取执行/调度/网关语义、读取观测与尝试、检查点、预算、模型、取消、候选池和完整主动研究影响集 **159 passed / 142.10s**。全库 Ruff、Python 编译及差异检查通过，mypy 与冻结基线 **115 current / 125 allowed，无新增**。`priority=P3`、`loop=static`、`owner=research/read-attempt-lifecycle`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。前一批 #586 CI `44790637176` 在本片启动时尚在运行，不能借其 CI 合并本片；本片须独立精确 HEAD CI 和审阅。**下一片**：先验收 #586 与本片门禁，再核对读取阶段提交后到证据整理之间是否存在真正的共享可变状态。

### 2026-11-21 全阶段计时诊断收归单一实时观测上下文（独立 P3 静态片）

- **范围与职责**：主动研究执行器过去对 `assessment`、`tier2_proposal`、`domain_targeted`、`late_tail`、`ranking`、`discovery`、`extraction`、`gating` 各自调用底层 `phase_timing.end(..., context=live.context)`，晚到候选的内部子阶段另用 lambda 隐式捕获 `live`。将读取观测上下文提升为 `ActiveRuntimeObservationContext`，统一绑定运行时阶段起止、读取重试时间和最新波次标识；删除旧 read-only 命名和单独闭包，不设兼容转发层。底层 `RuntimePhaseTiming` 和 `TimingLedger` 仍是原有唯一计时权威，读取网关继续拥有重试及升级语义。
- **冻结契约与负控**：所有阶段起止位置、`finally` 顺序、诊断字段/单位、模型与检索调用、预算预留/结算、恢复 schema、检查点与 Evidence Gate 均不变；阶段结束才读取当前 `live.context`，不会把检查点前的上下文快照写回来。新增跨五类阶段的重绑参数化负控及连续两阶段上下文替换负控，并保留现有读取重试与波次重绑测试。
- **静态证据与交接**：最初基于 `main@478f11f`，运行时观测/读取/搜索、模型尝试、checkpoint、wave settlement、预算时钟、主动研究与 TimingLedger 影响集 **134 passed / 82.42s**；#581 合并后重挂 `main@a6ec0afb4a12d8c534b8dab32aeddb64a1c59be9`，加入 RQCE trace/brief/state/CLI 相邻负控的组合集 **186 passed / 84.50s**。全库 Ruff、Python 编译与差异检查通过；mypy 基线 **115 current / 125 allowed（无新增）**。`priority=P3`、`loop=static`、`owner=research/runtime-observation`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；没有运行真实模型或搜索，未声称产品答案质量改善。分支 `codex/unify-active-runtime-observation-20261121`；精确 PR HEAD CI/审阅待提交后验证。已合并 #581 的 RQCE trace 退役属独立职责，不重复删除其代码。**下一片**：先收口本片精确 HEAD 的 CI/审阅，再继续在当前执行器梳理读取调度与模型调用之间的共享状态，不放宽已冻结的恢复/预算契约。
- **#582 精确门禁已完成**：PR HEAD `d87cadc90db20724567cea51318551653d144da4` 的 CI `44781252749` 中 classify、frontend、backend、browser、test 全部成功，审阅和讨论线程无阻断，SHA 保护 squash 合入 `main@8ed1430f92d43fa081ac206cd9cdd64b901add1b`。此前“待提交”的文本仅是当时的静态交接快照。

### 2026-11-20 检查点持久化与计时观察解耦（独立 P3 静态片）

- **现状/范围**：`ActiveResearchRuntimeExecutor.execute()` 中最后一个 `checkpoint()` 内部函数同时捕获 `ActiveRuntimeCheckpointSession`、可变 `live.context`、预算时间回调、`TimingLedger` 和诊断调用者。新增冻结且带槽位的 `ActiveRuntimeCheckpointRecorder`，直接绑定既有持久化 session 与同一 live owner，作为执行器所有原检查点位置的唯一回调；执行器删去计时闭包，只保留明确的上下文构造。不复制 state/cursor/context，不创建新仓储、预算或检查点权威。计时观察留在持久化 session 外，失效时也不改变持久化原语。
- **冻结契约与负控**：原先顺序 `elapsed_ms → session.checkpoint(stage, diagnostics) → finally: TimingLedger.record_checkpoint → _record_checkpoint_timing` 完全不变；分别保留两次独立时间读取、原调用者栈层级与 `settle_completed_wave` 标签，成功和存储异常都写诊断。新参数化负控涵盖成功/异常、live context 整体重绑、同一个可变 diagnostics 字典、计时调用顺序及 6ms/9ms 的两个时间窗口；现行单波集成测试继续核实实际预算/checkpoint 序列和调用者标签。恢复 schema、波次交接、checkpoint 次数/位置、预算结算、检索/读取/模型调用、Evidence Gate 与发布都不改。
- **静态验证/交接**：新增两种负控后，checkpoint session/波次结算/基线直接测试 **16 passed**，单波与计时 ledger 集成集 **14 passed**；完整主动研究、波次恢复、模型尝试、执行 guard、预算时钟、steering、重试准入与检查点观察 L1 影响集 **176 passed / 98.31s**。全库 Ruff 通过，mypy 仍是既有 **115 errors / 23 files**、无新增；未运行真实付费模型或外部检索。分支 `codex/checkpoint-observation-context-20261120`，初始基线 `main@46538fe`，本次重挂 `main@1bceb43` 后的组合复核见下；`priority=P3`、`loop=static`、`owner=research/checkpoint-observation`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本片仅为工程职责拆分，不宣称用户研究质量提升；待新精确 PR HEAD CI 和审阅成功后合入。
- **#579 合并后组合复核**：重挂 `main@1bceb438d5e21d08a7e6b30789b50430c3eae3e0` 时生产代码自动合并，唯一冲突为并列新增交接段落，均已保留。检查点记录、完整主动研究、波次恢复/结算、预算时钟、模型尝试、steering、重试/准入以及 #579 生产读取语义/单一权威的 L1 组合 **190 passed / 96.66s**；Ruff、编译与差异检查通过。原 PR HEAD `0443a72` 的旧 CI 不可用于本次组合验收；待新精确 HEAD CI、审阅后合并。
- **#580 精确门禁完成**：新 HEAD `2f41d3559771f69fb0c254b42336efc511de117a` 的 CI 运行 `44767605288` 全部成功、审阅及线程无阻断，以 SHA 保护 squash 合入 `main@478f11f426d116a53161b3094aadd1b68f9f9c3e`。此前“待 CI”的内容是当时交接快照，不是当前阻断。

### 2026-11-20 RQCE 未接线 trace 追加器与摘要容错包装成组退役（独立 P3 静态减负片）

- **生产可达性与删除范围**：完整扫描现行 `src/`、`tools/`、`tests/` 与 `.github/`，`src/web/research/trace.py` 的 `append_research_trace()` / `try_append_research_trace()`、`TraceAppendResult` 仅被历史 `test_research_quality_trace.py` 和 `test_studyctl_research.py` 的场景搭建使用；没有生产 trace writer、API 或工具入口调用。移除整份 147 行旧追加器及 192 行专属测试，并清理 `src/web/research/__init__.py` 三个 re-export 与 `tests/stage_gates.json` 的失效注册。`safe_build_research_brief_projection()` 仅供 `test_research_brief_projection.py` 的模拟抛错测试，移除该 fail-soft 包装、相应专项测试及 `__init__` / `__all__` 导出；无额外运行配置需要保留。
- **仍在用的契约绝不删除**：`ResearchTraceEvent`、`ResearchState.trace` 的持久化 schema / 版本序列、`build_research_state()` 验证、跨 run ID/未知证据拒绝和 `studyctl research inspect` 对真实记录的只读校验保留。CLI 测试场景直接用 `ResearchState.from_dict()` 从显式 trace 事件字典建样本，使测试继续经过现行真正的 schema 验证；保留缺失事件、污染数据和跨 run ID 的真实 CLI 负控。不改恢复游标、checkpoint、模型/检索/读取、预算结算、Evidence Gate 或发布。
- **静态验证与交接**：删除前 trace/brief/CLI/state/contract 直接测试 **83 passed / 8.64s**；删除后保留的四组直接测试 **72 passed / 7.73s**，再扩至包含 stop gate、离线研究评估与 studyctl 的相邻影响集 **111 passed / 11.59s**，阶段门/CI 范围与路由影响集 **112 passed / 9.72s**。全库 Ruff、编译、diff-check 与阶段门 JSON 校验通过；mypy 维持 **115 errors / 23 files（499 个源码文件，无新增）**。分支 `codex/retire-unwired-rqce-trace-20261120`，初始基线 `main@53ebc65`，现重挂已合入 #580 的 `main@478f11f`；`priority=P3`、`loop=static`、`owner=research/retired-compat-helper`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。未进行付费模型或真实搜索；新组合的精确 PR HEAD CI 和审阅仍是合并门禁。

- **#580 合并后实际主线组合复核**：重挂已合入的 `main@478f11f426d116a53161b3094aadd1b68f9f9c3e`，生产删改、测试和阶段门自动合并；唯一冲突是并列状态文档，已保留 #580 与本片完整记录。现行 RQCE schema/CLI/研究质量、stop gate、stage/CI 路由及 #580 检查点 session/波次结算合计 **236 passed / 16.89s**。全库 Ruff、编译、diff-check 和阶段门 JSON 均通过；废弃符号在生产、工具、测试及 CI 注册中无残余引用。分支候选必须推送为新的精确 PR HEAD，并等待其独立 CI、审阅验收；不宣称真实用户研究质量提升。

### 2026-11-20 未接线的对话回合宿主与费用闸门整链退役（独立 P3 静态片）

- **生产可达性**：`src/application/conversation_turn_lifecycle.py` 的 `TurnLifecycle` / `TurnDeadline` 没有任何生产构造或 CLI/API 入口，唯一进口是 `tests/test_turn_lifecycle.py`；`src/application/conversation_spend_gate.py` 的 `SpendGatedAdmission` 也仅供该未接线宿主和同一份测试使用。删除两个历史实现文件共 450 行、整份 546 行专项测试，不留只为模拟双轨计费而存在的适配薄层。精确扫描现行 `src/`、`tools/`、`.github/` 及 `tests/stage_gates.json`，无其它运行引用或专属阶段门、配置待删。
- **保留的真实权威**：现行聊天模型调用经过 `admitted_chat`、`spend_admission_factory`、`spend_settlement_adapter` 与真实费用账本；正式聊天取消由 API 与仓储的实际操作状态驱动，绝不经过已退役的 `TurnLifecycle`。保留现行额度拒绝、重试预留、未决消费、断流关闭、崩溃恢复、同一请求防双扣及取消竞态等负控，不改预算结算、恢复持久化格式或 checkpoint。`docs/CL_M1_REBIND_PREVIEW.md` 是 2026-10-23 的未接线预演快照，已加历史警示而非逐段擦除旧研究记录。
- **验证与交接**：删除前旧宿主专项 **23 passed / 3.33s**；删除后正式模型准入、费用授权/持久结算/恢复、对话取消、语义准入及决策调用影响集 **204 passed / 25.98s**。全库 Ruff、编译与差异检查通过；mypy **115/125，无新增**（检查源码从 502 减为 500 文件）。原基线 `main@510772d`、分支 `codex/retire-unwired-turn-lifecycle-20261120`；`priority=P3`、`loop=static`、`owner=conversation/retired-turn-host`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。#576 已合并，本片重挂 `main@2993aa9` 后必须通过新精确 HEAD CI 及审阅才可合并。

- **#576 合并后组合复核**：重挂 `main@2993aa97697363172b3e665b166b34c5ac09e53c` 后，正式费用授权/持久结算/取消的 204 项和已合入读取重试/准入的 28 项交叉验证 **232 passed / 27.79s**；Ruff、编译及差异检查通过。旧 #577 HEAD `8536da8` 的原 CI 不用于新 HEAD 合并门禁。

### 2026-11-20 波次结算的检查点交接收归现有执行上下文（独立 P3 静态片）

- **边界与改动**：`ActiveResearchRuntimeExecutor.execute()` 原内部 `settle_completed_wave()` 闭包同时捕获 `wave_handoff` 和 `checkpoint`，在提交成功或异常时把最新已准备的 live state/cursor/context 回写给结算快照。该唯一职责现成为 `ActiveWaveSettlementHandoff.settle_completed_wave(snapshot, *, checkpoint)`，由执行器使用 `partial` 显式绑定检查点回调；不创建第二份持久状态、不扩大 handoff 对 repository/预算的所有权。`execute()` 不再定义波次结算内部函数；直接复用现有 handoff 的 bind/refresh 协议。
- **严格冻结**：保持 `bind(snapshot)` → `checkpoint()` → 无论成功/失败都 `refresh_after_checkpoint(snapshot)` 的原顺序；新方法名仍为 `settle_completed_wave`，故 `_checkpoint_caller()` 的诊断标签不变。物理 checkpoint 仍由执行器原闭包调用，研究阶段、运行游标、波次预算结算、深层恢复、Evidence Gate 与发布均不变。`tests/test_research_runtime_wave_settlement.py` 原测试改为调用真实交接方法验证崩溃后的准备态回填，并增加成功完成后回填负控；不再在测试中复制一遍 bind/try/finally 实现。
- **验证与交接**：改动前波次结算及主动单波检查点标签 **5 passed / 1.89s**，改动后对应 **6 passed / 1.99s**；波次结算/基线/进度、完整主动研究、checkpoint、预算时钟、计时 ledger、steering 影响集 **127 passed / 85.60s**。全库 Ruff、编译、diff-check 通过；mypy **115/125，无新增**。起点 `main@510772d`，分支 `codex/wave-checkpoint-handoff-context-20261120`；`priority=P3`、`loop=static`、`owner=research/wave-checkpoint-handoff`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。#576 已合入；本片重挂其主线并追加 live 所有权收敛后重验，#577 合并后还须重挂最终组合 HEAD 方可合并。

- **#576 组合及状态所有权后续片**：`ActiveWaveSettlementHandoff` 原以 `capture` / `bind` 两个内部闭包捕获同一 `live` 实时状态，且 `for_live_values` 只为生成这些包装。现直接持有唯一 `LiveWaveValues` 引用，`capture()` / `bind()` 成为显式方法，执行器和测试直接构造 `ActiveWaveSettlementHandoff(live=live)`；没有复制 state/cursor/context，也没有新增可变 owner。新增「重绑 cursor/context 后仍捕获最新对象」回归，并与检查点成功/异常及 caller 标签测试并行。原 6 项专项变为 **7 passed / 3.28s**；重挂 #576 后波次结算、完整主动研究、checkpoint、预算时钟、steering、计时 ledger 与现行读取重试影响集 **156 passed / 102.69s**；全库 Ruff、编译、diff-check 通过，mypy **115/125、无新增**。
- **#577 合并后的重新验证**：#577 已合入 `main@46538fe`，#578 的唯一冲突是 handoff 并列新增段落，两批记录均保留。重挂后波次结算/基线/进度、完整主动研究、checkpoint、预算时钟、steering、计时 ledger 和读取重试/准入共 **166 passed / 110.49s**，Ruff 与差异检查通过；重新提交的 #578 新 HEAD 仍须通过独立 CI 与审阅门禁。

### 2026-11-20 生产读取重试与诊断依赖收归显式上下文（独立 P3 静态片）

- **范围与边界**：`build_production_gateway_read()` 原先在 `gateway_read()` 内嵌单次读取和升级账本两个闭包，隐式捕获网关、超时支持、研究时钟、当前游标字典、波次及回调。新增冻结、带槽位的私有 `_ProductionGatewayReadContext`，明确绑定这些稳定依赖，统一承担 `read_once()`、`read()` 和升级诊断记录。生产入口签名和唯一 `gateway_read` 工厂不变；不新建预算、状态或持久化权威，不改模型调用、搜索、读取次数、checkpoint 顺序、预算结算、证据资格及发布。
- **动态状态与负控**：上下文**只保存依赖回调，不缓存它们返回的字典、波次或剩余时间**。实际每次读取尝试前均重新获取最新 context/研究与硬时钟，维持独立 `retrieval_attempt_seq`、升级上下文设置及当次 timeout cap；重试的准入和剩余时间仍由现行 `read_with_bounded_retry()` 决定。新增一次读取失败后将 live context 整体重绑、研究窗口从 30 秒变为 4 秒的负控，确认第 2 次读取使用新 context 和 4 秒超时，且尝试序号分别写在两个实际 context 中。保留 phase start/end、重试诊断、升级账本和获取当前波次的原次序。
- **静态证据与交接**：改动前共享读取语义/单一权威/重试及准入 **39 passed**，改动后加新增负控同组 **40 passed**；生产读取运行时、读取观测与预算、站点选择与视觉证据的 L1 相邻影响集 **177 passed / 126.02s**。全库 Ruff 通过，mypy 维持 **115 errors / 23 files（无新增）**，无付费模型或外部检索。基于 `main@2993aa9`，分支 `codex/gateway-read-context-20261120`；`priority=P3`、`loop=static`、`owner=retrieval/read-orchestration`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。待精确 PR HEAD CI 和审阅验收；如果 #577/#578 先合入须重挂、复测并重新走 HEAD 门禁。

- **#578 合并后的组合复核**：#578 已合入 `main@53ebc65`；本片重挂时生产代码与测试自动合并，唯一冲突是并列 handoff，完整保留。重挂后生产读取语义/重试准入、完整主动研究、读取观察与预算、站点选择和视觉证据影响集 **177 passed / 117.99s**；全库 Ruff、差异检查通过，mypy 仍 **115 errors / 23 files**、无新增。新的精确 HEAD CI 与审阅是最终合并门禁，旧 HEAD `8e447d93` 的成功 CI 不可借用。

### 2026-11-20 仅由历史专项测试使用的研究兼容 helper 退役（独立 P3 静态减负片）

- **调用图与范围**：`safe_evaluate_shadow_stop()` 在仓内仅被 `test_research_quality_stop_gate.py` 的模拟异常用例调用，现行离线评估 `src/evals/research_quality_runner.py` 直接使用 `evaluate_shadow_stop()`；删除这条未接线的 fail-soft 转发及其 1 项专属测试，并从 `src/web/research/__init__.py` 移除公开重导出。`is_research_failure_code()` 仅被失败码目录测试的两个断言使用，删除这个不参与生产准入的宽松谓词及 `__all__` 导出，同时保留并继续测试真正的 writer-side `require_research_failure_code()`。**保留** `is_research_stop_reason()`：两个 `studyctl` 工具仍在实际使用它。无相关 CI、阶段门、配置或 CLI 注册需要改动。
- **冻结边界与验证**：不动 Shadow Gate 的真实 `evaluate_shadow_stop()`、Evidence Gate、失败码常量目录、正式写入校验、research-stop 判定或离线研究质量指标。不改模型/检索/读取调用、预算结算、恢复/schema、checkpoint 或发布。原两份专项测试合计 **14 passed / 0.66s**；修改后 Shadow Gate/失败码与真实离线评估、两个 studyctl 调用方、claim evidence/conflict/coverage、research-stop 和 Evidence Gate 影响集 **157 passed / 9.14s**。全库 Ruff、编译、差异检查通过；mypy **115/125、无新增**。本片不以未接线异常分支测试替代正式恢复负控。
- **交接**：基于 `main@8b3a03edd6e5ab2d07ceb3d1b73a301d1f070508`，独立分支 `codex/retire-test-only-research-compat-20261120`；`priority=P3`、`loop=static`、`owner=research/retired-compat-exports`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本片已通过精确 HEAD CI 和审阅门禁，于 #575 合入主线。下一片继续从当前运行器和明确的调用图里找未接线功能，但不能仅凭静态 grep 认定子进程入口或持久兼容格式可删。

### 2026-11-20 读取重试的实验性门槛配置与孤儿接口成组退役（独立 P3 静态片）

- **实际调用与删除范围**：`read_retry_enabled()` 仅被 `test_read_retry.py` 的两个自检断言调用，运行时由 `read_retry_mode()` 统一解析开关。`retry_window_floor_seconds()` 同样只有该文件内一项专项测试调用，随它一起删除从未被准入公式读取的 `RESEARCH_READ_RETRY_FLOOR_SECONDS` 环境变量名、18 秒历史默认常量、`__all__` 导出和旧配置边界专项测试。代码、测试、配置同批退役，不保留兼容薄壳；`docs/archive/` 中当时实验记录作为历史快照保留，不代表仍生效的运行配置。
- **真正的准入契约保留**：`READ_RETRY_ENV` / `read_retry_mode()` 仍被现行执行器和读取观测装配使用；`make_window_admission()` 始终使用 `retry_window_requirement(retry_number)` 的动态公式（尝试预算 + 下一次退避 + 末段预留），不查已删除的历史 floor 环境变量。保留对 off/on/window_aware、两次重试及 1s/2s 退避、fetch-only 重试、拒绝准入与计时/预算的现行测试；不改 checkpoint、研究恢复、预算结算、Evidence Gate 或发布。
- **验证与交接**：删除前本模块与准入专项 **29 passed / 2.60s**；删除后读取重试/准入、运行时读取观测、attempt context、读取预算、预算时钟和完整主动研究执行器影响集 **136 passed / 55.78s**；重挂 #575 后复测 **136 passed / 90.26s**。全库 Ruff、编译和差异检查通过。工作分支 `codex/retire-inert-read-retry-floor-20261120`，初始 `main@8b3a03e`；`priority=P3`、`loop=static`、`owner=research/read-retry`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。最终精确 HEAD `bd8f4dc` CI `44726446702` 成功、审阅无阻断，#576 已合入主线 `2993aa9`。

### 2026-11-20 未接线的 RQ1-C Phase Budget 预估器与专属测试成组退役（独立 P3 静态减负片）

- **可达性与范围**：`src/web/research/phase_budget.py` 的六类动作优先级、行动耗时/读槽/模型调用预估、`PhaseBudget`/`PhaseAdmission` 及 `admit_phase_action()` 没有生产或工具调用方；唯一生产引用是主动研究执行器借用其 `FINALIZATION_RESERVE_SECONDS=12.0` 常量。现将 **12.0** 明确归还给真实研究窗口所有者 `RESEARCH_WINDOW_RESERVE_SECONDS`，删除未接线的 214 行决策原型及仅验证该原型的 135 行专项测试，不保留兼容层。`DEEP_1_CONTRACT.md` 中两处失效引用同步更新；现行阶段门、CI、脚本和配置无专属注册需要改动。
- **冻结/负控与验证**：真正的 research-window reserve 从未使用已退役的 `admit_phase_action()`，而是由执行器按统一剩余时间、12 秒预留、实际读取/模型额度作准入。保留现行集成测试 `test_research_window_stops_new_waves_before_the_hard_deadline`（原本已断言 reserve 为 12 秒）与 `test_read_never_starts_outside_research_window`；不变更恢复 schema、checkpoint 次序、预算结算、搜索/读取调用、Evidence Gate 或发布。改前原型 7 例加现行窗口 2 例 **9 passed / 2.08s**；改后完整主动执行器、窗口/预算、读取额度、wave settlement、Deep execution/seed/handoff 影响集 **203 passed / 107.10s**，含上述两项真实窗口负控。全库 Ruff、编译及差异检查通过；mypy **115/125、无新增**。本片仓库净减约 345 行，不把删除旧模拟测试误称为真实质量提升。
- **交接**：独立起点 `main@93ec4c7`，分支 `codex/retire-unused-phase-budget-20261120`；`priority=P3`、`loop=static`、`owner=research/retired-scheduling-prototype`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。#573 已合并后将本片重挂至 `main@d7ccfaf`，仅此 handoff 并列新增冲突，执行器常量改动自动合并；新组合须单独回归验证，且精确新 HEAD CI、无阻断审阅后方可合并。下一片先收口 #574，再按调用图筛查其它孤立实验而不触碰仍在用的费用/恢复契约。
- **#573 组合复核完成**：在 `main@d7ccfaff74c166738aa69a4a0f8d61b2128a88f0` 上，完整主动执行器、预算/窗口/读取、Deep、wave settlement、评估结果上下文、late-tail、候选 pipeline/ranking、选择轨迹与 checkpoint 影响集 **251 passed / 143.92s**；Ruff、编译、差异检查及 mypy **115/125（无新增）**通过。删除旧 Phase Budget 后，真实 12 秒窗口的两项负控和 #573 的 6 项恢复/归档负控共同通过。原 #574 HEAD `480326c7` 的运行结果不用于新候选验收，待重推精确 SHA 的 PR CI。

### 2026-11-20 研究波次增益与发现进度结算收归实时上下文（独立 P3 静态片）

- **范围**：新增 `ActiveWaveProgressContext`，将 `execute()` 尾部交错的 Evidence Gain、逐 claim/gap 饱和计数、lead 发现增量判定和 `metrics.wave_progress` 有界记账统一收归单一执行上下文。lead 读取前的三个计数保存为只含整数的 `DiscoveryProgressSnapshot`，结算时重新读取唯一 `ActiveRuntimeLiveValues` 的最新 state/cursor/context，沿用原 `_wave_gap_provenance` 来源归因；删除执行器重复的 `_is_discovery_candidate`，执行器仅保留两次显式调用。与 `ActiveWaveSettlementContext` 的后续 steering/停止决定明确分工。
- **冻结契约**：以持久化波次开始时的原 state 为 gain baseline、以 `active_gap_ids` 为处理目标；新候选/域线索只能延迟本波饱和，**不能假冒证据增益，也不能重置既有 no-gain 计数**。无进展时逐 claim/gap 只增加一次，增益历史总是追加；诊断字段、最近 `MAX_RESEARCH_WAVES` 条截断、旧列表别名和 checkpoint 前写入顺序均保留。执行器原 `checkpoint() → research-window end → checkpoint() → timing flush → wave settlement` 调用位置完全不动；不改变恢复 schema、读取/模型/预算结算、证据门禁及发布资格。
- **验证**：新增 7 项直接负控，覆盖无进展饱和、三种发现信号、真实证据进展、跨 checkpoint live 重绑与有界诊断、归因异常前不写入；初始 6 项与主动研究执行器、波次基线/停止/settlement、checkpoint 会话及预算影响集 **119 passed / 98.19s**，随后补充异常负控并单独运行新专项 **7 passed**。全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。本片 `priority=P3`、`loop=static`、`owner=research/wave-progress`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；无真实搜索或付费模型，不能据此声称用户回答质量提升。
- **交接**：起点 `main@472cc7b`，独立分支 `codex/research-wave-progress-context-20261120`。此改动仅创建清晰的可变状态所有权、未迁移持久化权威；须以新 PR 的精确 HEAD CI 与无阻断审阅验收。#570 读取链测试、#562 late-tail 诊断、#571 旧研究记忆退役各有独立 PR，不挪用其未合代码。下一片优先收口开放 PR，再看 assessment 结果缓存与外部调度的可变状态交界，不扩张为模型预算重写。
- **主线整合复核**：原 PR HEAD `d0e9d3c4` 精确 CI `44611274220` 成功；随后 #570 和 #562 依次合入 `main@58b5894`。本片生产代码及专项测试自动合并，唯一冲突为 handoff 并列新增段落，已完整保留；组合下主动研究执行器、wave progress、late-tail 诊断、波次基线/settlement、checkpoint、读取链、检索结果 **119 passed / 77.84s**，全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。重挂后的精确 PR HEAD CI 尚须重新验收，不能沿用 `d0e9d3c4` 绿灯。
- **最终合并**：PR #572 精确 HEAD `6191d8f6589b02e5bb9db2a77e44a8a2e0a4570f` 的 CI `44696107007` 成功、reviews/threads 均为空，使用 SHA 保护 squash 合并为 `main@93ec4c721cc4af673f223b5baf7bfd8ce4757040`。以上历史“尚须验收”已由此状态更新取代。

### 2026-11-20 候选评估恢复缓存与排名归档收归显式上下文（独立 P3 静态片）

- **范围**：新增 `ActiveAssessmentResultContext`，把每波原本散落在执行器内的既有评估缓存恢复、逐 claim 的历史排名复用、成功评估合并与两份缓存投影归为单一 wave-local 工作状态。原普通 assessment 与 `_late_admission_tail` 共用 `record_assessment_result()`，集中实现 `旧结果合并 → rank_candidate_pool → selection trace 排名 → claim_rankings → assessments 缓存 → assessed_inputs 缓存 → 持久化上下文字典键`。原 `_assessment_store`、`_assessment_inputs_store` 与 `_ranked_from_dict` 实现和两枚持久化键定义迁入新模块；执行器保留同名键的导入出口，避免外部引用形状变化。
- **冻结契约**：在每波 `checkpoint(stage="assessing")` 后只恢复一次本波缓存副本，继续从 saved ranking 排除已评估 candidate；在可能的 checkpoint/context 重新绑定后，成功归档写入唯一 `ActiveRuntimeLiveValues.current_context()` 的最新字典；两个原有共享缓存和 `claim_rankings` 的对象引用仍由 late-tail、读取计划、lead 计划共同消费。原模型 policy/attempt/budget 准入、候选窗口筛选、普通/late-tail 模型调用、异常归档、checkpoint 时点/次数、候选排序、审计字段、来源与 Evidence Gate/发布完全不动；排名失败时不提前写入归档缓存。
- **验证**：新增 6 项直接负控覆盖持久化排名恢复与 alias、跨 checkpoint context 重绑、普通与 late-tail 两入口同一投影、无效旧缓存、排名失败前无部分写入；完整主动研究执行器、late-tail、候选 pipeline/ranking、选择轨迹、checkpoint 和模型尝试影响集 **139 passed / 74.33s**，专项 **6 passed**。全库 Ruff、编译及差异检查通过，mypy **115/125、无新增**。本片 `priority=P3`、`loop=static`、`owner=research/assessment-results`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；无真实搜索、付费模型和质量动态比较。
- **交接**：起点 `main@58b5894`，独立分支 `codex/research-assessment-results-context-20261120`；#572 波次进度 PR 的精确 HEAD CI `44696107007` 在本轮首次查询仍 `in_progress`，未合并，当前片不挪用其代码。该分支应独立取得精确 PR HEAD CI 与无阻断审阅，之后再与 #572 主线先后关系整合。下批先收口开放的上下文 PR，再考虑读计划与评估结果消费端的隐式参数，不扩大为模型预算/恢复 schema 迁移。
- **#571 主线重挂**：旧研究记忆栈退役 #571 已入 `main@c58ed4e`；本片重挂无冲突，差异仍只包括评估结果上下文、执行器归档调用、专项测试和本交接。新基线下再次验证完整候选评估与运行时影响集 **139 passed / 77.93s**；全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。该本地新提交和后续远端精确 PR HEAD 仍须独立 CI 验收。
- **#572 后续主线重挂**：#573 原精确 HEAD `37df42227487707ab19d1b28373715dc1fc386fb` 的 CI `44697525596` 成功且无阻断审阅。#572 合并后主线为 `93ec4c7`，仅此 handoff 同位置插入冲突；生产代码自动合并。本批将保留两批已冻结契约，补跑组合后的主动研究执行器、波次结算与评估归档影响集；新的 PR HEAD 必须单独完成 CI 才可合并。
- **组合验证完成**：基于 `main@93ec4c7` 重挂后的 #573 候选包含两组上下文；主动研究执行器、late-tail、候选 pipeline/ranking、选择轨迹、checkpoint、模型尝试、评估归档、wave progress/baseline/settlement 共 **155 passed / 89.70s**。全库 Ruff、编译和差异检查通过；mypy **115/125、无新增**。无真实模型/搜索或预算支出，`decision=engineering-only`。新远端 PR HEAD 的 CI 成功和无阻断审阅仍为最终合并门禁。
- **最终合并**：PR #573 精确 HEAD `d858a7c0631643ef85c499afcb6cf0db7fa7f27b` 的 CI `44700957122` 成功，reviews/threads 均为空；SHA 保护 squash 合并为 `main@d7ccfaff74c166738aa69a4a0f8d61b2128a88f0`。以上历史“待 CI”状态由此取代。

### 2026-11-20 读取链五组集成测试复用现有执行场景（独立 P3 静态减负片）

- **范围**：将 `test_active_research_runtime.py` 中五组历史 cutover 测试的重复环境变量、SQLite 仓库、待运行任务、模型/读取网关组装，统一复用同文件既有的 `_a2e_run()` 真实执行器场景。保留五个独立用例及全部断言，分别覆盖 HTTP tier 回退后单源、原生读取足够时不回退、tier 禁用、Wigolo 真实调用按次结算、候选/后端审计唯一性。原执行器路径和 run ID 保持不变，不再重复维护同一套场景搭建。
- **冻结契约**：测试专用工厂仍对每例使用独立 SQLite 和 `_TrackingRepository`、原 `_StructuredClient`、原生读取模拟与 Wigolo backend；明确保留禁用 tier 的 `escalation=None`、调用前清空 HTTP envelope 的次序及全部后续计费断言。工厂额外关闭未在这些用例中开启的 breaker 开关，避免测试受前序环境泄露影响。**不改生产代码**，不改研究状态/恢复、checkpoint 次数或顺序、外部调用、预算结算、证据门禁与发布。
- **证据/边界**：改动前五个用例 **5 passed / 6.13s**；改动后完整主动研究执行器、读取链单一权威、升级配置与读取调度影响集 **110 passed / 94.67s**（包含原五例）。测试文件 **+32/-56，净删 24 行**；全库 Ruff、编译、差异检查及 mypy 基线 **115/125、无新增**。本片只收敛测试造景，`priority=P3`、`loop=static`、`owner=retrieval/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；不能由静态测试净减行数推断真实研究质量提升。独立分支 `codex/read-chain-test-scenario-reuse-20261120`，基于 `main@d12766b`；精确 PR HEAD CI 和审阅仍须单独验收。
- **主线整合更新**：原 PR HEAD `ecc742da` 的精确 CI `44599153892` 已成功，但 #556、#569、#563、#561 进入主线后旧 HEAD 不再可合并。现重挂至 `main@2c58833`，仅并列保留 handoff 文本，测试代码无冲突；重新验证主动研究执行器、读取链单一权威、HTTP 升级与读取调度 **110 passed / 95.29s**，全库 Ruff、编译及差异检查通过，仍须新精确 HEAD CI 和审阅验收。
- **波次恢复基线后续重挂**：提交前 `main` 又合并 #564，已将本片重挂至 `main@cc82b44`（测试代码依然零冲突）；在该组合下补测本片五项读取链、波次恢复上下文五项、真实崩溃恢复及单一读取权威，共 **17 passed / 11.19s**。此前 110 项影响集属于 #564 之前的基线，不能单独充当最新主线的完整验证；以本 PR 新精确 HEAD CI 补齐门禁。
- **#566/#567 主线整合**：#567 检索结果上下文与 #566 四阶段取消回归进入 `main@472cc7b` 后，本片再次重挂；仅 `PROJECT_STATUS.md` 的顶部交接发生并列新增冲突，已保留三批交接，执行器测试代码自动合并。主动研究执行器、检索结果、读取链单一权威、读取调度、恢复波次基线及 checkpoint 会话联合影响集 **111 passed / 96.73s**；全库 Ruff、编译和差异检查通过，mypy **115/125、无新增**。重挂后的精确 PR HEAD 必须重新等待 CI 和审阅收口，旧 CI 不再适用。
- **下一片**：先收口开放的恢复/预算/搜索上下文 PR；下次只清理剩余有明确重复的数据搭建，不重新包装已独立拥有的上下文。

### 2026-11-20 主动研究四阶段取消回归共用场景搭建（独立 P3 静态测试片）

- **范围**：原 `test_active_research_runtime.py` 的 claim 规划、搜索后端、读网关、证据提取四项取消测试分别重建 SQLite 仓库、pending 研究运行、测试客户端和服务，再执行同一个取消终态断言。现在使用 `stage=model/search/read/extract` 参数化保留四项独立场景及各自唯一 run ID/数据库，按阶段只注入对应的取消回调。测试净删 **36 行**，无新辅助层、无删减四种中断时机。
- **冻结契约**：模型规划依然在第一次模型调用中取消；搜索场景依然在 `search_exact()` 内取消后返回原搜索结果；读取场景依然在读网关入口取消；提取场景只在第三次结构化模型调用中取消。四种路径都经过真实 `ClaimEngineDispatchWebLookupService.execute()` 和持久化 SQLite，继续核对 `cancelled` 状态/阶段、`user_cancelled` 原因及模型/外部尝试 inflight 清空。**不更改**生产代码、注入时点、恢复游标、checkpoint、预算入账、证据或发布；不把四种取消语义折叠成单一测试。
- **交接**：原四项 **4 passed**，参数化后四项仍 **4 passed**；完整主动研究执行器、研究取消、浏览器断联取消及 PR143 取消栅栏影响集 **97 passed / 87.00s**。全库 Ruff、测试编译和差异检查通过，mypy **115/125、无新增**。基于 `main@6fdc6cc`，独立分支 `codex/research-cancel-stage-fixture-20261120`；`priority=P3`、`loop=static`、`owner=research/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。不宣称真实研究质量改善；独立 PR 的精确 HEAD CI 与审阅为合并门禁。
- **主线整合更新**：原 PR HEAD `ebc9b312` 的精确 CI `44593124965` 已全绿；随着 #556、#569、#563、#561 合并，重挂到 `main@2c58833`。唯一冲突是本 handoff 同位置插入段落，已同时保留主线和本片记录，取消测试代码无冲突；重新跑完整执行器及四组取消相邻集 **97 passed / 88.40s**，全库 Ruff、编译及差异检查通过。旧 HEAD 绿灯不得替代重挂后的精确 PR HEAD CI。
- **#564 交叉验证**：随后恢复波次基线上下文 #564 合并，本片再次重挂到 `main@cc82b44`，测试代码仍无冲突；取消四阶段、真实崩溃恢复、波次基线上下文及取消栅栏相邻集 **22 passed / 5.42s**。之前 `main@2c58833` 的 97 项全模块验证与本次交叉负控各自限定基线；新精确 PR HEAD 的 CI 仍是最终合并门禁。
- **下一片**：在研究提取准入与失败归档的并行 PR 独立收口后，再从执行器中已确认重复的成功/失败来源摘要写入找收敛机会，优先净删实际重复路径。

### 2026-11-20 无生产调用方的历史研究记忆整链退役（独立 P3 静态片）

- **调用图/范围**：`ResearchMemoryService` 无 `src/`、工具入口、API 路由或应用装配调用方；唯一实例化处是 `tests/test_research_memory.py`。移除该服务、专属 `ResearchMemoryRepository`、`persistent_memory.py` 的历史记录模型及整份专项测试，连同 `research_memory` impact set、`research-memory-stack` stage gate 和其余阶段门里对已删除测试的引用。现行研究状态、证据投影、恢复、发布没有调用这套持久化历史线索能力。
- **仅保留真实调用**：离线 `studyctl research inspect` 原来从历史模型文件借用 `known_research_evidence_ids`；现在统一由现行 `src/web/research/state.py` 计算允许证据 ID，研究调度与离线诊断共用同一份权威快照映射，不保留历史记忆适配层。`test_studyctl_research.py` 的真实运行状态样例改在自己的测试内建立，不再跨测试导入已退役的专用场景。
- **数据/冻结边界**：SQLite v24 迁移是已经发布的不可变历史，`research_memory_*` 旧表定义保留以维持旧库 schema 版本序列及现存数据，不引入 DROP TABLE、回填或迁移重排。没有新增产品入口、旧模块兼容导出或新配置。恢复检查点、预算结算、来源身份、证据权威与研究发布均不变。`priority=P3`、`loop=static`、`owner=research/retired-memory`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；以精确 PR HEAD CI 和审阅为合并门槛。

### 2026-11-20 G13 旧证据归一化包与专属测试成组退役（独立 P3 静态片）

- **可达性与范围**：`src/evidence/evidence_ref.py` 仅被 `tests/test_evidence_ref.py` 导入；其 `normalize_evidence`、RAG/工具/研究归一化、去重和过滤函数在现行 `src/`、`tools/`、前端与 CI 中均无调用。删除整份 195 行旧实现、106 行专属测试及空 `src/evidence/__init__.py`；无现行路由、导出适配层、配置项或阶段门条目需要保留。历史 RQCE 任务书仍只作为当时入口快照，不作为当前可用模块清单。
- **权威与负控**：正式 ChatTurn 证据事实与选择/拒绝原因仍由 `src/domain/evidence.py` 的 `EvidenceRefV1`/`EvidenceSnapshotV1` 及其现行回归测试拥有；研究证据验收、SourceEvidence、引用发布和预算均不变。本次只去掉孤立的历史归一化实现，不删除任何实用数据路径，也不引入兼容壳。`priority=P3`、`loop=static`、`owner=evidence/legacy-projection`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- **验收边界**：验证现行 `test_evidence_snapshot*`、`test_chat_turn_evidence_snapshot.py`、`test_active_research_evidence_projection.py` 和 `test_verified_citation_projection.py`，并由精确 PR HEAD CI 守护全库无旧模块引用；不宣称研究质量提升。

### 2026-11-20 提取目标恢复准入归入现有结果缓冲区（独立 P3 静态片）

- **范围**：`ActiveResearchResultBuffers.admit_extraction_target()` 从已有的 `selected_sources` 活记录查找候选，核对实际读取成功状态，再检查逐 claim 的 `eligible` / `extractor_failed` 完成标记和旧单项 `extraction` 兼容标记。执行器的提取循环只请求符合条件的来源，随后保持原有模型预算检查、提取、归档和 checkpoint 操作；删去只在此处使用的 `_source_by_candidate`、`_read_status` 两个孤立 helper。**未新增上下文类或第二份来源快照**。
- **冻结契约**：保持首次匹配候选的查找语义、同一来源字典的对象别名和 `read.status == read` 限制；成功读取后即使某 claim 被跳过，也仍在任何模型调用前创建原 `extractions` 映射。已有逐 claim 成功/失败不重复提取，未完成状态可重试；仅当本 claim 没有逐项记录时才考虑旧单项摘要，并且仅对同 claim 的成功/失败跳过。**不改**恢复游标格式、检查点数量/时点、预算入账/结算、模型尝试编号、外部检索读取、证据资格与发布。
- **测试与交接**：新增结果缓冲区直接测试 **12 passed**，覆盖同源引用、未读来源不写入、逐 claim 完成/重试、旧单项兼容与重复候选的首次匹配；主动研究执行器、恢复、证据接纳、checkpoint、波次结算及发布合计 **121 passed / 103.38s**（包含上述 12 项）。全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。初始基线 `main@76b42a5`，PR 创建时因独立前端 #560 合并，已重挂至 `main@6fdc6cc`；分支 `codex/research-extraction-target-admission-20261120`。`priority=P3`、`loop=static`、`owner=evidence/extraction-admission`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。精确 PR HEAD CI 尚待核验；不将离线静态回归宣称为真实研究质量改善。
- **下一片**：待此片完成精确 CI 与审阅后，再沿已有的提取成功/失败上下文逐步清理失败归档中的隐式写入；不与仍待独立收口的提取失败归档 PR 混合。

### 2026-11-20 研究波次基线的恢复状态收归显式上下文（独立 P3 静态片）

- **现状/范围**：执行器每波开始时原先直接连续读写 `live.cursor.wave_id/active_gap_ids`、`live.context[claim_engine_wave_baseline]`，随后调用 checkpoint 并解析持久化基线。新增 `ActiveWaveBaselineContext`，只接收唯一 `ActiveRuntimeLiveValues` 和既有有序 gap 选择器；`begin_if_needed()` 负责波次身份与初始状态快照，`restore()` 总从最新 live context 读取并按原证据 ID 允许表还原状态。执行器仍在原条件下、原位置调用一次 checkpoint，诊断调用者标签也不变；不缓存 checkpoint/恢复/steering 可能重绑的旧字典。
- **冻结契约**：新波写入顺序仍是 `wave_id + active_gap_ids → 基线序列化 → checkpoint → 基线反序列化`；同一波恢复绝不覆盖读/提取前基线（防止崩溃后 Evidence Gain 假阴性），缺失或无效基线仍抛 `ValueError`。序列化失败时 cursor 已更新、context 尚未写基线的部分效果保持一致。没有第二个预算/状态/持久化权威；模型与搜索/读取次数、checkpoint 次数/时点、预算结算、Evidence Gate 与发布均不变。
- **静态证据**：新增 5 项可直接运行的波次边界负控（初始/重复波、checkpoint context 重绑、缺损基线和序列化部分失败），`python -m unittest discover -s tests -p test_research_runtime_wave_baseline.py` **5 passed**。既有 `test_crash_after_extraction_preserves_wave_baseline_and_gain` 继续负责真实 SQLite 崩溃恢复/读取次数集成验证，需由精确 PR HEAD CI 覆盖。`priority=P3`、`loop=static`、`owner=research/state-recovery`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- **交接/下一片**：独立于 #556 读取预算投影、#561 提取失败记录、#562 late-tail 诊断的执行区段；待精确 HEAD CI 与审阅通过后再合并。下一步继续检查波次恢复和调度之间的可变值边界，不扩大为 schema 或 checkpoint 语义迁移。

### 2026-11-20 检索结果与查询审计的共享写入收归显式上下文（独立 P3 静态片）

- **现状/范围**：主动研究执行器的搜索循环里，外部尝试耗尽与普通搜索结果分别内联更新 canonical failure、`RuntimeQueryOutcome`、按 URL 去重的候选池及面向前端的 `query_attempts` 审计列表。新增 `ActiveSearchOutcomeContext`，显式绑定唯一 `ActiveRuntimeLiveValues`、唯一 `ActiveResearchResultBuffers`、run/operation 身份与本次选择轨迹。两种分支的写入均在这个上下文内依原顺序完成；原 `_merge_runtime_candidates` 算法原样迁至相邻模块，执行器主文件净移出约 150 行。仍通过最新 live owner 取预算、cursor 和 steering，绝不使用上次 checkpoint 前的快照。
- **冻结契约**：尝试耗尽维持 `failure → unavailable query outcome → 审计列表 → checkpoint`；真实搜索维持 `外部尝试完成 checkpoint → ensure_active → (若 unavailable 则 failure) → query outcome + candidate merge → 查询审计列表 → checkpoint`。保留故障 logical call、`attempt_id`、provider code、`run_attempt`、operation ID、steering 归因、provider audit schema、URL 去重/容量与选择轨迹；候选合并或审计投影失败时，原先已写入内存的失败记录和游标状态仍保留，不提前提交后续步骤。不改任何模型、搜索、读取调用，外部尝试开始/结束标记、持久化 schema、checkpoint 次数/位置、预算结算、Evidence Gate 或发布。
- **静态证据与 CI 修复**：新增 6 项直接运行的负控，覆盖尝试耗尽、正常/失败搜索、重绑后的最新额度与 context、相同 URL 合并和部分失败次序；`python -m unittest discover -s tests -p test_research_runtime_search_outcomes.py` **6 passed**。旧 HEAD `6fe3006` 的 backend CI 还发现 `test_selection_trace.py` 从已搬迁的执行器模块导入私有合并函数，以及新专项测试多余的 `typing.Any`（Ruff F401）。已让原选择轨迹测试直接导入现行搜索结果 owner、删去多余导入；单独执行该合并契约测试通过、编译和差异检查通过。既有 `test_active_research_runtime.py` 仍负责真实持久化操作、取消/恢复、搜索失败和多波调度的端到端回归，须由新 PR 精确 HEAD CI 验收。本地缺少 pytest/Ruff/openai，不冒称完整影响集通过。`priority=P3`、`loop=static`、`owner=research/search-orchestration`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- **交接/下一片**：与 #556 读取预算、#561 提取失败、#562 late-tail、#564 波次基线、#565 提取目标准入各自位于不同执行区段；交接文档可能有顺序冲突。待本片单独完成 CI/审阅后合并；继续逐批抽离检索/读取调度交界面的共享写入，不迁移预算或恢复权威。

### 2026-11-20 研究崩溃恢复测试场景搭建去重（独立 P3 静态测试片）

- **范围**：`test_active_research_runtime.py` 中规划模型成功后崩溃、双 claim 提取中断、评估模型中断、提取第 2 次尝试后进程死亡四项恢复回归，各自重复创建 `ActiveResearchGateway`、`ActiveResearchRuntimeExecutor` 与 `ClaimEngineDispatchWebLookupService`。新增测试专用 `_service_with_runtime_components()`，显式接收既有模型网关、可选故障注入组件和搜索后端；四项测试仅替换重复工厂构造，保留原有自定义故障包装器、持久化 SQLite、恢复重试与全部断言。
- **冻结契约**：相同模型网关及故障注入组件仍跨 `service.execute()` 调用复用；默认每次网关创建独立 `_SearchBackend` / `_ReadGateway`，双 claim 场景仍显式使用原 `_ProvenanceSearchBackend` 对象。所有故障发生位置、异常类型、重试的逻辑调用 ID、attempt 次数、恢复游标、持久化状态及预算结算均由原测试继续核对。**不改任何生产代码、持久化 schema、CI 注册、真实模型/检索调用或产品行为**，不删除四项具有不同契约的恢复测试。
- **验证/交接**：修改前四项恢复场景 **4 passed**；修改后完整主动研究执行器模块 **83 passed**（包含原四项），重挂到最新主线后再次 **83 passed / 164.20s**；全库 Ruff、测试模块编译、差异检查通过，mypy **115/125、无新增**。工厂定义与四处调用净删约 23 行，保留每种崩溃时序独立断言。独立分支 `codex/research-crash-test-fixture-20261120`，从 `main@a1dd6159` 重挂至 `main@18c852a8`，包含已合并的 #552/#553/#555/#557/#558，未修改上述 PR 的生产代码。`priority=P3`、`loop=static`、`owner=research/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；不以测试去重宣称用户体验改善，尚须精确 PR HEAD CI 与审阅验收。
- **下一片**：本片精确 CI 与审阅收口后，再检查提取失败与成功归档之间剩余的共享状态写入；checkpoint 和预算结算仍保持执行器的原边界。

### 2026-11-20 证据提取失败状态与游标归档收归上下文（独立 P3 静态片）

- **范围**：新增 `ExtractionFailureContext`，把执行器三条提取失败分支重复的“同一来源记录的逐 claim `extractor_failed` 摘要 → 最新游标追加规范化失败记录”集中为一次明确操作。其依赖仅为执行期唯一 `ActiveRuntimeLiveValues`，每次现场读取 `current_cursor()/current_context()`，不缓存可被恢复或 checkpoint 替换的引用；源记录仍由原 `ActiveResearchResultBuffers` 及执行器持有，调用时显式传入。
- **冻结契约**：策略禁止仍是 `policy_blocked` 和 `policy:{logical_call_id}`，调用前模型尝试耗尽仍是 `model_attempts_exhausted`，提取器未完成仍按原 reason 映射 `extraction_failed`/`model_attempts_exhausted`；三者 phase 均为 `extracting`，item 为 candidate ID，detail 保持原原因。严格保留 **来源摘要先写 → 失败审计追加游标 → 立即 checkpoint → 跳过当前绑定** 的顺序；审计投影失败时保留已写来源摘要但不提前改游标。多 claim 的其他摘要、旧单项 `extraction`、Evidence Gate、source ID、模型重试上限、计费/持久化形状和 checkpoint 次数与时点不变。错误分类、模型准入、实际 checkpoint 和异常处理仍由执行器负责。
- **验证/交接**：新增六项真实 failure projection 单元负控覆盖三类错误与提取器特殊理由、去重审计 ID、来源别名、恢复后的最新游标/运行轮次以及审计异常的部分效果；完整主动研究执行器、模型策略/尝试、checkpoint、证据接纳及失败投影影响集 **118 passed / 112.00s**。全库 Ruff、编译和差异检查通过，mypy **115/125、无新增**。`priority=P3`、`loop=static`、`owner=evidence/failure-audit`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；未运行真实搜索或付费模型。独立分支 `codex/research-extraction-failure-context-20261120`，基于 `main@18c852a8`，与 #559 测试工厂去重的生产代码零交集；仍需精确 PR HEAD CI、审阅和合并门禁。
- **主线整理**：#561 原 HEAD `b14b7159` 的精确 PR CI `44589370461` 已成功，但主线新增 #559/#560；本批只解决 `PROJECT_STATUS.md` 同位置交接文字冲突，保留两项独立记录并重挂至 `main@6fdc6cc`。重挂后提取失败、完整主动研究执行器、模型策略/尝试、checkpoint、证据接纳及失败投影/契约扩展影响集 **137 passed / 104.32s**；全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。旧 CI 不作新 HEAD 验收依据，须按新精确 HEAD 独立核验。
- **#565 合并后的交叉修正**：`main@3b6e6ad` 已由 `ActiveResearchResultBuffers.admit_extraction_target()` 初始化逐 claim 摘要；本片三条失败分支改用 `ExtractionFailureContext.record()` 后，执行器原本保留的局部 `extractions = source_record["extractions"]` 变为未使用，Ruff 明确报 F841。只删除这一行死赋值，不修改映射初始化的原时点及任何恢复、预算、失败归档或 checkpoint 契约。叠加后的失败归档、结果缓冲、完整执行器、checkpoint、证据接纳和失败投影影响集 **113 passed / 116.20s**，全库 Ruff、编译、差异检查通过。仍须新精确 HEAD CI 验收。
- **下一片**：检查提取阶段的 `claim/candidate` 绑定与恢复跳过判定是否仍有隐式共享依赖；如状态转移已清楚，则继续清理相邻测试中的重复故障造景。

### 2026-11-20 合格提取结果的证据接纳顺序收归显式上下文（独立 P3 静态片）

- **范围**：新增 `ExtractedEvidenceAcceptanceContext`，在抽取器返回已验证的 `ExtractedEvidenceLink` 后，接管同一来源记录的逐 claim 提取摘要、首条合格的旧单项摘要、基于当前 selected/rejected 缓冲区的证据 ID 解析，以及最新 `ResearchState` 和读取游标的绑定。执行器仅显式传入 `source_record/candidate_id/claim_id/link` 并在接纳返回后原位 `checkpoint()`；上下文只引用现有的 `ActiveRuntimeLiveValues` / `ActiveResearchResultBuffers` 所有者，不缓存可能被恢复替换的状态快照。
- **冻结契约**：严格维持 `extractions[claim] → extraction（首条合格保留）→ evidence ID → ResearchState evidence link → read_outcomes evidence_id → checkpoint`，来源字典和结果列表的对象别名不变，多个 claim 仍能共用同一已读来源。若证据 ID 解析或状态投影抛异常，保留原有先写来源摘要的部分内存效果，尚未进行的状态或游标更新不得提前发生；异常由原执行器故障处理接管。不改恢复持久化字段、checkpoint 次数与时点、读取/模型预算结算、Evidence Gate、发布或实际外部调用。
- **验证与交接**：新增四项直接测试覆盖来源别名和更新次序、恢复后的状态/游标替换、多 claim 单项摘要保留、证据 ID 及状态投影失败后的部分效果。完整主动研究执行器、证据投影、来源附着与 checkpoint 影响集 **114 passed**，随后新增的一项失败负控在直接测试文件 **4 passed**，合计不重复 **115** 项；全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。`priority=P3`、`loop=static`、`owner=evidence/acceptance`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；仅工程静态验证，无付费模型、真实读取或产品质量对比。分支 `codex/extracted-evidence-acceptance-20261120`，由 `main@c5174e19` 重挂至 `main@a1dd6159`（#554 News 清理，运行时代码无交集），与 #556 读取预算投影及其他待验收 PR 分离；候选精确 HEAD 的 CI、审阅和合并门禁仍待确认。
- **下一片**：在本片的精确 HEAD 门禁收口后，优先清点相邻提取失败分支的重复测试造景，避免把失败归档与证据接纳一起扩大成一次语义迁移。

### 2026-11-20 前端旧布局状态收敛源码快照测试退役（P3 静态减负）

- `frontendStateConsolidation.test.ts` 两项测试只扫描 `workspaceReducer`、`WorkspaceView`、SettingsPanel 与学习会话源码，证明旧 `selectedPanel` / `START_NEW_CHAT_SESSION` / `Sidebar` / `Inspector` 字符串和已删除文件不再出现。它们不执行 reducer 或渲染界面，属于已完成布局迁移的防回退专项。
- 整体删除该 43 行历史源码测试，不留只验证旧文件已被删除的空壳。保留 `workspaceReducer.test.ts` 的真实状态转换、SettingsPanel 组件测试、`onboarding-settings.spec.ts` 的实际菜单与设置操作，以及 `AppBoundary.test.ts` 中仍在使用的应用/布局职责约束。当前没有专属适配层、配置或 CI 显式注册需要联动删除；生产组件、路由与状态逻辑不变。
- `priority=P3`、`loop=static`、`owner=UI/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本片只减少重复/过时测试，精确 PR HEAD CI 验收前不宣称产品质量改善。

### 2026-11-20 模型尝试编号由实时审计上下文统一计算（独立 P3 静态片）

- **范围**：`ActiveModelAttemptContext.next_attempt_number(logical_call_id)` 每次从当前 `ActiveRuntimeLiveValues.current_cursor()` 取得恢复后游标，调用既有 `_model_attempt_start` 计算下一编号。`execute()` 内规划、候选评估、证据提取三处原来直接读取外围 `live.cursor` 的调用改为上下文委托；别处显式传游标的独立 helper 不受影响。原 `started/finished` 回调、硬预算检查与“发送前 checkpoint、完成后仅内存记账”顺序不变。
- **冻结契约**：按完整 `logical_call_id` 读取已完成审计和恢复后的 `interrupted_unknown`，单逻辑调用最多两次；第三次在模型 I/O 前抛 `_ModelAttemptBudgetExhausted`，异常仍由各阶段原分支处理。计算编号本身不修改游标、不预占预算、不持久化、不调用模型；不更改检查点次数/顺序、恢复格式、检索读取、证据发布或任何外部可见结果。
- **证据/交接**：新增“恢复后中断尝试仍消耗编号、第三次拒绝且无副作用”负控，先失败于上下文缺失方法、实现后模型上下文专项 **8 passed**；主动研究/预算/恢复/Deep 主影响集 **216 passed**，基础运行时与失败契约相邻集 **50 passed**，两组不重复合计 **266 passed**。全库 Ruff、差异检查和 mypy **115/125、无新增**。基于 `main@7a5f0461` 的 `codex/model-attempt-number-live-20261120` 独立分支；#548、#550 仍在各自精确 CI 验收，不借用其结果。`priority=P3`、`loop=static`、`owner=model/attempt-budget`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；未产生真实模型调用或付费。
- **主线重挂（#548 合并后）**：原读重试诊断 PR #548 已合入 `main@ff619094`；本片源代码自动合并，保留两批交接记录，并将本段置顶以降低后续 #550 独立交接的冲突风险。新候选的模型/主动研究/预算/Deep/读取重试影响集 **228 passed**，基础运行时与失败契约 **50 passed**，合计 **278 passed**。新精确 PR HEAD CI 必须独立成功，旧运行号 `44573181445` 不作新 SHA 验收依据。
- **最新整合**：#549、#550、#551、#554 均已合入 `main@a1dd6159`；本批 #552 仅将交接文档的并列新增节合并到主线，模型尝试实现与负控无额外修改。旧 `c263a0b0` 的绿色 CI 不替代重挂后精确 HEAD 验收。

### 2026-11-20 三类读取共享波次预算投影上下文（独立 P3 静态片）

- **范围**：新增 `ReadWaveBudgetContext`，将 Deep 本地材料化、普通证据读取和 lead 读取三处重复的 `updated_runtime_budget(state, cursor, elapsed_seconds, reads_used)` 调用收敛为 `read_budget.project()`。每波绑定同一个既有 `ReadWaveQuotaContext`、运行期唯一的 `ActiveRuntimeLiveValues` 与预算时钟，调用时读取最新 state/cursor，不缓存 checkpoint/steering 恢复前快照。投影只返回新 `ResearchState`，执行器仍独占 `live.state` 回写、读取历史及持久化。
- **冻结契约**：Deep 材料化只计字符、不计读槽，投影→读取历史→checkpoint；普通物理读取在成功时计槽与字符、来源 upsert/视觉附着后投影→带 resolution 的读取历史→checkpoint；lead 成功读取计槽与字符、投影→checkpoint 后才做政策及模型发现。失败读取不增加槽；读取准入逐次取当前额度上限。`updated_runtime_budget` 的候选计数上限、读数、耗时算法不变；不更改任何 checkpoint 调用点/顺序、恢复 schema、模型及外部读取次数、发布资格、读取历史或诊断键。
- **验证**：新增预算投影正/负控，连同 Deep seed/续接、lead 发现、完整主动研究执行器、读取额度/预算时钟、checkpoint 与读取投影影响集在原候选 **173 passed**；重挂至 `main@c5174e1`、纳入 #550 新 checkpoint 会话和 #551 真实执行器场景后 **174 passed**。新候选全仓 Ruff、编译和差异检查通过，mypy **115/125、无新增**。未触发共享 schema 或生产权威切换，不运行 L3 全量；相关验证均为离线静态证据。
- **边界**：该上下文没有第二份预算/游标/持久化权威，也不接管 checkpoint；硬预算终止仍走执行器既有不带 reads_used 覆盖的通用投影。新增纯单元负控验证旧状态不变、恢复后 state/cursor 双重重绑定、Deep 零读槽、物理与 lead 共享计数、只采样一次 elapsed、不写诊断/游标。最初基于 `main@ff619094`；在 #549/#551/#550 合并后，保留其全部代码和交接并重挂到 `main@c5174e1`，仅交接文档同一插入点冲突；与开放中的 #552/#553 不叠加代码。独立分支 `codex/read-wave-budget-projection-20261120`。`priority=P3`、`loop=static`、`owner=read-budget/orchestration`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；没有真实搜索或付费模型调用。

- **主线整理**：#556 原 HEAD `56e6b964` 的精确 CI `44580739112` 已成功；主线随后新增 #552/#553/#555/#557/#558/#559/#560。只合并 `PROJECT_STATUS.md` 的并列交接节，运行时代码自动重挂至 `main@6fdc6cc`。重挂后完整执行器、Deep、lead、读取额度/时钟/投影及 checkpoint 影响集 **174 passed / 101.04s**，全库 Ruff、编译、差异检查通过，mypy **115/125、无新增**。旧 CI 不适用于新的 HEAD，必须重新核验。
- **再次重挂**：#565 提取目标准入合入 `main@3b6e6ad` 后，本片代码和交接记录再次自动重挂，无冲突。提取准入的更改不涉及读取预算三处写入；叠加后读取预算、来源准入、完整主动执行器和 checkpoint 影响集 **102 passed / 93.79s**，Ruff、编译与差异检查通过。新 PR HEAD 仍需独立 CI，原 174 项回归只能作为此前基线证据。

### 2026-11-20 读取重试与 inventory 诊断聚合提取（独立 P3 静态片）

- **范围**：将主动研究执行器的 `_inventory_fetch_with_retry` 和 `_accumulate_fetch_metrics` 归到 `research_runtime_fetch_retry_observation`，统一负责 sitemap/inventory 的四元组→可重试 payload 适配，以及原生读取/清单读取分别写入 `read_retry`、`inventory_fetch` 的有界诊断聚合。执行器仍通过原函数名称兼容导入，网关路径和域定向路径的调用点不变。没有新建可变状态持有者；每次调用显式接收当前上下文与剩余时间。
- **冻结契约**：读取重试的 `off`/`window_aware` 准入、每次 12 秒和 1,500,000 字节的 inventory 入场参数、transport 异常与空正文映射、最终四元组返回、retry/backoff/timing 指标的逐次舍入、8 条原因截断，及两类独立诊断键均保持原规则。**不改**真实重试次数、读槽/研究预算、模型次数、检查点时点/顺序、恢复游标与证据发布；此模块也不决定任何模型预算。
- **验证与边界**：新增负控检查上下文替换后计数互不污染、诊断长度和逐次舍入；原重试准入专项 **12 passed**，连同完整主动研究执行器、域定向、读取升级与选择器影响集不重复合计 **163 passed**。全库 Ruff、编译和差异检查通过；mypy 当前 **115** 项既有问题，低于基线 **125**，无新增。基于 `main@7a5f0461` 的独立 `codex/fetch-retry-observation-owner-20261120` 分支；`priority=P3`、`loop=static`、`owner=retrieval/fetch-observation`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`，未运行真实搜索、视觉或付费模型。
### 2026-11-20 检查点会话显式依赖与最新状态绑定（独立 P3 静态片）

- **范围**：新增 `ActiveRuntimeCheckpointSession`，在一次研究执行中持有仓库操作标识、结果缓冲、预算时钟回调与唯一 `ActiveRuntimeLiveValues`；每次 checkpoint 现场读取最新 `state/cursor/context`，即时构造 `ActiveRuntimeCheckpointContext`，按原逻辑准备/绑定/持久化并仅在写入成功后采用仓库返回的上下文。执行器的内部 `checkpoint()` 继续保留原计时边界、`_checkpoint_caller()` 栈深及异常 `finally` 记录，不移动实际调用点。
- **冻结契约**：保持 `stage → budget → runtime cursor → claim state → metrics → repository write → durable context rebind` 顺序；准备失败仍绑定已经完成的部分状态但禁止持久化，写入失败不采用新的仓库上下文。保留 repo-CAS/steering 合并、checkpoint 次数和时点、观测字段、预算/模型/读取次数、恢复持久化形状、Evidence Gate 与最终发布。**唯一可变状态所有者仍是 `ActiveRuntimeLiveValues`**，会话不缓存任何旧快照。
- **证据/交接**：新增两项负控覆盖跨 checkpoint 的三种实时值替换、仓库 steering 合并及序列化故障后部分投影；`test_research_runtime_checkpoint_context.py` **5 passed**，主动执行/恢复/预算/波次等影响集 **153 passed**，Deep 续接/steering/窗口诊断相邻集 **101 passed**，两组不重复合计 **254 passed**。全库 Ruff、差异检查与 mypy **115/125、无新增**。基于 `main@7a5f0461` 独立 `codex/checkpoint-persistence-session-20261120`，与尚在 CI 的 #548 读取重试诊断拆分不同职责；须取得此分支精确 PR HEAD CI 和审阅门禁才能合并。`priority=P3`、`loop=static`、`owner=research/checkpoint-recovery`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；未运行真实搜索、付费模型或动态产品比较。
- **主线重挂（#548 合并后）**：#548 的精确 CI 五项成功，已 squash 至 `main@ff619094`。本片仅顶部交接段落存在冲突，保留两批记录，运行时源代码自动合并。新候选含 #548 的读取重试模块，主动研究/恢复/预算/波次及读取重试 **165 passed**，Deep 续接/steering/窗口诊断 **101 passed**，合计 **266 passed**；mypy **115/125、无新增**。须按重挂后的精确 PR HEAD 重新验证远端 CI，旧运行号 `44571779039` 不作新 SHA 门禁依据。

### 2026-11-20 研究 steering 旧测试转发入口与重复幂等测试退役（P3 静态减负）

- `active_research_runtime.py` 仅为历史测试重导出的 `_apply_pending_active_steering` 没有生产调用；真正实现属于 `src.web.research.steering`，运行时经 `ActiveResearchSteeringContext.apply_pending()` 使用。删除这个测试专用入口，同时删除同文件中未被运行时/测试调用的 `_steering_graph_ids`、`_checkpoint_now_ms` 导入；不动上游实现或真实 steering 流程。
- 删除 `test_active_research_runtime.py` 中直接调用旧导出、模拟重复执行的 43 行专项；其幂等行为仍由真实执行器的下波应用测试及 checkpoint 前/后崩溃恢复双场景验证。为保留“同一波两条不同用户指令”的独有覆盖，将实际执行器测试强化为一次接收两条指令，并断言每条恰好一份 user claim、critical gap 与对应 ID。
- 无专属环境开关、CI 单独入口、兼容适配文件或配置引用；研究预算、持久化、checkpoint、用户指令和模型/搜索调用不改。`priority=P3`、`loop=static`、`owner=orchestration/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本地无 pytest/ruff；候选精确 HEAD CI 及审阅未验收。不以工程减负宣称产品质量提升。

### 2026-11-20 发现与深页定向诊断写入集中到实时上下文（独立 P3 静态片）

- **范围**：新增 `ActiveDiscoveryDiagnosticsContext`，将执行器中分散的 lead-discovery 计数、deeper targeting 策略/页面意图/最近记录写入归为一个诊断所有者。上下文仅持有本次执行的 `ActiveRuntimeLiveValues`，每次写入都从 `current_context()` 读取最新持久化字典，绝不缓存可能被恢复/检查点替换的指标引用；执行器不再保留 `_lead_metrics`、`_bump_lead_metric`、`_record_deeper_targeting` 的另一套实现。
- **冻结契约**：`metrics.lead_discovery` 各字段的计数、负增量不扣减，`metrics.deeper_targeting` 策略/意图计数、字段裁剪与最近 8 条保留完全不变；不改变模型/读取调用、额度、选源、定向策略、游标、持久化键、checkpoint 时点/顺序、证据发布与外部诊断。专门负控检查上下文替换、无 gap、策略计数及最近记录边界。
- **静态验证**：新增三项诊断上下文负控均通过；主动研究执行器、深页定向、读取观测和检查点影响集 **116 passed**，全库 Ruff、编译、差异检查和 mypy **115/125、无新增**。本片只重定位诊断写入，并显式依附可替换的 live context，没有任何付费或在线验证。
- **基线/边界**：独立 `codex/discovery-diagnostics-context-20261120` 分支基于 `main@45efaaff`，与仍在 CI 的 #544 视觉附着和 #545 读取测试场景去重无生产逻辑依赖。`priority=P3`、`loop=static`、`owner=diagnostics/discovery`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；无真实付费模型、外部搜索或产品动态比较。须在本地影响集、Ruff、mypy 基线通过后提交独立 PR，并以精确 PR HEAD CI 与审阅收口。

### 2026-11-19 读取来源记录与视觉附着顺序收归显式上下文（独立 P3 静态片）

- **范围**：新增 `ReadSourceEvidenceContext`，在读取投影成功/失败后统一执行 `upsert_selected_source(record)`；仅成功正文再读取声明式视觉证据，并把视觉单元附着到同一 `record`。该上下文持有结果缓冲区及视觉读取入口，调用时显式接收最新 `context`、`state` 和候选规范 URL，不捕获可被恢复/检查点替换的旧状态。
- **冻结契约**：原有顺序“来源 upsert → 成功时尝试视觉读取并追加诊断 → 更新运行预算 → 记录读取历史 → checkpoint”不变。失败正文不触发视觉，视觉空结果不增加字段；视觉读取 helper 的异常隔离、视觉预算门和诊断记录位置不变，持久化键、调用次数、模型/检索策略及发布规则均不改变。新增纯单元负控检查上载前别名、失败/空结果、状态/上下文替换，以及原真实执行器视觉影响测试。
- **证据**：新增三项纯单元负控并覆盖原真实执行器视觉影响集；来源投影、发布、读取额度与主动研究执行器合计 **105 passed**，全库 Ruff、编译、差异检查及 mypy **115/125、无新增**。均为静态离线验证，不将它们描述为真实模型或图像质量证据。
- **依赖/交接**：本片以 `#542` 的来源 upsert 所有权为前置，在 `codex/read-source-visual-context-20261119` 单独分支开发；允许先以 #542 分支为临时 base 建立**仅含视觉附着差异**的堆叠 PR，待 #542 精确 CI 全绿并安全合入主线后，才将本片重挂到最新 `main` 并以更新后的精确 HEAD 单独验收。`priority=P3`、`loop=static`、`owner=evidence/visual-read`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；没有真实模型、付费视觉或外网读取。

### 2026-11-20 无调用方手工熔断兼容入口退役（P3 静态减负）

- 旧 `PerRunBreaker.mark_open()` 是向后兼容的人工“后端全域熔断”入口，其唯一仓内调用方为 `test_health_breaker.py` 中 3 项专属兼容测试；从无实际 reader/执行器/配置/CI 调用。Wigolo provider 的 `mark_circuit_open()` 也没有任何仓内调用者，内部 `_circuit_open` 初始为假且仅由该孤儿方法改写，故其 `fetch()` 分支不可达。
- 成组删除两个手动熔断方法、Wigolo 不可达分支、breaker 的通配 host 回退/常量/旧转移标记，以及 3 项仅证明旧入口自身可用的测试；不添加替代兼容层。现行 `PerRunBreaker` 的每 `(backend, host)` 真实失败计数、关闭/打开/半开/冷却转换与 deadline 拒绝仍保留，后端预检与读取失败形态不变。
- 为冻结运行诊断字段形状，仍保留 `retrieval_policy` / breaker snapshot 中原有 `legacy: false` 键（现行路径一直为 false）；不变更持久化 schema、预算、checkpoint、真实调用量或可见结果。没有与旧手工入口绑定的环境开关、配置或阶段门条目需要删除。`priority=P3`、`loop=static`、`owner=retrieval/health-breaker`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；候选须以其精确 HEAD CI 与审阅验收。

### 2026-11-19 来源记录写入收敛至结果缓冲区（独立 P3 静态片）

- **范围**：将执行器内两个物理读取/耗尽路径的 `_upsert_source(selected_sources, record)` 改为唯一结果缓冲区 `ActiveResearchResultBuffers.upsert_selected_source(record)`；把原候选 ID 去重/原位置替换算法移入 `research_runtime_result_buffers.upsert_source_record`，供现有 Deep 本地材料化保持同样的显式列表写回。执行器不再定义另一份 `_upsert_source`。
- **状态与恢复契约**：`selected_sources` 仍只由 `ActiveResearchResultBuffers` 持有并被 checkpoint/publisher 共享；列表身份、原位置替换、新候选追加和记录本身的对象身份全部保留。特别冻结“来源先 upsert，视觉证据后附着到同一个 `record`”的顺序；后续附着的 `visual_units` 必须能从该列表读取。没有引入副本、第二持有者、新的持久化键、额外 checkpoint 或模型/读取调用。
- **验证与边界**：新增结果缓冲区回归，验证同候选替换顺序、列表/记录别名、视觉挂载后可见性；已有 Deep 材料化、证据投影、发布、波次结算与研究执行完整影响集 **120 passed**；Ruff、差异检查和 mypy **115/125、无新增**通过。分支 `codex/research-source-write-owner-20261119`，基线 `main@a1875ee1`；`priority=P3`、`loop=static`、`owner=evidence/source-records`，`dynamic_evidence=not_run`、`budget_authorization=not_applicable`。不修改来源读取内容、证据评分、最终发布规则或昂贵的真实模型/搜索链路。仍须以精确 PR HEAD CI 和审阅独立验收。
- **后续最小片**：再拆分读取成功后的视觉单元附着与其诊断，保持来源写入完成后才调用视觉读取，并保留视觉失败不影响成功正文的语义。

### 2026-11-19 读取选择器与视觉读点测试场景去重（独立 P3 静态片）

- **范围**：`test_read_site_selector.py` 和 `test_read_site_visual_evidence.py` 原先各自通过 `importlib` 动态加载同一大型执行器测试模块，重复创建相同的 SQLite 运行、结构化假模型、短文读取网关和升级后端。新增 `tests/research_read_site_scenarios.py` 中的 `run_read_site_scenario()`，共用一次模块导入及完全相同的离线执行构造；各测试仍独立设置 hint/vision 开关、上下文和 SQLite 文件并保留原断言。
- **冻结契约**：只重构测试搭建，不改研究运行时、模型、读取路由、视觉预算、持久化、检查点、证据发布或外部调用。原 selector + visual 测试按原名收集 **20 项**；连同完整主动研究执行器影响集 **104 passed**。全库 Ruff、编译和差异检查通过；没有付费模型、真实搜索/视觉或动态比较。本片 `priority=P3`、`loop=static`、`owner=tests/read-site`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
- **基线与收口**：最初基于 `main@34edd8a4` 的独立 `codex/read-site-test-scenario-20261119` 分支；#542 合并后整合到 `main@45efaaff`，仅交接顶部并列新增节出现文本冲突，保留两节内容。与仍在验收的视觉上下文 #544 没有生产代码依赖。新精确 PR HEAD 的 CI 和审阅须独立验收；不能拿旧 CI 或本地静态回归替代。

### 2026-11-19 移动端与输入框历史 CSS 字符串测试退役（P3 静态减负）

- 删除 `mobileLayoutContract.test.ts`（2 项）和 `composerLayoutContract.test.ts`（2 项）。两者只读取 CSS 文本，查 `flex-wrap`、`44px`、`grid-row` 等固定声明；CSS 换一种等价写法也会误报，实际渲染不正确却保留这些字面量时也会漏报。
- 产品契约改由既有 Playwright 真实布局验证承接：`composer-layout.spec.ts` 覆盖导航的 3 个操作按钮尺寸、发送按钮框内位置和窄屏水平溢出；`chat-role-settings.spec.ts` 验证角色面板位于输入框上方、输入和发送可见；`accessibility-responsive.spec.ts` 验证视口收缩后输入/发送可达、触控尺寸与键盘焦点。额外将“更多”弹出层**左右边界确实处于当前视口内**接到现有浏览器用例，不再断言 CSS 原字符串。
- 不改运行时 CSS、布局、控制器或业务行为；旧测试无独占 helper、适配层、配置或显式 CI 注册，无需保留空壳。仅工程性减负，`priority=P3`、`loop=static`、`owner=UI/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；精确 PR HEAD CI 验收前不宣称产品改进。

### 2026-11-19 公平读取规划共享状态收归上下文（独立 P3 静态片）

- **范围**：将 `_fair_read_plan()` 内约 210 行的读槽/claim 绑定/来源簇/冲突预留排程逻辑收进 `research_runtime_read_plan_context.FairReadPlanContext`；原函数仅保留调用接口与确定性 claim 顺序。两个原本隐式捕获外围可变集合的内部函数改为上下文方法；每个波次创建新实例，历史簇映射先复制，禁止回写调用方持有的簇集合。
- **冻结契约**：一份候选物理读取一次、多个 claim 可绑定各自提取目标；历史簇不可重复耗读槽；critical→major→conflict 排程和无冲突时预留返还、硬读额度及现有 trace/diagnostics 调用顺序不变。**不改**检查点时点/顺序、预算结算、模型次数、恢复游标/持久化字段、证据整理和发布。
- **静态证据**：改动前纯读取规划/冲突预留/调度 **16 passed**；改动后新增状态隔离负控，纯调度 **17 passed**、完整主动执行影响模块 **84 passed**、其余读取/恢复/检查点/模型尝试/预算相关模块 **96 passed**，均为当前候选树，组合 **180 passed**。Ruff、差异检查及 mypy 基线 **115/125、无新增**。一次过宽组合测试因环境明显变慢而中断，后拆成等价的不重复模块集逐项通过；不宣称本地 L3 全量测试完成。
- **基线/下一步**：`main@9fa4e3f6`（包含已合并 #527/#529 和其他窗口 #526/#528），分支 `codex/research-fair-read-plan-context-20261119`。#528 只改前端迁移面板、样式、CI 分类及主线交接，研究代码无冲突；该主线的内容已经保留。本片 `priority=P3`，`loop=static`，`owner=retrieval/read-planning`，`dynamic_evidence=not_run`，`budget_authorization=not_applicable`；未运行付费模型、真实搜索或动态产品比较。完成干净提交与独立 PR 后须以该精确 HEAD CI 和审阅收口，不借用之前主线 CI。
- **主线重整合**：#533 旧 HEAD `dbc757cd` 的 CI `44533206436` 已全部通过，但随后主线新增 #516/#520 等独立变更，导致交接文档冲突。仅将本片运行时代码、独立测试及此节交接增量重挂到 `main@57f0ad1e`，保留主线其他交接及 P1 空白终态防护。重挂后的精确 PR HEAD 必须重新取得 CI 全绿、无阻断审阅和可合并结果后才能合并；旧 CI 不可复用。

### 2026-11-19 读取链逐步账本转移归入 ActiveReadAttemptContext（独立 P3 静态片）

- **范围**：将执行器中每个实际 reader-chain step 的外部尝试标记、游标 outcome、失败投影与读取观测，收归 `ActiveReadAttemptContext.record_chain_attempts()`。上下文只持有 per-run breaker/观测依赖；每一步都通过显式回调将新游标交还给调用方，不捕获旧 cursor/context。
- **冻结契约**：逐步保持 `begin external → finish external → append outcome → observe → append failure` 顺序；诊断失败时，调用方游标已包含本次 outcome。Wigolo escalation signal 仍在所有 step 记录后产生，原有时钟采样次数不变。**不改** specialist/default chain 选择、调度、checkpoint 时点、预算结算、来源投影、证据提取或发布。
- **边界**：`ActiveResearchRuntimeExecutor` 仍负责 ensure-active、每候选 checkpoint、预算、selected_sources、projection 和持久化；本片只归拢真实链步骤的审计/观测转移。
- **测试**：新增独立纯单元测试覆盖双 backend 的标记/游标/失败/escalation 顺序，以及观测异常时游标先发布的负控；本地读取上下文与执行器影响集 **86 passed**。原精确 HEAD `728ce16e` 的 CI `44535451124` 五个作业全部通过，但主线随后前移，不将旧 CI 复用为重挂后提交的验收证据。
- **基线**：`main@37dc889b`；独立分支 `codex/read-attempt-cursor-context-20261119`。本片不依赖仍在验收的 #533。
- **重挂**：相同的运行时代码与测试重挂到 `main@57f0ad1e`；只合并此节交接文字与主线已有的 P1 空白答复、旧面板清理记录，保持和 #533 代码独立。重挂后须取得自己的精确 HEAD CI 与审阅验收，才能按顺序合并。


### 2026-11-20 主动研究实时值回调与 lead 候选诊断归属（独立 P3 静态片）

- **范围**：执行器将读取观测的 `context/cursor` getter、评估/提案/域定向/晚到候选的 `live_context` 以及读链的 cursor 回写，统一绑定到既有 `ActiveRuntimeLiveValues.current_context/current_cursor/set_cursor`；不再让这些调用点各自定义等价匿名闭包。lead 新候选 ID 的诊断投影从执行器移入既有 `ActiveDiscoveryDiagnosticsContext.record_lead_candidate_ids()`；每次读取最新 cursor，并向最新 context 写入相同 ID 列表。新负控在替换 cursor 与 context 后检查旧字典不被污染、当前列表顺序不变且不修改游标。
- **冻结契约**：`ActiveRuntimeLiveValues` 仍是运行期状态、游标、持久化上下文的唯一可变所有者，诊断上下文不缓存旧值；lead 仅在确实追加新候选后记录，键 `claim_engine_metrics.lead_discovered_candidate_ids`、来源过滤 `discovery_method == lead_url` 与既有顺序保持不变。没有修改模型/真实读取调用次数、预算结算/波次额度、恢复格式、checkpoint 时点或调用栈观测、证据资格和发布。通用阶段计时回调仍在执行器原位置，没有不合职责地迁入读取观测。
- **验证**：完整主动研究/模型尝试/读取观测及诊断影响集 **118 passed**；晚到候选、域定向、模型提案、选源权威、单一读取链、检查点与波次结算相邻影响集 **88 passed**，合计 **206 passed**；全库 Ruff、编译、差异检查通过；mypy **115/125，无新增**。均为离线静态验证，未运行 L3 全量。
- **状态**：基线 `main@ff619094`，独立分支 `codex/live-observer-bindings-20261120`；不依赖开放中的 #549–#552，尤其不触碰 #550 的 checkpoint 会话和 #552 的模型尝试编号。`priority=P3`、`loop=static`、`owner=orchestration/diagnostics`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。静态影响集与精确 PR HEAD CI 验收独立记录；未发起真实搜索或付费模型调用。
- **重挂收口（#553）**：在已合入 #549/#550/#551/#554 的 `main@a1dd6159` 上复用原运行时代码和负控，解决顶部交接插入冲突并将本节放入稳定历史位置。旧 `50fdf132` CI 成功不可代替新 HEAD 的独立验收。

### 2026-11-19 伪量化 Golden Journey 预算测试退役（P3 测试减负）

- `frontend/src/product-flow/goldenJourneyAudit.ts` 仅供测试使用，没有运行时消费者。其中“产品界面数量”“恢复前决策次数”等并非读取组件或浏览器实际状态，而是在测试里赋固定整数后与同模块中的固定预算比较；末尾测试甚至只检查这些静态预算常量本身，不能证明交互摩擦达标。
- 当时整体删除此伪量化测试配置和自证式预算测试，并同步清除 `githubEvidenceBoundary.test.ts` 对其中文描述常量的存在性断言。该次验收仍保留 `goldenJourneys.test.tsx` 的五个组件场景；**这是 11-19 的历史范围，不代表当前仍保留该文件**：11-20 的独立组件/E2E 去重片将其正式退役，见下文。本次没有汇报虚假的产品预算合格。
- 不改变组件、路由、会话、模型、检索、持久化和预算逻辑。定向 Vitest **4 files / 12 tests passed**（`goldenJourneys`、`githubEvidenceBoundary`、`ChatPanelBoundary`、`FireflyLessonBoundary`），`npm run build` 通过，`git diff --check` 通过；远端 CI 待核。分类为 `priority=P3`、`loop=static`、`owner=UI/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。
### 2026-11-19 每波读取额度共享状态归入 ReadWaveQuotaContext（独立 P3 静态片）

- **范围**：把 `execute()` 内原本跨证据读取、Deep 本地材料化与线索读取共享的 `successful_reads`、`used_chars` 归入每波新建的 `ReadWaveQuotaContext`；初始化仍复用原读取诊断与已保存 Deep seed 的一次性字符计费。物理成功读取耗一读槽并按最终正文长度计费，材料化仅耗字符、不耗读槽；线索读取与证据读取共用两项额度。
- **冻结契约**：每次入场仍读取当前 `live.state.budget.max_reads/max_total_chars`，绝不缓存恢复/steering 后的额度上限。Deep 材料化仍可使用全部剩余字符，真实 reader 与 lead 仍以 6000 字符为单次上限；零/负额度按原算式返回，由原入场判断拦截。更新 `ResearchState`、诊断、检查点及其顺序、外部调用、来源 upsert/视觉材料、证据发布和持久化格式均保持在原执行器原位置。
- **验证/交接**：新增纯单元回归验证历史读取加 seed 去重恢复、两个波次对象互不污染、动态更改预算上限、材料化/证据/线索共享计数与负额度不钳制的负控。当前候选基于 `main@5ce868e9`，分支 `codex/read-quota-context-20261119`；本地读取额度/投影/完整主动执行影响集 **91 passed**，相邻 Deep/恢复/预算/检查点/调度集 **54 passed**，两组合计 **145 passed**；Ruff、差异检查及 mypy **115/125、无新增**通过。远端精确 HEAD CI 仍须收口。`priority=P3`、`loop=static`、`owner=read-quota-accounting`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`。无真实付费模型或在线搜索。
- **主线重挂**：首次本地候选 `f6718638` 后主线又合入前端实验室清理与 GitHub 静态回放退役（`main@1ce267a5`）；仅交接文档顶部有冲突，保留两项独立清理记录。读取运行时代码、新额度上下文与测试均无交叉修改；新精确 PR HEAD 的 CI 与审阅仍须独立验收，不借用前一候选测试作远端 CI 结论。
- **下一片**：本片独立通过完整门禁、主线整合后，再考虑从执行器拆分来源记录及视觉附件写回；不要同时把 `selected_sources` 的发布所有权移出 `ActiveResearchResultBuffers`。

### 2026-11-20 GitHub 证据与学习会话旧源码归属快照测试退役（P3 静态减负）

- 两份 App 层测试 `githubEvidenceBoundary.test.ts`（2 项）和 `learningSessionViewBoundary.test.ts`（2 项）只读取 TS/TSX 源码，查某些函数名/字面量是否存在、某些历史变量名是否缺席；不执行真实 API、证据归一化、会话切换或渲染，且代码重命名即可引发误报。
- 直接删除合计 82 行的旧源码归属快照，没有独占运行时函数、适配层、开关或显式 CI 注册需要保留。**保留** `evidenceHelpers.test.ts` 对服务器证据契约/来源 ID 的实际归一化测试、`EvidenceTrail.test.tsx` 的可见证据状态、`learningSessionViewModel.test.ts` 对当前 thread 与恢复摘要优先级的选择结果，以及 `evidence-journeys.spec.ts` / `closure-session-journeys.spec.ts` 实际浏览器旅程。
- 不删除有独特运行契约的 Firefly 教学、聊天恢复/控制器边界测试；不更改任何生产 UI、恢复、研究执行、模型预算、checkpoint 或证据发布。基线 `main@a1dd6159`，独立 `codex/retire-source-owner-boundary-tests-20261120`，`priority=P3`、`loop=static`、`owner=UI/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；以精确 PR HEAD CI 验收，不宣称真实浏览器质量提升。

### 2026-11-20 已下线的手动任务意图选择器整链退役（P3 静态减负）

- **调用证据**：现行 ChatPanel 只有「对话/搜索」两个输入模式；全前端没有 `setPendingTaskIntentOverride()` 的生产调用，`TURN_TASK_INTENT_OPTIONS` 仅供旧测试读取。旧全局一次性覆盖变量只会在 API 请求构造时被消费，值恒为 `undefined`，旧请求因此恒发送 `task_intent: null`。服务端 `ChatRequest.task_intent` 默认为 `None`，去掉这个前端字段不改变自动任务判定；保留服务端供其它直接调用者使用的显式意图契约与已持久化 route 的显示逻辑。
- **成组删除**：旧选项表、全局 set/consume/clear 状态及调用、没有真实 UI 操作对象的 `taskIntentApi.test.ts` 两项人工覆盖传输专项、`taskContract.test.ts` 中选项/消费两项专项，及独立样式文件 `task-intent-selector.css` 和入口 CSS 导入；去掉 ChatPanel 测试针对不存在的芯片和覆盖状态的旧断言。原专项中独有的「流式无响应体时复用相同请求」契约迁至正式 `api.test.ts`，增加附件 ID 不丢失检查。旧 CSS 中唯一仍在用的 `.composer-main` 网格布局迁至 `styles.css`，保留触屏/无障碍响应式覆盖及实用的恢复/搜索行为测试。没有相关环境配置、阶段门或 CI 明确注册。
- **冻结/非范围**：正式任务分类、服务端 `task_intent` 可选 API 字段、学习/研究收束按钮、会话恢复、消息发送/重试/附件/预算/证据发布均不改；仅从浏览器移除未接线的人工覆盖管道。`priority=P3`、`loop=static`、`owner=UI/task-intent`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；本地差异检查与精确 PR HEAD CI 分别记录，不声称真实模型或浏览器体验已经验证。

### 2026-11-20 旧 Vitest Golden Journey 重复造景退役（独立 P3 静态片）

- **重复层级核实**：`frontend/src/product-flow/goldenJourneys.test.tsx` 的 5 项“旅程”实质是分别渲染 ChatPanel、RestoreCard、UploadLearningPrompt、ChatResearchRecovery 和 LearningStrip 的离线 DOM 快照，没有发送消息、持久化恢复、跨轮跳转或真实浏览器交互。五条行为均已有更直接的组件契约测试；其中首轮零配置、返回学习继续、失败研究恢复等由正式 `frontend/e2e/golden-journeys.spec.ts` 实测浏览器动作、刷新恢复和可交付产物，E2E 的两个 Playwright 项目配置继续运行。上传行动、研究重试及 durable 学习内容也各有组件直接交互测试。
- **整组退役**：删除唯一存在于 `frontend/src/product-flow/` 的旧 310 行综合渲染测试及其重复的情景工厂和文本断言，不补空壳或兼容重导出；无专用功能、API、CSS、环境变量、测试阶段注册或 CI 豁免需要保留。正式组件、真实浏览器 Golden Journey、状态恢复、源证据展示、预算与发布逻辑一律不动。
- `priority=P3`、`loop=static`、`owner=UI/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本地差异检查与精确 PR HEAD CI 分别验收，不能把删除测试说成用户体验改善。

### 2026-11-20 晚到候选诊断状态与终态写入显式化（独立 P3 静态片）

- **范围**：将研究执行器 `_late_admission_tail` 中的 `_live` / `_store` 隐式闭包及 `§70/B5` / `§71A` 六个仅用于该路径的诊断 helper 收归 `research_runtime_late_tail_diagnostics.py`。一个 `LateTailDiagnosticsContext` 明确持有本次评估的原始上下文、实时上下文提供者、预算时钟、截止时间及诊断 invocation；`begin/phase/store/finish` 操作都在原业务分支的相同位置调用，实时重新获取指标映射，不缓存被 steering/checkpoint 更换的字典。
- **冻结不变量**：无晚到候选时先记 `no_late_ids`；读槽/时限/政策/模型拒绝及失败时记相同 `skipped_reason`，异常路径写 `aborted:<type>`；正常评估的 `late_assessment_tail` / `late_tail_invocations` / `b1_critical_path` 键、长度上限、时钟采样和四舍五入、`recovered`/映射 identity 差异均保持原位置与算法。绝不重排模型尝试、阶段计时、已评估候选写回、预算结算或检查点，不改持久化 schema、来源阅读次数和证据 Gate/发布。
- **验证与交接**：新增三项直接离线负控（上下文替换、两个终态、只读指标映射）**3 passed**；两份源码编译和 `git diff --check` 通过。原有 `test_late_admission_tail.py` 的成功/拒绝/中止/替换/只读状态行为及研究执行器影响集必须由候选**精确 HEAD CI** 运行；本地缺少 pytest、Ruff 和 openai 运行依赖，未谎称完成整合测试。`priority=P3`、`loop=static`、`owner=diagnostics/late-tail`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`，未发起真实搜索、模型、付费实验。

### 2026-11-19 Firefly/Doupo 历史源码文案测试退役（P3 静态减负）

- 旧 `FireflyCopyStyle.test.ts` 的 5 项测试读取六个 TS/TSX **源码字符串**，禁止某些历史词或要求常量字面量存在。它们无法证明这些内容实际呈现在界面，且与正式 `FireflyDefaultLesson.test.tsx`、`DoupoDefaultLesson.test.tsx`、`LearningStrip.doupo.test.tsx` 的真实组件断言多处重复。
- 删除这份源码文字扫描专项测试，不再用硬编码文风禁词充当产品质量指标。将仍有价值的用户可见契约收进真实渲染测试：默认流萤卡展示起步/低金/老牌配置/高配四阶段、旧数据库索引教材不出现；斗破循环确实展示“公开硬证据”。现有 10 张内容卡、交互、实际爽点循环、叙事节奏与信息呈现测试全部保留。
- 没有运行时功能、接口、配置或 CI 单独入口需要删除。只属 `priority=P3`、`loop=static`、`owner=UI/tests` 的工程减负，不声明产品体验实测改善；精确 PR HEAD 的前端 Vitest/TypeScript/Vite CI 待验，付费模型与真实浏览器 `not_run`。

### 2026-11-19 P1 聊天空白终态防护（独立候选）

- **真实历史样本与当前缺口分开归因**：`docs/research_quality/ANSWER_AB.md` 的
  N16（2026-10-30）记录了研究结果 `completed` 但 `source_block_chars=0`、用户
  无最终答案；现行 `WebLookupRepository.complete` 已将“尝试读取且全部失败、无正文”
  改为 `partial`，`tests/test_web_lookup_run.py` 已有负控，不重复更改该修复。
  这条历史样本**不是**本片聊天模型空白输出的直接复现。
- **本片独立静态复现**：普通聊天模型返回 `""` / 纯空白，以及 SSE 无 token /
  只有空白 token，修复前四项负控均失败：后端持久化 `completed`，SSE 发送
  `done` 且无可见回答。`ChatService._complete_turn` 现在在真正完成写入前
  拒绝空白发布内容，写入 `failed` 与 generation `error`，释放操作所有权，
  让现有重试逻辑可在新 operation 下成功；SSE 发 `error` 而非 `done`。
- **边界**：不改已有非空答复、资料绑定、研究证据发布、预算、数据库结构、
  取消优先级或续写契约。原始负控 **4 failed**，修复后 **4 passed**；
  完整聊天/发布/中断/恢复影响集 **238 passed**，历史研究终态对照
  **3 passed**，全库 Ruff 与差异检查通过；mypy 已有债务基线
  **115/125（无新增）**。
  priority **P1**（无有效终态），loop **static**，owner **orchestration-contract**；
  dynamic_evidence **not_run**，budget_authorization **not_applicable**，
  decision **engineering-only**，不能据此宣称真实模型端到端答案质量改善。
- 独立分支 `codex/p1-empty-chat-final-20261119` 基于
  `main@3d048553f6c16305677a55aa95fb49d49d0c3541`；精确 PR-head
  CI 与审阅是合并前的剩余门。后续最小产品验证仍应在用户授权的真实
  运行环境检查一次最终消息确实可见，并对历史真实失败任务做零费回放。

### 2026-11-19 实验室入口重复源码断言收敛（独立测试减负片）

- 前端实验室入口拥有三层验证：`extensionLabBoundary.test.ts`、
  `extensionViewBoundary.test.ts` 和 `useExtensionRuntimeBoundary.test.ts`，
  其中菜单唯一入口、延迟加载分支和三种能力选择多次按源码字符串重复断言。
- 保留真实浏览器 `extension-lab-journeys.spec.ts`（直接菜单中只有实验室、
  三种选项可见、选择前零扩展请求、选择后正确读取、返回焦点恢复），以及
  `useExtensionRuntimeBoundary.test.ts` 的控制器归属、恢复、按需加载和协调权威
  负控；`extensionViewBoundary.test.ts` 继续验证组件绑定和宿主隔离。
- 删除全为旧入口快照断言的 `extensionLabBoundary.test.ts`（4 项），并删除
  `extensionViewBoundary.test.ts` 中已经由运行期边界测试保护的 1 项重复
  能力加载断言。没有更改在用实验室、路由/权限、运行配置或 E2E 注册；
  这是 P3 离线测试减负，不是体验改善结论，精确 PR CI 另行验收。

### 2026-11-19 未挂载的旧回答检查器退役（独立 UI 减负片）

- `frontend/src/features/route/RoutePanel.tsx` 的唯一组件调用方为自己的
  `RoutePanel.test.tsx`；当前 App、路由及其它组件没有挂载该旧“回答检查器”。
  2026-07 的界面设计文档已要求将展示职责收敛到 EvidenceTrail，不再独立
  挂载旧面板；本片只删除从未呈现的遗留 UI，不重新设计现行诊断展示。
- 将该组件与 6 项专属组件测试、仅用于它的 `.route-grid` 样式、
  `AppBoundary` 中已无意义的禁用导入名称、CI 前端目录清单的 `route` 项
  一并退役；保留 `ToolPanel` 使用的 `.metric-row`、EvidenceTrail、
  正式后端 route 元数据与其现行安全/诊断测试。
- 无专属 API、适配层或运行时配置；只跑静态离线门禁，精确 PR HEAD 的 CI
  和审阅仍须单独通过，不能以本地删除结果宣称真实回答质量提升。

### 2026-11-20 旧单体新闻执行与审计产物整链退役（P3 静态减负）

- **调用核对**：旧 `wechat_service.run_news_round()` / `RuntimeContext` 与搜索、正文读取包装函数只有 `test_wechat_service.py` 中 4 项专项测试调用；正式 API 的新闻流程由 `NewsService` 经 `NewsRepository` 分阶段提交搜索、读取、摘要与讨论，调用的是仍在使用的 `run_digest_stage`、`run_discussion_stage`，不是单体入口。
- **成组删除**：旧单体 runner、独占的 `src/news/audit.py` JSON/Markdown 审计落盘器、`build_pipeline_trace` 整轮汇总/Markdown 展示及 `feed_health_rows` 适配、专属 `test_wechat_service.py` 和 `test_news_audit.py`。原 pipeline 测试中仅服务旧整轮报告的 3 项一并删除；保留并改名为 `test_news_item_trace.py` 的 2 项仍验证在线源块使用的逐条证据、域名策略与跳转链。仓内无该旧链专用 CI、阶段门或运行时开关需要额外清理。
- **保留的现行契约**：`format_news_source_block` → `build_item_trace`、摘要覆盖率与警告、群聊状态同步、`NewsService` 失败回滚/重试/持久化以及活跃的 API、群聊与来源追溯测试不变；不更改查询/读文章预算、模型次数、checkpoint、对外接口或证据展示。同步修正 `docs/NEWS_PIPELINE.md` 对已不存在审计文件的描述。
- `priority=P3`、`loop=static`、`owner=news/legacy-audit`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。本地静态检查及精确 PR HEAD CI、审阅单独记录；无真实检索或付费模型实测。

### GitHub PR 历史静态回放评估链退役（2026-11-19，独立减负片）

- `record_github_replay.py` / `evaluate_github_replay.py`、三份专属
  `github_pr_review_{recording,replay,evaluation}` 模块及其专项测试，
  只在彼此之间调用；正式 API、`studyctl`、现行 CI/阶段门、前端均不依赖。
  17 份已录制的 PR 上下文及配套 manifest 仅被这条手工回放测试链读取。
- 此回放统计的是**固定 JSON 快照**的符号映射/CI 关联精确率，
  并不重新执行当前审查实现，历史分数不应被当成当前产品的回归门禁。
  本片连同静态测试数据整体退役，不另立兼容入口；归档报告仍可供历史核对。
- **保留** `GitHubPRReviewContextService`、GitHub Provider 分页和现行
  `test_github_pr_review_context*` / `test_github_provider_pagination.py`，
  真实 API 审查、固定 SHA、预算边界与缓存行为不变；不发起外部 GitHub 请求。

### 2026-11-19 读取计划的累计来源簇覆盖职责提取（独立 P3 静态片）

- **范围**：从 `active_research_runtime.execute()` 的读取计划阶段提取 `merge_covered_clusters(context, selected_sources)` 至 `research_runtime_read_coverage.py`；执行器只传递当前持久化上下文与实际来源列表，覆盖合并及排序回写由读取覆盖模块负责。原 `ACTIVE_RESEARCH_COVERED_CLUSTERS_KEY` 在执行器中继续可导入，持久化键值不变。
- **冻结契约**：已有波次的累计簇覆盖不能丢失；一份物理读取的来源簇同时归属 assessment 所有者及 extraction map 绑定的其他 claim；失败读取及缺少合法 assessment 的记录不新增覆盖，旧数据格式的宽容处理与稳定排序保留。**不改**候选选择、读取额度、恢复游标、模型尝试/预算、检查点位置/顺序或证据发布。
- **证据**：改动前两项真实执行器累计/共享来源簇回归 **2 passed**；改动后覆盖专项及研究执行/恢复/检查点/预算/读取关联测试 **131 passed**，Ruff、差异检查、mypy **115/125（无新增）**通过。基线 `main@56e2f23e`；单独分支 `codex/research-read-coverage-20261119`，与正在等候精确 CI 的 #517 测试去重 PR **没有代码依赖**。`priority=P3`，`loop=static`，`owner=retrieval/read-planning`，`dynamic_evidence=not_run`，`budget_authorization=not_applicable`。无真实付费模型/浏览器/外部搜索或产品动态对比。
- **下一执行片**：完成本独立片的干净提交、PR 推送及精确 HEAD CI 记录；仅当该 SHA CI 全绿、审阅无阻断且无冲突才合并。#517 仍按其独立精确 CI 完成收口，不能复用其它提交的绿色结果。

### 2026-11-20 无效新闻已读条目持久化链退役（P3 静态减负）

- **证据**：`fetch_news_items()` 在每轮搜索后调用 `mark_seen_entries()` 把历史 URL 写入 `logs/news_feed_state.json`；但生产调用方从未读取 `seen_entries` 决定候选、排序、去重或结果，`filter_unseen_entries()` 的仅有调用是自身 2 项测试。结果是新闻历史键随检索增长，文件写入却无实际效果。
- **成组删除**：去掉每轮无效写入、`FeedState.seen_entries` 持久化字段、读/写转发、`entry_key`、`mark_seen_entries`、`filter_unseen_entries`、2 项独占测试，以及零调用方的 `fetch_latest_news_items` 单行历史包装入口。不保留新兼容方法，也无专属配置/CI 项；旧状态中的 `seen_entries` 被宽容忽略并在后续健康状态写入时淘汰，其他字段仍按原 schema 读取。
- **保留**：SearXNG/RSS 搜索及单次检索的标题、规范 URL 去重与缓存；有实际消费方的 feed 健康成功/失败、错误、ETag、Last-Modified 记录、重试与警告，以及正式 `NewsService`。健康写入测试继续校验有效字段，并核对输出仅含 `health`；不更改返回的新闻项目、模型、检索预算、checkpoint 或研究证据发布。
- **基线/边界**：基于已合并 #549、#551、#550 的 `main@c5174e19`，独立 `codex/retire-news-seen-state-20261120`；另有 #552 精确 CI 已成功但仍须核对可合并性，#553/#554 在本轮首次 CI 查询时尚在运行。`priority=P3`、`loop=static`、`owner=news/feed-state`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`；精确候选 CI/审阅待验，不发起真实 RSS/付费模型。

### 2026-11-19 旧迁移路线图展示组件退役（独立减负片）

- `frontend/src/features/migration/RoadmapPanel.tsx` 只被自己的两项组件测试引用；
  应用入口、路由、构建入口、其它功能和 E2E 均未挂载该组件。原静态内容仍在
  叙述已完成的 Streamlit→React 迁移，并非在用产品功能。
- 连同 `RoadmapPanel.test.tsx` 和 `styles.css` 中仅服务该面板的
  `.roadmap-list` 样式一起退役；保留与之共用原选择器的 `.session-list`、
  `.session-row` 样式。历史设计文档已允许移除旧面板，仍按原文归档。
- 首次 PR CI `44518827611` 前端与构建通过，但全量后端测试
  `test_every_frontend_feature_directory_is_registered_or_declared` 发现
  `tools/ci_scope.py` 仍将已不存在的 `migration` 目录列为“未注册”特例。
  后续连同这项死配置一并删除，保留前端目录清单的完整性校验，不放宽门禁。
  本批不改应用布局、真实聊天/研究功能、迁移机制或运行时配置；新候选
  必须重新取得精确 HEAD CI 成功。历史设计文档继续保留归档。

### 2026-11-19 历史会话导航适配壳退役（独立 P3 静态片）

- 已核实 `WorkspaceView` 的侧栏与抽屉均直接挂载 `SessionNavigator`，不再引用 `SessionsPanel` / `SessionSidebar`；组件、生产入口、E2E、注册表都没有其它调用。两只旧壳只被自己的源码结构测试和重导出测试维持。
- 一并删除两个兼容包装、只验证包装存在的 `SessionNavigatorBoundary.test.ts`、`SessionsPanel.test.ts` 和 `AppBoundary` 对旧类名的禁用断言；原 `sessionIdFromRow` 三种解析场景迁入正式 `sessionNavigation.test.ts`，继续保护实际导航使用的解析函数。保留 `SessionNavigator` 两种展示模式及其真实交互测试、所有在用会话 API 和共用样式。
- 本批只减少过时兼容与重复测试，不改变数据格式、恢复、模型、预算和显示逻辑；定向导航/App 边界 **13 passed**，生产 TypeScript/Vite 构建通过；默认高并发全量 Vitest 曾受资源争用影响，出现 2 个超时与 worker 启动错误，限制为 `--maxWorkers=2` 后完整前端 **126 files / 740 passed**。`git diff --check` 通过；仓库 Ruff 由精确 PR CI 再验。`priority=P3`、`loop=static`、`owner=UI/tests`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。

### P1 SSE 终态正文与界面一致性（2026-11-19，独立静态片）

- **等级/归属**：P1 预防性修复，UI/传输发布契约；未从真实用户
  任务轨迹归因，故仅为 `static / engineering-only`。假 SSE 负控先红：
  ① 服务端 `done.reply` 已发布修订答案，但前端请求层仍返回先前 token 草稿；
  ② 服务端 `cancelled.partial` 是持久化部分正文，但浏览器没收到 token
  时，请求层返回空串且聊天控制器在取消回调后再次清空已恢复的内容；
  ③ 服务端明确发布空正文时，控制器的 `||` 回退会重新显示未发布草稿。
- **实施**：独立分支 `codex/p1-sse-final-authority-20261119`，基线
  `main@c6e8e6c4af37fd4731d109da584b2914015cbb7c`。SSE `done.reply`
  以服务端最终正文为权威返回值，`cancelled.partial` 以服务端持久化部分为
  权威；控制器保留已结算的取消状态和恢复卡，使用 `null` 区分“没有终态”
  与“终态明确为空”，拒绝草稿回流。仅改前端传输与控制器、相应测试；
  不改后端生成/存储、研究证据门、成本或模型调用。
- **证据/限制**：四项终态负控及相邻影响集与 TS/Vite 构建见对应 PR；
  默认 Playwright 用例尝试时缺少所需 Chromium，系统 Chromium 又因执行
  环境拒绝创建 socket 而退出，故真实浏览器可见性 `not_run`，需要在
  具备浏览器权限的 CI/人工环境再验；真实模型、搜索、付费比较 `not_run`，
  预算授权 `not_applicable`，不据此宣称实际用户体验已验证。
- **主线重新整合**：基于 `main@3ac77fd6` 将 #522 重挂；唯一冲突为本
  交接文档，保留主线检查点修复记录和当前 SSE 契约记录，未改变实现范围。
  前端相邻影响集 **95 passed / 7 files**，TS/Vite 生产构建、全仓 Ruff、
  差异检查与 mypy 基线 **115/125（无新增）**通过；新 HEAD 的远端 CI
  仍须独立验收，不能复用旧提交结果。
- **进一步主线整合**：上一 HEAD `3ee86fb8` 的 CI `44491085376` 已
  成功，但 `main` 又加入模型审计与失败终态发布改动；以 `main@82399918`
  重新挂载 #522，只保留其前端传输、控制器与测试修改。冲突仅为本交接
  文档，已保留研究终态发布记录；新 HEAD 仍需独立 CI 和审阅验收。
- **本轮终态补强**：已核对正式后端的 `finish_cancelled_turn`：SSE
  `cancelled.partial` 只包含本次生成的可发布后缀，续写时会与此前已保存
  的前缀一起持久化。浏览器旧实现却优先拿临时 token 充当恢复正文，
  即使服务端保存为空也残留未发布草稿。三条负控（临时 token 与服务端
  partial 不一致、服务端明确空 partial、续写时前缀 + 服务端后缀）
  先失败后修复；恢复与可见正文现在均从服务端部分正文构造，临时 token
  只用于执行中的预览。属于 P1 静态交付一致性，不宣称实际模型体验已验证。
- **当前整合**：基于 `main@bab64534` 保留 #479 选源观测、#481
  已合并交接记录，唯一冲突仍为本状态文件；#522 前端修复与新增负控
  一起进入精确候选，需在新的 HEAD 上重新跑 CI 才可合并。
- **2026-11-19 收口进度**：上一精确 HEAD `a23c3bba` 的 CI
  `44504307978` 成功、无审阅阻断；随后主线合入 #523 与 #521。
  现重新整合至 `main@77caf8b6`，唯一冲突是本交接标题，保留主线
  附件材料与可读性契约，不改变本 PR 前端 SSE 生产代码；新的精确
  HEAD 必须重新跑 CI，不能沿用上一绿色结果。
- **下一独立片**：#522 与 #524 完成合并后，用 Fake Provider 核验
  附件进入模型入参与用户界面最终交付的完整链路；真实模型和搜索
  需独立授权与预算上限。
- **合并收口**：#522 最新精确 HEAD `fe50537c` 的 CI `44509211830`
  成功，审阅线程为空，已按预期 HEAD 合入 `main@f133aebf`。

### P1 附件异步请求的会话归属（2026-11-19，#524 独立片）

- **等级/归属**：P1 数据归属与消息选中安全，`UI / session-bound async result`；
  基于现有代码与先红负控的工程风险，未从真实用户轨迹归因，属于
  `static / engineering-only`。独立增量分支
  `codex/p1-attachment-session-selection-20261119` 以 #523 的已验证树为
  前置依赖，不把叠加结果误报为直接基于 `main` 的合并资格。
- **根因与修复**：原 Composer 的旧会话附件列表、上传、首次自动建会话、
  删除请求在等待网络结果期间可能遇到导航切换；完成回调仍能写入
  当前附件列表、误选当前消息，或让新会话持续显示旧上传的 busy。
  现在用 `session id + visit generation` 约束异步回写，阻断“切走又
  切回同一 ID”的过期响应；列表、错误与上传忙状态都按所属会话展示。
  首次上传创建的会话如已被父级接管，只有返回同一 ID 才继续上传；
  旧会话删除完成不得清理当前选择。服务端存储与鉴权未更改。
- **离线负控**：旧列表晚返回、旧上传完成后会话变化、首次建会话
  晚返回、父级接管同一新会话、回到同 ID 的旧请求、旧删除晚返回均有
  专属前端用例；先红 3 项，修复后 Composer 与相邻 UI 影响集
  **77 passed / 7 files**，TypeScript/Vite 生产构建、全仓 Ruff、
  差异检查和 mypy 基线 **115/125（零新增）**通过，无 Python 代码变更。
  已再次重挂到 #523 修复浏览器夹具后的精确 HEAD `c94f8f5f`
  （其基线 `main@82399918`），仅带入 #524 的三文件增量；此新树重验
  **77 passed / 7 files**、TS/Vite 构建、Ruff 与 mypy 115/125 通过。
  新 HEAD 的 CI 仍须独立验收，不能借用 #523 或旧 #524 的结论。
  实际浏览器、付费模型、云视觉、搜索与动态竞品对比 `not_run`，
  预算授权 `not_applicable`。
- **后续**：#521 服务端材料绑定与 #523 前端可读性验收合入后，
  用 Fake Provider 完整核验上传→选择→发送→模型收到正文；叠加 PR
  须在前置 #523 合入后重新挂到主线，重新验证精确 HEAD CI。
- **主线收口（2026-11-19）**：#523 精确 HEAD `c6ea4987` 的 CI
  `44502846780` 成功、无审查阻断，已 squash 合并到 `main@2ae50fc7`。
  本片保留原 3 文件会话归属增量，直接重挂到这一最新主线，不再把
  #523 的可读性代码作为 PR 差异；本次本地验收及新精确 HEAD CI
  需分别记录，不能借用叠加分支的绿色结果。下一步是按精确新 HEAD
  验收并合并 #524，再做附件→模型可见材料的零付费闭环。
- **进一步整合（2026-11-19）**：#521 后端可读材料校验的精确 CI
  `44506118129` 成功并合入 `main@77caf8b6`；#524 保持独立 3 文件
  增量，重挂该主线。唯一冲突为本交接记录，前端会话所有权实现未改；
  由于上次在叠加 PR 阶段更新 HEAD、后切换 base 至 `main`，新 HEAD
  未观察到 PR CI，因此本次以正式 `main` 为 base 再发布精确提交，
  必须等待真正针对该提交的 CI 验收。
- **最新整合**：原 HEAD `e877c669` 的精确 CI `44509511046` 成功且
  审阅无阻断，但 #522 合入后交接文档产生唯一冲突；保留两片记录，
  在 `main@f133aebf` 上重新生成本片候选。新提交仍须独立精确 CI。

### P1 本轮附件真正进入模型请求（2026-11-19，独立静态片）

- **等级/归属**：P1，编排契约与附件读取层；无本轮真实用户失败轨迹。
  静态负控复现：① 未开视觉识别的图片为 `ready`，选中后却没有可读内容；
  ② 已就绪文档的临时索引丢失，选中后仍被接受；③ 消息绑定 5 份附件，
  原读取默认只取前 4 份，模型看不到第五份；④ 入口验证通过后附件绑定
  或正文失效，以及重试绑定内容哈希变化，可能不被检测到。
- **本片**：`codex/p1-attachment-visible-material-20261119`，基线
  `main@e5ec70059d35c9e209768d8461b2440ece6da83c`。消息/研究队列/
  研究 steering 选择必须有实际可读的索引内容，否则返回可解释的冲突并阻止提交；
  聊天进入模型/研究工具前再检查已保存的 ID 与内容哈希，并复用同一份
  快照到提示词和研究工具。每条消息最多 10 份的全部已选内容按 12,000
  字符总预算公平节选，不再默默丢失第五份；明确标示截断以及图片描述不等于原图。
  原有存储 `ready` 状态不改：它只证明上传/存储完成，不保证模型可读取。
- **证据边界**：负控旧行为先红后绿，假模型实际入参逐份包含五个附件的标记；
  本地离线 Ruff、相关 L1、mypy 基线和 diff 范围核验见对应 PR。
  未调用付费模型、视觉 API 或真实浏览器，**不宣称真实图片理解或用户任务已成功**。
  不含前端“已就绪”徽标语义调整和完整 SSE 可视化验收。
- **2026-11-19 主线重挂**：主线推进到 `main@3ac77fd6ca2f33c34f639d84993dd6c07361236a`
  （#514 检查点回绑），原 #521 的唯一冲突是本节与 #514 的交接标题。
  两条现状均保留，附件与研究运行期生产代码无语义冲突；更新候选
  在 13 个直接影响模块 **141 passed**，全库 Ruff、差异检查和 mypy
  **115/125（无新增）**通过。新远端 HEAD 须独立通过精确提交 CI，
  上一 SHA 的结果不能替代；真实模型与浏览器 `not_run`。
- **失败 CI 修复与新主线整合**：旧 HEAD `be5f4769` 的 CI `44490460070`
  完成 **6769 passed / 1 failed**；失败只在历史 D1 持久化测试将附件引用
  当作可读取正文，触发新验证器正确拒绝。已在该测试夹具补充与引用哈希
  一致的可读取材料，保留生产 fail-closed 逻辑与负控；受影响后端测试
  **52 passed**。再次整合 `main@82399918` 时仅交接文档有冲突，保留
  主线终态发布记录；Ruff、差异检查、mypy **115/125** 通过。
  浏览器和动态模型调用 `not_run`，新精确 HEAD CI 尚待独立验证。
- **主线收口（2026-11-19）**：原精确 HEAD `41c46fc4` 的 CI
  `44499999149` **success**，无审阅阻断；主线已合入 #479 和 #523，
  此次重挂到 `main@2ae50fc7`。冲突仅涉及本交接章节，保留附件 UI
  可读性与研究观测记录，不改变后端材料验证行为。新的精确 HEAD
  须重新 CI 验收，不能复用旧绿色结果。
- **下一独立片**：#521 合并后，以 Fake Provider 验证“上传→选择→发送→
  模型实际收到全部可读材料→界面显示发布答案”；真实付费模型、视觉和
  搜索需要另外授权，不把离线证明当作动态产品结论。

### P1 附件保存状态与消息可读性分离（2026-11-19，独立静态片）

- **等级/归属**：P1 防止用户把不可用文件当成已交给模型的附件；
  `UI / attachment-readability contract`，仅由服务处理记录与离线
  负控证明，未归因于真实用户轨迹，标记为 `static / engineering-only`。
  基线 `main@c6e8e6c4af37fd4731d109da584b2914015cbb7c`，独立分支
  `codex/p1-attachment-readability-ui-20261119`，不叠加未合并的 #521/#522。
- **证据与修复**：服务端对未启用云端图片理解的图片会写入
  `status=ready`（保存/流程结束）及 `indexing.retrievable=false`
  （无可用正文）。原 Composer 只检验 `ready`，会显示“已就绪”、
  允许手动选中并在上传后自动选入消息。现在只接受末次 indexing
  明确 `completed + retrievable=true` 的附件；无记录时保守拒绝。
  上传混合可用/不可用文件只选可用项，刷新时移除已有不可读选择，
  保留并发上传期间其它有效选择；图片显示“已保存·未识别”并提示
  开启云端图片理解后重新上传。来源面板共用状态判定，不再展示
  不可读正文的阅读入口；文件大小提示在刷新后不被清除。
- **静态门禁**：先红的负控覆盖未识别图片自动/手动选择、混合上传、
  历史选择清理与来源面板不可读正文；重挂 `main@b677d74c` 后的
  前端相邻影响集 **71 passed / 7 files**，TypeScript/Vite 构建、
  全仓 Ruff、`git diff --check` 和 mypy 基线 **115/125（零新增）**通过。
  重挂时唯一冲突为本交接文档，保留主线的模型审计/检查点记录；
  新精确 HEAD 的 CI 仍须独立验收，不能沿用旧提交通过结果。
  真实浏览器、真实图片模型、搜索或付费动态对比 `not_run`，不得据此
  宣称用户任务端到端完成。
- **失败浏览器 CI 修复与新主线整合**：旧 HEAD `2d5c0f59` 的 CI
  `44496632775` 仅在连续研究会话的桌面/移动 Chromium 用例失败：
  `notes.txt` 测试夹具虽为 `ready`，却没有 completed/retrievable 的
  indexing 记录，新 UI 因此正确地拒绝自动选中。已仅修复夹具，
  不放宽生产可读性门。重新整合 `main@82399918`，唯一冲突仍为交接
  文档；相邻前端测试 **71 passed / 7 files**，TS/Vite 构建、Ruff、
  差异检查和 mypy **115/125** 通过。Playwright 用例清单已解析，
  真正浏览器执行仍须在新精确 HEAD 的 CI 重新验收。
- **合并收口重挂**：修复夹具后的 HEAD `c94f8f5f`，CI `44499994030`
  已成功且审阅线程为空。主线随后合入 #479（`main@bab64534`），
  因交接标题冲突无法直接合并；本次保留主线 #479 诊断与 #481 已合并
  记录，仅将 #523 的原 UI/测试增量重挂，新精确 HEAD 必须重新 CI 验收。
- **下一独立片**：待 #521 的服务端选中正文契约验收合入后，使用
  假 Provider 做“上传 → 选中 → 发送 → 模型可见材料”的离线跨层负控；
  同时审计原会话切换与队列发送期间的附件选择隔离，不开付费 API。

### 2026-11-19 选源追踪上下文所有权（独立 P3 静态片）

- 将 `SelectionTraceCollector` 的历史指标恢复、运行期状态持有和指标刷新交给 `research_selection_observability.ResearchSelectionTraceContext`；执行器只在原有位置初始化一次，并在原波次位置调用 `flush(live.context)`。原 `_flush_selection_trace` 私有包装与仅依赖它的测试调用一起删除，测试转为验证新上下文。**不改**选源排序/过滤、trace 字段、指标键、保留上限、恢复游标、模型预算、检查点或发布契约。
- 新负控验证恢复后指标回读、检查点回绑新 context 后的写回、旧映射不被改写、损坏指标与空追踪时无副作用。本地同树选源/执行/读取观测/恢复/检查点/预算组合影响集 **154 passed**，专项测试及 Ruff、差异检查、mypy **115/125（无新增）**通过。基于 `main@964a52cd` 的独立分支 `codex/research-selection-trace-context-20261119`，与待验收 #527 无代码依赖。`priority=P3`，`loop=static`，`owner=observability`，`dynamic_evidence=not_run`，`budget_authorization=not_applicable`，未进行付费模型、搜索或动态对比。
- **下一执行片**：单独推送本批 PR，精确 HEAD CI、审阅和主线无冲突后才能合并；#527 仍须以自己的精确提交 CI 收口。

### 2026-11-19 读取候选测试搭建去重（#517 已合并）

- `tests/research_read_candidate_factory.py` 合并读取调度、执行、投影测试内三份重复的 `CandidatePoolItem` 构造；保留 ID、URL、标题和来源场景原值，不改生产检索、读取、恢复、检查点或预算。
- #479 精确 HEAD `9086a708`、CI `44499513153` 成功且无审阅阻断，已合并 `main@bab64534`。#517 保留 P1 附件/SSE/真实服务栈回归主线内容，仅迁移测试场景去重；新精确 HEAD `4bd57091`、CI `44515032318` 成功、无审阅阻断，已 squash 合并为 `main@964a52cd`。读取/选源影响集 **37 passed**，此前跨恢复、检查点、模型预算、发布、选源和读取组合影响集 **151 passed**，Ruff、差异检查通过。`priority=P3`，`loop=static`，`owner=orchestration-contract`，`dynamic_evidence=not_run`，`budget_authorization=not_applicable`。

### 2026-11-19 选源窗口诊断职责整合（#479 已合并）

- #481 精确 HEAD `b1f2729b` 的 CI `44497014870` 全绿、无审阅阻断，已 squash 合并到 `main@82399918`。#479 基于这条主线重新挂载；`research_selection_observability.record_selection_authority()` 接管选源输入指纹、候选变化数、排除状态变化、独立的开始/结束时钟采样与最近 40 条记录。`active_research_runtime` 仍负责模型准入、选源、退化与实时 context 回读；不转移检索策略或模型预算所有权。
- 专项负控覆盖连续波次输入变化、两个独立计时采样以及损坏历史记录后的 40 条上限。本地相同代码组合影响集 **112 passed**、Ruff 和差异检查通过，mypy **115/125** 无新增。此批 `priority=P3`、`loop=static`、`owner=orchestration-observability`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`；精确 HEAD `9086a708`、CI `44499513153` 成功，已合并 `main@bab64534`。

### 2026-11-19 失败终态发布上下文整合（#481 已合并）

- 旧 #481 在当前 #512—#515 整合树上重新实现：`ActiveResearchPublisher.fail` 统一持有无证据终态的 repository 调用，三处规划失败与异常无证据路径不再传递四个共享结果列表。`_terminal_unavailable` 从当前结果缓冲区读取证据 ID，仍在原位附加游标、Claim Engine 状态、执行 Stop Gate，再发布；检查点、模型计费、恢复格式、读取策略均不变。
- 新负控固定恢复后 `research_context`、实时查询尝试列表、操作租约与失败原因；本批属于 `priority=P3`、`loop=static`、`owner=orchestration-contract`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`。精确 HEAD `b1f2729b` 的 CI `44497014870` 成功，已合并 `main@82399918`。

### 2026-11-19 模型尝试实时状态绑定（重新验收候选）

- 在检查点顺序、游标、持久化上下文、波次交接与检查点回绑的最新组合上重挂模型审计绑定；必须以新精确 HEAD 的 CI 验收，不沿用旧提交的结果。

### 2026-11-19 检查点准备回绑单一持有（重新验收候选）

- #510 已在主线，因此本批只保留 `live.bind_prepared_checkpoint` 对 `prepare_and_persist` 的回绑：移除多余内部函数，保证准备抛异常时 state/context 同时回绑。原 #514 的双父合并历史不再重复带入已合并的 #510 内容；新树需精确 HEAD CI。

### 2026-11-19 波次绑定重挂检查点整合树（重新验收候选）

- 将 #513 的波次交接绑定协议重挂在已更新的 #512 上。保留 #510 的检查点顺序和 #511/#512 的单一运行期状态所有权；此候选需要新的精确 HEAD CI，不能沿用旧的绿色结果。

### 2026-11-19 持久化上下文所有权与检查点顺序重新整合（重新验收候选）

- 基于已合并 #510 的 `main@a63e9440` 和重新挂载的 #511，重新应用 #512。冲突点为检查点内的 `nonlocal context`，统一回绑 `live.state/live.context`，但保留 `ActiveRuntimeCheckpointContext.prepare_and_persist` 的准备、回绑、持久化顺序。该候选需独立精确 HEAD CI。

### 2026-11-19 游标单一持有与检查点整合（重新验收候选）

- #510 已以精确 HEAD `36a377e4`、CI `44375838320` 成功验收并合入 `main@a63e9440`。#511 原 HEAD `3d361a39` 的 CI 已成功，但因主线推进产生冲突，基于当前 `main@a63e9440` 重新应用游标所有权变更；恢复与检查点的现有实现保持 #510 语义，重新验证精确 HEAD 后才允许合并。

### 2026-11-19 检查点准备与持久化顺序封装（已合并）

- 后续本地补强：检查点专项测试共用统一构造器，新增成功路径顺序负控，明确 `bind_prepared` 必须先于仓库 `checkpoint`；检查点、实时状态、波次结算和守卫专项集 **10 passed**，未触及生产代码。此补强仍属于未推送的同一候选，不能代替 L3 或远端 CI。
- 基于上一状态单一持有候选 `e13960c8`，分支 `codex/research-cursor-context-20261119`。将主动执行器检查点内的 `prepare → finally 回绑状态/上下文 → persist` 提取为 `ActiveRuntimeCheckpointContext.prepare_and_persist`，明确准备异常后仍回绑已投影的内存值，同时禁止失败后继续持久化；执行器仍唯一持有实时状态、游标和持久化上下文，后两者不作双份镜像。
- 专属负控冻结 Claim Engine 序列化异常时预算投影与游标上下文保留、仓库不写入；检查点、实时状态、波次结算、守卫与主动执行影响集 **93 passed**，Ruff、差异检查及 mypy 基线 **115/125（无新增）**通过。全量 L3 已启动但观察到首 1% 用时较长，为避免无界后台执行而中断，**尚未通过**；远端精确提交 CI 待验收。真实搜索、付费模型与动态比较 `not_run`，预算授权 `not_applicable`。属 P3 / static / orchestration-contract / engineering-only。下一片在主线整合后处理游标、持久化上下文的单一所有权，不在本片同时迁移。
### 2026-11-19 模型审计与实时状态绑定（独立叠加候选，待验证）

- `ActiveModelAttemptContext.for_live_values(live, ...)` 以最小 `LiveModelAttemptValues` 协议统一绑定当次研究的实时状态/游标；执行器不再分别拼接三个状态读取/回写回调。新负控覆盖恢复后状态替换的预算检查、检查点后波次游标替换时审计写回最新游标。
- **冻结契约**：开始审计仍按 `ensure_active → ensure_budget(current_state) → begin_model_attempt → checkpoint`，结束审计仍只在内存完成并在 `ensure_active` 后交还控制；模型网关、真实调用次数、超时预算采样、结算和后续语义检查点均不变。影响集 **104 passed**，Ruff、差异检查及 mypy 基线 **115/125** 通过。本片 P3 / static / orchestration-contract / engineering-only；真实模型/搜索 `not_run`，预算授权 `not_applicable`。依赖前述整合候选，不能直接合并主线。

### 2026-11-19 检查点顺序与实时状态持有者整合演练（本地，待验证）

- 将 #510 检查点 `prepare_and_persist` 与 #511—#513 的 `ActiveRuntimeLiveValues` 在独立演练分支组合。冲突点是旧 #510 的 `nonlocal context` 绑定闭包；改为 `live.bind_prepared_checkpoint` 绑定方法，保证准备阶段异常时仍先回绑最新 state/context，不重引入双重上下文所有权。整合影响集 **123 passed**，Ruff、差异检查及 mypy 基线 **115/125** 通过；真实模型和检索 `not_run`，本地 L3 `not_run`。该演练不代表任何现有 PR 已合并，也不替代精确远端 HEAD CI。

### 2026-11-19 波次交接绑定协议（叠加候选，待验证）

- 在 #512 的上下文单一持有之后，`ActiveWaveSettlementHandoff.for_live_values()` 显式接受仅含 `state/cursor/context` 的 `LiveWaveValues` 协议，负责捕获和回绑快照；`execute()` 不再定义 `bind_wave_snapshot` 内部函数或快照捕获 lambda。测试使用真实 `ActiveRuntimeLiveValues` 构建波次场景，删除测试自己维护的重复绑定逻辑。
- **冻结契约**：`settle()` 的 `try/finally` 回绑、检查点失败后的最新投影回读、steering 处理与发布顺序保持不变；没有更改持久化格式、预算/模型调用、检索策略。本片属 P3 / static / orchestration-contract / engineering-only；真实模型与搜索 `not_run`，预算授权 `not_applicable`。此片是叠加 PR，必须等前序 #511/#512 验收后再重挂主线。

### 2026-11-19 持久化上下文单一持有（叠加候选，待验证）

- 在游标单一持有候选之上，分支 `codex/research-context-single-owner-20261119` 将一次 `execute()` 的持久化 `research_context` 交由同一 `ActiveRuntimeLiveValues.context` 持有；不留与其并行的局部字典。Deep 预检、游标恢复、steering 刷新、规划、检索/读取、模型回调、证据整理和波次交接通过该持有者读取当前上下文。
- **冻结契约**：检查点仍是 `prepare → finally 回绑 state/context → persist → 持久化 context 回读`；波次交接仍一次性回绑 state/cursor/context；模型尝试、预算结算、证据发布、Deep 预检和持久化结构均不增删动作。负控覆盖检查点/波次替换后回调读取最新字典、不同执行默认上下文隔离。本片属 P3 / static / orchestration-contract / engineering-only；动态模型与真实搜索 `not_run`，预算授权 `not_applicable`。
- 此片依赖游标候选；检查点顺序独立 PR #510 尚未整合时，不在本片同时改变检查点实现。验证结果以本分支精确 HEAD 和后续 PR CI 为准。

### 2026-11-19 运行期游标单一持有（当前独立候选）

- 基于 #508 已合并的 `main@455e1105`，分支 `codex/research-cursor-single-owner-20261119`；与仍待 CI 的检查点顺序 PR #510 分开，不提前合并两批语义。`ActiveRuntimeLiveValues` 除 `ResearchState` 外开始唯一持有 `ResearchRuntimeCursor`：执行器内的游标赋值、恢复后替换、外部调用审计、读取观测、模型回调、波次结算与检查点都使用 `live.cursor`；移除专为模型回调回写外围游标而存在的 `set_model_cursor` 闭包。
- **冻结契约**：持久化 `context` 仍只在执行器持有；不复制游标到其他可变持有者。两次中断尝试恢复、模型开始与完成审计、查询开始与结束、波次交接与检查点的位置和次数不变；`ResearchRuntimeCursor` 持久化结构与预算结算不变。新负控覆盖模型/读取回调跨游标替换读取最新值，以及不同运行不共享默认游标。真实检索、付费模型和动态比对 `not_run`。属于 P3 / static / orchestration-contract / engineering-only；整合及 CI 以候选精确 HEAD 为准。

### 2026-11-19 检查点准备与持久化顺序封装（当前候选）

- 后续本地补强：检查点专项测试共用统一构造器，新增成功路径顺序负控，明确 `bind_prepared` 必须先于仓库 `checkpoint`；检查点、实时状态、波次结算和守卫专项集 **10 passed**，未触及生产代码。此补强仍属于未推送的同一候选，不能代替 L3 或远端 CI。
- 基于上一状态单一持有候选 `e13960c8`，分支 `codex/research-cursor-context-20261119`。将主动执行器检查点内的 `prepare → finally 回绑状态/上下文 → persist` 提取为 `ActiveRuntimeCheckpointContext.prepare_and_persist`，明确准备异常后仍回绑已投影的内存值，同时禁止失败后继续持久化；执行器仍唯一持有实时状态、游标和持久化上下文，后两者不作双份镜像。
- 专属负控冻结 Claim Engine 序列化异常时预算投影与游标上下文保留、仓库不写入；检查点、实时状态、波次结算、守卫与主动执行影响集 **93 passed**，Ruff、差异检查及 mypy 基线 **115/125（无新增）**通过。全量 L3 已启动但观察到首 1% 用时较长，为避免无界后台执行而中断，**尚未通过**；远端精确提交 CI 待验收。真实搜索、付费模型与动态比较 `not_run`，预算授权 `not_applicable`。属 P3 / static / orchestration-contract / engineering-only。下一片在主线整合后处理游标、持久化上下文的单一所有权，不在本片同时迁移。

### 2026-11-19 研究状态单一持有（新独立候选）

- #495 的精确 HEAD `cd85309d`、CI `44359098528` 成功，已合并 `main@5c695ff8`；#502 的精确 HEAD `e7d2ebf1`、CI `44361647146` 全部成功、审阅线程为空，已合并 `main@47c8f041`。本片基于这两项收口后的主线，职责属 **P3 / static / orchestration-contract / engineering-only**，付费模型、真实搜索及动态产品比对 `not_run`，预算授权 `not_applicable`。
- `ActiveRuntimeLiveValues` 成为一次主动研究执行中 `ResearchState` 的唯一可变持有者。`execute()` 里的 86 处状态引用统一由 `live.state` 读取；规划、检查点准备、steering、预算刷新、证据投影和波次交接产生的新状态均写回该持有者。预算时钟和模型准入绑定持有者方法，跨检查点/恢复回绑后读到的始终是同一份实时状态。
- **冻结顺序与语义**：检查点仍先准备投影、即使序列化失败也先回绑局部状态/上下文，再持久化；模型尝试的开始审计→检查点→调用、完成计费/游标更新与后续检查点原位保留；波次完成、窗口观测、超时分支的诊断→检查点顺序不变。无持久化格式变更、无额外预算采样、检索/读取、证据发布或模型调用次数变更。`cursor` 和持久化 `context` **暂留执行方法局部变量**，不在本片复制进持有者；后续分别迁移单一所有权。
- 专属负控冻结「状态替换后，预算时钟与模型守卫同时读取恢复后的硬时限」；主动执行、Deep、检查点和恢复影响集 **156 passed / 1 skipped**，Ruff、差异检查及 mypy 基线 **115/125，无新增错误**通过。**全量 L3 与精确远端 HEAD CI 待验收**；不据此宣称产品体验改善。

### 2026-11-19 读取观测实时绑定（已合并）

- #493 的精确 HEAD `cee81a55`、CI `44351248954` 成功并合入 `main@083a0172`；#494 的重挂 HEAD `ee05454e`、CI `44357775209` 成功并合入 `main@cf54cc59`。#495 模型预算状态绑定提交 `cd85309d`、CI `44359098528` 成功合入 `main@5c695ff8`；本片 #502 的精确 HEAD `e7d2ebf1`、CI `44361647146` 全绿，已合入 `main@47c8f041`。
- 新增短生命周期依赖的 `ActiveReadObservationContext`，统一绑定生产读取器需要的最新 `context`、`cursor.wave_index`、相位开始/结束及重试耗时钩子。保留当前值读取回调，且在 `phase_end` 时重新获取可能已被检查点替换的 `context`；观测对象没有修改研究状态、游标、读取重试策略、预算或持久化的权限。
- 两条专属测试共享同一时钟/游标/上下文造景，冻结「相位开始之后上下文被替换，计时仍写入最新上下文」和「波次索引变化、重试计数仍读取最新游标/同一账本」。基于已合并 #494 的主线，生产读取语义、计时、主动执行与恢复整合影响集 **134 passed**，Ruff、差异检查和候选精确 HEAD CI 均通过。**P3 / static / retrieval+orchestration / engineering-only**，付费搜索及模型 `not_run`。

### 2026-11-19 搜索单次执行上下文（已合并）

- #490 已通过精确 HEAD CI `44347405572` 并合入 `main@56ebfd6f`；#493 的整合树已完成精确提交验收并合并，#494 的检索执行独立片以重挂提交 `ee05454e`、CI `44357775209` 成功并合入 `main@cf54cc59`。
- 从主动执行器的逐查询 `search_exact` 闭包抽出短生命周期 `ActiveSearchQueryExecution`；它显式接受本次查询的 `context/cursor/claim_id`、预算时钟、网关和相位计时器，持有该次 provider audit。旧的搜索发现顺序号、最新定向提示解析、可信线索提示提取都移入同一检索/观测模块；旧 `_lead_hints_for_claim` 通过执行器导入兼容现有测试及调用方。
- 冻结边界：`begin_external_attempt → checkpoint → search`、`finally finish_external_attempt → checkpoint`、查询结果归档后再次 `checkpoint` 不变。搜索超时计算仍取当次实时剩余硬预算且保留最终化预留；`last_search_audit → 搜索发现诊断 → phase_timing.end` 顺序不变。上下文不写回持久化、不结算预算，也不发布证据；搜索异常仍由候选池映射为 unavailable。
- 新测试共享搜索场景搭建，覆盖成功时实时截止时间/审计/发现序号/相位计数，以及异常时相位关闭且不伪造审计；影响集 **115 passed**。属 **P3 / static / orchestration+retrieval / engineering-only**；动态搜索与付费模型 `not_run`，预算授权 `not_applicable`。

### 2026-11-19 研究结构整合收口（以精确提交为准）

- #488（研究窗口检查点顺序）CI `44344609900` 成功，合并 `main@caefa350`；#489（执行守卫与实时预算）CI `44345569048` 成功，合并 `main@51da57f2`。两项均已确认无审阅线程，使用精确 PR HEAD 保护合并。
- #490（证据身份实时投影）与 #493（波次状态交接）在同一执行器上有交叠。基于 `main@51da57f2` 依次整合二者，修复 `gain_history` 恢复路径的一处冲突：必须先执行 `ResearchWindowDiagnostics.record_end`、再 `checkpoint()`、最后 `wave_handoff.settle(...)`，不能因替换旧 `settle_wave` 丢掉窗口检查点。合并演练 **96 passed**，Ruff/差异检查通过；该结果仅证明本地整合树，不替代远端精确提交 CI。
- #490 后续 CI `44347405572` 成功并按 HEAD 保护合入 `main@56ebfd6f`；#493 整合树 `cee81a55` 的 CI `44351248954` 成功、审阅线程为空，按 HEAD 保护合入 `main@083a0172`。真实搜索、模型、付费动态测试未运行。

### 2026-11-19 研究窗口检查点顺序显式化（独立候选）

- 基线 `main@739d74f7`，分支 `codex/research-context-next-20261119`。将 `execute()` 内四个 `record_research_window` 闭包调用展开为显式的 `ResearchWindowDiagnostics.record_end(context, hard_seconds=state.budget.hard_timeout_seconds, elapsed=elapsed, exhausted=...)`，随后按原位置调用 `checkpoint()`。诊断仍由专属上下文写入，检查点仍由原执行器控制；观察时钟每次仍取样两次，预算耗尽分支原有的后续额外检查点仍保留。
- 不触及恢复游标、费用预留及结算、状态序列化、模型请求或发布权威；不进行真实搜索/付费调用。下一片聚焦执行器的其他隐式共享变量，优先做具备对应回归用例的窄范围切分；本候选测试与提交状态以实际执行记录为准。
### 未接线的配置缓存与性能日志工具退役（2026-11-19，独立减负片）

- 旧 `src/config.py` 的 `get_config/validate/reload_config` 及模块级缓存没有
  现行调用方；生产 `src/llm_client.py` 已直接从 provider 环境配置读取并以
  凭据、端点和重试配置签名自动刷新缓存。旧 `reset_client()` 唯一调用方
  是 `src/config.py`，其专项测试只检查源码字符串是否存在。
- 旧 `src/perf.py` 的 `PerfTracker/PerfMetrics/write_perf_log` 同样没有
  生产、脚本、CI 或测试调用方；现行性能观测由研究运行器及独立诊断
  模块承担。本片成组移除两个孤立模块、旧重置函数和源码存在性测试，
  用现行同步/异步 Provider 客户端行为测试直接验证凭据变化后的缓存更新。
  Ruff 全库及 `git diff --check` 通过，配置/Provider/会话/打包影响集
  **127 passed**。不更改生产 Provider 调用、真实预算或研究检查点语义，
  且不发起真实模型 API；L3 未运行。
### 未接线的旧 Discovery 适配器退役（2026-11-19，独立减负片）

- `src/web/research/discovery.py` 持有一套历史 `DiscoveryRequest/Hit/Batch`、
  `DiscoveryProvider` 和未注册的 `LegacyDiscoveryAdapter`；全仓生产、测试、
  CLI、路由及注册机制都没有导入它或其符号。正式检索已经使用
  `src/web/research/retrieval_backends.py` 的独立 `DiscoveryRequest` 契约。
- 整个旧模块删除，不增加同名重导出、兼容 shim 或只验证删除结果的测试；
  现行检索、浏览器、查询预算、状态恢复和证据发布契约均不变。
  本片为 P3 离线工程减负：Ruff 全库通过，检索后端/主动研究适配器/
  诊断观测/主动研究运行器影响集 **129 passed**，`git diff --check` 通过。
  不声称提高检索质量，也不发起付费 API 调用；L3 未运行。

### 2026-11-19 模型尝试实时预算状态绑定（独立候选）

- #493 的精确 HEAD `cee81a55`、CI `44351248954` 已成功并合入 `main@083a0172`。#494 搜索执行上下文以相同文件树重新挂到此主线，精确 HEAD `ee05454e` 正在等待新 CI `44357775209`；上一 HEAD 的绿色 CI 不替代本次重挂后的验证。
- `ActiveModelAttemptContext` 现在显式接收 `current_state()` 和 `ensure_budget(state)`，而非隐藏了当前状态读取的无参预算回调。模型网关触发开始回调时，顺序仍为：检查当前操作有效性 → 读取最新 `ResearchState` 并按原硬预算规则验证 → 写入 inflight 模型尝试 → durable checkpoint → 真正发送。模型结束仍只更新内存审计，等语义结果的原检查点一起入库。
- 共享既有模型尝试造景 `_callbacks`，增加检查点/恢复重新绑定后的预算状态身份负控；不改变尝试次数、成本预留/结算、恢复游标、模型网关路由或任何持久化格式。L1 影响集 **108 passed**，Ruff、差异检查通过；mypy **115/125，无新增**。**P3 / static / orchestration+model / engineering-only**；动态搜索、模型和付费调用 `not_run`，预算授权 `not_applicable`。独立 PR 和精确提交 CI 以远端状态为准。

### F2 历史双读取器配对实验退役（独立片）

- `tools/run_f2_paired.py` 对固定六类本地页面重复运行旧 default/Crawl4AI
  采样，是 §143-B 阶段的手工表征实验；无生产、前端、CI/阶段门或其它当前
  资格工具调用。连同只验证其报告逻辑的 `tests/test_f2_paired_harness.py`
  一并退役。**保留**供当前 Crawl4AI 集成测试使用的
  `tools/f2_paired_fixture_server.py`；`tests/test_reader_task_request.py`
  的可选真实环境操作员测试直接指向共享夹具，并将以前从实验脚本导入且
  未撤销的 SSRF 放宽补丁改为 pytest `monkeypatch` 生命周期内的局部放宽。
  生产读取链、安全策略、升级后端、请求契约和历史结果档案不变；不进行外部读取。

### Search-to-Answer-1 历史检索层基线退役（独立减负片）

- 旧 `tools/run_search_to_answer_baseline.py` 只在 2026-10-28 的冻结题库上测量
  搜索和前两个结果的技术读取，不测最终回答、证据判断或多轮研究。实际使用者
  仅是专属 `tests/test_search_to_answer_baseline.py`；生产、前端、其它工具与 CI
  无调用，并且存在独立的当前搜索阶段门覆盖。成组移除该工具、专项测试、仅供
  它们使用的 `tests/fixtures/search_to_answer/baseline_v1.json`，同时从
  `tests/stage_gates.json` 的 `search_flow` 注册中摘除。旧评测报告保留为历史
  档案并注明不可从现行 HEAD 运行；正式 `GeneralWebGateway`、研究路由、
  搜索回退/读取/恢复/预算和当前搜索测试一律不动。无联网或付费测试调用。
### 2026-11-19 波次状态快照回写上下文（独立候选）

- 基线 `main@739d74f7`，分支 `codex/research-wave-state-handoff-20261119`。新增 `ActiveWaveSettlementHandoff`，明确从运行器捕获 `state/cursor/context` 快照、结算后（含异常）将快照写回实时状态，以及检查点执行失败时将内存中部分更新重新交还给结算快照。移除原 `settle_wave` 内部函数，将两个结算入口交给上下文；运行器仅保留一处显式 `bind_wave_snapshot` 写入接口。
- 原 `settle_completed_wave` 函数仍直接调用 `checkpoint()`，因此指标 `checkpoint_timing.caller` 保持现有标签；检查点、预算结算、恢复、波次决策和发布顺序不变。新增异常路径与原调用方标签负控，两条异常测试共享同一运行快照构造，避免重复造景；不调用外部检索或付费模型。#488–#490 各自为独立待审 PR，不混入本候选。

### 旧 HTTP 研究入口退役（待精确提交验收）

- `codex/retire-web-lookup-compat-20261118`：仓内唯一实际使用旧
  `POST /web-lookup-runs` 的真实验收脚本 `tools/studyctl_live.py`
  已迁至正式 `POST /research-runs` 创建、再用 `POST /research-runs/{id}/search`
  执行。完整退役四条 `/web-lookup-runs` 兼容路由、其无用转发函数、
  `NewsLookupRequest` 模型及旧入口专项测试；正式研究恢复测试补足
  `/research-runs` 读取/列表覆盖。`docs/TECH_STACK.md` 的现行调用说明同步迁移。
  **保留**供评测及业务继续调用的 `WebLookupService.lookup()`，研究持久化、
  恢复和预算逻辑不变。本项尚未进行真实服务/付费检索验收；合并状态以对应 PR 为准。

### 2026-11-19 研究检查点证据身份投影（独立候选）

- 分支 `codex/research-checkpoint-live-evidence-20261119`，基线 `main@739d74f7`。`ActiveRuntimeCheckpointContext.prepare()` 使用自身已有的 `results` 和 `run_id`，从当前结果缓冲区直接计算证据 ID；移除只服务该检查点的 `known_evidence_ids` 外部回调传参。波次结算上下文也直接持有结果缓冲区和运行 ID，以现有结算位置生成最新证据 ID。两处回调改为显式依赖后，证据身份仍由单一结果缓冲区投影。
- 新增专属检查点测试、波次结算测试，覆盖两次准备之间结果变化、预算时间重新取样，以及结算上下文创建后新增证据的读取。阶段、预算、游标、Claim Engine 状态与诊断指标的原检查点顺序不变；不修改恢复模式、波次停机决策、持久数据格式和费用语义。前一阶段的 `#488` / `#489` 尚属独立 PR，不并入本片；CI/合并情况以精确提交为准。

### 当前研究结构收口（精确合并）

- **2026-11-18 新收口**：故障游标显式更新 [#454](https://github.com/2002yy/study-agent/pull/454) 的 HEAD `691000e7`、精确 CI `44296684690` 成功，审阅线程为空，已用预期 HEAD 保护合并 `main@4bb5a6bd`。原 17 处故障写入不再经由捕获当前游标的内层闭包；失败标识、去重、恢复与检查点位置不变。
- **预算片已合并**：[#457](https://github.com/2002yy/study-agent/pull/457) HEAD `42850d71`，精确 CI `44301137902` 成功，审阅线程为空，按预期 HEAD 合并 `main@7aa32510`。`execute()` 不再通过捕获 `state/cursor` 的 `update_budget` 闭包更新四处预算；三个读取路径和预算耗尽分支仍各自原位取样、检查点，`reserve_call`、恢复和费用结算不变。整合影响集 **137 passed**、阶段门 **458 passed/4 skipped**、mypy **115/125**。
- **测试造景去重**：[#458](https://github.com/2002yy/study-agent/pull/458) HEAD `bc071bf7`，独立删除 `_cutover_service` 的重复构造，净减 **37 行**，原完整主动研究运行器 **84 passed**；精确 PR CI `44302192557` 最近观察仍在运行，不提前当作已合并。
- **下一独立候选**：`codex/research-window-explicit-state-20261118`（原远端提交 `78e61a80`）；四个 `record_research_window` 调用显式传入当前 `state/context`，保留原诊断→检查点、两次耗时取样及预算/发布权威。已无冲突整合 `main@7aa32510`，本地影响集 **93 passed**、Ruff/diff-check、mypy **115/125** 通过；远端精确 PR CI 尚未执行。
- 本轮核验主线：`main@f7531d19f7716198d97b6c78ea5dcbca7f229e0b`（tree `3e428c04cde38b92d7faafc6d9bde063de7d3f7c`）；这是交接时刻快照，下一窗口仍须重新读取最新主线。
- 研究预算时钟 [#405](https://github.com/2002yy/study-agent/pull/405)：HEAD `8ba1b995`、精确 CI `44161777666` 成功，合并 `3ea013b6`。
- 当前 steering/波次结算 [#409](https://github.com/2002yy/study-agent/pull/409)：HEAD `ff6375a0`、精确 CI `44161971315` 成功，合并 `486bcf78`。
- 当前研究窗口/计时观测 [#420](https://github.com/2002yy/study-agent/pull/420)：HEAD `2d71a79d`、精确 CI `44162132016` 成功，合并 `7cbe6a94`。
- 共享证据结果缓冲区 [#422](https://github.com/2002yy/study-agent/pull/422)：HEAD `878e37d7`、精确 CI `44162348067` 成功，合并 `f7531d19`。
- 四片已依次对齐父分支、核对无冲突的主线合并树，并按预期 HEAD 保护成功合入。**合并后的最新 main CI 仍待独立确认**，不能把 PR 头提交的绿色 CI 冒充主线绿色。动态浏览器、真实模型及付费调用未运行。

### 2026-11-19 研究执行守卫上下文（独立候选）

- 以 `main@739d74f7` 为基线，分支 `codex/research-execution-guard-20261119`。新增 `ActiveResearchExecutionGuard`：取消检查固定使用当前 `run_id/operation_id` 查询仓库，硬预算检查显式接收当前 `ResearchState`，避免持有已被检查点/恢复替换的旧预算。执行器去掉两个捕获外围变量的 `ensure_active`、`ensure_budget` 内部函数；内部模型尝试仍以回调使用最新 `state`，其余五处预算准入显式传 `state`。
- 守卫不改变恢复游标、预算入账、计时样本、模型开始检查点或发布操作；保留既有异常类别及原导出。专项测试覆盖取消实时检查和恢复后预算上限变化，完整回归结果以本候选精确提交为准。#488 另属研究窗口诊断与检查点顺序片，不与本片混合。

### 历史减负候选快照（部分已合入，以下不是当前待办）

#### 历史召回/候选供应商资格工具整链退役（2026-11-19，独立片）

- 旧 §44A/§44C 研究阶段的“已知目标召回审计 → Brave API 资格评估 / URL 提案
  候选替代方案资格评估”未进入生产执行链；三套脚本只被彼此依赖及专属测试
  引用。现行代码、阶段门、CI、活跃文档均无调用方，旧决策背景保存在
  `docs/archive/PROJECT_STATUS_PRE_177_FINAL_REVIEW_2026-10-06.md`。
- 删除 `run_recall_target_audit.py`、`run_brave_qualification.py`、
  `run_url_proposal_qualification.py` 及三份同名专项测试。旧冻结参数不再作为
  产品门槛维护；不补适配层、别名或空测试。正式 `research_url_proposal`、
  Browse 搜索和通用质量门不变。离线影响集 **112 passed**，Ruff 与差异检查
  通过；未执行 Brave API、DeepSeek、真实浏览器或其它付费请求。

#### CL-1D-1 单步会话实验编排器退役（2026-11-19，独立片）

- `run_conversation_step` 只由单步专项和旧 follow-up 集成测试调用；
  正式 `DeepSeekConversationService.start` 直接组合 `run_conversation_loop`，
  并由 `ConversationLoopSession` 管理流。删除旧 `conversation_action_step.py`、
  177 行专项测试及 follow-up 中重复的模型→工具→再决策→答复用例；
  同步移除阶段门 **16 处**无效注册、`tools/ci_scope.py` 的旧命名范围及
  合同测试，更新历史设计文档。保留正式 bounded-loop 的观察、暂停/取消、
  费用准入、终态及恢复测试，**不保留**兼容空壳。
- `TurnLifecycle` 仍涉及未来生产宿主/费用结算边界，不因未接入而删除。
  原定向 **288 passed**、会话 L1 **482 passed**、Ruff、diff-check、
  mypy 基线 **115/125**；未调用模型或付费 API。

- **2026-11-18 RQ1-C 成对归因实验链退役（独立片）**：
  `codex/retire-rq1c-paired-attribution-20261118`。旧 `run_paired_attribution.py`
  只调度同阶段 `run_rq1c_calibration.py` 和
  `run_environment_fingerprint.py`，三套工具没有现行应用、CI、阶段门或
  其他工具调用；旧产物仅供诊断，**不是**正式资格证据。连同唯一专属
  `test_paired_attribution.py`（20 个历史测试）整链删除，净减 **1,941 行**。
  保留正式 `run_rq1c_bounded_qualification`、冻结 holdout 清单、阶段门、
  成本/预算及相关现行测试；不改变生产搜索、研究恢复或预算决策。

- **2026-11-19 RQ1-C 无调用方 guard 二次转发模块退役（独立片）**：
  `tools/run_rq1c_bounded_qualification_guard.py` 只把正式预算守卫及资格
  实现的符号重新导出，重复提供 `main()`，没有活跃代码、测试、CI、
  阶段门或操作文档调用。该兼容壳已删除，不增补空桩、别名或专项测试；
  正式 `run_rq1c_bounded_qualification.py`、预算类型、8 次调用上限、
  硬截止、前置守卫和真实付费 API 权限边界不变。原影响集 **54 passed**；
  本片未执行付费资格实验，精确提交的更新验收以对应 PR 为准。

- **2026-11-18 旧 B-Search 离线目录实验退役（独立片）**：
  OPML 导入工具、静态信源目录、Top-K 目录召回模块及其专项测试只连接
  `tools/run_research_tool_agent.py` 手动实验入口，无生产请求、现行 CI、
  阶段门或用户任务调用方。成组退役该工具链、目录配置和专属测试；
  将唯一被当前 `entry_selection` 使用的中英文分词逻辑移入正式相关性模块，
  以现行准入测试继续覆盖连续中文的二元分词。`research_tool_agent` 本体、
  `research_shadow_seam`、页面准入/证据门、恢复和计费逻辑均保留。
  本次只做离线静态减负，不发起模型、搜索或付费调用。

- **2026-11-18 旧 §44B 提供商归因实验退役（独立片）**：
  `run_provider_attribution.py` 的旧三提供商归因/地区化判定仅由本身的
  专项测试调用，无生产路由、当前 CI/阶段门或在用执行入口；成组移除
  工具及其测试。Brave 资格工具先解除从旧实验导入两个字符串检查函数的
  隐式依赖，直接在自身定义并由现行 Brave 测试覆盖深层路径/CJK 统计。
  不修改实际搜索路由、资格门槛和预算/恢复契约；不运行外部搜索。

- **2026-11-18 付费样本演示入口退役（独立片）**：
  `tools/run_sample_research.py` 的 `--execute` 分支实际上只打印指导文本，
  不发起 Chat/研究请求；仓内没有真实调用方、CI 配置或专属测试。删除这一
  已失去执行价值的示例工具及其独占的 `LLM_SAMPLE_PAID_RUN_CONFIRMED`
  约定。**保留**独立的 `tools/precheck_sample_budget.py`、
  `tests/test_spend_boundary_controls.py` 和生产预算账本/真实验收流程，
  因为它们仍承担有效的费用安全检查；历史文档的原始文件清单不追溯修改。

- **2026-11-18 虚假跨层测试清理（独立片）**：两项 Python 测试
  名为“前端刷新竞态”和“部分接口失败保留旧状态”，实际只重复请求
  `/health`，既未制造竞态也未触发接口失败。移除这些误导性的
  旧专项测试，改由 `frontend/src/api.test.ts` 直接验证旧响应晚到
  不覆盖新结果，以及 RAG 状态暂时失败时保留前次有效快照并显示错误。
  同时删除允许缺少 CORS 响应头仍通过的伪跨层检查；真正的开发环境
  默认允许来源与预检响应已有 `test_cors_policy.py`、`test_api.py` 覆盖。
  此外删除未经注入搜索桩、会意外调用真实检索服务的新闻安全模式专项测试
  （安全模式持久化已由 `test_news_service.py` 覆盖），以及仅断言后端返回
  搜索词、却声称验证前端按钮失效的旧测试；保留能实证正文传入摘要的链路检查。
  另删除手工创建却没有撤销补丁、可能污染后续用例的群聊会话标记专项检查：
  对应标记和群聊隔离已由 `test_wechat_service_news_flow.py`、`test_api.py` 分别覆盖。
  只调整测试与交接，不更改运行时；验证状态以对应 PR 为准。

- **2026-11-18 交互历史阶段一报告脚本退役（独立片）**：
  `tools/interactive_history_report.py` 是仅需手工指定 SQLite 库的阶段一
  压缩前后比较脚本，库内无其它调用方、CI 配置、专属测试或发布依赖。
  删除该一次性报告入口；保留正式聊天上下文使用的
  `src/interactive_history.py` 及 `tests/test_interactive_history.py`，
  继续检查用户原文保留、版本来源和历史压缩契约。

- **2026-11-18 M4-D 一次性补丁演示退役（独立片）**：确认
  `tools/interactive_patch_demo.py` 只作为历史手工演示入口使用，
  `frontend/e2e/acceptance/incrementalPatch.spec.ts` 只在设置
  `M4D_PATCH_DEMO_DIR` 时执行；生产代码、现行 CI 和正式 UI 均无调用。
  整组删除演示运行器及其专属浏览器用例，把原先误从演示工具导入的
  测试构造函数移入 `tests/test_interactive_patch.py`。
  **当时**保留 `src/interactive_patch.py`、恢复契约以及增量修改/能力继承的
  单元测试。后续证实补丁核心 `prepare_patch/PatchCandidate/TextEdit` 仅由
  两份测试调用，未接入正式 API、会话、前端、CLI 或阶段门；本独立片删除
  原型模块与整份专属测试，Three 能力测试改为直接覆盖正式
  `interactive_history` → `interactive_restore` 的版本恢复和冲突语义，
  并在历史原型文档中撤销过时演示命令。保留正式恢复、版本识别、Three
  沙箱加载及其测试；不补兼容空壳。原离线影响集 **82 passed**、Ruff、
  diff-check、mypy 基线 **115/125** 通过；未执行付费 API。

- **2026-11-18 M4-C3 历史实验闭环退役（独立片）**：
  11 月 4 日固定批次已有原始结果和费用回执，今天的产品/CI 不再调用当时的
  付费样本执行器与一次性数据调查工具。成组移除 M4-C3 的五个执行/预算/导出
  脚本、五个专项测试、两个配置、冻结提示清单和已过时的执行说明；
  同时退役旧 SQLite 大范围扫描/导出工具及其一次性浏览器重放用例。
  保留 `docs/M4C3_FIRST_RESULTS_2026-11-04.md` 历史评测事实、
  `frontend/e2e/fixtures/m4c3-first` 的原始失败样本及正式源码恢复测试，
  保留沙箱双视口语义/Three 按需加载用例。真实预算闸门、
  `src/interactive_history.py` 和生成/发布路径不变；无付费调用。

- **2026-11-18 M4-C 候选轨迹离线审计退役（独立片）**：
  `tools/audit_tool_agent_candidates.py` 仅消费旧运行记录生成供人工查看的
  `m4c-tool-agent-candidate-audit-v1` 报告；全库没有正式业务、CI、阶段门或
  其他工具调用它，只有 `tests/test_tool_agent_candidate_audit.py` 检查其输出。
  成组删除这个阶段性报告器和全部专属测试。保留生产运行时真正生成的
  `candidate_trace`、`candidate_audit` 观测字段和现行 Web Tool Agent 测试；
  旧集成收口文档中对应的历史文件列表不追溯篡改。

- **2026-11-18 旧记忆接口与专项测试退役（独立片）**：以
  `main@d879a4af79d99521129f361e07866cedc3fa0064` 为基线。
  前端现行记忆操作已由 `POST /memory-runs` → `POST /memory-runs/{id}/commit`
  承担，仓库内已确认旧 `POST /memory/preview`、`POST /memory/commit` 无生产调用方；
  移除两条兼容路由、旧响应模型、前端无调用封装及其专项测试。
  将剩余的预览格式、非法目标、重复替换、只读模式拒写负控集中到
  `tests/test_memory_run.py` 的正式运行流程，保留运行记录、哈希冻结、权限与恢复契约。
  静态验证与精确提交 CI/合并状态须以对应 PR 为准；无付费模型调用。

- **2026-11-18 RAG 索引旧接口退役（独立片）**：基线
  `main@95fdbe964990eab6329c7e36c244b416eea0afb3`，候选分支
  `codex/retire-rag-index-compat-20261118`。核实前端、工具和 CI 无
  `POST /rag/index` 调用，正式入口是 `POST /rag-runs/index`；删除旧
  同步响应转换适配，8 处测试调用统一改用正式接口。保留仍被前端使用的
  `/rag/upload`、`RagIndexResponse` 和 `/rag` 代理前缀。L1 **57 passed**、
  Ruff 和差异检查通过；无模型调用。精确 HEAD CI/审查及合并状态见对应 PR。

- **2026-11-19 无调用方的研究匹配/调度包装函数退役**：
  `facet_coverage._contains` 和 `scheduler._lead_is_schedulable` 都没有生产、
  工具、测试或阶段门引用，分别是旧的全词匹配和线索调度包装，直接删除，
  不增加空测试、适配或配置。现行 `_pattern/_term_positions`、
  `is_schedulable_lead` 与 `plan_read_wave` 不变。另有 `_prose_score` 疑似死代码，
  但扩展测试的 `test_goal_evidence.py::test_agent_records_evidence_per_goal_and_keeps_records_apart`
  在未改动的主线上已有失败，因此不在此片混删相关证据路径或失败测试。
  原匹配/调度/读取影响集 **84 passed**，Ruff、差异检查与 mypy 基线
  **115/125** 通过；无真实搜索或付费调用。

- 上轮历史减负收口：[#449](https://github.com/2002yy/study-agent/pull/449)
  精确 CI 成功，合并 `32ed94f5`；[#450](https://github.com/2002yy/study-agent/pull/450)
  精确 CI 成功，合并 `92243d58`；[#452](https://github.com/2002yy/study-agent/pull/452)
  精确 CI 成功，合并 `34c02510`。三片删除旧实验执行器及专项测试、合并重复
  的抽屉入口测试、退役 `POST /rag` 根路径别名及其测试；只作为离线工程减负，
  不代表动态检索质量改善。

- **2026-11-18 旧提供商路由实验退役片（独立于研究运行器重构）**：基线
  `main@ee0f7c284c4074d9334efc4f13ce955325a59b0a`，工作分支
  `codex/retire-orphan-tools-20261118`。移除无生产、CI、阶段门调用方的
  `tools/run_provider_routing_replay.py` 与专属 `tests/test_provider_routing_replay.py`，
  不再维护旧 E0–E3 历史重放策略；留存历史数据/报告及当时供 Browse 搜索探针使用的
  `qp1c_queries_v1.json`（探针后于 2026-11-19 退役）。局部检索影响集 **27 passed**；Ruff 通过，
  无模型/API 费用。此项仅为离线工程清理，不代表检索效果变化或动态验收。
  PR #449 已通过精确提交 CI 并合并；不影响独立研究运行器重构片。

- **2026-11-19 旧 Browse 四站点小样本探针退役（独立片）**：
  `tools/probe_browse_engines.py` 只对 QP1-C 的 A01/A05 两题手工循环
  Google、DuckDuckGo、Bing、Brave 打印 URL，没有生产、CI、测试、
  阶段门或其它工具调用方。删除孤立脚本及旧复测命令，但保留历史
  `BROWSE_ENGINE_PROBE_20261115.md` 观测和 `qp1c_queries_v1.json`
  题集来源；正式 Browse 路由、站点选择、SSRF、人机验证终止规则不动。
  离线 Browse/站点池/搜索策略/工具网关影响集 **60 passed**，无真实
  浏览器或付费 API。新精确提交 CI 以本片对应 PR 验收为准。

- #406：移除无前端调用方的新闻运行客户端兼容接口及对应历史测试，约净减 530 行。
- **2026-11-19 微信旧兼容门面退役（独立减负片）**：`src/wechat.py`
  是历史拆分后没有正式生产/路由/CLI 调用方的转发 facade，仓内仅有
  经门面导入的行为测试和 `test_wechat_decoupling.py` 源码存在性检查。
  成组删除门面及其专属架构测试；新闻正文、去重、群聊状态的有效测试
  直接导入现行 `wechat_state/generator/format` 和新闻模块，并在临时目录
  隔离群聊状态。同步修正打包必需文件清单，防止废弃模块误当依赖。
  正式聊天、微信及新闻的业务/费用契约不变；无真实模型或浏览器调用。
- #407：移除 17 份只供历史阶段使用的单次实验脚本及配套专项测试，净减约 4,495 行。
- **2026-11-18 匿名平台探测实验退役（独立片）**：原
  `qualify_anonymous_platforms.py` 只对四个固定公网 URL 发一次匿名 HTTP
  请求，结果始终标为 `qualified=false`，既未接入产品，也无法证明
  视频/站点读取能力。移除脚本、其两类专项模拟测试及阶段门中的旧条目；
  `discovery_platform_contracts_v1` 仍执行正式的来源搜索、来源评估和
  Web Tool Agent 测试。不改平台接入、真实浏览器读取或鉴权流程，
  不发公网请求。
- **2026-11-18 无调用的会话手动落盘链路退役（独立片）**：前端已用
  SQLite 会话列表/详情和正式归档流程，没有 `flushSession` 调用；同步移除
  `POST /sessions/{id}/flush`、后端 `SessionService.flush_session`、
  仅服务该入口的当前 Markdown 导出方法，以及无人引用的前端
  `loadSessions`/`loadRagStatus` 快捷封装。原先以手动落盘制造旧镜像的测试
  改为直接构造历史镜像，继续验证归档清理、失败恢复和清理失败保留归档，
  不删旧版文件导入器，也不改变 SQLite 会话和归档的产品契约。
- **2026-11-19 旧 session logger 镜像整体退役（独立片）**：
  正式聊天与恢复由 SQLite `ChatThread/ChatTurn`、`SessionService`、
  `LegacySessionImporter` 承担。`src/session_logger.py` 的 `log/flush/save`
  从未填充正式会话 `_state`，`src/session_store.py` 只服务这个旧镜像；
  微信群读取最近单聊和写入旧 `wechat_interactive` 标记没有真实上游。
  同步删除两模块、专属 flush 测试、只检查其源码结构的打包断言、
  过时微信状态桩及重复列表用例。历史 Markdown 导入/恢复测试改为
  直接构造旧快照，保留正式 SQLite、学习记忆和预算/恢复行为。
  原离线影响集 **128 passed**、扩展会话/微信 **170 passed**、
  学习记忆 **28 passed**；Ruff、差异检查及 mypy 基线 **115/125**
  通过。无真实模型或付费搜索。
- 本轮独立片：移除 `src.api` 的旧测试打桩重导出和生产 `_api()` 回绕桥接；实际调用改向模块所有者，测试与真实测试入口同步迁移，并让两项微信正文安全测试不再依赖真实域名解析。保留 `from src.api import app` 公共入口；不删除持久数据、恢复和费用约束。此条是本地待提交状态，不代表 CI 通过或已合并。

上述候选都基于同一主线快照开展，合并前须逐个核对最新主线、差异和文档重叠；另一个窗口的研究运行器职责拆分不得与这些减负片混写。

### 研究运行器职责拆分续片（2026-11-18）

- #466 检索库存读取诊断的最新上下文修复已合并 `bf9d39ca`；#470 Tier-2 提议诊断的最新上下文修复，精确 PR CI `44316133679` 成功，已合并 `209f50f7`。
- 基于最新 `main@32ab17cf`，候选选择器显式接收 `live_context`，在模型调用后的上下文回填上记录选择诊断和编排调用次数；保持原候选集兜底、恢复检查点与预算结算时序不变。受测候选 `9d43b667`：161 项影响测试通过，Ruff、mypy 既有基线通过；新 PR / CI 待收口，非真实模型验收。
- 下一独立片：梳理选择诊断记录构造与性能采样的所有者，继续缩短大运行器；先冻结重复调用时的输入变化统计、计时采样顺序与环形记录上限，再迁移纯投影。不得混入新闻/API 清理。

### 权威基线（按精确 SHA 核实）

- 历史基线：`main@265bd4eaa438dafce84bde31eb9535ac17fefc32`（#406 合并后，tree `52147fdb1b0b366dd5ed7bf4e0d713f33c37028a`）；#403 的已验收父树为 `37be116f`。最新研究结构主线见上方当前研究结构收口；**新会话须重新获取最新 main**。
- **研究发布**：#360 已将 `simple` 设为默认：检索、读取正文、生成、检查引用属于已读 URL，再无损发布；`strict` 显式保留旧逐段校验。简单模式**不提供逐条事实已核实**的保证。历史 q9 曾一次完整输出（50.31 秒，3,173 字符），**不能据此认定跨题质量达标**。
- **检索**：#365 双通道与 #366 基于已读正文的缺口查询已入主线；双通道默认关闭。#368 中文社区浏览器在 `main@5f146a67` 合并，修复米游社游戏分区路由。#369 免费覆盖探针见下文；**搜索发现的 URL 不等于正文已读、可以引用的证据**。
- **DeepSeek 官方 Search / Fetch**：#370 于 `main@6a1c880e` 合并，仅预接入。两套 `ENABLED=false`、`MAX_REQUESTS=0` 独立默认关断；敏感 URL 和危险跳转不得发送至外部 Fetch。**未授权真实计费调用，未启用生产路由**。
- **交互 UI**：M4-A/B/C 与后续修复、Three、媒介选择能力已有静态交付；真实模型挑选媒介和自动修复成功率尚无动态验收结论。

### 本轮交付与验证（Static Loop；不冒充产品动态验收）

| PR | 已实施工作 | 精确证据 |
| --- | --- | --- |
| [#368](https://github.com/2002yy/study-agent/pull/368) | 中文站点浏览器及米游社分区修复 | 合并 `5f146a67`；PR 审阅/精确 CI 已收口 |
| [#369](https://github.com/2002yy/study-agent/pull/369) | 免费社区覆盖探针：fast / 浏览器增量 URL、实际读取、失败诊断，禁止继承错误搜索策略，付费开关开启时拒绝执行 | HEAD `9456271e`；合并 `faf1a94b`；CI `44034118706` 成功；审阅 P2 已修复 |
| [#370](https://github.com/2002yy/study-agent/pull/370) | 官方 Search/Fetch 双重默认关闭、安全校验、离线负控 | 合并 `6a1c880e`；精确 PR CI `44031322548` 成功 |
| [#371](https://github.com/2002yy/study-agent/pull/371) | 有日期、可复核的执行审计与工作树整理 | 合并 `e06b882e` |
| [#373](https://github.com/2002yy/study-agent/pull/373) | 研究运行器纯证据投影函数抽离：`active_research_runtime.py` 7,453→7,167 行 | 合并 `92af5937`；CI `44030559637` 成功；AST 函数体一致 |
| [#374](https://github.com/2002yy/study-agent/pull/374) | 网页读取证据与预算纯函数抽离：`web_lookup_service.py` 3,013→2,739 行 | 合并 `e5d4f037`；CI `44032955744` 成功；AST 一致 |
| [#375](https://github.com/2002yy/study-agent/pull/375) | 聊天研究发布策略抽离：`chat_service.py` 2,589→2,361 行 | 合并 `8fe57bc5`；CI `44032951521` 成功；AST 一致 |
| [#376](https://github.com/2002yy/study-agent/pull/376) | 读取调度纯测试独立成模块：`test_active_research_runtime.py` 5,934→5,458 行 | 合并 `fb527250`；CI `44033439005` 成功；67/67 顶层测试 AST 保留；补齐三项阶段门禁登记 |
| [#382](https://github.com/2002yy/study-agent/pull/382)–[#384](https://github.com/2002yy/study-agent/pull/384) | steering 状态投影、模型尝试预算判定归位；读取计划测试净删重 126 行 | 已合并；精确 HEAD CI `44074227494` / `44074756787` / `44075417217` 成功 |
| [#385](https://github.com/2002yy/study-agent/pull/385) | 冻结模型 inflight、阶段检查点及预算单调契约，保留崩溃恢复与费用结算负控 | 已合并 `383e6440`；精确 HEAD CI `44077179183` 成功 |
| [#390](https://github.com/2002yy/study-agent/pull/390) | 读取调度显式传入候选身份，后端尝试历史统一计算 | 已合并 `96ac38b6`；精确 HEAD CI `44086183784` 成功 |
| [#391](https://github.com/2002yy/study-agent/pull/391) | 阶段计时上下文拥有可变计时状态，替代执行闭包 | 已合并 `6e7e6c53`；HEAD `9f1a8c7f`，精确 CI `44089619882` 成功 |
| [#393](https://github.com/2002yy/study-agent/pull/393) | 读取诊断/后端健康记录迁出大运行器，保留旧导入入口 | 已合并 `5bcfc8a0`；HEAD `271010c3`，精确 CI `44100349280` 五项全绿 |
| [#392](https://github.com/2002yy/study-agent/pull/392) | 模型政策审计纯投影独立化，保留请求前持久化和预算结算原顺序 | 已合并 `cfe9ca16`；HEAD `c45b8287`，精确 CI `44106896286` 五项全绿 |
| [#394](https://github.com/2002yy/study-agent/pull/394) | 读取尝试游标/诊断上下文显式化、测试恢复游标重复解码去重 32 处 | 已合并 `b6c98f9d`；HEAD `7f7dbf7a`，精确 CI `44108108094` 五项全绿；#392 合并后同树验收 |
| [#395](https://github.com/2002yy/study-agent/pull/395) | 将读取预调度闭包迁为显式传入当前候选、游标历史、上下文、断路器和研究时钟的函数 | HEAD `f4c63a26`；精确 CI `44125608541` 成功，合并 `bd7fd5dc`；合并后 tree `9d96107b` 与验收树一致 |
| [#396](https://github.com/2002yy/study-agent/pull/396) | 研究窗口诊断独立化；保留两次时间采样和记录后检查点顺序，不改预算准入 | HEAD `bcd8d697`；精确 CI `44126675280` 成功，合并 `30c27cf2`；合并后 tree `02c395cf` 与验收树一致 |
| [#397](https://github.com/2002yy/study-agent/pull/397) | 读取链测试共用服务/运行记录/来源投影，净减 45 行，生产代码不变 | HEAD `8e781a64`；精确 CI `44127618845` 成功，合并 `4f46684d`；合并后 tree `7044d37f` 与验收树一致 |
| [#398](https://github.com/2002yy/study-agent/pull/398) | 模型准入政策以当前 `context` 显式入参；不变回调封装为 `RuntimeModelPolicyContext` | HEAD `25ae27cd`；精确 CI `44135910377` 成功，合并 `b4ae4291`；合并后 tree `69154167` 与验收树一致 |
| [#399](https://github.com/2002yy/study-agent/pull/399) | 故障记录显式读取当前游标/上下文，保持尝试 ID 与去重 | HEAD `b676659b`；精确 CI `44136804289` 成功，合并 `f2666db8`；合并后 tree `618e987f` 与验收树一致 |
| [#400](https://github.com/2002yy/study-agent/pull/400) | 模型尝试回调归入 `ActiveModelAttemptContext`，锁定开始检查点、费用前时序及完成后内存审计 | HEAD `b505fb3f`；精确 CI `44138134273` 成功，合并 `9abe320d`；合并后 tree `8e9fef3e` 与验收树一致 |
| [#401](https://github.com/2002yy/study-agent/pull/401) | 专家读取的路由、预算窗口与来源诊断归入 `ActiveReadSiteContext`；保持默认读取链为兜底 | HEAD `4d01a312`；精确 CI `44140163266` 成功，合并 `8f5a2ff0`；合并后 tree `50211070` 与验收树一致 |
| [#402](https://github.com/2002yy/study-agent/pull/402) | 三类有证据终态统一由 `ActiveResearchPublisher` 接收当前上下文和停止结果；检查点仍在执行器 | HEAD `a7d67a07`；精确 CI `44141917095` 成功，合并 `ef99b162`；合并后 tree `66a33f5f` 与验收树一致 |
| [#403](https://github.com/2002yy/study-agent/pull/403) | 波次结束停止信号纯投影：当前缺口、饱和阈值、恢复后迟到 steering，`ResearchStopGate` 仍独占裁决 | HEAD `3271c810`；133 passed、精确 CI `44145248671` 成功；合并 `f9332655`、tree `37be116f` 与验收树一致 |
| [#404](https://github.com/2002yy/study-agent/pull/404) | 共用切换/普通研究测试工厂，保留升级网关对象身份 | HEAD `ab298385`；84 passed；精确 CI `44146778208` 成功；待独立审阅及合并 |
| [#405](https://github.com/2002yy/study-agent/pull/405) | 独立研究预算时钟、Deep 恢复基线和窗口超时 | 原 HEAD `dec1dd3d`；精确 CI `44149454756` 成功；本次仅处理与 #406 文档冲突，合并修复后的新 HEAD 须重新验收 |
| [#406](https://github.com/2002yy/study-agent/pull/406) | 移除旧新闻前端包装与历史冗余测试 | 精确 CI `44150453199` 成功；已合入 `main@265bd4ea`，保留现存服务端持久化/API |

**当前结构片**：[#387](https://github.com/2002yy/study-agent/pull/387) 的 40 处测试初始化删重已合并 `main@315b07a1`，原 63 个测试函数与 474 条断言保持、84 passed，精确 PR CI `44079893336` 成功；[#386](https://github.com/2002yy/study-agent/pull/386) 将有序检查点封装为执行上下文，精确 HEAD CI `44080509512` 成功、合并 `df6f2a7e`；[#388](https://github.com/2002yy/study-agent/pull/388) 将结果缓冲区显式化，精确 HEAD CI `44080750573` 成功、合并 `0e72901d`。这些是各 PR 头提交的验证，不冒充合并主线后的独立 CI。重复的 #389 已关闭，未入主线。

这四项大文件工作是**职责拆分、单文件认知负担下降**，绝非宣称全库代码行数下降：新模块、测试和导入使合计行数略有增加。没有删除故障、恢复、权限、计费等关键回归。

### 测试与执行成本的量化基线

- 历史结构审计约 **588** 个 `tests/test_*.py` 文件、**5,917** 个测试函数定义；到 `main@f9332655` 增至 **601** 个文件，#406 合并后减至 **597**。预算时钟片（#406 合并前）同口径实测 `src/**/*.py` **149,719 行**、`tests/**/*.py` **152,805 行**，测试/主体约 **1.02:1**；这一数字是历史快照，不冒充当前主线。全仓结构相同的测试函数只发现 9 组、10 个额外定义，**不能仅凭测试行数与主体接近就机械批量删除**。
- #373 的一次完整后端 CI：**7,347 passed、21 skipped、1,376.13 秒**（约 22 分 56 秒）；单个最慢测试约 5.13 秒。主要负担是对小变更触发整套回归，不是个别慢用例。
- `tools/ci_scope.py` 目前只对 `developer-cli`、`conversation-decision`、`standard` 类别登记精准影响集；通用 `learning-backend`、新增纯研究模块仍常走全量。后续应按**明确文件→直接引用测试→下层契约测试**新增影响集，保留 L3 主线/发布门和未知路径保守兜底；不能靠跳过覆盖换速度。
- **2026-11-18 第一批删重（#406 已合入）**：删除无人调用的 6 个 NewsRun 前端包装、配套类型、旧工作台形状测试以及 v0.3 过时冒烟测试；净减 **530 行**、4 个后端和 1 个前端测试文件。保留新闻持久化/API 和当前研究路径；精确 HEAD `cfa14169` 的 CI `44150453199` 五项全绿，已合入 `main@265bd4ea`。
- 该片的本地前端依赖曾因离线缓存缺失而未安装，故本机 Vitest 不构成验证；完整远端 CI 已补齐，且没有发起付费模型或真实浏览器调用。
- **2026-11-18 同一不变量的跨层重复测试收口（独立片）**：
  三个模块原样重复查询 SQLite `sqlite_master`，只断言没有 `deep_` 表；
  保留 `tests/test_deep_trigger.py` 中的数据库负控，删除另两处没有额外造景的
  同义断言。默认读取器链的静态元组断言散落在三处，保留
  `tests/test_crawl4ai_specialist_integration.py` 更完整的专用读取器隔离检查，
  删除另外两处同义断言及不再使用的导入。仅减测试重复，没有降低真实功能门、
  调用预算或恢复保护；正式行为未变。
- **2026-11-19 旧课后 Markdown 更新警告器退役**：
  `src/update_validator.py::validate_updates` 只由
  `tests/test_after_session.py` 的四条专属断言调用；正式课后生成、学习闭环、
  API、工具与阶段门并未接线。函数仅返回提醒，并不拒绝内容，旧测试名
  所称的情绪/隐私/版本“拒绝”从未是产品保证。删除它及四个无效专项测试，
  不迁移启发式提示至正式链，也不削弱现有外部数据保护。保留正在调用的
  `after_session` 解析生成、`safe_writer`、学习闭环及预算安全测试。
  原影响集 **46 passed**，Ruff、差异检查、mypy **115/125**；无模型费用。
- **另一独立清理片（待 PR）**：退役不再被生产、CI、现有工具或当前评测调用的旧网页重试特征统计、学习状态临时方案对照、S1/S2 阶段观察，以及重试统计专属测试。共 4 文件，原始约 639 行；不触碰实际网页读取器、持久学习模型、计费安全和故障恢复用例。旧实验结论仍可从 Git 历史或归档文档查看。
- **后继学习状态实验链（依赖上一片先合并）**：完整移除早期 §164/165/168 的下一步、误解、持续对话、阶段 D 取样、影子采集和 S1/S2 真实观察六份单次脚本；其中唯一跨脚本调用源 `run_phase2_rollout_observation` 已在上一片删除。生产 `learner_state_durable_adapter`、`learner_state_shadow_seam`、持久学习状态及相关测试不动，仅更新说明中对已退役脚本的提及。此片独立验证，不能将未完成的 CI 视为通过。

### 2026-11-18 旧 Wigolo 浏览器对比运行器退役（独立片）

- 早期 A3 的 `tools/run_browser_bakeoff.py` 只有其专属
  `tests/test_browser_bakeoff_harness.py` 调用，不参与现行检索、Crawl4AI
  资格评测或 CI 执行。退役整组脚本和历史联调测试，并移除阶段门中这份
  旧专项测试的两处重复引用；旧测试的浏览器是否升级/壁垒分类行为现由
  `test_chain_executor.py`、`test_progressive_routing.py` 与当时的
  `test_wigolo_browser_executor.py` 验证（后者已在后续独立片退役，
  现行共享安全不变量迁至 `test_browser_honesty.py`）。当时 Crawl4AI cohort v2
  尚调用 `browser_bakeoff.py` 的结果构造/校验与旧 manifest，故暂留旧合同与
  共享 fixture 服务；**后续 §118/§120 整链退役时**，唯一消费者一并移除，
  旧合同、专属测试、manifest 和阶段门注册也同步退役。共用 fixture 服务
  因仍被现行超时/读取测试调用而保留。不修改真实浏览器读取逻辑，
  不执行外部浏览器或付费模型调用。

- **2026-11-19 未注册 Wigolo 后端整体退役（独立片）**：现行
  `ACTIVE_READER_CHAIN`、API、研究执行器、正式 Crawl4AI 专家读取及工具
  均未实例化 `WigoloBrowserBackendExecutor`。删除明确标注 production-inert 的
  `wigolo_browser_executor.py` 及其独占 451 行测试；阶段门两处引用替换为
  正式浏览器链使用的 `test_browser_honesty.py`，冻结壁垒分类、受限前缀
  与故障真实性负控。保留 Crawl4AI/默认读取链、预算恢复、安全开关，
  及仍被结果契约使用的 bakeoff manifest/能力词表。原定向
  **188 passed / 1 skipped**、L2 **414 passed / 4 skipped**，Ruff、
  diff-check、mypy **115/125**；无真实浏览器或付费模型调用。
- 同轮审计发现 `conversation_action_step` 仅被旧集成测试使用，但其仍挂
  大量会话阶段门，须独立重建 bounded-loop 覆盖后退役；
  `ResearchMemoryService` 承担已建持久化契约、`backup_manager` 涉及 `.bak`
  恢复，均不因“无直接导入”而机械删除。

### 2026-11-18 历史诊断脚本退役（独立清理片）

- 代码提交 `ef29cab8`（分支 `codex/retire-oneoff-probes-20261118`，基于 `main@f9332655`）：**17 个文件、4,501 行移除**，含 F2 早期定点延迟/账本脚本，以及 RQ1C 历史实验的答复生成、时间线、推理政策、冻结 A/B、断言形状、选择器格式探针。删除脚本时同步删除其 **6 个专属测试文件、36 个测试函数**。
- 逐个检索生产实现、CI、门禁、测试、前端和配置，没有留下直接引用；共享的 `run_f2_paired`、当前研究/发布功能、真实任务测量工具及历史结果文件保留。代码在 Git 历史中可恢复。
- 验证：`pytest tests --collect-only` **7,420 tests collected**，未出现缺失模块导入；保留的 F2/发布测试 **64 passed**，Ruff 和 `git diff --check` 通过。**不宣称全量 L3、产品效果或动态实验通过**；PR 精确 CI 与审查尚待完成。
- **后继独立清理片（依赖上批先合并）**：删除 5 份旧的选择器/Agent 循环实验工具及 5 份专属测试；这些工具只通过彼此和配套测试互相引用，未接入生产运行器、当前测试门禁、前端、配置或持续集成。唯一额外依赖 `run_selector_schema_probe.py` 已在上批删除，因此两片须按依赖顺序合并。只保留 Git 历史和旧报告，不再维护无产品调用方的第二套模型选择器原型。

### 2026-11-18 §37B 候选来源报告器退役（独立片）

- `tools/run_selection_provenance.py` 是 §37B 评测阶段的离线报告格式转换器，
  用当时双人标注的 `likely_target` 统计首个候选丢失位置；除专属的
  `tests/test_selection_provenance_tool.py` 外，没有生产、CI、阶段门或工具调用方。
  一并删除报告器及四项报告格式测试，避免为旧实验的 JSON 输出继续维护接口。
  **不删除** `src/web/research/selection_trace.py`，也不改变运行时的
  `selection_trace` 字段或候选筛选、调度与读取的正式测试。

### 2026-11-18 无调用方网站池测速器退役（独立片）

- `tools/bench_site_pool.py` 只含固定 12 题和浏览器站点池的单次测速输出；
  全库无生产、CI、阶段门、其它工具或测试调用，也无专项配置和测试。
  移除该无维护价值的外部浏览器实验入口，不触及在用的
  `src/web/site_pool.py`、真实检索路由及其回归测试。未实际运行外部浏览器。

### 安全边界与工作树

- **Quality-0 预演运行器退役候选**：旧 `quality_0_arms` 是仅由自身测试调用的未接线四臂运行器；其计划预演脚本、两组专属测试、预演配置和旧操作文档一并移除。仍保留 20 题离线质量评测、评分脚本、文件资产，以及实际被模型支出门禁引用的 `send_budget`、`llm_spend_guard` 和负控。此变更须通过独立 PR 的精确 CI，不代表当前主线已清理。

- 本轮**0 次真实付费模型、DeepSeek Search/Fetch 调用**；各 CI 使用离线测试，不代表已做真实站点浏览器或动态答案质量对照。
- #371 曾确认 12 个工作树中的七个历史阶段目录干净并移除，Git 分支/提交保留；**用户原工作树五处未提交修改保持原样**（`.env.example`、`src/web/browse_search.py`、`tests/test_browse_search.py` 及两份新增文件）。收尾用精确路径复核并仅移除干净临时工作树。
- 专项安全扫描技能配置不可读，本批以精确差异人工审查、CI 与负控替代，**不宣称专项安全扫描通过**。历史 #367 是被 #371 取代后关闭的重复文档 PR。

### 当前仍开放的工作（按优先级）

| 优先级/归属 | 问题 | 最小下一步 |
| --- | --- | --- |
| P0 / 费用与安全 | DeepSeek Search/Fetch 没有持久跨进程共享费用账本；不得启用 | 新用户授权额度后先接费用准入和多 worker 负控，再考虑带费验收 |
| P1 / 研究最终答案 | 部分真实用户题虽搜索成功，最终答案完整性与引用有效性仍缺跨题验证 | 用已存真实失败轨迹做零费回放；新的真实模型对照单独获预算 |
| P1 / 普通聊天/多模态 | 多轮、图片真正理解、取消/恢复、用户可见终态仍需实际供应商/设备验收 | 选一条真实任务做完整动态端到端，不把模拟测试当用户成功 |
| P2 / 中文社区与延迟 | 实际增量、正文可读率及 P50/P95 未在当前部署环境回放 | 用 #369 工具跑零模型调用探针，区分命中与可用证据；保留社区浏览器能力 |
| P2 / 维护成本 | 大文件第一轮职责拆分完成，但仍有大文件、测试夹具重复与全量 CI 约 23 分钟 | 小范围分析影响集、夹具公共化的实益，逐片拆分，保持全量 L3 门 |
| 待立项 / 部署并发 | 操作心跳续租、设置丢更新、超时线程回收、多用户隔离尚不完整 | 单独设计并发/数据完整性门，不能在清理 PR 中顺手重写 |

### 唯一下一执行片

**已合并的读取边界**：[#434](https://github.com/2002yy/study-agent/pull/434) 将读取准入、实时后端历史和断路器健康归入 `ActiveReadDispatchContext`，精确 HEAD `5ff7b4b4`、CI `44263823378` 成功，合并 `008dc2c1`。[#437](https://github.com/2002yy/study-agent/pull/437) 将专家/默认链派发归入 `ActiveReadExecutionContext`，精确 HEAD `884dc459`、CI `44267030564` 成功，审查没有阻断，合并 `b3350fd2`。两片均保持 `execute()` 对恢复状态、游标、检查点和实际费用的唯一写入权威；无真实付费调用。

**已合并读取投影片**：[#443](https://github.com/2002yy/study-agent/pull/443)，HEAD `4f522e26`，精确 CI `44276778323` 成功、机器人审查无发现，预期 HEAD 保护合并至 `main@b613c96c`。该片把读链单来源投影迁到 `project_read_chain`，纯路由诊断归入读取观测模块；合并前同主线的读取栈回归 **467 passed / 4 skipped**，mypy 基线 **115/125** 通过。真实尝试、失败、读额度、恢复、费用、来源 upsert 与检查点顺序均不动。

**已合并读取历史片**：[#447](https://github.com/2002yy/study-agent/pull/447) HEAD `65deabb9`，精确 CI `44284842449` 成功、机器人审查无发现，预期 HEAD 保护合并至 `main@7da66efb`。将三处 `reads` 快照合并为 `_record_read_history(context, current_outcomes)`，仅真实链结束时额外写 `candidate_resolution`；主线隔离整合影响集 **101 passed**（78.73 秒），此前独立候选 mypy 基线 **115/125**。实时读取历史、检查点及预算结算时序保持不变。

**已合并原子路由诊断片**：[#451](https://github.com/2002yy/study-agent/pull/451) HEAD `cecb9775`，精确 PR CI `44289328844` 成功，审查无未解决线程，预期 HEAD 保护合并至 `main@95fdbe96`。原执行器仍独占 `route_missing_atomic_claims`、`extraction_targets/routed_pairs` 与每次检查点；“决定路由后”和“真实提取后”的两个指标写入移至读取观测模块，保留每项 60 条上限、既有字段及顺序，未改变实际 claim 支持关系。在当时最新主线复核读取栈 **458 passed、4 skipped**、定向 **19 passed**，mypy 仍为 **115/125**；无模型/付费调用。

**共享可变状态边界**：① `execute()` 仍唯一持有、在恢复检查点后重新绑定 `state/cursor/context`；② `ActiveReadDispatchContext`/`ActiveReadExecutionContext` 只留运行期稳定依赖，当前候选和读取历史逐次显式传入；③ 读链投影只返回结果；④ `selected_sources` 在实际提取后由执行器更新；⑤ 观测函数只在调用时写当前 `context.metrics`，不持有旧快照；⑥ 模型 inflight、`reserve_call` 及最终结算、证据发布均由原权威负责。

**历史 read-plan v1 加载器退役（2026-11-19，独立片）**：主动研究运行器中
`_load_read_plan` 与唯一专用的 `_read_plan_entries` 曾将旧版单列表计划转换为
v2 双列表，但在仓内运行、恢复、测试及阶段门已无调用方。二者成组删除，不留
兼容空壳。**保留**现行 `claim_engine_read_plan` 字段、
`ACTIVE_RESEARCH_READ_PLAN_KEY`、活动计划和持久化恢复契约，不修改 schema，
也不声称删除实际数据库迁移能力。原影响集 **96 passed**，Ruff、差异检查、
mypy 基线 **115/125** 通过；真实检索和模型 `not_run`。

**后继故障记录显式游标片（本地独立候选）**：基于 `main@95fdbe96`，直接在 17 个故障分支调用已经存在的 `with_appended_runtime_failure(cursor, context, ...)` 并显式绑定返回游标，移除 `execute()` 内捕获 `cursor/context` 的 `_append_failure` 闭包。未更改已有纯投影函数、失败 ID/去重、异常处理、检查点、恢复、预算或发布代码。冻结契约的基础运行器与故障投影回归 **87 passed**，预算时钟/模型尝试/失败契约/结算/steering **37 passed**；读取栈阶段门 **458 passed、4 skipped**（107.59 秒），全库 Ruff、diff-check 与 mypy 基线（115/125）通过。新候选精确 HEAD CI 另行验收，当前绝不冒充已合并。

**唯一下一收口动作**：完成上述候选的读取栈阶段门、差异范围核对与精确 HEAD CI，审阅通过后独立合并；之后再按真实测试调用方清理重复造景，不重新建立模型、恢复或发布权威。#404 测试造景由另一窗口处理；原 #369 零模型社区覆盖探针仍待真实浏览器与 SearXNG 验证，不构成当前结构片动态 PASS。

### 2026-11-19 一次性实验账本演示退役（独立 P2 减负片）

- `tools/check_experiment_spend_ledger.py` 只在自身 CLI 使用示例和历史
  `CL_M1_REBIND_PREVIEW.md` 快照中出现；现行应用、`studyctl`、CI、阶段门、
  配置及测试没有调用。它模拟两次预留、一次超限与子进程读数，属于
  早期账本能力展示，不承担产品准入或当前人工预检。
- 整体移除该演示入口（109 行），**不**删除生产 `llm_spend_guard`、
  SQLite 实验账本、费用预留/结算、`precheck_sample_budget.py`，
  也**不**删除真实跨进程持久性/超限负控测试。当前正式验收文档仍引用
  `check_llm_spend_guard.py`，因此那条实际预检入口保留。
- 本片没有独占适配层、配置或专属测试可删除；历史文档不追溯改写。
  仅属无调用方实验工具减负，真实模型/搜索与费用支出均未发生。

### 2026-11-19 候选评估旧诊断异常及自证测试退役（P3 静态减负）

- `CompactAssessmentGainSignalDuplicateError` 明确标注只为旧诊断兼容保留；
  仓内从未抛出或捕获，仅由一项测试导入并检查继承关系。删除此孤儿异常和
  `__all__` 导出，连同只断言 Python 类继承关系的四项自证断言一起退役。
- 保留当前真实解析会抛出的 `CompactAssessmentCodeError`、relevance/role/gain
  分类异常、非法枚举与重复/无序响应的 fail-closed 解析，以及直接验证
  这些失败行为的参数化测试。无需适配层或配置调整；生产模型、候选排序、
  恢复与预算逻辑均不变。
- 仅静态验证 Python 编译、全仓孤儿引用和 diff；新精确 PR CI 才能证明
  完整回归。`priority=P3`、`loop=static`、`owner=retrieval/candidate-assessment`、
  `dynamic_evidence=not_run`、`budget_authorization=not_applicable`、
  `decision=engineering-only`。

### 2026-11-19 RQ1-C 双重 `_impl` 兼容转发层退役（P3 静态减负）

- 正式限定资格入口 `run_rq1c_bounded_qualification.py` 与确定性协议探针入口
  `run_rq1c_protocol_probes.py` 原先均经过仅转发符号、CLI 参数和结果的
  `_impl` 兼容模块再进入 `_core`。仓内消费者只有上述正式入口及针对旧层级的
  防绕过专项测试；生产研究、当前 CI/阶段门、发布和运行配置均不引用这两层。
- 删除两个 `_impl.py`，将原有 CLI 参数、输出、退出码保留在正式入口，直接
  调用原 `_core`；资格入口的预算上限、provider monkeypatch 注入点及
  binding-row 默认解析仍由原 guardrails 维护。核心实现、12 个 holdout、
  六个协议探针、失败即 NO-GO 的评估器和运行产物格式均不改变。
- 同步将旧适配层的执行/导入/脏工作树校验迁至正式入口和 `_core` 双边，
  保留精确 HEAD 不匹配、脏跟踪文件时禁止运行的负控，测试文件重命名为
  `test_rq1c_exact_head_entrypoints.py`。无需新适配层或配置；现行
  `tests/stage_gates.json`、`tools/ci_scope.py` 无旧文件显式注册。
- 本地已完成 Python 编译检查、零遗留调用检索与差异检查；执行环境无
  pytest/ruff 离线依赖，完整资格/预算测试与 CI 需在此候选精确 HEAD 验收。
  首轮 CI 发现 4 项预算用例仍经由已删除的 `_impl` 取 guardrails/binding
  provider，且 1 项精确 HEAD 负控仍把私有 `_run_case` 当作公开入口导出；
  已改为直接验证真实 guardrails/core 所有者，公开 `run_qualification` 的
  精确 HEAD 拒绝负控仍保留，不恢复无产品调用方的私有兼容转发。
  本片 `priority=P3`、`loop=static`、`owner=qualification/tooling`、
  `dynamic_evidence=not_run`、`budget_authorization=not_applicable`、
  `decision=engineering-only`，没有调用任何付费模型或外部检索。

### 2026-11-22 §159–§161 未获评分资格的语义探针退役（P3 静态候选）

- **依据**：历史 §159 自动诊断探针与 §161 校准结果明确是 `qualified_judge=false`、`formal_semantic_label=false`、`release_gate=NO_GO`；实际校准特异性仅 1/6。这套同供应商模型自测不能作为正式发布质量评价，后续 §162 独立盲评/资格流程才是现役入口。
- **整链处理**：移除 `src/evals/release_benchmark_semantic_probe.py`、`src/evals/release_benchmark_semantic_calibration.py`、两个旧 CLI 及两个专属测试，并从 `tests/stage_gates.json` 的 `release-benchmark-pilot` 去掉两项已删除的测试注册。不存在需要删除的专属生产环境开关或 API 路由。
- **保留的现役共享逻辑**：旧 probe 模块的 `materialize_review_items` 与冻结控制样例生成由正式 `tools/run_release_benchmark_blind_review.py`、`tests/test_release_benchmark_blind_review.py` 直接使用，已原样迁入纯数据准备模块 `src/evals/release_benchmark_review_material.py`；CLI 与测试只更换导入。继续保留 `release_benchmark_semantic_controls.py`、正式资格机制、冻结源/holdout、盲评 CLI 测试、真实预算/证据边界。
- **历史证据边界**：`docs/research_quality/RELEASE_BENCHMARK_SEMANTIC_PROBE_2026-09-29/` 和 `RELEASE_BENCHMARK_SEMANTIC_CALIBRATION_2026-09-29/` 的原始失败记录不删除、不改写；它们是可核实的历史结果，但不再是当前可运行命令。
- **验收**：分支 `cleanup/retire-disqualified-release-semantic-probe-20261122` 从 `main@42329be` 独立起步；本批尚未执行本地 pytest/Ruff，CI 精确 HEAD 与审查必须通过后才能合并。建议影响集：`test_release_benchmark_blind_review.py`、`test_release_benchmark_blind_review_cli.py`、`test_release_benchmark_reviewer_qualification.py`、`test_release_benchmark_qualification_holdout.py`、`test_stage_gates_policy.py` 以及 `release-benchmark-pilot` 阶段门。不能用历史 §161 的测量代替新 HEAD CI。
- **决策**：`priority=P3`、`loop=static`、`owner=evals/release-benchmark`、`dynamic_evidence=not_run`、`budget_authorization=not_applicable`、`decision=engineering-only`。与 #614 的研究执行器旧别名收口独立；未改变正式研究结果、持久状态和费用结算。

### 2026-11-22 冻结来源读取历史评分记录器退役（同一 Release Benchmark 减负片）

- 旧 `run_release_benchmark_recorded_pilot.py` 把五个冻结来源的读取成功/不可用投影为无真实答案的记录，产物始终是 `NO_GO`；现行离线字节绑定读取已有 `run_release_benchmark_frozen_pilot.py`，正式远程答案观察与独立盲评拥有各自路径。此旧记录器不再承担独立质量判定。
- 连同 `src/evals/release_benchmark_recorded_pilot.py`、专属 CLI、`tests/test_release_benchmark_recorded_pilot.py` 整组删除；移除 `tests/stage_gates.json` 的专项测试注册，修正 `tests/fixtures/release_benchmark/README.md` 中已经不存在的命令。保留现行冻结读取 CLI、`src/evals/release_benchmark_replay.py`、正式观察和评分器、其相关测试，以及 2026-09-29 的历史 bundle/observation/score 三份原始产物。
- 这不是删除生产预算/安全/证据保护，不修改正式模型派发、恢复、检索来源和评分器语义。**无真实调用或动态质量测量**；精确 HEAD 的 CI 尚待通过，审查未结论前不得合并。该退役须与上方旧语义探针一并审核新 HEAD 范围。

## 0A. 已冻结研究路线（摘要）

`Lookup → VERIFIED / SAFE_ABSTAIN / ESCALATE_STANDARD`；Standard 的多源/比较/冲突和 Deep 的计划/缺口/收益/暂停恢复复用既有 `ActiveResearchRuntimeExecutor`，不另起第二套研究引擎。`usable/read_backed/relevant` 不能等同逐条 claim 支持；默认 `simple` 只验证引用 URL 属于已读来源，不标逐条 verified。

## 0B. M4 智能 UI 决策（摘要）

保留 M4-C 测量链路及 M4-D 增量修改基础；M4-E 受控修复须带版本/源码哈希及明确错误判据，失败保留旧版本；M4-F Three/WebGL 在受控沙箱执行，禁止加载任意第三方脚本；M4-G 根据问题选文字、静图、动画、交互或 3D。默认局部修改、修复成功率和媒介选择质量需真实任务验证。

## 历史原文与追踪

- **2026-11-19 §118/§120 Crawl4AI 历史资格工具整链退役（独立片）**：
  `tools/run_crawl4ai_qualification.py` 曾在固定端口启动浏览器夹具和 worker，
  串行执行四项手工门，随后可选调用唯一后继
  `tools/run_crawl4ai_cohort_v2.py` 运行冻结前置状态的 12 行 cohort。
  前者无现行消费者，后者除前者外也没有生产、测试、CI、阶段门、活跃文档
  或其他工具调用方。两份旧脚本成组删除后，历史 bakeoff 结果合同及
  六类冻结 manifest 仅被自己的专属测试引用；故再移除
  `src/web/research/browser_bakeoff.py`、`tests/test_browser_bakeoff_contract.py`、
  旧 manifest、两处阶段门注册及 README 中过时的当前维护承诺。
  不留孤儿 CLI、兼容入口、假产品负控或配置。原始资格观测仍在 Git 历史/归档。
  **保留**真实 Crawl4AI 专家读取、仍被当前超时/集成测试使用的
  `browser_bakeoff_fixture_server.py`，以及 shutdown、安全、预算/读取调度负控。
  本片仅执行离线影响测试，
  不改变生产浏览器路径；真实浏览器资格重跑和付费模型 `not_run`。

- **2026-11-19 无调用方的游标/新鲜度辅助函数退役**：
  `src/web/research/runtime.py::_counter_mapping` 与
  `src/web/github_freshness.py::_payload_compact` 均无生产、工具、测试、
  CI、阶段门调用，也非动态入口，直接删除，不保留空壳或测试/配置。
  正式 `ResearchRuntimeCursor.from_dict` 的 v1/v2 游标格式和逐字段校验、
  GitHub 新鲜度缓存及主/辅证据与漂移判断均不变。原游标恢复和快照
  影响集 **74 passed**，Ruff、差异检查、mypy 基线 **115/125** 通过；
  真实远程 GitHub 请求及付费模型 `not_run`。

- **压缩前原始 1,466 行**：[`main@cf62add5/docs/PROJECT_STATUS.md`](https://github.com/2002yy/study-agent/blob/cf62add59d4a35e9a2060cbeafc68be1572ad570/docs/PROJECT_STATUS.md)，原始记录完整存于 Git 历史。
- [2026-10-24 999 行归档](archive/PROJECT_STATUS_HANDOFF_PRE_CLEANUP_2026-10-24.md)、[2026-10-23 旧档](archive/PROJECT_STATUS_HANDOFF_PRE_CLEANUP_2026-10-23.md)、[2026-10-06 旧档](archive/PROJECT_STATUS_PRE_177_FINAL_REVIEW_2026-10-06.md)。
- 2026-11-17 完整执行链以本文件上方 PR/CI、[有日期执行记录](research_quality/RETRIEVAL_LEAN_EXECUTION_20261117.md)、各 PR 讨论及可还原的提交历史复核。
