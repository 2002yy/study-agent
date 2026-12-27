import { useState } from "react";
import { BookOpen, ChevronDown, ChevronRight, FileText, FolderOpen, PanelsTopLeft } from "lucide-react";
import { discussionTitle } from "../rag/discussion";
import { useReadingWorkspace } from "./ReadingContext";

export function ReadingLibraryNavigation() {
  const reader=useReadingWorkspace();
  const [expanded, setExpanded] = useState(false);
  if(!reader)return null;
  const currentId = reader.target?.scope === "knowledge" ? reader.target.documentId : undefined;
  const shown = expanded ? reader.documents : reader.documents.filter(item => item.document_id === currentId);
  const canExpand = reader.documents.some(item => item.document_id !== currentId);
  return <section className="reading-library-navigation" aria-label="资料导航">
    <div className="reading-library-heading"><span>资料</span></div>
    <div className="reading-library-row">
      <button className="reading-library-open" type="button" onClick={reader.browse} aria-label="管理阅读资料" title="资料库">
        <FolderOpen size={18}/><span>资料库<small>打开正文，边读边聊</small></span>
        {!canExpand && <ChevronRight size={14}/>}
      </button>
      {canExpand && <button className="reading-library-toggle" type="button"
        aria-expanded={expanded} aria-label={expanded ? "收起资料列表" : "展开资料列表"}
        title={expanded ? "收起资料列表" : "展开资料列表"} onClick={() => setExpanded(value => !value)}>
        {expanded ? <ChevronDown size={16}/> : <ChevronRight size={16}/>}
      </button>}
    </div>
    {reader.openSide && <div className="reading-library-row">
      <button type="button" className="reading-library-open" aria-label="边看边聊" title="边看边聊 · 文章和视频"
        onClick={() => reader.side ? reader.showReader() : reader.openSide?.()}>
        <PanelsTopLeft size={18}/><span>边看边聊</span>
      </button>
    </div>}
    {reader.target && reader.target.scope !== "knowledge" ? <button type="button" className="reading-library-document is-current" onClick={reader.showReader}><BookOpen size={17}/><span><strong>{reader.document?.title || "当前资料"}</strong><small>{reader.target.scope === "session" ? "本会话附件" : "正在阅读"}</small></span></button>:null}
    <div className="reading-library-documents">
      {shown.map(doc => {
        const discussion = discussionTitle(doc.title);
        const title = discussion?.replace(/^讨论摘记 · /, "") ?? doc.title;
        const active = currentId === doc.document_id;
        return <button key={doc.document_id} type="button" title={title}
          className={`reading-library-document${active ? " is-current" : ""}`}
          aria-current={active ? "page" : undefined}
          onClick={() => reader.open({scope:"knowledge", documentId:doc.document_id, revision:doc.revision_id, sourcePath:doc.source_path})}>
          <FileText size={16}/>
          <span><strong>{title}</strong><small>{discussion ? "讨论摘记" : doc.file_type.toUpperCase()} · 长期资料</small></span>
        </button>;
      })}
    </div>
  </section>;
}
