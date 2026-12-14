import { CheckCircle2, Library, Loader2, LogOut, CircleUserRound, Settings, Upload } from "lucide-react";
import type { DrawerId } from "../../types";
import { ExtensionLauncher } from "../extensions/ExtensionLauncher";
import { RAG_UPLOAD_HELP_TEXT } from "../rag/uploadContract";

function BudgetSummary({ value }: { value: unknown }) {
  const data = value && typeof value === "object" ? value as Record<string, unknown> : {};
  if (data.scope === "unconfigured") return <small>当前未设置预算</small>;
  const { cap_micros: cap, reserved_micros: reserved, remaining_micros: remaining, calls } = data;
  if ((data.scope !== "experiment" && data.scope !== "process") || typeof cap !== "number"
    || typeof reserved !== "number" || typeof remaining !== "number"
    || ![cap,reserved,remaining].every(n => Number.isSafeInteger(n) && n >= 0)) {
    return <small>预算数据暂不可用</small>;
  }
  const money = (n:number) => "¥" + (n/1e6).toFixed(2);
  return <>
    <div>{data.scope === "experiment" ? "实验预算" : "本次服务预算"}<b>{money(cap)}</b></div>
    {cap > 0 && <progress max={cap} value={reserved} aria-label="已预留预算"/>}
    <div>已预留 {money(reserved)}<strong>剩余 {money(remaining)}</strong></div>
    <small>{typeof calls === "number" && Number.isSafeInteger(calls) ? <>{calls} 次调用预留<br/></> : null}扣费以服务商账单为准</small>
  </>;
}

export function WorkspaceActions({budget,serviceOnline,onRefresh,onUploadClick,onOpenDrawer,onEndSession,isEndingSession,isSending,canClose,closureLabel}: {
  budget?:unknown; serviceOnline?:boolean; onRefresh?:()=>Promise<void>;
  onUploadClick:()=>void;onOpenDrawer:(drawer:DrawerId)=>void;onEndSession:()=>void;
  isEndingSession?:boolean;isSending:boolean;canClose:boolean;closureLabel:string|null;
}) {
  const openFromMenu=(drawer:DrawerId,target:HTMLButtonElement)=>{
    const menu=target.closest("details"); menu?.removeAttribute("open");
    menu?.querySelector<HTMLElement>("summary")?.focus();onOpenDrawer(drawer);
  };
  return (
    <div className="workspace-navigation-actions" aria-label="工作台工具">
          {closureLabel && canClose ? (
            <button
              aria-label={closureLabel}
              className="end-session-button"
              disabled={isEndingSession || isSending || !canClose}
              onClick={onEndSession}
              type="button"
              title="整理本次学习成果（确认后才写入）"
            >
              {isEndingSession ? <Loader2 className="spin" size={16} /> : <LogOut size={16} />}
              {closureLabel}
            </button>
          ) : null}
          <button
            aria-label="上传学习资料"
            className="sidebar-upload-button"
            onClick={onUploadClick}
            type="button"
            title={`上传学习资料。${RAG_UPLOAD_HELP_TEXT}`}
          >
            <Upload size={16} />
            <span>上传资料</span>
          </button>
          <details className="workspace-menu" onToggle={event=>{if(event.currentTarget.open) void onRefresh?.();}}>
            <summary aria-label="个人工作区，打开更多学习工具" className="workspace-menu-trigger" title="个人工作区 · 设置与工具">
              <CircleUserRound size={16} />
              <span>个人工作区</span>
            </summary>
            <div className="workspace-menu-popover" role="menu">
              <section className="workspace-usage" aria-label="用量与预算">
                <div><b>个人工作区</b><small>{serviceOnline ? "服务在线" : "连接待确认"}</small></div>
                <BudgetSummary value={budget}/>
              </section>
              <button onClick={(event) => openFromMenu("sources", event.currentTarget)} role="menuitem" type="button">
                <Library size={16} />
                <span><strong>资料与来源</strong><small>查看回答引用和已上传资料</small></span>
              </button>
              <button onClick={(event) => openFromMenu("memory", event.currentTarget)} role="menuitem" type="button">
                <CheckCircle2 size={16} />
                <span><strong>学习成果</strong><small>整理并确认本次学习沉淀</small></span>
              </button>
              <button onClick={(event) => openFromMenu("settings", event.currentTarget)} role="menuitem" type="button">
                <Settings size={16} />
                <span><strong>设置</strong><small>调整学习体验、资料使用与隐私</small></span>
              </button>

              <ExtensionLauncher onOpen={openFromMenu} />
            </div>
          </details>
          </div>
  );
}
