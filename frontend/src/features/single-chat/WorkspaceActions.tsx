import { useEffect, useRef } from "react";
import { CheckCircle2, Library, Loader2, NotebookPen, UserRound, Settings, Upload } from "lucide-react";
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
  const gross = data.gross_reserved_micros;
  const metered = typeof gross === "number" && Number.isSafeInteger(gross) && gross > reserved;
  return <details className="budget-breakdown">
    <summary>{data.scope === "experiment" ? "实验限额" : "服务限额"} <b>{money(cap)}</b></summary>
    {cap > 0 && <progress max={cap} value={reserved} aria-label={metered ? "已占用预算" : "已预留预算"}/>}
    <div>{metered ? "已占用" : "已预留"} {money(reserved)}</div>
    <div>预算剩余 {money(remaining)}</div>
    {metered ? <small>累计释放 {money(gross - reserved)}。已核对的用量按峰时价计入，未确认的请求保留全额预留。</small>
      : <small>{typeof calls === "number" && Number.isSafeInteger(calls) ? <>{calls} 次调用预留<br/></> : null}预留包含最大输出和重试，未按实际用量扣减。</small>}
  </details>;
}

function ModelUsage({ value }: { value: unknown }) {
  const data = value && typeof value === "object" ? value as Record<string, unknown> : {};
  const {calls, priced_calls: priced, estimated_cost_cny: cost, prompt_tokens: prompt,
    completion_tokens: output, cached_tokens: hits, usage_calls: observed} = data;
  const count = (n: unknown): n is number => typeof n === "number" && Number.isSafeInteger(n) && n >= 0;
  if (!count(calls) || !count(priced) || !count(observed) || priced > observed || observed > calls
    || !count(prompt) || !count(output) || !count(hits)) return <small>用量暂不可用</small>;
  if (!calls) return <small>服务启动后暂无用量记录</small>;
  const showCost = priced > 0 && typeof cost === "number" && Number.isFinite(cost) && cost > 0;
  return <>
    <div className="usage-estimate">
      <span>{priced < calls ? "部分费用估算" : "模型费用估算"}</span>
      <b>{showCost ? (cost < 0.001 ? "< ¥0.001" : "¥" + cost.toFixed(cost < 0.1 ? 3 : 2)) : "暂不可估"}</b>
    </div>
    <small>服务启动至今 · {calls} 次响应</small>
    {observed > 0 && <div className="usage-tokens">
      <span>输入 {prompt.toLocaleString("zh-CN")}</span>
      <span>输出 {output.toLocaleString("zh-CN")}</span>
      {hits > 0 && <span>缓存命中 {hits.toLocaleString("zh-CN")}</span>}
      <span>单位为 Token</span>
    </div>}
    {priced < calls && <small>{calls - priced} 次缺少用量或价格，未计入估算</small>}
    {showCost && <small>按缓存与峰谷价估算，实付以账单为准。</small>}
  </>;
}

export function WorkspaceActions({usage,budget,serviceOnline,onRefresh,onUploadClick,onOpenDrawer,onEndSession,isEndingSession,isSending,canClose,closureLabel}: {
  usage?:unknown; budget?:unknown; serviceOnline?:boolean; onRefresh?:()=>Promise<void>;
  onUploadClick:()=>void;onOpenDrawer:(drawer:DrawerId)=>void;onEndSession:()=>void;
  isEndingSession?:boolean;isSending:boolean;canClose:boolean;closureLabel:string|null;
}) {
  const menuRef = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const dismiss = (event: Event) => {
      const menu = menuRef.current;
      if (menu?.open && event.target instanceof Node && !menu.contains(event.target)) menu.open = false;
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, []);
  const openFromMenu=(drawer:DrawerId,target:HTMLButtonElement)=>{
    const menu=target.closest("details"); menu?.removeAttribute("open");
    menu?.querySelector<HTMLElement>("summary")?.focus();onOpenDrawer(drawer);
  };
  return (
    <div className="workspace-navigation-actions" aria-label="工作台工具">
      <div className="workspace-shortcuts">
        {closureLabel && canClose ? (
          <button
            aria-label={closureLabel}
            className="end-session-button"
            disabled={isEndingSession || isSending || !canClose}
            onClick={onEndSession}
            type="button"
            title="整理本次学习成果（确认后才写入）"
          >
            {isEndingSession ? <Loader2 className="spin" size={16} /> : <NotebookPen size={16} />}
            <span>{closureLabel}</span>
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
      </div>
      <div className="workspace-account">
        <details ref={menuRef} className="workspace-menu" onKeyDown={event=>{
          if (event.key !== "Escape" || !event.currentTarget.open) return;
          event.stopPropagation();
          event.currentTarget.open = false;
          event.currentTarget.querySelector("summary")?.focus();
        }} onToggle={event=>{if(event.target === event.currentTarget && event.currentTarget.open) void onRefresh?.();}}>
          <summary aria-label="个人工作区，打开更多学习工具" className="workspace-menu-trigger" title="个人工作区 · 设置与工具">
            <UserRound size={16} aria-hidden="true" />
            <span>个人工作区<small className="workspace-service" data-online={serviceOnline}>{serviceOnline ? "服务在线" : "连接待确认"}</small></span><span aria-hidden="true" className="workspace-chevron"/>
          </summary>
          <div className="workspace-menu-popover" role="menu">
            <section className="workspace-usage" aria-label="用量与预算">
              <div><b>用量与预算</b><small className={serviceOnline ? "service-online" : undefined}>{serviceOnline ? "服务在线" : "连接待确认"}</small></div>
              <ModelUsage value={usage}/>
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
        <button type="button" className="workspace-settings" title="设置" aria-label="打开设置"
          onClick={() => {
            if (menuRef.current) menuRef.current.open = false;
            onOpenDrawer("settings");
          }}>
          <Settings size={18} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
