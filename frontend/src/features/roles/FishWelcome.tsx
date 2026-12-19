import { BookOpen, CornerDownLeft, RefreshCw, X } from "lucide-react";
import { useRef, useState } from "react";
import { discussionTitle } from "../rag/discussion";
import { useReadingWorkspace } from "../reading/ReadingContext";
import { fishPassages, openers } from "./fishTopics";
import { FishFace } from "./FishFace";
import { fishExpressions } from "./fishMood";

export function FishWelcome({ onDraft, openerIndex, onNext }: {
  onDraft: (text: string) => void;
  openerIndex: number;
  onNext: () => void;
}) {
  const reader = useReadingWorkspace();
  const portrait = useRef<HTMLDialogElement>(null);
  const [showPortrait, setShowPortrait] = useState(false);
  const [expression, setExpression] = useState<typeof fishExpressions[number]>();
  const [index, setIndex] = useState(0);
  const doc = reader?.document;
  const passages = doc ? fishPassages(doc) : [];
  const pick = passages.length ? passages[index % passages.length] : undefined;
  const opener = openers[openerIndex];
  const notes = reader?.documents.filter(item => discussionTitle(item.title) && item.document_id && item.revision_id && item.source_path) ?? [];
  const note = notes.length ? notes[index % notes.length] : undefined;
  const inReader = !!reader?.target;
  const title = inReader ? pick ? pick.label + " · L" + pick.line : "一起读" : opener.topic;
  const line = !inReader ? opener.line : pick ? "“" + pick.text + "”"
    : reader.loading ? "等正文打开，我们再一起看。" : reader.error ? "这页没读到，先看看资料栏吧。"
    : "挑一段你在意的原文，我陪你看。";
  const blocked = !!reader?.passage || !!reader?.following;
  function draft() {
    if (!inReader) return onDraft(opener.draft);
    if (!reader || !pick || blocked) return;
    reader.ask(pick.text, pick.line, pick.line);
    onDraft(doc?.scope === "web" ? "这句里你最在意哪个细节？" : "");
  }
  return <section className="fish-welcome" aria-label="大肥鱼的开场">
    <button type="button" className="fish-mark" title="查看大肥鱼立绘" aria-label="查看大肥鱼立绘"
      aria-haspopup="dialog" onClick={() => {setShowPortrait(true); portrait.current?.showModal();}}>
      <img alt="" width="112" height="112" src="/assets/avatars/dafeiyu_chibi.png"/>
    </button>
    <dialog ref={portrait} className="fish-portrait" aria-label="大肥鱼立绘"
      onClose={() => { setShowPortrait(false); setExpression(undefined); }}>
      <button type="button" aria-label="关闭立绘" onClick={() => portrait.current?.close()}><X size={19}/></button>
      {showPortrait && <>
        <div className="fish-stage">
          {expression ? <FishFace mood={expression.id} /> :
            <img src="/assets/avatars/dafeiyu_standing.png" alt="大肥鱼捧着笔记本，举起一枚浅蓝色书签"/>}
        </div>
        <div aria-live="polite" aria-atomic="true">
          <strong>{expression ? expression.label : "大肥鱼"}</strong>
          <p>“{expression?.line ?? "别急着翻页，我在这儿夹了张书签。"}”</p>
        </div>
        <div className="fish-expressions" role="group" aria-label="表情示例">
          <button type="button" aria-label="立绘" title="立绘" aria-pressed={!expression} onClick={() => setExpression(undefined)}>
            <img src="/assets/avatars/dafeiyu_standing.png" alt="" />
          </button>
          {fishExpressions.map(item => <button key={item.id} type="button" aria-label={item.label} title={item.label}
            aria-pressed={expression === item} onClick={() => setExpression(item)}>
            <FishFace mood={item.id} />
          </button>)}
        </div>
      </>}
    </dialog>
    <div aria-live="polite" aria-atomic="true">
      <span className="fish-topic">大肥鱼 · {title}</span>
      <h2>{line}</h2>
    </div>
    <div className="fish-actions">
      {(!inReader || pick) && !blocked && <button type="button" className="fish-draft" onClick={draft}>
        <CornerDownLeft size={15}/>{inReader ? "引用这句" : "聊聊这个"}
      </button>}
      {(!inReader || passages.length > 1) && <button type="button" onClick={() => { setIndex(i => i + 1); if (!inReader) onNext(); }}>
        <RefreshCw size={14}/>{inReader ? "换一句" : "换个话题"}
      </button>}
    </div>
    {!inReader && note && <button type="button" className="fish-note" onClick={() => reader?.open({
      scope: "knowledge", documentId: note.document_id, revision: note.revision_id, sourcePath: note.source_path,
    })}><BookOpen size={15}/><span>翻翻摘记《{discussionTitle(note.title)?.replace(/^讨论摘记 · /, "")}》</span></button>}
  </section>;
}
