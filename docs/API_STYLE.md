# API Style Guide

本文件固定 Study Agent 的 HTTP 接口风格，供新接口与重构使用；既有动作接口不做破坏性重命名。

## 资源与动作

1. **资源接口按 REST 建模**
   - 集合使用复数名词：`/sessions`、`/wechat/threads`、`/skills`。
   - 读取用 `GET`，新建集合项用 `POST /集合`，局部修改用 `PATCH /资源/{id}`，整体替换用 `PUT`，删除用 `DELETE /资源/{id}`。
   - `GET` 必须安全、无副作用、可重复调用；实时探测/写操作必须改为 `POST` 或 `PATCH`。
2. **动作接口是明确的例外**
   - 流式（SSE）、取消、重试、恢复、研究 steering、工具执行等状态机命令允许 `POST /资源/{id}/动作`。
   - 动作接口必须使用 `operation_id` / `request_id` 保证幂等，并在文档/响应模型中说明状态冲突语义。
   - 不要把纯只读查询（如搜索）做成 `POST` 动作接口。

## 状态码与错误体

统一使用 `src/api/errors.py` 的语义 helper：

| 类别 | helper | 状态码 |
| --- | --- | --- |
| 资源不存在 | `not_found(detail)` | 404 |
| 状态冲突 / 重复 / 版本变化 | `conflict(detail)` | 409 |
| 请求格式/字段错误 | `bad_request(detail)` | 400（schema 校验由 FastAPI 返回 422） |
| 无权限 | `forbidden(detail)` | 403 |
| 请求超时 | `request_timeout(detail)` | 408 |
| 资源已移除/旧路径 | `gone(detail)` | 410 |
| 请求体过大 | `payload_too_large(detail)` | 413 |
| 语义校验失败 | `unprocessable_entity(detail)` | 422 |
| 上游网关错误 | `bad_gateway(detail)` | 502 |
| 上游超时 | `upstream_timeout(detail)` | 504 |
| 依赖暂不可用 | `unavailable(detail)` | 503 |
| 客户端在途取消 | `client_closed(detail)` | 499（非标准约定，仅生成取消兼容） |

领域异常（如 `ReadingUnavailable`）暴露语义 `category`，路由用 `reading_unavailable(exc)` 统一映射到上表 helper；不要在路由里直接按 `exc.status_code` 透传 `HTTPException`。

错误体保持 FastAPI `{"detail": ...}`，不要在不同路由间对同一类失败返回不同状态码。

## 响应模型与兼容

- 新接口必须声明 Pydantic `response_model`；不要直接返回裸 `dict[str, Any]`。
- 旧路径需要迁移时，保留旧路径作为 `deprecated=True` 的兼容别名，新调用方使用新路径/方法；前端、脚本、测试同步迁移。
- 列表接口统一使用 `limit` / `offset` 等分页参数，并返回总量字段（如 `{items, total}`）。
- 不对外暴露本地绝对路径、凭据或内部模型原文；模型/检索证据边界遵循 `PRODUCT_ITERATION_POLICY.md`。

## 新接口提交前自检

- [ ] `GET` 不会写状态、不会触发外部网络探测或计费调用。
- [ ] 新建/更新/删除使用了正确的 HTTP 方法与资源路径。
- [ ] 所有错误分支使用了 `src/api/errors.py` 的合适状态码。
- [ ] 有 Pydantic `response_model`，前端类型同步更新。
- [ ] 如有旧路径/旧方法，提供兼容别名并测试新、旧两条路径。
- [ ] 有副作用/长任务的动作接口有幂等键与冲突处理。
- [ ] 相关单元/API 测试、Ruff、`tsc` 与差异检查通过。

## 相关 backlog

专项 REST 优化切片见 [`API_REST_OPTIMIZATION.md`](API_REST_OPTIMIZATION.md)。
