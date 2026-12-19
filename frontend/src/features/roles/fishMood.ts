import type { ChatMessage, ChatResearchProgress } from "../../types";

export const fishExpressions = [
  { id: "proud", label: "得意", line: "灯是你关的。嘿，这回算我猜中了。" },
  { id: "sheepish", label: "心虚", line: "啊，我把起售日当成发货日了。哪天寄还没写。" },
  { id: "studying", label: "认真研究", line: "等一下，两张表的单位好像不一样。" },
  { id: "discovery", label: "发现新鲜事", line: "咦，镜子里的猫先回头了。" },
] as const;
export type FishMood = typeof fishExpressions[number]["id"];

// A playful question sets the context. The answer still needs an observation
// of its own. "咦" alone also introduces everyday questions and bad news.
function showsDiscovery(question: string, opening: string): boolean {
  const uncertain = /[？?]|没看清|看不清|不确定|[未没]核实|无法确认|可能|也许|猜测|大概|应该是|似乎|还以为|我记错/;
  if (uncertain.test(opening)) return false;
  const badNews = /出错|报错|失败|不对|丢了|没了|损坏|走失|事故|出事|受伤|去世|生病|难过|失业|噩耗/;
  if (badNews.test(question) || badNews.test(opening)) return false;
  if (/^(?:有人说|他说|她说|原话|据说|听说)/.test(opening)) return false;

  const explicit = /^(?:我(?:刚刚?|还)?发现了?一?个(?:有趣|好玩|意外|不起眼)的细节|有个细节(?:特别|很|挺)有意思|最妙的是|有意思的是)/;
  if (explicit.test(opening)) return true;
  const playful = /有趣|好玩|好笑|有意思|笑点|这个梗|反差|彩蛋|发现.{0,4}(?:细节|什么)/.test(question);
  if (!playful && !/^咦[，,]/.test(opening)) return false;
  return /对调|互换|颠倒|反过来|反倒|居然|竟然|原来(?!如此|是这样)|抢先|先[^，。]{1,8}了|藏在/.test(opening);
}

// Only decorate the displayed answer. Never classify a partial sentence as a reaction.
export function fishMoodFor(
  message: ChatMessage, active: boolean, progress?: ChatResearchProgress | null, question = "",
): FishMood | undefined {
  if (message.role !== "assistant" || message.transient || message.cancelNotice ||
      (message.turnStatus && !["streaming", "completed"].includes(message.turnStatus)) ||
      progress?.error || (progress && ["failed", "partial", "cancelled"].includes(progress.status))) return;
  if (active && message.turnStatus !== "completed") {
    if (progress?.status === "running" && ["searching", "assessing", "reading", "synthesizing", "gating"].includes(progress.stage)) {
      return "studying";
    }
    return;
  }
  if (message.turnStatus === "streaming") return;
  // Ignore quoted speech, writing on someone's behalf, and requests to stay serious.
  if (/照抄|原样输出|翻译|代写|帮我写|替我回|只输出|(?:别|不要|不许).{0,4}(?:开玩笑|闹|搞笑|卖萌)|严肃一点|数据丢失|没做备份|别飘|别.{0,4}邀功/.test(question)) return;
  const opening = message.content.trimStart().slice(0, 120).split("\n", 1)[0].replace(/\*\*/g, "");
  if (/^[>#'"“‘「『\x60]/.test(opening) || /示例|台词|误删|数据丢失|无法恢复|还没解决|仍然失败/.test(opening)) return;
  const [first, second] = opening.split(/[。！!]+/, 2);
  if (/[？?]/.test(first)) return;

  // Keep the speaker explicit. A user's mistake doesn't belong to the fish.
  const subject = first.replace(/^(?:抱歉|啊|哦|噢|哎呀|行|嗯)[，,—…\s]+/, "").replace(/^(?:那|这次|这回)?是?我/, "我");
  const admission = /^我(?:刚才|刚刚|之前|上次)?(?:把[^，。]{1,16})?(?:看岔|弄错|搞错|看反|说反|说错|算错|读错|记错|写错|看错)了(?:$|[，,、…：:—\s])/;
  const mixup = /^我(?:刚才|刚刚)?把[^，。]{1,15}(?:看成|误读成|当成|认成|听成)(?:了[^，。]{1,14}|[^，。]{1,14}了)(?:$|[，,])/;
  // “当成” can also mean treating a person as a friend or using an object as a tool.
  const intentional = /把(?:你|他|她|我们|自己)当成|(?:用|做|处理)了/;
  if (admission.test(subject) || /^(?:看岔|看反)了[，,]是我/.test(subject) ||
      (mixup.test(subject) && !intentional.test(subject))) return "sheepish";

  if (/^(?:太好了[，,]|漂亮[，,])?(?:终于)?(?:跑通|搞定|过关|做对|解决|通过)了$/.test(first)) return "proud";
  // The fish often gives the user credit first and takes a small bow in the next sentence.
  const credit = /^(?:嘿[，,]|行[，,])?(?:这回|这次|这波|那)?(?:算我(?:猜中|猜对|摸鱼摸对)|我(?:还真|可|又)?猜(?:中|对)|半分算我的)(?:了|吧)?(?:$|[，,、…—\s]|在)/;
  if (credit.test(first) || (second && !/[？?“”「」"‘’]/.test(first + second) && credit.test(second.trimStart())) ||
      /^(?!你|他|她)[^，。]{1,16}猜中了[，,]得意一下$/.test(first)) return "proud";
  if (showsDiscovery(question, opening)) return "discovery";
}
