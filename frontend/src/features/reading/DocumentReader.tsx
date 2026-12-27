import { proseLanguage } from "../../utils/proseLanguage";
import { isDirectVideo, videoEmbed } from "./videoEmbed";
import {
  BookOpen, Check, ChevronDown, ChevronLeft, ChevronRight, ExternalLink, FolderOpen,
  Film, Globe, Link2, List, ListOrdered, Maximize2, MessageCircle, MessageSquare, Minimize2, PenLine, TextSelect, Type, X,
} from "lucide-react";
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { MoreActions } from "../../components/MoreActions";
import { visiblePassage } from "./visiblePassage";
import { parseVideoLine } from "../rag/videoNote";
import { discussionTitle } from "../rag/discussion";
import { safeLinkUrl } from "../answer-ui/answerUiProtocol";
import { useReadingWorkspace } from "./ReadingContext";

const discussionIcons = new Map([
  ["视频线索（待复核）", Film], ["我的提问", MessageCircle], ["我的批注", PenLine], ["本轮回答引用的网页", Link2], ["助手回答（待核实）", MessageSquare],
]);

const PdfReader=lazy(()=>import("./PdfReader"));

export function DocumentReader() {
  const reader = useReadingWorkspace()!;
  const {document, target} = reader;
  const web = document?.scope === "web";
  const discussion = document?.scope === "knowledge" && discussionTitle(document.title);
  const wholeDiscussion = discussion && document && document.start_line === 1 && document.end_line === document.total_lines
    && document.text.length <= 4000 && !document.content_truncated ? document : null;
  const { bodyRef } = reader;
  const [fontSize, setFontSize] = useState(17);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [showNumbers, setShowNumbers] = useState(false);
  const [jumpLine, setJumpLine] = useState("1");
  const [selection, setSelection] = useState<{text:string;start:number;end:number} | null>(null);
  const [pdfMode,setPdfMode]=useState(true);
  useEffect(()=>{setPdfMode(true);setSelection(null)},[target?.scope,target?.documentId,target?.attachmentId,target?.runId,target?.url]);
  useEffect(()=>{if(document && target?.startLine && !document.pdf_page_map?.length)setPdfMode(false)},[document,target]);
  // Commit initial line positioning before a fast first jump can be edited.
  // A passive effect could otherwise reset jumpLine after the user types a line.
  useLayoutEffect(() => {
    setSelection(null);
    setOutlineOpen(false);
    setJumpLine(String(document?.start_line ?? 1));
    if (!document) return;
    const line = target?.startLine ?? document.start_line;
    const element = bodyRef.current?.querySelector<HTMLElement>(`[data-line="${line}"]`);
    if (element && target?.startLine) {
      element.scrollIntoView({block:"center"});element.focus({preventScroll:true});
    } else if(bodyRef.current) bodyRef.current.scrollTop = 0;
  }, [document,target,pdfMode]);
  // Reflect only the loaded window. Scrolling never reads or sends document text.
  const progress = useRef<HTMLProgressElement>(null);
  useLayoutEffect(() => {
    const body = bodyRef.current;
    const bar = progress.current;
    if (!body || !bar || !document) return;
    const update = () => {
      const travel = body.scrollHeight - body.clientHeight;
      bar.hidden = travel <= 1 || !body.clientHeight;
      bar.value = travel > 0 ? Math.max(0, Math.min(1, body.scrollTop / travel)) : 0;
    };
    update();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(body);
    if (body.firstElementChild) observer?.observe(body.firstElementChild);
    body.addEventListener("scroll", update, {passive:true});
    return () => {
      observer?.disconnect();
      body.removeEventListener("scroll", update);
    };
  }, [bodyRef, document, pdfMode]);
  // The outline describes only this loaded window, never an invented full TOC.
  const headings: {line:number;level:number;text:string}[] = [];
  let fence: string | null = null;
  document?.text.split("\n").forEach((text,index) => {
    const marker = /^\s{0,3}(`{3,}|~{3,})/.exec(text);
    if (marker) {
      if (!fence) fence = marker[1];
      else if (marker[1][0] === fence[0] && marker[1].length >= fence.length) fence = null;
      return;
    }
    const heading = !fence && /^(#{1,6})\s+(.+)$/.exec(text);
    if (heading) headings.push({line:document!.start_line+index,level:heading[1].length,text:heading[2]});
  });
  function locateLine(line: number) {
    setSelection(null);
    const element = bodyRef.current?.querySelector<HTMLElement>(`[data-line="${line}"]`);
    element?.scrollIntoView({block:"start",behavior:"instant"});
    element?.focus({preventScroll:true});
  }
  function captureSelection() {
    const selected = window.getSelection();
    if (!selected?.rangeCount || !bodyRef.current) {setSelection(null);return}
    const range = selected.getRangeAt(0);
    const lineOf = (node: Node) => (node.nodeType === Node.ELEMENT_NODE ? node as Element : node.parentElement)?.closest<HTMLElement>("[data-line]");
    const first = lineOf(range.startContainer), last = lineOf(range.endContainer);
    const text = selected.toString().trim();
    if (text && first && last && bodyRef.current.contains(first) && bodyRef.current.contains(last)) {
      setSelection({text,start:Number(first.dataset.line),end:Number(last.dataset.line)});
    } else setSelection(null);
  }
  const filename = document?.source_path.split(/[\\/]/).pop();
  const nativePdf=Boolean(pdfMode && document?.file_type === "pdf" && target);
  const locatedPage=document?.pdf_page_map?.reduce((page,item)=>item.line<=(target?.startLine ?? document.start_line)?item.page:page,1) ?? 1;
  const site = web && safeLinkUrl(document.source_path) ? new URL(document.source_path).hostname : "";
  const original = site && document ? new URL(document.source_path) : null;
  const title = discussion ? discussion.replace(/^讨论摘记 · /, "") : document?.title || "资料阅读";
  const source = target?.scope === "session" ? "本会话附件" : "长期资料";
  const format = document?.file_type.toUpperCase();
  const subtitle = web ? "已保存网页" : discussion ? "讨论摘记 · 长期资料" : document
    ? `${source} · ${filename && filename !== title ? filename : format}` : "只读正文";
  const paged = document && (document.start_line > 1 || document.end_line < document.total_lines);
  const showActions = !nativePdf && document && Boolean(selection || web || wholeDiscussion);
  const quoteLabel = !selection ? "引用整篇摘记"
    : selection.text.length > 4000 ? "选段过长，请缩小到 4000 字符以内"
    : selection.start === selection.end ? `已选第 ${selection.start} 行`
    : `已选第 ${selection.start}–${selection.end} 行`;
  function jumpToLine() {
    const line = Number(jumpLine);
    if (!document || !Number.isInteger(line) || line < 1 || line > document.total_lines) return;
    if (line >= document.start_line && line <= document.end_line) locateLine(line);
    else {
      bodyRef.current?.focus({preventScroll:true});
      reader.goToLine(line);
    }
  }
  const focusLabel = reader.focused ? "恢复并排" : "专注";
  return <section className="document-reader" aria-label="资料正文" data-web={web || undefined}>
    <header className="document-reader-toolbar">
      <div className="document-reader-title">
        <span className="reader-symbol">{web ? <Globe size={18} aria-hidden/> : <BookOpen size={18} aria-hidden/>}</span>
        <div>
          <strong title={title}>{title}</strong>
          {web && site ? <a href={document.source_path} target="_blank" rel="noreferrer" aria-label="打开原网站">
            {site} · 已保存 <ExternalLink size={12} aria-hidden/>
          </a> : <small title={subtitle}>{subtitle}</small>}
        </div>
      </div>
      <div className="document-reader-actions">
        {original && reader.openSide && (videoEmbed(original) || isDirectVideo(original)) &&
          <button type="button" onClick={() => reader.openSide?.({url:original.href})}>看视频</button>}
        <button type="button" aria-label={focusLabel} title={focusLabel} className="reading-focus-button" aria-pressed={reader.focused} onClick={reader.toggleFocus}>
          {reader.focused ? <Minimize2 size={17}/> : <Maximize2 size={17}/>}
        </button>
        <MoreActions label="阅读选项">
          {!nativePdf && <label><Type size={16}/>阅读字号
            <span className="reader-size-control">
              <select value={fontSize} onChange={event=>setFontSize(Number(event.target.value))}>
                {[16,17,18,19,20,21,22].map(size=><option key={size} value={size}>{size} px</option>)}
              </select>
              <ChevronDown size={14} aria-hidden/>
            </span>
          </label>}
          {!nativePdf && <button type="button" aria-expanded={outlineOpen} aria-controls="reading-window-outline" disabled={!document} onClick={()=>setOutlineOpen(value=>!value)}><List size={16} aria-hidden/>本段目录</button>}
          {!nativePdf && document && <button type="button" aria-pressed={showNumbers} onClick={() => setShowNumbers(!showNumbers)}>
            <ListOrdered size={16} aria-hidden/>显示行号{showNumbers && <Check size={15} aria-hidden/>}
          </button>}
          <button type="button" onClick={reader.browse}><FolderOpen size={16} aria-hidden/>切换资料</button>
          {!nativePdf && document && document.total_lines > 0 &&
            <form className="reading-line-jump" onSubmit={event => { event.preventDefault(); jumpToLine(); }}>
              <label>行号<input type="number" aria-label="跳转到正文行号" min={1} max={document.total_lines}
                step={1} required value={jumpLine} onChange={event => setJumpLine(event.target.value)}/></label>
              <input type="submit" value="跳转"/>
            </form>}
        </MoreActions>
        <button type="button" aria-label="关闭资料阅读" title="关闭" onClick={reader.close}><X size={18}/></button>
      </div>
      {!nativePdf && document && <progress hidden ref={progress} className="reading-window-progress"
        aria-label="本段阅读进度" title="当前加载内容的阅读进度" max={1}/>}
    </header>
    {document?.file_type === "pdf" && <div className="document-reader-navigation">
      <div className="reading-view-tabs"><button type="button" aria-pressed={pdfMode} onClick={()=>{setPdfMode(true);setSelection(null)}}>PDF 原页</button><button type="button" aria-pressed={!pdfMode} onClick={()=>setPdfMode(false)}>解析文字</button></div>
    </div>}
    {outlineOpen && document ? <nav className="document-outline" id="reading-window-outline" aria-label="当前正文窗口目录">
      <p>当前已载入正文的标题 · L{document.start_line}–L{document.end_line}</p>
      {headings.length ? <ol>{headings.map(heading => <li key={heading.line} className={heading.level>1 ? "outline-subheading" : ""}><button type="button" onClick={()=>locateLine(heading.line)}>{heading.text}<small>L{heading.line}</small></button></li>)}</ol> : <p>这一段没有章节标题，可按行号定位。</p>}
    </nav> : null}
    {nativePdf && document && target ? <Suspense fallback={<div className="reading-empty" role="status">正在载入阅读器…</div>}><PdfReader target={target} revision={document.revision_id} initialPage={locatedPage} onText={()=>setPdfMode(false)}/></Suspense> : null}
    <div className="document-reader-body" hidden={nativePdf} ref={bodyRef} onMouseUp={captureSelection} onKeyUp={captureSelection} onTouchEnd={captureSelection} tabIndex={0} aria-label="可滚动资料正文">
      {reader.loading ? <div className="reading-empty" role="status">正在读取资料正文…</div> : null}
      {reader.error ? <div className="reading-empty" role="alert"><strong>{reader.error}</strong><p>资料被删除或版本变化时，请关闭阅读并重新选择资料。</p><button type="button" onClick={reader.retry}>重试</button>
        {target?.scope === "web" && safeLinkUrl(target.url) && <a href={target.url} target="_blank" rel="noreferrer">打开原网站</a>}{reader.error.includes("正文过长") ? <button type="button" disabled={target?.windowLines===1} onClick={reader.shrinkWindow}>缩小阅读窗口</button> : null}</div> : null}
      {document ? <article className={discussion ? "document-paper discussion-paper" : "document-paper"} style={{fontSize}} data-numbered={showNumbers || undefined}>
        {discussion && <div className="document-reading-label">助手回答需独立核实</div>}
        {web && document.content_truncated && <p className="reading-source-note">阅读时保存的部分正文，内容有截断。</p>}
        {document.evidence_status !== "active" ? <p className="reading-eligibility-note">{document.evidence_status === "excluded" ? "已排除" : "旧版本"}资料：可阅读，不自动恢复为回答证据。</p> : null}
        {document.text.split("\n").map((text,index) => {
          const line = document.start_line+index;
          const heading = /^(#{1,6})\s+(.+)$/.exec(text);
          const clip = discussion && parseVideoLine(text);
          const link = discussion && safeLinkUrl(text);
          const Icon = discussion && heading?.[1] === "##" ? discussionIcons.get(heading[2]) : undefined;
          const highlighted = Boolean(target?.startLine && line>=target.startLine && line<=(target.endLine ?? target.startLine));
          return <div className={`document-text-line${highlighted ? " citation-located" : ""}${heading ? ` document-heading heading-${heading[1].length}` : ""}${!text ? " blank-line" : ""}`} key={line} data-line={line} lang={proseLanguage(text)} dir="auto" tabIndex={-1}>
            {showNumbers && <span className="document-line-number" aria-hidden="true">{line}</span>}
            {Icon && <Icon aria-hidden="true" size={16} strokeWidth={1.8}/>}
            {clip ? <span className="discussion-mark">
              <a href={clip.href} target="_blank" rel="noreferrer" title={clip.visual ? `从约 ${clip.start} 秒开始回看 · ${clip.url}` : clip.url}
                onClick={event => {
                  if (!reader.openSide || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                  event.preventDefault();
                  reader.openSide({url:clip.href, excerpt:clip.description});
                }}>{clip.label} · {clip.stamp} ↗</a>
              <button type="button" disabled={!reader.canAsk || reader.loading || !reader.reviewClip}
                title={reader.reviewClip ? "加入可编辑的研究草稿，确认发送后复查" : "请先处理输入框里的草稿"} onClick={() => reader.reviewClip?.(line)}>复查这段</button>
              <br/>{clip.description}
            </span> : <span>{link ? <a href={link} target="_blank" rel="noreferrer">{text}</a> : heading ? heading[2] : (discussion ? text.replace(/^> /, "") : text) || "\u00a0"}</span>}
          </div>;
        })}
        {!web && !wholeDiscussion && <p className="reading-quote-hint" aria-hidden={!!selection}>
          <TextSelect size={15} aria-hidden/>选中文字即可提问
        </p>}
      </article> : null}
    </div>
    {showActions && <div className={`document-reader-selection${selection ? " has-selection" : ""}`}>
      {web && !selection ? <button type="button" role="switch" aria-checked={reader.following}
        aria-label="跟随阅读" className="follow-toggle" title="仅本页生效，发送时附上可见文字" disabled={!reader.canAsk}
        onClick={() => reader.setFollowing(!reader.following)}>
        <i aria-hidden/>跟随阅读
      </button> : <div>
        <strong>{quoteLabel}</strong>
        <span>先加入草稿，确认后发送</span>
      </div>}
      {selection ? <button type="button" className="reading-clear-selection" aria-label="取消正文选段" onClick={()=>{window.getSelection()?.removeAllRanges();setSelection(null)}}><X size={16}/></button> : null}
      {reader.following && !selection ? <button className="follow-chat" type="button" onClick={reader.showChat}>
        <MessageSquare size={15} aria-hidden/>去提问
      </button> : <button type="button" disabled={(selection?.text.length ?? 0) > 4000 || !reader.canAsk || reader.loading} onClick={()=>{
        if (selection) reader.ask(selection.text, selection.start, selection.end);
        else if (web && bodyRef.current) {
          const visible = visiblePassage(bodyRef.current);
          if (visible.text) reader.ask(visible.text, visible.start, visible.end);
        }
        else if (wholeDiscussion) reader.ask(wholeDiscussion.text, 1, wholeDiscussion.end_line);
      }}><MessageSquare size={15} aria-hidden="true"/>{web ? selection ? "问选中内容" : "问这一屏" : discussion ? selection ? "继续讨论选段" : "接着讨论" : "解释选中文字"}</button>}
    </div>}
    {!nativePdf && paged && !selection && <footer className="document-reader-footer">
      <span>第 {document.start_line}–{document.end_line} 行 · 共 {document.total_lines} 行</span>
      <div>
        <button type="button" aria-label="上一段正文" title="上一段正文" disabled={document.start_line===1}
          onClick={()=>reader.goToLine(Math.max(1,document.start_line-(target?.windowLines ?? 100)))}><ChevronLeft size={17}/></button>
        <button type="button" aria-label="下一段正文" title="下一段正文" disabled={document.end_line===document.total_lines}
          onClick={()=>reader.goToLine(document.end_line+1)}><ChevronRight size={17}/></button>
      </div>
    </footer>}
  </section>;
}
