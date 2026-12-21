import { conciseTurn, visualHint } from "./visualGuidance";
import { CHAT_VISUAL_DESIGN } from "./chatVisualDesign";
import { INTERACTIVE_CONTEXT, type InteractiveCard } from "./interactiveRuntime";

export type AnswerCard =
  | InteractiveCard
  | { type: "memory_lab"; title: string; initialName: string; updatedName: string }
  | { type: "performance_lab"; title: string; pages: number; concurrency: number; readSeconds: number; summarySeconds: number }
  | { type: "evidence_lab"; title: string; mode: "simulation"; sources: ({ label: string; kind: "measurement"; aSeconds: number; bSeconds: number } | { label: string; kind: "opinion"; text: string })[] }
  | { type: "media"; title: string; kind: "audio" | "video"; src: string; cues: { seconds: number; label: string }[] }
  | { type: "image"; title: string; src: string; alt: string; caption?: string }
  | { type: "plot"; title: string; fn: "linear" | "quadratic" | "sine"; a: number; b: number }
  | { type: "chart"; title: string; view?: "bar" | "line"; unit?: string; comparison?: { current: string; baseline: string }; points: { label: string; value: number; baseline?: number }[] }
  | { type: "actions"; title: string; items: { label: string; prompt: string }[] }
  | { type: "map"; title: string; points: { label: string; lat: number; lon: number }[] };

const record = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown, max = 100): v is string => typeof v === "string" && !!v.trim() && v.length <= max;
const number = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && Math.abs(v) <= 1e12;
export function safeImageUrl(value: unknown): value is string {
  if (!text(value, 2048) || /[\x00-\x20\\]/.test(value)) return false;
  if (value.startsWith("/assets/") && !value.includes("..")) return true;
  try { const url = new URL(value); return url.protocol === "https:" && !url.username && !url.password; } catch { return false; }
}

/** A receipt link is rendered as a link only when it is a real, credential-free
 *  http(s) URL; anything else stays plain text. */
export function safeLinkUrl(value: unknown): string | null {
  if (!text(value, 2048) || /[\x00-\x20\\]/.test(value)) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    if (url.username || url.password) return null;
    return url.toString();
  } catch { return null; }
}

export function parseAnswerCard(raw: string): AnswerCard | null {
  if (raw.length > 96000) return null;
  try {
    const c: unknown = JSON.parse(raw);
    if (!record(c) || !text(c.title)) return null;
    // Copy recognized data only. The interactive document has its own opaque
    // sandbox; legacy components never interpret model-supplied markup or code.
    const title = c.title;
    if (c.type === "interactive" && text(c.id, 64) && /^[a-zA-Z0-9_-]+$/.test(c.id)
      && Number.isInteger(c.revision) && typeof c.revision === "number" && c.revision >= 1 && c.revision <= 999
      && text(c.summary, 1200) && text(c.html, 60000)) {
      if (c.capabilities !== undefined && (!Array.isArray(c.capabilities) || (c.capabilities.length !== 0 && (c.capabilities.length !== 1 || c.capabilities[0] !== "three")))) return null;
      return { type: "interactive", id: c.id, revision: c.revision, title, summary: c.summary, html: c.html,
        ...(!Array.isArray(c.capabilities) || c.capabilities.length === 0 ? {} : { capabilities: ["three"] }) };
    }
    if (raw.length > 24000) return null;
    if (c.type === "memory_lab" && text(c.initialName, 30) && text(c.updatedName, 30))
      return { type: "memory_lab", title, initialName: c.initialName, updatedName: c.updatedName };
    if (c.type === "performance_lab" && number(c.pages) && Number.isInteger(c.pages) && c.pages >= 1 && c.pages <= 40
      && number(c.concurrency) && Number.isInteger(c.concurrency) && c.concurrency >= 1 && c.concurrency <= 12
      && number(c.readSeconds) && c.readSeconds >= 1 && c.readSeconds <= 20
      && number(c.summarySeconds) && c.summarySeconds >= 0 && c.summarySeconds <= 30)
      return { type: "performance_lab", title, pages: c.pages, concurrency: c.concurrency, readSeconds: c.readSeconds, summarySeconds: c.summarySeconds };
    if (c.type === "evidence_lab" && c.mode === "simulation" && Array.isArray(c.sources) && c.sources.length >= 1 && c.sources.length <= 8
      && c.sources.every(p => record(p) && text(p.label, 100) && (p.kind === "opinion" ? text(p.text, 500)
        : p.kind === "measurement" && number(p.aSeconds) && p.aSeconds > 0 && number(p.bSeconds) && p.bSeconds > 0)))
      return { type: "evidence_lab", title, mode: "simulation", sources: c.sources.map(p => p.kind === "opinion"
        ? { kind: "opinion", label: p.label, text: p.text } : { kind: "measurement", label: p.label, aSeconds: p.aSeconds, bSeconds: p.bSeconds }) };
    if (c.type === "media" && (c.kind === "audio" || c.kind === "video")
      && safeImageUrl(c.src) && c.src.startsWith("https://")
      && Array.isArray(c.cues) && c.cues.length <= 12
      && c.cues.every(p => record(p) && text(p.label, 60) && number(p.seconds) && p.seconds >= 0 && p.seconds <= 86400)) {
      const path = new URL(c.src).pathname;
      if (!(c.kind === "audio" ? /\.(mp3|m4a|wav|ogg|opus)$/i : /\.(mp4|webm|ogv)$/i).test(path)) return null;
      return { type: "media", kind: c.kind, title, src: c.src, cues: c.cues.map(p => ({ seconds: p.seconds, label: p.label })) };
    }
    if (c.type === "image" && safeImageUrl(c.src) && text(c.alt, 300)
      && (c.caption === undefined || text(c.caption, 600))) return { type: "image", title, src: c.src, alt: c.alt, caption: c.caption };
    if (c.type === "plot" && ["linear", "quadratic", "sine"].includes(String(c.fn))
      && number(c.a) && Math.abs(c.a) <= 5 && number(c.b) && Math.abs(c.b) <= 10)
      return { type: "plot", title, fn: c.fn as "linear" | "quadratic" | "sine", a: c.a, b: c.b };
    if (c.type === "chart" && Array.isArray(c.points) && c.points.length >= 2 && c.points.length <= 40
      && (c.view === undefined || c.view === "bar" || c.view === "line")
      && (c.unit === undefined || text(c.unit, 20))
      && c.points.every(p => record(p) && text(p.label, 60) && number(p.value))) {
      const comparison = c.comparison;
      if (comparison !== undefined) {
        if (!record(comparison) || c.view !== "line" || !text(comparison.current, 24)
          || !text(comparison.baseline, 24) || comparison.current.trim() === comparison.baseline.trim()
          || !c.points.every(p => number(p.baseline))
          || new Set(c.points.map(p => p.label.trim())).size !== c.points.length) return null;
        return { type: "chart", title, view: "line", unit: c.unit,
          comparison: { current: comparison.current, baseline: comparison.baseline },
          points: c.points.map(p => ({ label: p.label, value: p.value, baseline: p.baseline })) };
      }
      if (c.points.some(p => p.baseline !== undefined)) return null;
      return { type: "chart", title, view: c.view, unit: c.unit, points: c.points.map(p => ({ label: p.label, value: p.value })) };
    }
    if (c.type === "actions" && Array.isArray(c.items) && c.items.length >= 1 && c.items.length <= 4
      && c.items.every(p => record(p) && text(p.label, 40) && text(p.prompt, 600)))
      return { type: "actions", title, items: c.items.map(p => ({ label: p.label, prompt: p.prompt })) };
    if (c.type === "map" && Array.isArray(c.points) && c.points.length >= 1 && c.points.length <= 12
      && c.points.every(p => record(p) && text(p.label, 60) && number(p.lat) && Math.abs(p.lat) <= 85
        && number(p.lon) && Math.abs(p.lon) <= 180))
      return { type: "map", title, points: c.points.map(p => ({ label: p.label, lat: p.lat, lon: p.lon })) };
  } catch { /* Incomplete or unsupported data remains ordinary readable Markdown. */ }
  return null;
}

export type AnswerPart = { kind: "markdown"; content: string; key: number }
  | { kind: "card"; card: AnswerCard; key: number } | { kind: "pending"; key: number }
  | { kind: "incomplete"; content: string; key: number }
  | { kind: "html-source"; content: string; source: string; key: number };

export function splitAnswerContent(content: string, streaming = false): AnswerPart[] {
  const parts: AnswerPart[] = [];
  const lines = content.split(/\r?\n/);
  let start = 0;
  let cards = 0;
  for (let i = 0; i < lines.length; i++) {
    const open = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(lines[i]);
    if (!open) continue;
    const marker = open[1];
    const ui = open[2].trim() === "study-ui";
    let end = i + 1;
    while (end < lines.length && !new RegExp(`^ {0,3}${marker[0]}{${marker.length},}\\s*$`).test(lines[end])) end++;
    const raw = lines.slice(i + 1, end).join("\n");
    if (!ui) {
      // A standalone HTML document is still source, never an executable card.
      // Keep snippets and nested Markdown examples on the ordinary code path.
      if (!streaming && open[2].trim().toLowerCase() === "html"
        && /^\s*(?:<!doctype\s+html\b[^>]*>\s*)?<html(?:\s|>)/i.test(raw)) {
        if (i > start) parts.push({ kind: "markdown", content: lines.slice(start, i).join("\n"), key: start });
        parts.push({ kind: "html-source", source: raw, content: lines.slice(i, Math.min(end + 1, lines.length)).join("\n"), key: i });
        start = Math.min(end + 1, lines.length);
      }
      i = end;
      continue;
    }
    const unfinishedApp = cards < 4 && !streaming && /"type"\s*:\s*"interactive"/.test(raw) && (end === lines.length || !parseAnswerCard(raw));
    if (unfinishedApp) {
      if (i > start) parts.push({ kind: "markdown", content: lines.slice(start, i).join("\n"), key: start });
      parts.push({ kind: "incomplete", content: raw, key: i });
      cards++;
      start = Math.min(end + 1, lines.length);
      i = end;
      continue;
    }
    if (end === lines.length && !streaming) break;
    const card = end < lines.length && cards < 4 ? parseAnswerCard(raw) : null;
    if (card || end === lines.length) {
      if (i > start) parts.push({ kind: "markdown", content: lines.slice(start, i).join("\n"), key: start });
      // Executable documents wait for the final server-validated answer.
      const pendingDocument = streaming && card?.type === "interactive";
      parts.push(card && !pendingDocument ? { kind: "card", card, key: i } : { kind: "pending", key: i });
      if (card) cards++;
      start = Math.min(end + 1, lines.length);
    }
    i = end;
  }
  if (start < lines.length) parts.push({ kind: "markdown", content: lines.slice(start).join("\n"), key: start });
  return parts;
}

export const ANSWER_UI_CONTEXT = `【回答中的学习交互组件 v1；仅本轮界面能力，不是学习事实】
先判断用户读完要做什么。遵守本轮的格式要求，尤其是“只用文字”。不输出选择过程。先回答问题，再按需要提供一个能帮助下一步操作的载体。
• 要结论、解释、单个数值或直接改代码时，直接给短文、结果或代码。追问只改一处时，沿用前文条件，说明变化，不重放整套组件。
• 要辨认实物、按钮或游戏动作时，优先给能核对的原图或带时间点的画面。若只有字幕，说明没看到什么。画示意图只能解释关系，不能冒充实拍。
• 要比较地点方位时，用同一张地图列出可核实的地点。问交通、可达性或最短路线时另核对道路和时间。只有地点名称时按顺序给文字，禁止猜坐标。
• 只查一个价格给数字；查各档价格用表；看命中率如何影响费用用有序折线图，让用户选点追问。改变假设需要重算时更新数列及结论。
• 用户要自己试参数、观察变化或逐步调试时才做模拟器。能用预设图表就不写脚本。需要代码模拟时，先完成最小能运行的输入→计算→反馈，提供重置与边界值。缺少工具时点明哪一步无法完成以及需要哪种工具，不编造已运行或已下载。
图片和示意图放在对应解释段之后。需要看外观时使用有来源的 Markdown 图片并附原文链接。解释结构或流程可用 svg 围栏，写一个含 viewBox 和 title 的静态 SVG，只用基本形状、路径与文字，属性直接写在元素上，不用样式表、脚本、外链或引用。只在有帮助时绘图。用短标签，窄屏放不下的解释移到图下。用户明确要 HTML 源码时用 html 围栏，想直接操作时用下述 interactive。
优先给出简洁文字，只有确实帮助理解时才添加组件。遵守当前教学策略、引用与证据发布约束；不要输出内部思维链，不要宣称尚未核验的事实。正文继续使用 Markdown，组件放在独立的 study-ui fenced JSON 代码块中，每块仅一个对象，完整关闭后即可显示。最多4块。支持以下格式：
{"type":"plot","title":"探索函数","fn":"quadratic","a":1,"b":0}：fn只能linear/quadratic/sine，分别y=a*x+b、y=a*x*x+b、y=a*sin(x)+b；a在[-5,5]、b在[-10,10]，x固定[-5,5]，控件可调a/b。适合说明，不是实测数据。
{"type":"chart","title":"示意：两种方案的耗时","view":"bar","unit":"秒","points":[{"label":"方案甲","value":2},{"label":"方案乙","value":3}]}：2到40项；view可选bar/line，省略默认bar；unit可选，最多20字。只用有依据的数据；示例必须在标题和正文标注。原有引用写在相邻正文中。
{"type":"image","title":"示意图","src":"https://...","alt":"图像描述","caption":"来源与说明"}：仅用已知可访问的真实图片URL或/assets/路径，不编造URL、不使用代码或data URL。
{"type":"actions","title":"继续探索","items":[{"label":"练习一下","prompt":"给我一道相关练习题"}]}：1到4个按钮，仅将问题放入输入框由用户决定发送，不执行外部操作。
追问修改假设或对比两条有序趋势时，若两组数值均有依据且横轴、单位一致，优先同图显示并在正文点明关键差额。标题简短，不重复整张表。格式示例：
{"type":"chart","title":"示意：调整前后耗时","view":"line","unit":"秒","comparison":{"current":"调整后","baseline":"原方案"},"points":[{"label":"一月","value":3,"baseline":4},{"label":"二月","value":2,"baseline":3}]}。两名称须不同且各限24字，横轴标签唯一。每点必须含同口径原值 baseline，缺失时只给已知数据，禁止猜测或补零。
需要听原话、音色或观察连续动作时，用已核实的 HTTPS 媒体文件直链，禁止猜链接或时间。格式示例 {"type":"media","title":"采访片段","kind":"audio","src":"https://example.org/interview.mp3","cues":[{"seconds":12,"label":"主持人提问"}]}。audio 支持 mp3/m4a/wav/ogg/opus，video 支持 mp4/webm/ogv。cues 最多12条，无时间依据用空数组。B站等网页只给原链接和已核实的时间点。能播放不代表已分析。
{"type":"map","title":"地点","points":[{"label":"地点名","lat":30,"lon":120}]}：只用有依据的坐标，lat在[-85,85]、lon在[-180,180]；地点选择可打开OpenStreetMap底图，没有坐标时改用文字。
还支持同一状态驱动的小型实验应用：
{"type":"memory_lab","title":"Java引用实验","initialName":"甲","updatedName":"乙"}：操作引用与对象，可连续执行修改属性/重新赋值/置空/重置。仅概念模拟，不执行Java。
{"type":"performance_lab","title":"研究性能实验","pages":8,"concurrency":3,"readSeconds":4,"summarySeconds":6}：本地模拟读数量/并发/耗时，pages整数1-40、concurrency整数1-12、readSeconds 1-20、summarySeconds 0-30；必须说明等时长、无开销等假设，不能称为真实压测。
{"type":"evidence_lab","title":"证据审查实验","mode":"simulation","sources":[{"label":"编码任务","kind":"measurement","aSeconds":1.4,"bSeconds":2},{"label":"检索任务","kind":"measurement","aSeconds":2.6,"bSeconds":2.1},{"label":"主观评论","kind":"opinion","text":"感觉A更快"}]}：检验“A在所有任务都比B快”的逻辑，只接受明确simulation教学数据，勾选后实时区分有限支持/反例/观点；不得用此控件表示真实研究已通过。
以上预设组件只接受对应数据。更自由的交互使用下述interactive格式；任何组件都不能调用外部操作。现有文本回答始终可用。
${INTERACTIVE_CONTEXT}`;

export function packAnswerUiContext(instruction: string, lesson: string, question = ""): string {
  // Preserve the history capability marker even when no generation recipe is needed.
  const brief = conciseTurn(question);
  const guidance = brief ? ["【自由交互界面 v1】", brief] : [ANSWER_UI_CONTEXT, CHAT_VISUAL_DESIGN];
  const base = [...guidance, lesson.trim()].filter(Boolean).join("\n\n");
  const hint = brief ? "" : visualHint(question);
  // Never cut a reference snippet in half or push existing lesson state out of the envelope.
  const enriched = hint ? base + "\n\n" + hint : base;
  return "__STUDY_AGENT_TURN_CONTEXT_V1__" + JSON.stringify({
    conversation_instruction: instruction,
    turn_context: enriched.length <= 12000 ? enriched : base,
  });
}

export function answerCopyText(content: string): string {
  return splitAnswerContent(content).map(part => {
    if (part.kind === "markdown" || part.kind === "html-source") return part.content.trimEnd();
    if (part.kind === "pending") return "";
    if (part.kind === "incomplete") return "交互内容未完整生成，可请求生成完整版本。";
    const c = part.card;
    const detail = c.type === "interactive" ? `${c.summary}\n交互界面 ${c.id} · 版本 ${c.revision}（当前操作状态可通过界面内的继续问按钮附带）。`
      : c.type === "memory_lab" ? `Java概念实验：初始 a、b 指向 name=${c.initialName} 的同一对象；修改值=${c.updatedName}。`
      : c.type === "performance_lab" ? `模拟参数：${c.pages}页，并发${c.concurrency}，每页${c.readSeconds}秒，总结${c.summarySeconds}秒。不是实测。`
      : c.type === "evidence_lab" ? `虚构证据实验：${c.sources.map(p => p.label).join("、")}；本地选择不改变正式研究结论。`
      : c.type === "chart" ? chartRows(c).join("\n")
      : c.type === "media" ? [c.src, ...c.cues.map(p => `${p.seconds} 秒 · ${p.label}`)].join("\n")
      : c.type === "image" ? [c.alt, c.caption, c.src].filter(Boolean).join("\n")
      : c.type === "map" ? c.points.map(p => `${p.label}：${p.lat}°, ${p.lon}°`).join("\n")
      : c.type === "actions" ? c.items.map(p => `${p.label}：${p.prompt}`).join("\n")
      : `y = ${c.a}${c.fn === "quadratic" ? "x²" : c.fn === "sine" ? "sin(x)" : "x"} + (${c.b})（数学示意，可调参数）`;
    return `${c.title}\n${detail}`;
  }).join("\n\n").trim();
}

export type ChartCard = Extract<AnswerCard, { type: "chart" }>;

export function chartDelta(value: number, baseline: number) {
  const delta = Number((value - baseline).toPrecision(12));
  return delta > 0 ? "+" + delta : String(delta);
}

export function chartRows(card: ChartCard) {
  const unit = card.unit ? " " + card.unit : "";
  const names = card.comparison;
  return card.points.map(p => names && p.baseline !== undefined
    ? `${p.label}：${names.current} ${p.value}${unit}，${names.baseline} ${p.baseline}${unit}，差额 ${chartDelta(p.value, p.baseline)}${unit}`
    : `${p.label}：${p.value}${unit}`);
}
