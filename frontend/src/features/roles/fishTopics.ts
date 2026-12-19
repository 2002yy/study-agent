import { discussionTitle } from "../rag/discussion";
import type { DocumentReading } from "../reading/readingApi";

// Authored conversation starters, never presented as recent news or viewing history.
export const openers = [
  {
    topic: "游戏",
    subject: "速通玩家",
    mentions: /速通|急性子|慢性子|(?:省|快|就|才|差|这|那)三秒|练一整晚/,
    line: "为了快上三秒，能把同一个跳跃练一整晚。速通玩家到底算急性子，还是慢性子？",
    draft: "为了省三秒，速通玩家能练一整晚。你觉得他到底是急性子还是慢性子？",
  },
  {
    topic: "电影",
    subject: "恐怖片里的静音",
    mentions: /恐怖片|吓人|背景音|音乐一停|没声音|捂耳朵/,
    line: "恐怖片里最吓人的一刻，可能是背景音乐突然停了。耳朵比眼睛先跑出电影院。",
    draft: "恐怖片里，为什么音乐一停反而更吓人？用一个不剧透的例子聊聊。",
  },
  {
    topic: "摸鱼",
    subject: "摸鱼回本",
    mentions: /摸鱼|回本|三百天|300天|(?:每天|省|就|才|这|那)两秒|(?:花|这|那)十分钟/,
    line: "花十分钟写个脚本，每天省两秒。头三百天，都是在给那十分钟打工。",
    draft: "每天省两秒的脚本要写十分钟。除了省时间，还有什么理由值得写它？",
  },
  {
    topic: "游戏",
    subject: "舍不得用的药水",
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
