import { BookmarkPlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { discussionFile, type Discussion } from "./discussion";
import { readVideoExcerpts } from "../reading/readingApi";
import { parseVideoLine, videoLine } from "./videoNote";
import "./discussion.css";

export function SaveDiscussion({ discussion, sessionId, onClose, onSave }: {
  sessionId?: string;
  discussion: Discussion;
  onClose: () => void;
  onSave: (file: File) => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState((discussion.question || discussion.reply).replace(/\s+/g, " ").slice(0, 36));
  const [note, setNote] = useState("");
  const [options, setOptions] = useState<string[]>([]);
  const [clips, setClips] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!sessionId || !discussion.runId) return;
    const controller = new AbortController();
    readVideoExcerpts(sessionId, discussion.runId, controller.signal).then(items => {
      if (!controller.signal.aborted) setOptions([...new Set(items.map(videoLine).filter(Boolean))]);
    }).catch(() => {
      if (!controller.signal.aborted) setNotice("无法读取研究片段，仍可保存讨论。");
    });
    return () => controller.abort();
  }, [sessionId, discussion.runId]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  async function save() {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await onSave(discussionFile(discussion, title, note, clips));
      onClose();
    } catch (reason) {
      setPending(false);
      setError(reason instanceof Error ? reason.message : "保存失败，请检查我的资料。");
    }
  }

  return createPortal(<dialog ref={dialog} className="discussion-dialog" aria-label="保存为资料"
    onCancel={event => { event.preventDefault(); if (!pending) onClose(); }}>
    <form onSubmit={event => { event.preventDefault(); void save(); }}>
      <header><BookmarkPlus size={19}/><strong>保存为资料</strong>
        <button type="button" className="icon-button" aria-label="关闭保存窗口" disabled={pending} onClick={onClose}><X size={18}/></button>
      </header>
      <label>标题<input value={title} maxLength={42} disabled={pending} onChange={e => setTitle(e.target.value)} required/></label>
      <label>我的批注（可选）<textarea rows={2} value={note} disabled={pending} onChange={e => setNote(e.target.value)}
        placeholder="记下你的看法，或下次想接着问的问题"/></label>
      <section aria-label="本轮内容">
        {options.length > 0 && <>
          <strong>视频线索 · 选存片段（{clips.length}/3）</strong>
          {options.map(line => {
            const clip = parseVideoLine(line)!;
            const checked = clips.includes(line);
            return <label key={line} className="discussion-clip">
              <input type="checkbox" checked={checked} disabled={pending || (!checked && clips.length >= 3)}
                onChange={() => setClips(current => checked ? current.filter(c => c !== line) : [...current, line])}/>
              <span><b>{clip.label} · {clip.stamp}</b>　<span className="clip-source">{clip.url.split("/").pop()?.split("?")[0]} · P{clip.url.split("?p=")[1]}</span><br/>{clip.description}</span>
            </label>;
          })}
        </>}
        {discussion.question && <><strong>我的提问</strong><p>{discussion.question}</p></>}
        <strong>助手回答 · 待核实</strong><p>{discussion.reply}</p>
        {!!discussion.sources.length && <><strong>本轮引用的网页</strong>
          {discussion.sources.map(url => <p key={url}>{url}</p>)}</>}
      </section>
      <small>{options.length > 0 && "仅保存勾选的片段文字和时间点，不存原片。"}将以上文字存入“我的资料”，可跨会话检索，按资料隐私设置处理。不会保存附件或写入个人记忆。</small>
      {notice && <small role="status">{notice}</small>}
      {error && <small role="alert">{error}</small>}
      <footer>
        <button type="button" disabled={pending} className="ghost-action" onClick={onClose}>取消</button>
        <button type="submit" disabled={pending || !title.trim()}>{pending ? "正在保存…" : "保存到我的资料"}</button>
      </footer>
    </form>
  </dialog>, document.body);
}
