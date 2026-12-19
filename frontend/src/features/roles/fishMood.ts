import type { ChatMessage, ChatResearchProgress } from "../../types";

export const fishExpressions = [
  { id: "proud", label: "得意", line: "终于跑通了！这碗白饭我可没白吃。" },
  { id: "sheepish", label: "心虚", line: "我看岔了，那个按钮写的是预约，还不能下载。" },
  { id: "studying", label: "认真研究", line: "等一下，两张表的单位好像不一样。" },
  { id: "discovery", label: "发现新鲜事", line: "有个细节很有意思，镜子里的猫先回头了。" },
] as const;
export type FishMood = typeof fishExpressions[number]["id"];

// Only decorate the displayed answer. Never classify a partial sentence as a reaction.
export function fishMoodFor(
  message: ChatMessage, active: boolean, progress?: ChatResearchProgress | null,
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
  const start = message.content.slice(0, 80).trimStart();
  const first = start.split(/[。！!\n]/, 1)[0].replace(/\*\*/g, "");
  if (/[？?]/.test(first)) return;
  if (/^(?:抱歉[，,]|啊[，,]|这次是)?我(?:刚才|刚刚|之前|上次)?(?:把[^，。？?“”]{1,14})?(?:看岔|弄错|搞错|看反|说反|说错|算错|读错|记错|写错|看错)了(?:$|[，,、…：:\s])/.test(first)) return "sheepish";
  if (/^(?:太好了[，,]|漂亮[，,])?(?:终于)?(?:跑通|搞定|过关|做对|解决|通过)了$/.test(first)) return "proud";
  if (/^(?:我(?:刚刚?|还)?发现了?一?个(?:有趣|好玩|意外|不起眼)的细节|有个细节(?:特别|很|挺)有意思)/.test(first)) return "discovery";
}
