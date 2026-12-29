import { authHeaders } from "../../apiToken";
import { requestUuid } from "../chat/requestUuid";

export type BiliVideo = { bvid: string; title: string };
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
