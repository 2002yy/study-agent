import type { EvidenceKnowledgeDocument } from "../rag/evidenceEligibilityApi";
import { discussionTitle } from "../rag/discussion";
import type { DocumentReading } from "../reading/readingApi";

// Authored conversation starters, never presented as recent news or viewing history.
export const openers = [
  {
    topic: "游戏",
    related: /游戏|速通|关卡|跑酷|跳跃|攻略|通关|蔚蓝/,
    subject: "速通玩家",
    premise: "为了快三秒练一整晚",
    anchor: /三秒|3\s*秒/,
    followUp: /练了|快了|省了|这一跳/,
    mentions: /速通|急性子|慢性子|(?:省|快|就|才|差|这|那)三秒|练一整晚/,
    line: "为了快上三秒，能把同一个跳跃练一整晚。速通玩家到底算急性子，还是慢性子？",
    draft: "为了省三秒，速通玩家能练一整晚。你觉得他到底是急性子还是慢性子？",
  },
  {
    topic: "电影",
    related: /电影|影评|镜头|配乐|音效|恐怖片|悬疑片|剧情|结局/,
    subject: "恐怖片里的静音",
    premise: "恐怖片里突然停下的音乐",
    anchor: /恐怖片|音乐|静音/,
    followUp: /捂耳|安静|静下来|突然停|声音/,
    mentions: /恐怖片|吓人|背景音|音乐一停|没声音|捂耳朵/,
    line: "恐怖片里最吓人的一刻，可能是背景音乐突然停了。耳朵比眼睛先跑出电影院。",
    draft: "恐怖片里，为什么音乐一停反而更吓人？用一个不剧透的例子聊聊。",
  },
  {
    topic: "摸鱼",
    related: /脚本|省时|自动化|效率|摸鱼/,
    subject: "摸鱼回本",
    premise: "脚本每天省两秒",
    anchor: /(?:每[天日]|一天|省).{0,6}(?:两|二|2)\s*秒/,
    followUp: /(?:我|其实|花了|用了|写了|要|得).{0,8}(?:小时|分钟|秒钟|天才)|多久|划算/,
    mentions: /摸鱼|回本|三百天|300天|(?:每天|省|就|才|这|那)两秒|(?:花|这|那)十分钟/,
    line: "花十分钟写个脚本，每天省两秒。头三百天，都是在给那十分钟打工。",
    draft: "每天省两秒的脚本要写十分钟。除了省时间，还有什么理由值得写它？",
  },
  {
    topic: "游戏",
    related: /游戏|背包|道具|消耗品|攻略|通关|关卡/,
    subject: "舍不得用的药水",
    premise: "背包里舍不得用的药水",
    anchor: /药水|药瓶/,
    followUp: /没用|不舍得|留着|留到|没喝|舍得喝/,
    mentions: /药水|舍不得用|通关|隐藏关|隐藏首领|boss|下一关/i,
    line: "背包里最珍贵的药水，往往能原封不动地陪人看完制作人员名单。",
    draft: "为什么玩游戏时，总舍不得用最好的药水，直到通关还留着？",
  },
];

// A first reply may refer to a visible starter. Keep unrelated questions independent.
export function repliesToOpener(text: string, index: number): boolean {
  const opener = openers[index];
  const reply = text.trim();
  if (!opener || !reply || reply === opener.draft || reply.length > 64 || /[\r\n]/.test(reply)) return false;
  if (/换个|换一|别聊|不聊|说正事|帮我|工作|写个|代码|编程|调试|报错|搜索|查一下|查查|联网|翻译|资料|文件|https?:/i.test(reply)) return false;
  if (opener.mentions.test(reply)) return true;
  const reaction = reply.replace(/[\s，,。.!！?？～~…、]/g, "");
  const rest = reaction.replace(/^(?:哈|😂|🤣)+/u, "");
  if (reaction && !rest) return true;
  const response = /^(?:笑死我?了?|确实|嗯+|对+|是啊|是的|有道理|好像是|还真是|我也(?:是|这样)|我就是(?:这样|这种人)?|我也是这样|真的|有意思|好吧|不一定)(?:呀|啊|吧|呢|嘛|诶|啦)*$/;
  return response.test(rest) || /^(?:然后呢|后来呢|为什么|为啥|怎么说|继续|真的假的|还有呢|展开讲讲|说来听听|你觉得呢|那你呢)$/.test(rest);
}

// A local suggestion only. Never turn a guess into transmitted context.
export function suggestPremise(index: number, history: string[], draft: string) {
  const opener = openers[index];
  if (!opener || history.length < 2 || history.length > 6 || history.length % 2) return false;
  if (history.some(text => opener.anchor.test(text)) || opener.anchor.test(draft)) return false;
  const continues = (text: string) => repliesToOpener(text, index) ||
    (text.length <= 40 && !/[\r\n]|https?:|换个|不聊|说正事|帮我|写个|代码|搜索|查一下|联网|翻译|文件/.test(text)
      && opener.followUp.test(text));
  return continues(draft) && history.every((text, i) => i % 2 === 1 || continues(text));
}

export function fishPassages(doc: DocumentReading) {
  const note = doc.scope === "knowledge" && discussionTitle(doc.title);
  let section = "";
  return doc.text.split(/\r?\n/).flatMap((raw, index) => {
    const line = doc.start_line + index;
    if (line > doc.end_line) return [];
    if (raw.startsWith("## ")) section = raw.slice(3).trim();
    // A saved discussion also contains assistant prose and URLs. Never
    // attribute those to the reader, including in a later, partial window.
    if (note && (!["我的批注", "我的提问"].includes(section) || !raw.startsWith("> "))) return [];
    const text = (note ? raw.slice(2) : raw).trim();
    if (text.length < 6 || text.length > 120 || !/[\p{L}]/u.test(text)
      || /^(?:#|[>|{]|!\[)|https?:\/\/|[\u202a-\u202e\u2066-\u2069]/iu.test(text)) return [];
    const score = (note && section === "我的批注" ? 10 : 0)
      + (/[？?]|但是|却|反而|直到|只有|不过|然而/.test(text) ? 3 : 0)
      + (/\d/.test(text) ? 2 : 0);
    return [{ text, line, score, label: note ? section : "正文摘录" }];
  }).sort((a, b) => b.score - a.score || a.line - b.line);
}

// Rank titles only after the reader asks. Never infer a profile from other files.
export function discussionChoices(documents: EvidenceKnowledgeDocument[], openerIndex: number) {
  const opener = openers[openerIndex];
  return documents.flatMap(doc => {
    const title = discussionTitle(doc.title)?.replace(/^讨论摘记 · /, "");
    if (!title || doc.evidence_status !== "active" || !doc.chunks ||
        !doc.document_id || !doc.revision_id || !doc.source_path) return [];
    const score = opener.mentions.test(title) ? 2 : opener.related.test(title) ? 1 : 0;
    return [{doc, title, score}];
  }).sort((a, b) => b.score - a.score);
}

// Each prompt is a new question, never a claim about what the user did or likes.
// Only the explicitly selected line supplies the premise, not the old answer.
export function discussionHook(pick: ReturnType<typeof fishPassages>[number]): {
  aside?: string; question: string; mood: "proud" | "discovery" | "studying";
} | undefined {
  const {text, label} = pick;
  if (label !== "我的批注" && label !== "我的提问") return;
  const count = text.match(/(?:^|[^零一二两三四五六七八九十百千万亿\d.,，．-])([零一二两三四五六七八九十百千万亿\d]{1,12}个数)/)?.[1];
  if (count && /猜数|二分查找/.test(text)) {
    return { aside: `我偷偷把这${count}翻了一倍。`, question: "用二分查找，最坏情况下要多猜几次？", mood: "proud" };
  }
  if (/药水|血瓶|回复药/.test(text) && /舍不得|囤|通关|背包|留到|攒/.test(text)) {
    return { aside: "我给药水加了行小字，过了这关就失效。", question: "你会立刻喝掉，还是留到最后一滴血？", mood: "proud" };
  }
  if (/恐怖片|惊悚片|悬疑片/.test(text) && /音乐|声音|静音|音效|配乐/.test(text)) {
    return { aside: "门慢慢开了。", question: "你觉得哪版更吓人，门轴吱呀一声，还是连门轴都没响？", mood: "discovery" };
  }
  if (/速通|跑酷/.test(text) && /跳/.test(text)) {
    return { question: "假如计时器坏了，那一下跳得比昨天漂亮，你还会再跑一遍吗？", mood: "discovery" };
  }
  if (/脚本|自动化/.test(text) && /省时|省下|省了|秒|分钟|回本/.test(text)) {
    return { question: "要是省下的时间还不够修一次脚本，光凭以后不用惦记这件事，值不值？", mood: "studying" };
  }
  if (/二分查找/.test(text) && /复杂度|减半|对数/.test(text)) {
    return { aside: "我把猜数范围从一百放大到一百万。", question: "先别套公式，你觉得猜的次数会涨多少？", mood: "discovery" };
  }
}
