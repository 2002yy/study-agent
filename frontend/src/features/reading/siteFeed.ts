import { authHeaders } from "../../apiToken";
import { requestUuid } from "../chat/requestUuid";
import { platforms, type Platform } from "./feedCommand";
import { answerUrl, loadAnswers, type Answer } from "./zhihu";

export type ReaderPlatform = Exclude<Platform, "B 站">;
export type Entry = {
  key: string; url: string; title: string; author: string; text: string; votes?: string; answer?: Answer;
};
const sources = {
  "掘金": {search:"https://juejin.cn/search?query=", url:"https://juejin.cn/post/", id:/^[1-9][0-9]{5,22}$/},
  GitHub: {search:"https://github.com/search?type=repositories&q=", url:"https://github.com/",
    id:/^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9_.-]{1,100}$/},
  "小红书": {search:"https://www.xiaohongshu.com/search_result?keyword=", url:"https://www.xiaohongshu.com/explore/",
    id:/^[0-9a-f]{24}$/},
  YouTube: {search:"https://www.youtube.com/results?search_query=", url:"https://www.youtube.com/watch?v=",
    id:/^[A-Za-z0-9_-]{11}$/},
};

export function searchUrl(platform: ReaderPlatform, topic: string) {
  const root = platform === "知乎" ? "https://www.zhihu.com/search?type=content&q=" : sources[platform].search;
  return root + encodeURIComponent(platform === "GitHub" ? topic + " is:public" : topic);
}

export async function loadEntries(platform: ReaderPlatform, topic: string, item: Entry | undefined,
  confirmed: boolean, signal: AbortSignal): Promise<Entry[]> {
  if (platform === "知乎") {
    const answers = await loadAnswers(topic,item?.answer,confirmed,signal);
    return answers.map(answer=>({...answer, key:answer.answer_id, url:answerUrl(answer), answer}));
  }
  const base = import.meta.env.VITE_API_BASE_URL ?? "";
  const site = platforms[platform].site;
  const source = sources[platform];
  const params = item ? {key:item.key} : {topic};
  const response = await fetch(base + (item ? "/runtime/site-reads" : "/runtime/site-searches"), {
    method:"POST", headers:{...authHeaders(),"Content-Type":"application/json"}, signal,
    body:JSON.stringify({...params,site,confirmed,request_id:requestUuid()}),
  });
  const data = await response.json().catch(()=>null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "加载失败，请重试。");
  if (item) {
    if (data?.key !== item.key || typeof data.text !== "string" || !data.text.trim())
      throw new Error("条目不匹配，请查看原文。");
    return [{...item,text:data.text}];
  }
  const items = new Map<string,Entry>();
  for (const row of Array.isArray(data?.items) ? data.items : []) {
    if (typeof row?.key !== "string" || !source.id.test(row.key) || /\/\.{1,2}$/.test(row.key) ||
        typeof row.title !== "string" || !row.title.trim()) continue;
    items.set(row.key,{key:row.key,url:source.url+row.key,title:row.title,
      author:typeof row.author==="string" ? row.author : "",text:typeof row.text==="string" ? row.text : ""});
  }
  if (!items.size) throw new Error("没有读到可用结果，请检查登录状态或换个关键词。");
  return [...items.values()];
}

export function quoteEntry(item: Entry, text: string) {
  return [item.title,item.author,item.url,text].filter(Boolean).join("\n").replace(/^/gm, "> ");
}
