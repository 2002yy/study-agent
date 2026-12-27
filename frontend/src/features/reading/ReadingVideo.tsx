import { useEffect, useRef, useState } from "react";
import { Clock3 } from "lucide-react";

export function ReadingVideo({ file, url, onDraft }: {
  file?: File; url?: string; onDraft?: (text: string) => void;
}) {
  const ref = useRef<HTMLVideoElement>(null);
  const [local, setLocal] = useState<string>();
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!file) return;
    const src = URL.createObjectURL(file);
    setLocal(src);
    return () => URL.revokeObjectURL(src);
  }, [file]);
  function ask() {
    const player = ref.current;
    if (!player || !ready || !onDraft) return;
    player.pause();
    const t = Math.floor(player.currentTime);
    const stamp = Math.floor(t / 60) + ":" + String(t % 60).padStart(2, "0");
    onDraft(`关于视频 ${stamp} 这一刻，我看到的内容是：`);
  }
  return <div className="reading-video">
    {failed ? <p role="status">浏览器无法播放此视频。请检查文件格式或换用本地 MP4、WebM 视频。</p>
      : <video ref={ref} controls playsInline preload="metadata" aria-label={file?.name ?? "视频播放器"}
          src={file ? local : url} crossOrigin={file ? undefined : "anonymous"}
          onLoadedMetadata={() => setReady(true)} onError={() => setFailed(true)} />}
    {!failed && <button type="button" disabled={!ready || !onDraft} onClick={ask}>
      <Clock3 size={16}/>引用当前时间
    </button>}
    <small>只把时间写入草稿。视频和画面不会自动发给 AI。</small>
  </div>;
}
