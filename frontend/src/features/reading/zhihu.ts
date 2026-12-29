import { authHeaders } from "../../apiToken";
import { requestUuid } from "../chat/requestUuid";

export type Answer = {
  question_id: string; answer_id: string; title: string; author: string; votes: string; text: string;
};

function isAnswer(row: Partial<Answer> | null): row is Answer {
  return !!row && [row.question_id,row.answer_id].every(id => typeof id === "string" && /^[1-9]\d{0,19}$/.test(id)) &&
    typeof row.title === "string" && !!row.title.trim() && typeof row.text === "string" && !!row.text.trim() &&
    typeof row.author === "string" && typeof row.votes === "string";
}

export function answerUrl(row: Answer) {
  return "https://www.zhihu.com/question/" + row.question_id + "/answer/" + row.answer_id;
}

export async function loadAnswers(topic: string, item: Answer | undefined, confirmed: boolean, signal: AbortSignal) {
  const base = import.meta.env.VITE_API_BASE_URL ?? "";
  const path = item ? "/runtime/zhihu-answer-reads" : "/runtime/zhihu-searches";
  const params = item ? {question_id:item.question_id, answer_id:item.answer_id} : {topic};
  const response = await fetch(base + path, {
    method:"POST", headers:{...authHeaders(),"Content-Type":"application/json"}, signal,
    body:JSON.stringify({...params,request_id:requestUuid(),confirmed}),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "知乎加载失败，请重试。");
  if (item) {
    if (!isAnswer(data) || answerUrl(data) !== answerUrl(item)) throw new Error("回答不匹配，请查看原文。");
    return [data];
  }
  const items: Answer[] = Array.isArray(data?.items) ? data.items.filter(isAnswer) : [];
  if (!items.length) throw new Error("没找到可读的知乎回答，请换个关键词或在知乎查看。");
  return items;
}

export function quoteAnswer(row: Answer, text: string) {
  return [row.title, row.author, answerUrl(row), text].filter(Boolean).join("\n").replace(/^/gm, "> ");
}
