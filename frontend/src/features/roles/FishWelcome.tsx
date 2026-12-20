import { BookOpen, CornerDownLeft, RefreshCw, X } from "lucide-react";
import { useRef, useState } from "react";
import { parseVideoLine } from "../rag/videoNote";
import { discussionTitle } from "../rag/discussion";
import { useReadingWorkspace } from "../reading/ReadingContext";
import { discussionChoices, discussionHook, fishPassages, openers } from "./fishTopics";
import { FishFace } from "./FishFace";
import { fishExpressions } from "./fishMood";

function FishBookmarks({openerIndex}: {openerIndex: number}) {
  const reader = useReadingWorkspace();
  const [state, setState] = useState<"closed" | "loading" | "ready" | "failed">("closed");
  const [page, setPage] = useState(0);
  const refresh = reader?.refreshDocuments;
  if (!reader || !refresh) return null;
  const notes = state === "ready" ? discussionChoices(reader.documents, openerIndex) : [];
  const start = page * 3 < notes.length ? page * 3 : 0;
  const expanded = state !== "closed";
  return <div className="fish-bookmarks">
    <button type="button" className="fish-note" aria-expanded={expanded} disabled={state === "loading"}
      onClick={async () => {
        if (expanded) return setState("closed");
        setPage(0);
        setState("loading");
        setState(await refresh() ? "ready" : "failed");
      }}>
      <BookOpen size={15}/>{expanded ? "收起摘记" : "从摘记找话题"}
    </button>
    {expanded && <div role="status">
      {state === "loading" ? "正在翻目录…" : state === "failed" ? "目录没打开，收起后再试一次。" :
        !notes.length ? "把想接着聊的回答保存为资料，就能在这里找到它。" :
        notes[start].score ? "我把标题相关的放前面了。选一篇再读正文。" : "选一篇，我从你的提问和批注里找找看。"}
    </div>}
    {notes.slice(start, start + 3).map(({doc, title}) =>
      <button type="button" key={doc.document_id} className="fish-choice" title={title}
        onClick={() => {
          reader.open({scope:"knowledge", documentId:doc.document_id, revision:doc.revision_id, sourcePath:doc.source_path});
          reader.showChat();
        }}><span>{title}</span></button>
    )}
    {notes.length > 3 && <button type="button" onClick={() => setPage(start + 3 >= notes.length ? 0 : page + 1)}>
      <RefreshCw size={14}/>换一批
    </button>}
  </div>;
}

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
  const opener = openers[openerIndex];
  const note = doc?.scope === "knowledge" && discussionTitle(doc.title)?.replace(/^讨论摘记 · /, "");
  const clips = note && doc ? doc.text.split("\n").flatMap((raw, i) => {
    const clip = parseVideoLine(raw);
    return clip ? [{ ...clip, line: doc.start_line + i }] : [];
  }) : [];
  const count = clips.length + passages.length;
  const slot = count ? index % count : 0;
  const video = clips[slot];
  const pick = passages[slot - clips.length];
  const hook = note && pick ? discussionHook(pick) : undefined;
  const followUp = hook ? `你刚才问「${hook.aside ?? ""}${hook.question}」换你来答，你会怎么想？`
    : note && pick ? "从这句话里挑一个值得细想的地方，直接说说你的看法。别复述原话。" : "";
  const inReader = !!reader?.target;
  const title = inReader ? pick ? pick.label + " · L" + pick.line : "一起读" : opener.topic;
  const line = !inReader ? opener.line : pick ? "“" + pick.text + "”"
    : reader.loading ? "等正文打开，我们再一起看。" : reader.error ? "这页没读到，先看看资料栏吧。"
    : "挑一段你在意的原文，我陪你看。";
  const blocked = !!reader?.passage || !!reader?.following;
  function draft(question = "") {
    if (!inReader) return onDraft(opener.draft);
    if (!reader || !pick || blocked) return;
    reader.ask(pick.text, pick.line, pick.line, question);
    onDraft(doc?.scope === "web" ? "这句里你最在意哪个细节？" : "");
  }
  return <section className="fish-welcome" aria-label="大肥鱼的开场">
    <button type="button" className="fish-mark" title="查看大肥鱼立绘" aria-label="查看大肥鱼立绘"
      aria-haspopup="dialog" onClick={() => {setShowPortrait(true); portrait.current?.showModal();}}>
      {hook || video ? <FishFace mood={hook?.mood ?? "studying"}/> :
        <img alt="" width="112" height="112" src="/assets/avatars/dafeiyu_chibi.png"/>}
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
      <span className="fish-topic">大肥鱼 · {note ? "翻到一页摘记" : title}</span>
      {note && <div className="fish-source">《{note}》{pick && ` · ${pick.label} · 第 ${pick.line} 行`}</div>}
      {hook && <p className="fish-quote">{line}</p>}
      {hook?.aside && <p className="fish-aside">{hook.aside}</p>}
      {video && <p className="fish-quote">{video.label} · {video.stamp}　“{video.description}”</p>}
      <h2>{video?.question ?? hook?.question ?? line}</h2>
    </div>
    <div className="fish-actions">
      {video && !blocked && <button type="button" className="fish-draft" title={reader?.reviewClip ? "把复查问题放进输入框" : "请先处理输入框里的草稿"} disabled={!reader?.canAsk || !reader?.reviewClip}
        onClick={() => {reader?.reviewClip?.(video.line); onDraft("");}}><CornerDownLeft size={15}/>一起复查</button>}
      {followUp && !blocked && <button type="button" className="fish-draft" title="把这句摘记和追问放进输入框"
        onClick={() => draft(followUp)}><CornerDownLeft size={15}/>接着聊</button>}
      {(!inReader || pick) && !blocked && <button type="button" className={followUp ? "" : "fish-draft"} onClick={() => draft()}>
        <CornerDownLeft size={15}/>{inReader ? "引用这句" : "聊聊这个"}
      </button>}
      {(!inReader || count > 1) && <button type="button" onClick={() => { setIndex(i => i + 1); if (!inReader) onNext(); }}>
        <RefreshCw size={14}/>{inReader ? clips.length ? "换一条" : "换一句" : "换个话题"}
      </button>}
    </div>
    {!inReader && <FishBookmarks openerIndex={openerIndex} key={openerIndex}/>}
    {(note || (reader?.target?.scope === "knowledge" && reader.error)) &&
      <button type="button" className="fish-note" onClick={reader?.close} title="关闭资料阅读，保留草稿">先放一放</button>}
  </section>;
}
