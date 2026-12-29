import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, Play, Volume2, VolumeX } from "lucide-react";
import { searchBili, type BiliVideo } from "./bilibili";
import { useReadingWorkspace } from "./ReadingContext";
import { videoEmbed } from "./videoEmbed";
import { SiteLogin } from "./SiteLogin";
import "./biliPlayer.css";

export function BiliPlayer({topic, policy}: {topic: string; policy?: string}) {
  // Changing settings alone must never start an unapproved or stopped search.
  const [automatic, setAutomatic] = useState(policy === "auto");
  useEffect(() => { if (policy !== "auto") setAutomatic(false); }, [policy]);
  if (policy !== "ask" && policy !== "auto") return <p role="status">联网已关闭，播放已停止。</p>;
  const ask = policy === "ask" || !automatic;
  return <Playlist key={ask ? "confirm" : "auto"} topic={topic} ask={ask} />;
}

function Playlist({topic, ask}: {topic: string; ask: boolean}) {
  const [videos, setVideos] = useState<BiliVideo[]>([]);
  const [muted, setMuted] = useState(false);
  const [index, setIndex] = useState(0);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(!ask);
  const [error, setError] = useState("");
  const [end, setEnd] = useState(false);
  const active = useRef<HTMLButtonElement>(null);
  const request = useRef<AbortController | null>(null);
  const current = videos[index];
  const control = useReadingWorkspace()?.feedControl;
  function select(i: number) {
    setIndex(i);
    setError("");
  }
  useEffect(() => {
    if (!control || !current || loading) return;
    control.current = delta => {
      const to = index + delta;
      if (to < 0) setError("已经是第一条了。");
      else if (to < videos.length) select(to);
      else if (end) setError("已经是最后一条了。");
      else if (ask) setError("请点击「联网换一批」继续搜索。");
      else void load(page + 1, videos);
    };
    return () => { control.current = null; };
  }, [control, current, index, videos, page, loading, end, ask]);
  const site = current ? "https://www.bilibili.com/video/" + current.bvid + "/"
    : "https://search.bilibili.com/video?keyword=" + encodeURIComponent(topic);

  async function load(next: number, seen: BiliVideo[]) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError("");
    try {
      const rows = await searchBili(topic, next, ask, controller.signal);
      if (controller.signal.aborted) return;
      const added = rows.filter(item => !seen.some(old => old.bvid === item.bvid));
      if (!added.length) {
        if (seen.length) setEnd(true);
        else setError("没有读到可播放的视频，请换一个关键词或稍后重试。");
        return;
      }
      setVideos([...seen, ...added]);
      setIndex(seen.length);
      setPage(next);
      setEnd(next >= 1000);
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "搜索未完成，请重试。");
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    // Avoid a second browser search during development-mode StrictMode remounts.
    const start = !ask ? window.setTimeout(() => void load(1, []), 0) : undefined;
    return () => {
      window.clearTimeout(start);
      request.current?.abort();
    };
  }, [topic, ask]);

  useEffect(() => {
    const row = active.current;
    if (!row?.parentElement) return;
    const list = row.parentElement;
    const box = row.getBoundingClientRect();
    const bounds = list.getBoundingClientRect();
    if (box.top < bounds.top) list.scrollTop -= bounds.top - box.top;
    else if (box.bottom > bounds.bottom) list.scrollTop += box.bottom - bounds.bottom;
  }, [index]);

  return <div className="bili-feed">
    <div className="bili-heading">
      <strong>{topic}</strong>
      <a href={site} target="_blank" rel="noopener noreferrer">{current ? "原视频" : "站内搜索"} <ExternalLink size={14}/></a>
    </div>
    {current && <>
      <iframe key={current.bvid} title="B 站视频播放器" src={videoEmbed(new URL(site), {muted}) ?? undefined}
        allow="autoplay; fullscreen" allowFullScreen sandbox="allow-scripts allow-same-origin allow-presentation"
        referrerPolicy="strict-origin"/>
      <div className="bili-step">
        <button type="button" onClick={() => select(index - 1)} disabled={!index || loading}>
          <ChevronLeft size={16}/>上一条
        </button>
        <span aria-live="polite">{index + 1} / {videos.length}</span>
        {index < videos.length - 1
          ? <button type="button" disabled={loading} onClick={() => select(index + 1)}>下一条<ChevronRight size={16}/></button>
          : <button type="button" disabled={loading || end} onClick={() => void load(page+1, videos)}>
            {end ? "已到底" : ask ? "联网换一批" : "换一批"}<ChevronRight size={16}/>
          </button>}
      </div>
      {/* Narrow embeds omit the native speaker. Changing the URL restarts playback. */}
      <div className="bili-sound">
        <button type="button" className="bili-replay" data-muted={muted} onClick={() => setMuted(!muted)}>
          {muted ? <Volume2 size={17}/> : <VolumeX size={17}/>}
          {muted ? "开声重播" : "静音重播"}
        </button>
        <small><span>点播放器内的扬声器开关声音。</span>未播放时请点视频。AI 看不到画面。</small>
      </div>
    </>}
    {!loading && <SiteLogin site="bilibili"/>}
    {loading && <div role="status">正在用配对浏览器搜索 B 站…</div>}
    {error && <div role="alert">{error}</div>}
    {!current && !loading && <div className="bili-consent">
      <p>仅用「{topic}」搜索，播放时可能有声。配对浏览器和播放器可能使用 B 站登录态。</p>
      <button type="button" onClick={() => void load(1, [])}>{error ? "重试" : "允许本次搜索并播放"}</button>
    </div>}
    {current && <div className="bili-results" role="group" aria-label="B 站播放列表">
      {videos.map((video, i) => <button key={video.bvid} type="button" aria-current={index === i}
        ref={index === i ? active : undefined} disabled={loading} onClick={() => select(i)}>
        <span>{index === i ? <Play size={15} fill="currentColor"/> : i+1}</span>{video.title}
      </button>)}
    </div>}
  </div>;
}
