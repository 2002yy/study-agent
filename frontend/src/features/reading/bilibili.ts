import { authHeaders } from "../../apiToken";
import { requestUuid } from "../chat/requestUuid";

export type BiliVideo = { bvid: string; title: string };
export type BiliFeed = { id: string; topic: string };

// Only an explicit, single-purpose composer instruction can open a feed.
// Never derive a search from assistant text, a quote, an attachment or a URL.
export function biliTopic(input: string): string | null {
  const text = input.trim();
  if (/[\r\n?？;；]|:\/\//.test(text) || text.length > 150) return null;
  if (!/^(?:@?大肥鱼|请|你|给我|帮我|打开|进入|在|去|到|上)/u.test(text)) return null;
  const match = /^(?:@?大肥鱼[，,：:、\s]*)?(?:你|请你?|帮我|给我|去|在|到|先|\s){0,8}(?:打开|进入|上)?\s*(?:b\s*站|哔哩哔哩|bilibili)[，,\s]*(?:帮我|给我|开始)?(?:刷一刷|刷一下|刷点|刷些|刷个|刷|看看|看点|看一下|播放|搜一下|搜索|搜|看)\s*(.*)$/iu.exec(text);
  if (!match) return null;
  const topic = match[1].replace(/[。！!]+$/u, "").trim();
  if (!topic || topic.length > 100 || /[，,。！]|(?:吗|呢|么)$|然后|顺便|并且|帮我总结|给我总结/u.test(topic)) return null;
  if (/^(?:什么|怎么|为啥|为什么)|好不好|有什么|会不会|能不能|可不可以/u.test(topic)) return null;
  return topic;
}

export function biliStep(input: string): 1 | -1 | null {
  const match = /^(?:@?大肥鱼[，,：:\s]*)?(?:换|播放)?(上|下)一(?:条|个)(?:视频)?[。！!]?$/u.exec(input.trim());
  return match ? (match[1] === "下" ? 1 : -1) : null;
}

export async function searchBili(topic: string, page: number, confirmed: boolean, signal: AbortSignal) {
  const base = import.meta.env.VITE_API_BASE_URL ?? "";
  const response = await fetch(base + "/runtime/bilibili-searches", {
    method:"POST", headers:{...authHeaders(), "Content-Type":"application/json"}, signal,
    body:JSON.stringify({topic, page, confirmed, request_id:requestUuid()}),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "搜索失败，请检查连接后重试。");
  if (!Array.isArray(data?.items)) throw new Error("未能读取视频列表。");
  return data.items.filter((v: BiliVideo) => typeof v?.title === "string" &&
    typeof v.bvid === "string" && /^BV[a-zA-Z0-9]{10}$/.test(v.bvid)) as BiliVideo[];
}
