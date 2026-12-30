# API REST 风格优化清单

> 目的：把“接口风格与一致性”从靠人提醒，变成可追踪的工程清单。
> 原则：新增接口按 REST 约束；旧接口不做破坏性重命名；动作/状态机/SSE 流式接口保留 POST 动作，但统一幂等与错误语义。

## 新接口自检清单

- URL 表示资源（名词），动作交给 HTTP 方法；集合用复数名词。
- `GET` 安全、无副作用、可缓存、可重复；实时探测/写操作不得挂在 GET 上。
- 新建资源用 `POST /集合`；局部更新用 `PATCH /资源/{id}`；整体替换用 `PUT`；删除用 `DELETE`。
- 状态码：资源不存在 `404`、状态冲突 `409`、字段校验 `422`、上游超时 `504`。
- 有副作用的动作端点允许 `POST /资源/{id}/动作`，但必须携带 `operation_id`/`request_id` 幂等键，并在文档标明是动作例外。
- 响应尽量使用 Pydantic response model，不用裸 `dict`。
- 修改旧路径时必须保留旧别名或一次性迁移前端、脚本与测试。

## 现状盘点

### 已符合 REST（模板）

- `POST /runtime/site-searches` 为掘金、GitHub 公开仓库、小红书、YouTube 发起主题搜索，200 返回 SiteItems。前三者可用 `POST /runtime/site-reads` 通过站点及条目标识读取可见正文，200 返回 SiteBody。只允许本进程最近 30 分钟搜索结果内的 ID（至多 2048 个），无自定义 URL。成功 no-store，沿用鉴权、联网策略和 120 秒 UUID 防重。401 未授权，403 策略、登录验证或选择失效，409 重复，422 参数有误，502 读取失败，503 插件不可用，504 超时。无持久写入，旧接口保持兼容。登录枚举新增小红书、YouTube。

- `POST /runtime/site-logins` 由用户明确点击发起一次配对浏览器官网登录交接。只接受白名单站点、confirmed=true、UUID request_id。沿用鉴权与联网策略，同进程 420 秒防重、串行执行。200 返回 no-store 的 LoginResult，仅 continued/closed/cancelled，不断言登录成功。401 未鉴权，403 未确认或策略拒绝，409 重复或忙，422 无效站点或字段，503 浏览器不可用，504 交接超时。无自定义 URL、凭据、登录快照或持久化，无旧路径变更。

- `POST /runtime/zhihu-searches` 以单行主题发起配对浏览器搜索，200 返回 `AnswerList`（允许空）。`POST /runtime/zhihu-answer-reads` 仅以十进制字符串 question_id 和 answer_id 读取指定回答，200 返回 `Answer`。都只返回可见纯文本及标识，不接受自定义 URL，无持久写入，成功响应 no-store。沿用鉴权和联网策略，ask 每次须 confirmed。UUID request_id 与 B 站共用进程内两分钟防重，重复 409。未鉴权 401，策略或站点验证 403，参数 422，读取失败或回答不符 502，浏览器不可用 503，超时 504。无旧路径变更。

- `POST /runtime/bilibili-searches` 显式发起一次配对浏览器搜索，只接受关键词、页码、确认标记和 UUID `request_id`，不接受任意 URL。沿用 API 鉴权及联网策略。进程内两分钟内重复 ID 返回 409，不二次导航。200 返回 `BilibiliResults`（仅标题和 BV 号，无结果为空列表），不创建持久记录。未授权 401，策略拒绝或站点验证 403，参数错误 422，上游失败 502，浏览器不可用 503，超时 504。无旧路径变更。

- `GET/PATCH /runtime/settings`
- `GET/DELETE /runtime/reasoning-storage`
- `GET/POST /skills`、`GET/PATCH/DELETE /skills/{id}`
- `GET /knowledge-base/documents`、`GET/PATCH/DELETE /knowledge-base/documents/{id}`
- `GET /sessions`、`POST /sessions`、`GET /sessions/{id}`、`PATCH /sessions/{id}/title`
- `GET/PATCH /memory/personal`、`DELETE /sessions/{id}/memory-consent`
- `GET /wechat/messages`、`POST /wechat/threads`、`PATCH /wechat/threads/{id}`
- `GET/PUT /sessions/{id}/interactive-state`
- `POST/GET /research-runs`、`GET /research-runs/{id}`
- `POST/GET /rag-runs`、`GET /rag-runs/{id}`
- `POST/GET /github-repo-snapshots`、`GET /github-repo-snapshots/{run_id}`

### 待优化

| 优先级 | 现状 | 问题 | 目标 | 状态 |
| --- | --- | --- | --- | --- |
| P1 | `GET /health/providers` 默认 `probe=True` | GET 会发真实联网探测 | GET 只读；新增 `POST /health/providers/probe` | **Slice 1 已完成** |
| P1 | `POST /sessions/new` | 集合外造 `/new` 路径 | `POST /sessions`，旧路径兼容别名 | **Slice 2 已完成**（PR #893 `0fc82eab`） |
| P1 | `GET/POST /memory/personal` | 更新用 POST 整体提交语义不清 | 更新改为 `PATCH /memory/personal`，旧 POST 兼容 | **Slice 2 已完成**（PR #893 `0fc82eab`） |
| P1 | `POST /sessions/{id}/memory-consent/revoke` | 撤销授权是动作路径 | `DELETE /sessions/{id}/memory-consent`，旧路径兼容 | **Slice 2 已完成**（PR #893 `0fc82eab`） |
| P2 | `POST /wechat/search` | 只读搜索用 POST | `GET /wechat/messages?keyword=&limit=`，旧路径兼容 | **Slice 3 已完成**（PR #894 `335677e0`） |
| P2 | `POST /wechat/reset`、`POST /wechat/mark-read` | 动词路径、语义混合 | 新建群聊/已读游标资源化，旧路径兼容 | **Slice 3 已完成**（PR #894 `335677e0`） |
| P2 | `POST /memory-runs/{id}/commit` | 状态推进写成动作 | 评估 `PATCH` 或文档明确动作例外 | 待评估 |

### 保留动作风格（不强改）

这些接口有真实副作用、长任务或流式语义，不强行 REST 化：

- 聊天：`POST /chat`、`POST /chat/stream`、`POST /chat/turns/{id}/cancel`、`POST /sessions/{id}/commit-turn`、`POST /sessions/{id}/turns/{id}/abandon`
- 研究：`/research-runs/{id}/retry|resume|cancel|steer|queue|queue/{request_id}/complete`
- 学习闭环：`/learning-closure-runs/{id}/retry|cancel|commit`、`POST /claims/{id}/revalidate`
- 新闻：`/news/runs/{id}/search|enrich|digest|discuss`
- 工具：`/tools/{name}/preview|call`、`/tool-runs/{id}/call`
- 归档：`POST /sessions/{id}/archive`

### 横向规范（Slice 4 已完成）

状态：**Slice 4 已完成**（PR #895 `252a8ded`）：新增 `src/api/errors.py` 语义状态码 helper、`docs/API_STYLE.md` 风格与 7 项自检清单，并为 5 个裸 dict 端点补充 Pydantic 响应模型；尚未迁移的历史路由继续由 `docs/ADJACENT_FINDINGS.md` 的 AF-001 跟踪。

1. 统一错误状态码映射（404/409/422/504）。
2. 裸 `dict[str, Any]` 响应补充 Pydantic response model。
3. 创建类 POST 统一幂等键；异步任务返回 `202 Accepted` + `Location` 的约定先写入风格文档，暂不破坏旧响应。
4. 列表分页/筛选参数统一命名。
5. 后续新增接口执行本文件顶部的自检清单。

## 为什么要做这份清单

旧接口长期存在、测试只验证行为不验证方法语义、AI 按最小切片工作，导致 REST 问题不会触发任何失败信号。本文件作为持久 backlog 和自检规则，后续切片每完成一项更新“状态”列。
