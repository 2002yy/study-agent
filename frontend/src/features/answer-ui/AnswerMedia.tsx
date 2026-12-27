import { useRef, useState } from "react";
import { ArrowUpRight, Headphones, Video } from "lucide-react";
import type { AnswerCard } from "./answerUiProtocol";
import { useReadingWorkspace } from "../reading/ReadingContext";

function timeLabel(seconds: number) {
  return Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
}

export function AnswerMedia({ card, onDraft }: {
  card: Extract<AnswerCard, { type: "media" }>;
  onDraft?: (prompt: string) => void;
}) {
  const player = useRef<HTMLMediaElement | null>(null);
  const reader = useReadingWorkspace();
  const [approved, approve] = useState("");
  const [duration, setDuration] = useState(0);
  const [seekError, setSeekError] = useState(false);
  const [failed, fail] = useState(false);
  const video = card.kind === "video";
  const attributes = {
    src: card.src, controls: true, preload: "metadata", crossOrigin: "anonymous" as const,
    "aria-label": card.title,
    ref: (element: HTMLMediaElement | null) => { player.current = element; },
    onLoadedMetadata: () => setDuration(player.current?.duration ?? 0),
    onError: () => fail(true),
  };
  return <>
    {failed ? <p role="status">当前浏览器无法加载这段媒体，请打开原文件核对。</p>
      : approved !== card.src ? <>
        <p>来自 {new URL(card.src).hostname}，确认加载后浏览器才会向该网站请求文件。</p>
        <button type="button" onClick={() => approve(card.src)}>{video ? <Video aria-hidden="true" size={18}/> : <Headphones aria-hidden="true" size={18}/>}加载{video ? "视频" : "音频"}</button>
      </> : video ? <video {...attributes} playsInline/> : <audio {...attributes}/>}
    {seekError && <p role="status">当前文件暂不支持跳到这个位置，请等待缓冲或打开原文件。</p>}
    <div className="answer-controls">
      {video && reader?.openSide && <button type="button" onClick={() => {
        player.current?.pause();
        reader.openSide?.({url:card.src});
      }}>边看边聊</button>}
      {card.cues.map((cue,i) => <button key={i} type="button" disabled={failed || !(cue.seconds < duration)}
        onClick={() => {
          const media = player.current;
          if (!media) return;
          media.currentTime = cue.seconds;
          setSeekError(Math.abs(media.currentTime - cue.seconds) > 0.1);
        }}>
        {timeLabel(cue.seconds)} · {cue.label}
      </button>)}
      <a href={card.src} target="_blank" rel="noreferrer noopener">打开原文件<ArrowUpRight aria-hidden="true" size={15}/></a>
      {onDraft && duration > 0 && !failed && <button type="button" onClick={() => {
        const t = player.current?.currentTime ?? 0;
        onDraft(`请核对「${card.title}」${timeLabel(t)}（${t.toFixed(2)} 秒）附近的${video ? "画面变化" : "声音"}，区分能确认的内容和推测。无法读取时请说明。`);
      }}>追问当前片段</button>}
    </div>
  </>;
}
