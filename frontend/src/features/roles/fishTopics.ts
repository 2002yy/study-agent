import { discussionTitle } from "../rag/discussion";
import type { DocumentReading } from "../reading/readingApi";

// Authored conversation starters, never presented as recent news or viewing history.
export const openers = [
  {
    topic: "游戏",
    line: "为了快上三秒，能把同一个跳跃练一整晚。速通玩家到底算急性子，还是慢性子？",
    draft: "为了省三秒，速通玩家能练一整晚。你觉得他到底是急性子还是慢性子？",
  },
  {
    topic: "电影",
    line: "恐怖片里最吓人的一刻，可能是背景音乐突然停了。耳朵比眼睛先跑出电影院。",
    draft: "恐怖片里，为什么音乐一停反而更吓人？用一个不剧透的例子聊聊。",
  },
  {
    topic: "摸鱼",
    line: "假如我花十分钟写个脚本，替自己省下每天两秒钟，得坚持摸鱼三百天才能回本。",
    draft: "每天省两秒的脚本要写十分钟。除了省时间，还有什么理由值得写它？",
  },
  {
    topic: "游戏",
    line: "背包里最珍贵的药水，往往能原封不动地陪人看完制作人员名单。",
    draft: "为什么玩游戏时，总舍不得用最好的药水，直到通关还留着？",
  },
];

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
