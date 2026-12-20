import type { ChatMessage } from "../../types";
import { answerCopyText, safeLinkUrl } from "../answer-ui/answerUiProtocol";
import { normalizeEvidence, verifiedCitations } from "../evidence/evidenceHelpers";

export function completedAnswer(message: ChatMessage) {
  return message.role === "assistant" && message.turnStatus === "completed"
    && !!message.turnId && !message.transient && !!message.content.trim();
}

export function discussionFrom(messages: ChatMessage[], index: number) {
  const answer = messages[index];
  if (!answer || !completedAnswer(answer)) return null;
  const question = messages.find(item => item.role === "user" && item.turnId === answer.turnId
    && !item.researchQueued && !item.researchSteering && !item.transient);
  const reply = answerCopyText(answer.content).trim();
  if (!reply) return null;
  const sources = verifiedCitations(normalizeEvidence(answer.evidence ?? {})).flatMap(ref => {
    const url = safeLinkUrl(ref.url);
    return url && ref.type !== "local" ? [url] : [];
  });
  const rag = answer.evidence?.rag;
  const runId = rag?.web_tools?.run_id || (rag?.web_context?.used ? rag.web_context.run_id : "");
  return { question: question?.content.trim() ?? "", reply, sources, ...(runId ? {runId} : {}) };
}

export type Discussion = NonNullable<ReturnType<typeof discussionFrom>>;

// Keep user/model text out of the document heading structure, even for Markdown answers.
function quote(value: string) {
  return value.trim().split(/\r\n?|\n/).map(line => `> ${line}`).join("\n");
}

export function discussionFile(discussion: Discussion, title: string, note: string, clips: string[] = []) {
  const name = Array.from(title.replace(/[\\/:*?"<>|\p{Cc}\p{Cf}]+/gu, " ").trim()).slice(0, 42).join("");
  if (!name) throw new Error("请给讨论起一个有效的标题。");
  const id = Array.from(crypto.getRandomValues(new Uint8Array(8)), n => n.toString(16).padStart(2, "0")).join("");
  const body = [
    `# ${name}`,
    `保存于 ${new Date().toLocaleString("zh-CN", {dateStyle:"medium", timeStyle:"short"})}`,
    clips.length && `## 视频线索（待复核）\n${clips.join("\n")}`,
    discussion.question && `## 我的提问\n${quote(discussion.question)}`,
    note.trim() && `## 我的批注\n${quote(note)}`,
    discussion.sources.length && `## 本轮回答引用的网页\n${discussion.sources.join("\n")}`,
    `## 助手回答（待核实）\n${quote(discussion.reply)}`,
  ].filter(Boolean).join("\n\n");
  // The upload server stores originals by filename. Avoid clobbering same-title notes.
  return new File([body], `讨论摘记 · ${name} · ${id}.md`, { type: "text/markdown" });
}

export function discussionTitle(title: string) {
  return /^讨论摘记 · .+ · [a-f0-9]{16}$/.test(title) ? title.slice(0, -19) : null;
}
