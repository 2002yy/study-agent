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
