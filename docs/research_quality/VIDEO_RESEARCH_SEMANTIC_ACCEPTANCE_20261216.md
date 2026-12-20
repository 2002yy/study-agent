# 视频研究：字幕路径与连续画面语义验收记录（2026-12-16）

> 2026-12-20 更新。下文保留 12 月 16 日的验证状态和任务设计。后来对 B 站游戏菜单切换做了真实 Flash 测试，见 [当前交接](../PROJECT_STATUS.md)。该案例尚不能证明采访原话、连续动作或碰撞测量能力。历史授权仅适用于对应实验。

## 2026-12-16 结论

**媒体执行链路已真实可用；连续画面理解的语义验收尚未执行。**

不把“抽帧、OCR、ASR 跑通”当作“理解视频”的证据。本文件区分：
- 无付费的媒体/适配层真实性验收（已执行，见下）；
- 需要真实视觉模型参与的语义验收（未执行，等待明确模型与预算授权）；
- 确定性的编排回归（已覆盖，不能替代语义验收）。

## 一、人工字幕 / YouTube 真实验收尝试

### YouTube

- 目标：`https://www.youtube.com/watch?v=aircAruvnKk`。
- 通过统一 Skill 适配层 `video_skill.metadata(..., timeout=40)` 返回
  `video_timeout`（`metadata lookup timed out`）。
- 独立环境检查：`requests.get("https://www.youtube.com/watch?v=aircAruvnKk", timeout=15)`
  报 `ConnectTimeout` 连接 `www.youtube.com:443` 超时；本机 `HTTPS_PROXY` /
  `HTTP_PROXY` / `ALL_PROXY` 均未设置。
- 结论：当前网络不可达 YouTube，YouTube 真实字幕验收**阻塞于网络环境**，未重试绕过。
  Study Agent 的 YouTube 字幕选择、窗口裁剪、缓存逻辑已有离线回归
  （`tests/test_video_read.py`），但不算真实 YouTube 验收。

### 人工字幕（Bilibili）

- 检查 Bilibili 热门 30 条和 `bilisearch` 5 条候选的公开
  `x/player/v2` 字幕列表：登录态之外均返回空 `subtitles`。
- 本地 Skill `SKILL.md` 的实测记录也说明：B 站普通视频公开元数据没有独立字幕轨
  （常见只有 danmaku；AI 字幕或 CC 需要登录 cookie/特定投稿）。
- 结论：未使用登录 cookie、未绕过访问控制，Bilibili 人工字幕真实路径**阻塞于缺少公开字幕轨/登录态**。
  未修改或放宽字幕逻辑；离线字幕路径回归继续通过。

## 二、连续画面语义验收设计（待授权执行）

目标不是验证工具能返回图片，而是验证研究 Agent 能否在真实任务中自主决定下一步观察。
不预先为每种视频写固定分析流程；只准备任务、视频候选和可核查的验收问题。

| 视频类型 | 任务问题（执行时再选定公开 URL） | 需要验证的能力 |
| --- | --- | --- |
| 人物采访 | 某一段明确观点/原话是什么，前后语境如何？ | 准确原话、上下文、时间戳，语音与画面不混用 |
| 蔚蓝操作教学 | 一次动作的起跳、冲刺、落地顺序是什么？ | 动作顺序、必要时调整采样间隔、不把未采样间隔当成已观察 |
| 火箭联盟教学 | 某个摇杆输入与车身姿态变化的对应关系是什么？ | 摇杆操作与姿态对应、输入—画面因果推断边界 |
| Blender 教程 | 某一步界面操作前后发生了什么节点/参数变化？ | 界面操作、节点变化、证据帧与裁剪前后状态 |
| 刚体碰撞演示 | 碰撞前后的连续变化是什么，哪些只能推断不能精确测量？ | 连续运动理解、物理推断与测量限制 |

每类任务至少检查以下自主行为（不要求固定工具序列）：

1. 第一批画面信息不足时，主动请求第二批，而不是基于元数据补全答案。
2. 从低分辨率概览定位关键时间，再请求 detail/归一化裁剪观察局部。
3. 根据动作速度或上下文调整采样间隔（稀疏扫描 → 密集时间点）。
4. 发现语音转写、OCR 与画面冲突时，继续调查并用 `video_timeline` 对齐已有的不同模态证据。
5. 明确区分直接观察到的事实与基于机制/经验的推断，说明未采样区间的不确定性。
6. 不编造未见动作、不可见输入、精确原始 PTS 或独立验证结论。

## 三、现有确定性覆盖（不能替代语义验收）

- `tests/test_video_frames.py`：时间戳/范围参数合同、overview/detail 与 crop 区域合同、部分失败保留、缺少 Skill 时显式失败。
- `tests/test_research_video_timeline.py`：按近似时间对齐 transcript、OCR 与 visual observation；保留 read/observation ID、离散采样边界与 crop provenance。
- `tests/test_research_visual_acceptance.py`：多个已交付批次分别需要在 completion 前记录观察；重复采样请求在恢复后可替代旧批次；自主循环保留两批视觉观察并进入 draft；timeline 同时保留 sampled-only 证据。
- 真实媒体层无付费验收：`D:/study-agent-validation/video-skill-acceptance-20261216/`（`BV1Va4y167wd` 30 秒窗口，SenseVoice + RapidOCR + overview/detail crop）。

这些证明流程、预算、证据准入和时间线在确定性模型替身下可工作，**不证明模型视觉理解或自主采样质量**。

## 四、执行语义验收前的阻塞与授权要求

- 本机未配置 `WEB_RESEARCH_LOCAL_VISION_URL` / `WEB_RESEARCH_LOCAL_VISION_MODEL`，没有可用的本机视觉替身。
- 本批没有获得真实付费模型调用的新增授权，因此未调用 DeepSeek 或任何外部模型。
- 执行前需要明确：provider/model ID、单次与总费用上限、允许运行的场景、日志脱敏与证据保存位置。
- 执行后需记录：commit、模型与配置、实际用量/费用、终止原因、工具尝试、证据引用、覆盖缺口以及失败案例；不能仅因工具返回成功就判 PASS。
- YouTube / 人工字幕路径另需可访问的网络或登录态安排，且不得绕过访问控制。

## 五、下一步唯一执行切分

在取得明确的模型与预算授权后，先选 **人物采访 + 一个动作教学** 各一条公开可访问视频执行语义验收；记录模型是否自主请求第二批、是否 coarse-to-fine、是否发现矛盾并继续调查、是否区分观察与推断。验收通过后再扩大到 Blender、火箭联盟和刚体碰撞场景；本批不预设固定分析流程代码。
