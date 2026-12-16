# 本地 Video Study Skill 审计与统一执行层收回（2026-12-16）

## 范围与基线

- Study Agent：`origin/main` = `18f7764d3318d726eb1dd54965562fc00fee4bb4`。本批在该基线上修改，未提交、未推送。
- 规范 Skill：`C:\Users\Zhang\Desktop\视频\z-skills\z-video-study-webpage`（git 仓库，工作区已有他人未提交改动）。
- 部署副本：`C:\Users\Zhang\.config\opencode\skills\z-video-study-webpage`。
- 审计前 `sync_skills.py --check` 已存在 5 个漂移文件：
  `scripts/page_recall.py`、`scripts/win_ocr.ps1`、`tests/test_page_recall.py`、
  `tests/test_speech_index.py`、`tests/test_verify_clip.py`。其中部署副本的
  `win_ocr.ps1`（2026-12-14）比规范副本（2026-10-27）新，带 `-Structured` 字框；
  其余 4 个规范副本较新。**本批没有运行全量同步覆盖这些文件**，只新增了
  `scripts/clip_media.py` 与 `tests/test_clip_media.py` 并复制到部署副本；
  审计后漂移清单仍为这 5 个文件。

## 能力核对（读源码后的实际结论）

| 能力 | 本地 Video Study Skill 实际实现 | 收回前 Study Agent | 结论与本批处理 |
| --- | --- | --- | --- |
| URL 下载 / 分段下载 | `video_study.py` 只接受本地 `--video`；`SKILL.md` 明确把 URL 交给 `z-video-downloader`，该 Skill 是整段视频 / 播放列表下载与报告，不是限时分段 JSON 接口，也没有共享媒体缓存 | `video_read.py` 直接调 `yt-dlp`：元数据、字幕、`--download-sections` 分段；`video_frames.py` 复用 `_download_section` | 并非重复实现，而是 Skill 缺口。新增 `clip_media.py` 的 `metadata/subtitles/download/frames` 操作，把 yt-dlp 执行收回 Skill |
| 语音转写 | `asr_sensevoice.py`（SenseVoice，自带 FFmpeg 提取 16k wav）、`video_study.py --speech-only` / `build_speech_index` | 已调用 `asr_sensevoice.py`；但 `audio_read.py` 自己又用 FFmpeg 裁窗后再交给 ASR | 转写调用不重复；`audio_read` 的 FFmpeg 裁剪重复。本批把裁剪移入 Skill `trim-audio`，Study Agent 不再直接调 FFmpeg |
| OCR 字幕 | `video_study.py --ocr-subtitles`、`ocr_subtitle_band`（RapidOCR / Windows OCR、PTS 时间、完整性、条带检测 `detect_subtitle_band.py`、`verify_clip.py`） | `video_skill.ocr_transcript` 已经调用 Skill 的 `video_study.py`（通过 `--mock-analysis --skip-transcribe` 进入 prep 模式），并做时间平移和窗口过滤 | 无重复实现，保持适配层转换。待优化：为 OCR 增加专用的机器 JSON 入口，避免复用整页管道的 prep 参数 |
| 视频抽帧 / 多尺度采样 / 裁剪 | `extract_frames`（4–36 张均匀抽帧）、`extract_frames_at`（全分辨率定点）、`--contact-sheet`、`--subtitle-sheet`、`motion_probe.py`、`cast_extract.py`、`salience.py`；`render_region_crops` 只服务分析页（最小宽 480、最大放大 4 倍） | `video_frames.py` 自己实现稀疏/密集分组、限时窗口下载、归一化裁剪先于缩放、overview 480p / detail 1080p、JPEG 大小上限、部分失败保留 | 确实存在 FFmpeg 能力重叠。本批把采样分组、下载、裁剪、缩放、JPEG 校验和部分失败处理移到 Skill `clip_media.py`；Study Agent 只保留工具参数合同（范围/归一化校验）与证据结果转换 |
| 媒体缓存 | Skill 只有单次运行的 `out-dir` 资产生命周期（`publish_asset`、`hold_run_lock`、`prune_assets`、`sync_video_copy`），没有跨运行的共享媒体缓存 | `media_cache.py`：按视频/分段/字符上限缓存读取结果 JSON，原子写入、分段锁、独立 work 目录 | 两者不是同一种缓存。读取结果缓存携带 `max_chars` / `scope` / OCR 升级等证据语义，留在适配层；暂不把证据结果缓存塞进 Skill。若后续测到重复下载成本，再在 `clip_media.py` 内加媒体工件缓存 |
| 证据时间线与自主调查 | 不在该 Skill 的任务范围内 | `research_video_timeline.py`、`research_visual.py`、`research_local_vision.py`、`research_budget.py` | 保留在 Study Agent；不是媒体执行重复建设 |

## 本批改动

### 本地 Skill（规范副本 + 部署副本新增文件）

- `scripts/clip_media.py`：新的机器可调用媒体执行边界。
  - stdin 接收一个 JSON 请求，stdout 返回一个 JSON 结果：
    `clip_media.py <metadata|subtitles|download|frames|trim-audio> --out-dir DIR --timeout SECONDS`。
  - `metadata`：只返回研究需要的 `title/duration/language/subtitles/automatic_captions` 键摘要，避免把带签名 URL 的完整 yt-dlp 元数据带出。
  - `subtitles`：按 `manual*/auto*` 选择 `--write-subs` / `--write-auto-subs`，返回 VTT 文本，临时目录自清理。
  - `download`：限时分段、音频/视频与 480/1080 视觉轨道选择、`--no-playlist`。
  - `frames`：稀疏扫描分组、最大窗口 60s / 间隔 15s、detail 1080p / overview 480p、归一化裁剪先于缩放、JPEG 魔数与字节上限校验、逐时间戳保留部分失败，清理临时下载目录。
  - `trim-audio`：将音频限时裁成 16k 单声道 wav。
  - URL 主机白名单、数值范围、错误码；不渲染页面、不调用模型、不写证据记录；错误不返回下载器 stderr。
- `tests/test_clip_media.py`：14 个离线/本地 FFmpeg 测试（含旧 Study Agent 的裁剪尺寸与真实不同帧断言）。

### Study Agent

- `src/web/video_skill.py`：保留原 OCR 适配；新增 `metadata/subtitles/download_section/frames/trim_audio` 与 `_run_cli`（超时、非法 JSON、缺脚本、非零退出显式报错，不泄露 stderr）。
- `src/web/video_read.py`：删除 `_ytdlp_prefix` 及所有直接 yt-dlp 调用；元数据、字幕、分段下载经 Skill 适配层；缓存、预算、时间平移、`content` 证据投影保持不变。
- `src/web/video_frames.py`：删除 `sample_groups`、`frame_filter`、`extract_frame` 和直接下载；保留 `build_frame_plan` 请求合同、`validate_request`、证据 `frame_id` 与 `scope` 转换。
- `src/web/audio_read.py`：`_trim_to_wav` 经 Skill `trim-audio`，删除 Study Agent 内 FFmpeg 调用。
- 测试：更新 `tests/test_video_read.py`、`tests/test_video_frames.py`、`tests/test_media_cache_concurrency.py`、`tests/test_audio_read.py`；新增 `tests/test_video_skill.py`。

## 验证证据

- Skill 新增测试：`py -3.12 -m pytest tests/test_clip_media.py -q` → **14 passed**。
- Study Agent 影响集：
  `py -3.12 -m pytest tests/test_video_skill.py tests/test_video_read.py tests/test_video_frames.py tests/test_media_cache_concurrency.py tests/test_media_resource_admission.py tests/test_audio_read.py tests/test_research_video_timeline.py tests/test_read_budget.py tests/test_tool_gateway_read_codes.py tests/test_browse_read.py -q`
  → **114 passed**（36.49s）。
- `py -3.12 -m ruff check src/web/video_skill.py src/web/video_read.py src/web/video_frames.py src/web/audio_read.py tests/test_video_skill.py tests/test_video_read.py tests/test_video_frames.py tests/test_media_cache_concurrency.py tests/test_audio_read.py` → All checks passed。
- `git diff --check`：无空白错误（仅有既有提示性 CRLF 警告）。
- 手动验证部署副本的 JSON 协议：不支持的 host 返回 `video_unsupported`；真实本地 wav 经 `trim-audio` 成功；非法 frames URL 返回 `frame_request_invalid`。
- 未运行：真实 Bilibili 联网下载/抽帧验收（本批测试全部离线 mock 适配边界；Skill 自身用本地合成视频测了 FFmpeg 裁剪与取帧）；未运行 L3（属于适配层/媒体执行收回，不涉及持久化 schema、权限或生产授权切换）。未产生付费模型调用。

## 保留、待扩展与下一片

1. **保留**：`_public_url` 安全边界与 URL 规范化（Study Agent 侧合同校验 + Skill 侧白名单双重保护）；读取结果缓存与 `media_cache.py`；共享计算槽 `_media_compute_budget`；证据时间线/视觉记录；OCR 结果的时间平移和窗口过滤。
2. **下一片建议**：先用一条短的公开 Bilibili 视频做真实链路验收（不调用付费模型），核对分段下载时间精度、字幕/ASR 回退、frames 裁剪与超时；随后补 OCR 专用机器 JSON 入口，替换 `video_study.py --mock-analysis` 的 prep 调用。
3. **可选后续**：`asr_sensevoice.py` 接受已裁剪 wav 或时间范围参数，去掉 `trim-audio` 后再由 ASR 二次 FFmpeg 提取的重复转码；若真实运行显示重复下载显著，再在 `clip_media.py` 内实现带锁、原子落盘的媒体工件缓存。
4. **Skill 内部整理**：规范副本存在未提交的大改动且部署副本有 5 个文件的混合漂移，需由 Skill 仓库负责人先清理/整合；本批不覆盖、不强行同步。

## 第二批（2026-12-16 续）：保存、远程兼容、版本诊断与真实链路验收

### 保存与分支状态

- **Study Agent**：分支 `refactor/video-skill-media-execution-20261216`（基线 `18f7764d`）。提交：
  - `b6a1186a` 第一轮媒体执行层收回；
  - `af4240de` 合并 `origin/chatgpt/research-acceptance-media-20261216`（包含远程 #858、#859 的全部提交）；
  - `12af6e06` 接口版本检测、OCR 独立 JSON 入口及 #859 测试边界迁移；
  - 本文档与交接记录随后提交。原有未跟踪文件均保留未动。
- **Skill 仓库**：`z-skills` 的 `main` 上只提交本批新增/修改的 4 个文件：
  - `6f02a45` 新增 `clip_media.py` 与 `test_clip_media.py`；
  - `ecc0782` 接口版本/`describe`、OCR 操作、SenseVoice 跳过冗余提取及测试；
  - 原有 11 个已修改文件和 5 个未跟踪文件保持原状、未纳入本批提交。部署副本的 `clip_media.py`、`asr_sensevoice.py` 及测试与规范副本哈希一致。

### #858 / #859 兼容性

- #859 的“语音失败但请求了 OCR 时保留 OCR 证据”语义完整保留在 `video_read.py`：
  `_content` 空语音不输出 `[语音转写]`；`allow_ocr_only` 缓存只对 `include_ocr=True` 生效；`speech_error` 独立记录且 `scope.may_be_partial=True`；只有 `include_ocr=False` 时 ASR 失败直接返回失败。
- #859 原测试与旧实现一样 patch `video_read._run` 模拟 yt-dlp 元数据；执行层迁移后该边界已不存在，测试会绕过适配层且可能落到真实网络。已改为 mock `video_skill.metadata`，保持离线与语义覆盖；`test_asr_failure_does_not_discard_successful_requested_ocr`、`test_empty_speech_with_ocr_failure_remains_failure` 通过。
- #858 的 `src/tools/web_agent.py` 批次完成判定与 `tests/test_research_visual_acceptance.py` 原样进入分支并通过（3 个验收用例随影响集通过）。
- #858/#859 的差异没有新增任何 yt-dlp/FFmpeg/OCR/ASR 执行代码，只涉及完成判定、证据语义与测试。

### P2 接口版本检测与缺失能力诊断

- Skill `clip_media.py` 新增 `describe` 操作：返回
  `{"interface": "clip-media/1", "version": 1, "operations": ["metadata","subtitles","download","frames","trim-audio","ocr"]}`。
- 适配层 `video_skill.media_skill_status(force=False)` 以脚本路径+mtime+size 缓存探测结果：
  - 脚本缺失 → `video_skill_unavailable`，带 `missing_operations`；
  - 无 `describe`/版本不匹配/缺少任一必需操作 → `video_skill_incompatible`，带 `interface`、`version`、`supported_operations`、`missing_operations`；
  - 不保留旧实现回退。
- 每次操作前检查 `operation in supported_operations`，缺失能力显式报 `video_skill_incompatible`；启动时 `src/api/app.py` 的 lifespan 记录 warning（不阻断启动），便于本机发现 Skill 未更新。
- 新增/更新 `tests/test_video_skill.py` 覆盖缺脚本、版本不兼容、缺能力、无 `describe` 旧脚本、非法 JSON、超时与 OCR 错误码映射。

### P1 独立 OCR JSON 接口

- `clip_media.py` 新增 `ocr` 操作，直接加载同目录 `video_study.py` 并调用 `ocr_subtitle_band`/`ffprobe_info`/`duration_from_info`，不再通过 `--mock-analysis --skip-transcribe --ocr-subtitles` 的整页 prep 入口。
- 请求字段：`video`、`interval`（默认 3.0）、可选 `engine/band/time_source/threads/fill_from_asr`；默认条带 `(0.76, 1.0)`、时间源 `pts`、引擎 `auto`。
- 适配层 `video_skill.ocr_transcript` 改为调用 `_run_cli("ocr", ...)`，保留原有时间字段四舍五入、空白过滤、空结果 `video_ocr_empty`、超时/不可用/失败映射。

### P1 SenseVoice 冗余音频提取

- `asr_sensevoice.py` 新增 `is_canonical_wav`：输入已是 16 kHz 单声道 16-bit PCM wav 时直接读取，不再运行第二次 FFmpeg，也不再写 `audio-16k.wav`；统计增加 `audio_extracted`。
- `audio_read._trim_to_wav` 经 Skill `trim-audio` 已产出 canonical wav，再交给 SenseVoice 时走直通。真实检查：1 秒裁剪 wav 在 ASR 环境 `transcribe` 返回 `{"audio_extracted": false, "audio_seconds": 1.0, ...}`。

### P1 远程媒体处理代码去重核查

- `git grep -n -E 'yt-dlp|yt_dlp|download-sections|ffmpeg|ffprobe|asr_sensevoice|video_study|clip_media' -- src` 结果：`src` 中已无任何直接调用 yt-dlp 或 FFmpeg 的代码，只剩错误文案、方法名与 Skill 脚本路径。
- 唯一剩余直接 Skill 脚本调用是 `video_read._transcribe_media` 调用 Skill 自己的 `asr_sensevoice.py` 并解析返回行（适配层的参数/超时/结果转换，不是重复媒体实现）；其余媒体入口统一经 `video_skill.py`。
- 远程 #858/#859 合并后无新增媒体执行代码；可把 ASR 调用也移入 `video_skill.py` 作为后续单点收口，但不影响本批去重结论。

### P0 真实 Bilibili 无付费链路验收

- 目标：`https://www.bilibili.com/video/BV1Va4y167wd`，标题《【原神】如何配队，配队思路讲解，学会自己配队！》，时长 547.387 秒；验收缓存与报告保存在 `D:\study-agent-validation\video-skill-acceptance-20261216`。
- `video_read.read_video(..., max_seconds=30, include_ocr=True, timeout=180)`：18.1 秒完成，`ok=true`，`method=sensevoice`，2 条语音转写共 187 字，OCR 引擎 `rapidocr` 输出 10 段，完整性 11/11 采样、11/11 有字幕、无缺失采样，`sources={"speech":"sensevoice","ocr":"ocr"}`，`content` 同时含画面 OCR 与语音转写；缓存复读 0.01 秒。证据：`video-read-report.json`。
- `video_frames.read_frames`：
  - overview `[5, 12]` 4.1 秒，2 帧 JPEG，640×361，`failed=[]`，单窗口 `clip_requested_start=5, clip_seconds=15`；
  - detail + 归一化裁剪 `{x:.5,y:0,width:.5,height:.5}` 于 8.0 秒，5.0 秒，1 帧 960×540，`failed=[]`，保留 crop/view  provenance。
  - 证据：`frames-report.json` 与 `frames/*.jpg`。
- 未调用任何付费模型；本次只验收一条视频的 30 秒窗口、抽帧与裁剪，不能代表全部视频类型。

### 本批验证汇总

- Skill：`test_clip_media.py` **16 passed**；`test_asr_sensevoice.py` **8 passed**；`test_clip_media.py + test_asr_sensevoice.py + test_speech_index.py` **42 passed**。
- Study Agent：`tests/test_video_skill.py`、`test_video_read.py`、`test_video_frames.py`、`test_audio_read.py`、`test_media_cache_concurrency.py`、`test_media_resource_admission.py`、`test_research_visual_acceptance.py`、`test_research_video_timeline.py`、`test_read_budget.py`、`test_tool_gateway_read_codes.py`、`test_browse_read.py` → **124 passed**。
- Ruff（覆盖 `src/api/app.py`、`src/web/video_skill.py`、`src/web/video_read.py`、`src/web/video_frames.py`、`src/web/audio_read.py`、`src/tools/web_agent.py` 及相关测试）：All checks passed。
- 未运行 L3（本批为适配层/媒体执行/接口合同变更，没有持久化 schema、权限或生产授权切换），未产生付费调用。

### 剩余风险与下一片

1. Skill 仓库既有未提交改动与部署副本 5 个文件漂移仍需要负责人整理；启动诊断会明确报告缺失/不兼容，但不会自动同步。
2. 真实验收只覆盖一条公开视频的 30 秒窗口；建议再选一条带人工字幕的视频验证字幕优先路径与 YouTube 字幕路径（仍需无付费）。
3. 可选收口：把 `video_read._transcribe_media` 对 `asr_sensevoice.py` 的直接调用也封装进 `video_skill.py`，使所有 Skill 脚本调用只有单点适配入口。
4. 当前接口版本探测是启动 warning + 每次操作前显式失败，尚未加到 `/health` API；如运维需要可视诊断可后续增加。

## 第三批（2026-12-16 续二）：交付、ASR 单点、健康诊断与验收边界

### 远程合并、推送与 PR

- 远程 PR #858 已合并：`f2607d41d62c462756a0b70063fce207eb8ecf56`（合并进 `main`）。
- 远程 PR #859 先将 base 改为 `main` 后合并：`bed28b8d61c26698346262154e3126724ddb15ff`（合并进 `main`）。
- Skill 提交已推送到 `2002yy/z-skills` 的 `fork/main`：`6f02a45`、`ecc0782`；原有 11 个未提交修改和 5 个未跟踪文件仍留在本地工作区未提交。
- Study Agent 分支 `refactor/video-skill-media-execution-20261216` 已合入远程 `main` 的最新提交（merge commit 使用 `origin/main` = `bed28b8d`），推送并创建 PR **#860**：
  `https://github.com/2002yy/study-agent/pull/860`。CI 首次查询：run `49747704718`，head `ee2a0565`，进行中；后续提交会触发新的 exact-head CI。

### P1 ASR 单点适配入口

- `video_skill.asr_transcript()` 接管 `STUDY_AGENT_ASR_PYTHON` / `STUDY_AGENT_SENSEVOICE`、时间平移和错误返回；`video_read._transcribe_media` 只保留共享计算槽预算获取后转调该函数。
- 删除 `video_read._run`（已无直接 yt-dlp/FFmpeg/子进程执行）；`src` 中仍无直接媒体工具调用。
- `tests/test_media_resource_admission.py` 改为在 `video_skill.subprocess.run` 边界验证共享计算槽与异常释放；新增 ASR 运行时缺失显式错误测试。

### P2 `/health` 能力状态

- `HealthResponse` 新增 `video_skill` 字段；`/health` 返回脱敏后的
  `ok/interface/version/operations/missing_operations/error_code/error`，不包含本机脚本绝对路径。
- 前端 `HealthResponse` 类型同步扩展；后端新增测试验证字段与路径不泄露。

### P1 人工字幕 / YouTube / 语义验收尝试结果

- **YouTube 真实验收被网络阻塞**：统一适配层调用 `video_skill.metadata("https://www.youtube.com/watch?v=aircAruvnKk", timeout=40)` 返回 `video_timeout`；直接 `requests` 对 `www.youtube.com:443` 报 `ConnectTimeout`，本机无代理环境变量。未反复重试或绕过。
- **Bilibili 人工字幕被公开元数据边界阻塞**：抽样热门 30 条及 5 条搜索结果，公开 `x/player/v2` 均无 `subtitles`；本地 Skill 文档也记录 B 站公开发布没有独立字幕轨/需登录态或特定投稿。未使用 cookie、未绕过访问控制。
- **连续画面语义验收未执行**：本机未配置 `WEB_RESEARCH_LOCAL_VISION_URL/MODEL`，且本批没有新的付费模型调用授权。已写清验收场景、自主决策阈值、阻塞和授权要求，见
  `docs/research_quality/VIDEO_RESEARCH_SEMANTIC_ACCEPTANCE_20261216.md`；未将确定性替身测试冒充语义验收。

### P2 既有 5 个 Skill 漂移文件独立审查（不强同步）

逐字节比对规范副本与部署副本：
- `scripts/page_recall.py`、`tests/test_page_recall.py`、`tests/test_speech_index.py`、`tests/test_verify_clip.py`：
  规范化换行后内容一致，仅行尾差异（规范副本 CRLF、部署副本 LF）；不是功能漂移。
- `scripts/win_ocr.ps1`：真实内容漂移。部署副本比规范副本多约 73 行（新增 `-Pattern`、`-Structured` 字框输出等），规范副本较旧；不覆盖部署副本，留待 Skill 仓库负责人决定是否回写规范副本。
- 本批未修改或同步这 5 个文件；`sync_skills.py --check` 结论保持不变。

### #846 历史 PR 快速复审（未迁移）

- #846 = `integration/r63-search-benchmark-checkpoint`，8 个分支提交、12 个文件、相对 merge-base +976/-25；分支基于旧 main，已落后 main 155 个提交，不可直接合并。
- 其中提交 `6291e767`（R63P5a）与 `73a078c8`（R63P5b）修改 `src/web/tool_gateway.py`：增加独立的
  `_SEARCH_ADMISSION` 提供方全局/单提供方并发上限、browser lane 单槽位与忙时跳过、
  fast results 已满时提前取消浏览器 lane、`provider_busy`/`browser_lane_busy`/`fast_results_full`
  诊断。当前 main 没有这些符号/状态（`git grep` 无命中），说明**搜索并发优化的核心价值仍在**。
- 后续 R63P6a–d（benchmark 工具/文档/测试约 700+ 行）属于旧基准与活体资格评估资产，需按当前架构重新判断，不建议随并发修复整批迁移。
- 结论：不要机械解决 #846 全分支冲突；建议从当前 main 新建小分支，只抽取并适配 `6291e767` + `73a078c8` 的并发/诊断改动及对应测试，验证后单独交付。本批不改 #846。

### 本批补充验证

- 后端 + API 影响集：`test_video_skill`、`test_video_read`、`test_video_frames`、`test_audio_read`、`test_media_cache_concurrency`、`test_media_resource_admission`、`test_research_visual_acceptance`、`test_research_video_timeline`、`test_read_budget`、`test_tool_gateway_read_codes`、`test_browse_read`、`test_api`、`test_api_auth_required` → **176 passed**；Ruff 通过。
