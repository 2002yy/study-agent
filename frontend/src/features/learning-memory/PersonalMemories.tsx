import { BookmarkCheck, PencilLine, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { personalNotes, type PersonalNote, type PersonalNotes } from "../../api";
import "./personalMemories.css";

export function PersonalMemories({ initial, close }: { initial: string; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<PersonalNotes>();
  const [draft, setDraft] = useState<PersonalNote | null>(initial ? {topic:"", text:initial} : null);
  const [original, setOriginal] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    let active = true;
    personalNotes().then(snapshot => {
      if (!active) return;
      setData(snapshot);
      if (!snapshot.writable) setDraft(null);
    }).catch(() => {
      if (active) setError("暂时无法读取共同记忆，请稍后重新打开。");
    });
    return () => { active = false; el.close(); };
  }, []);

  function edit(note: PersonalNote | null) {
    setDraft(note);
    setOriginal(note?.topic || null);
    setRemoving(null);
    setError("");
    setNotice("");
  }

  async function save() {
    if (!data?.writable || pending || (!draft && !removing)) return;
    setPending(true);
    setError("");
    try {
      const next = await personalNotes({
        revision: data.revision, original: removing ?? original,
        replacement: draft && {topic:draft.topic.trim(), text:draft.text.trim()},
      });
      setData(next);
      edit(null);
      setNotice(removing ? "已移除，下次提问不再从共同记忆读取。" : "已记住。可以随时修改或移除。");
    } catch (e) {
      const code = e instanceof Error ? e.message.slice(0, 3) : "";
      setError(code === "409" ? "记忆有变化，请重新打开后核对。" :
        code === "403" ? "记忆已切换为只读。" :
        code === "400" ? "请检查重复话题、换行或不可见字符。" : "未能确认保存结果，请重新打开核对。");
    } finally {
      setPending(false);
    }
  }

  const duplicate = draft && data?.notes.some(note => note.topic !== original &&
    note.topic.toLowerCase() === draft.topic.trim().toLowerCase());
  const invalid = draft && (draft.topic.trim().length < 2 || draft.topic.length > 32 ||
    draft.topic.includes("：") || !draft.text.trim() || draft.text.length > 240 || !!duplicate);
  return createPortal(<dialog ref={dialog} aria-label="共同记忆" className="discussion-dialog personal-memories"
    onCancel={event => { event.preventDefault(); if (!pending) close(); }}>
    <form onSubmit={event => { event.preventDefault(); if (draft && !invalid) void save(); }}>
      <header><BookmarkCheck size={19} aria-hidden/><strong>共同记忆</strong>
        <button className="icon-button" type="button" aria-label="关闭共同记忆" onClick={close} disabled={pending}><X size={18}/></button>
      </header>
      <small>保存在本机，各角色单聊共用。隐私设置允许时，提到话题原词最多带两条给模型。
        {data?.association_enabled && "已开启联想，换个说法提到旧事也可能带上一条。"}
      </small>
      {error && <small role="alert">{error}</small>}
      {notice && <small role="status">{notice}</small>}
      {!data && !error && <small>正在读取…</small>}
      {data && !data.writable && <small>{data.preview_only
        ? "当前只预览。要保存，请到「设置 → 外发数据与联网 → 记忆写入」选择「确认后写入」并保存。"
        : "当前记忆只读，无法新增、编辑或移除。"}</small>}
      {data && (draft ? <>
        <label>提到什么话题时想起
          <input value={draft.topic} maxLength={32} placeholder="例如，自动化脚本" disabled={pending}
            onChange={e => setDraft({...draft, topic:e.target.value})}/>
        </label>
        {duplicate && <small role="alert">已有这个话题，请返回列表修改。</small>}
        <label>希望记住的事
          <textarea rows={4} value={draft.text} disabled={pending}
            placeholder="例如，我花了两小时写脚本，每天能省两秒。"
            onChange={e => setDraft({...draft, text:e.target.value.replace(/[\r\n]+/g," ")})}/>
          <small role={draft.text.length > 240 ? "alert" : undefined}>{draft.text.length} / 240 字 · 请勿保存密码或敏感信息</small>
        </label>
        <footer>
          <button type="button" className="ghost-action" disabled={pending} onClick={() => edit(null)}>取消</button>
          <button type="submit" disabled={pending || !!invalid}>{original ? "保存修改" : "确认记住"}</button>
        </footer>
      </> : <>
        {data.notes.length > 0 ? <ul>
          {data.notes.map(note => <li key={note.topic}>
            <div><strong>{note.topic}</strong><p>{note.text}</p></div>
            {data.writable && <div className="personal-actions">
              <button type="button" disabled={pending} aria-label={"编辑 " + note.topic}
                title="编辑" onClick={() => edit(note)}><PencilLine size={16}/></button>
              <button type="button" disabled={pending} aria-label={"移除 " + note.topic}
                title="移除" onClick={() => {setRemoving(note.topic); setNotice("");}}><Trash2 size={16}/></button>
            </div>}
            {removing === note.topic && <div className="forget-note">
              <small>移除后不再用于新提问。已有聊天、已发请求和本地备份仍会保留。</small>
              <footer><button type="button" disabled={pending} onClick={() => setRemoving(null)}>取消</button>
                <button type="button" disabled={pending} onClick={() => void save()}>确认移除</button></footer>
            </div>}
          </li>)}
        </ul> : <section>这里暂时没有记忆。你可以从自己发过的消息里挑一句，改好再保存。</section>}
        {data.writable && <button type="button" className="new-note" disabled={pending || data.notes.length >= 40}
          onClick={() => edit({topic:"",text:""})}><Plus size={16}/>添加记忆</button>}
      </>)}
      <small>可在「设置 → 外发数据与联网」调整记忆联想。关闭记忆、仅发问题、只发近期对话或只读索引时，不带上这些内容。</small>
    </form>
  </dialog>, document.body);
}
