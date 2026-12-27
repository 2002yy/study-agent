import { useEffect, useRef, useState } from "react";
import { ExternalLink, X } from "lucide-react";
import { ReadingVideo } from "../reading/ReadingVideo";
import { isDirectVideo, videoEmbed } from "../reading/videoEmbed";

export function SourcePreview({ url, excerpt, close, inReader, onDraft }: {
  url: string; excerpt?: string; close: () => void;
  inReader?: boolean; onDraft?: (text: string) => void;
}) {
  const [approved, approve] = useState("");
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previous = document.activeElement;
    button.current?.focus();
    return () => { if (previous instanceof HTMLElement && previous.isConnected) previous.focus(); };
  }, []);
  const site = new URL(url);
  const player = videoEmbed(site);
  const video = !!player || isDirectVideo(site);
  const canEmbed = site.protocol === "https:" && site.hostname.includes(".") &&
    !/(?:\.local|\.localhost|\.internal|\.\d+)$/.test(site.hostname);
  return <aside className="source-preview" aria-label="来源预览"
    onKeyDown={event => { if (event.key === "Escape") close(); }}>
    <header><strong>{site.hostname}</strong>
      <a target="_blank" rel="noopener noreferrer" href={url}>打开原文 <ExternalLink size={14}/></a>
      {!inReader && <button type="button" ref={button} aria-label="关闭来源预览" onClick={close}><X size={18}/></button>}
    </header>
    {excerpt && <details open={approved !== url}><summary>已读摘录 · 未独立核实</summary><blockquote>{excerpt}</blockquote></details>}
    {approved === url && canEmbed ? player ? <>
      <iframe className="side-player" title="站内视频播放器" src={player} allowFullScreen
        sandbox="allow-scripts allow-same-origin allow-presentation" referrerPolicy="strict-origin" />
      <small>播放由原站提供。AI 无法直接看到播放器，提问时请注明时间和画面。若播放受限，可打开原文。</small>
    </> : video ? <ReadingVideo url={url} onDraft={onDraft}/> : <>
      <small>网站可能限制嵌入或需要脚本。若页面空白，请打开原文。</small>
      <iframe sandbox="" title="来源网页" src={url} referrerPolicy="no-referrer" />
    </> : <div className="source-preview-intro">
      <p>{url}</p>
      {canEmbed ? <><p>{video ? `加载视频会连接 ${player ? new URL(player).hostname : site.hostname}，浏览器可能会携带该站的 Cookie。`
        : "加载网页会连接该网站。预览中禁用脚本和表单。若无法显示，可切换到粘贴文章。"}</p>
        <button type="button" onClick={() => approve(url)}>{video ? "在此加载视频" : "在此加载网页"}</button></>
        : <p>该地址仅支持在新标签页打开。</p>}
    </div>}
  </aside>;
}
