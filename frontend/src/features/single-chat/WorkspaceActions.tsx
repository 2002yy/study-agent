import { useEffect, useRef } from "react";
import { CheckCircle2, ChevronDown, Library, Loader2, LogOut, CircleUserRound, Settings, Upload } from "lucide-react";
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
  const money = (n:number) => n > 0 && n < 1000 ? "< ¥0.001" : "¥" + (n/1e6).toFixed(n > 0 && n < 100000 ? 3 : 2);
  const {reconciled_micros: reconciled, gross_reserved_micros: gross} = data;
  const verified = typeof reconciled === "number" && Number.isSafeInteger(reconciled)
    && reconciled > 0 && reconciled <= reserved;
  return <details className="budget-breakdown">
    <summary><span>{data.scope === "experiment" ? "实验限额" : "服务限额"}</span><b>{money(cap)}</b><ChevronDown size={16} aria-hidden/></summary>
    {cap > 0 && <progress max={cap} value={reserved} aria-label="预算占用"/>}
    <div>{verified || data.scope === "process" ? "预算占用" : "已预留"} <span>{money(reserved)}</span></div>
    {verified && <>
      <div>按用量计入 <span>{money(reconciled)}</span></div>
      <div>待核实预留 <span>{money(reserved - reconciled)}</span></div>
      {typeof gross === "number" && Number.isSafeInteger(gross) && gross > reserved &&
        <div>累计释放 <span>{money(gross - reserved)}</span></div>}
    </>}
    <div className="budget-available">预算剩余 <span>{money(remaining)}</span></div>
    <small>{typeof calls === "number" && Number.isSafeInteger(calls) ? <>{calls} 次调用。 </> : null}按峰时价计入，含缓存优惠。未核实部分保留预估上限。</small>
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
    <small>本次启动后 · {calls} 次响应</small>
    {observed > 0 && <div className="usage-tokens">
      <span>输入 Token <b>{prompt.toLocaleString("zh-CN")}</b></span>
      <span>输出 Token <b>{output.toLocaleString("zh-CN")}</b></span>
      {hits > 0 && <span>缓存命中 <b>{hits.toLocaleString("zh-CN")}</b></span>}
    </div>}
    {priced < calls && <small>{calls - priced} 次缺少用量或价格，未计入估算</small>}
    {showCost && <small>已计缓存和峰谷价，实付以账单为准。</small>}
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
          <details ref={menuRef} className="workspace-menu" onKeyDown={event=>{
            if (event.key !== "Escape" || !event.currentTarget.open) return;
            event.stopPropagation();
            event.currentTarget.open = false;
            event.currentTarget.querySelector("summary")?.focus();
          }} onToggle={event=>{if(event.target === event.currentTarget && event.currentTarget.open) void onRefresh?.();}}>
            <summary aria-label="个人工作区，打开更多学习工具" className="workspace-menu-trigger" title="个人工作区 · 设置与工具">
              <CircleUserRound size={16} />
              <span>个人工作区</span><span aria-hidden="true" className="workspace-chevron"/>
            </summary>
            <div className="workspace-menu-popover" role="menu">
              <section className="workspace-usage" aria-label="用量与预算">
                <div><b>个人工作区</b><small className={serviceOnline ? "service-online" : undefined}>{serviceOnline ? "服务在线" : "连接待确认"}</small></div>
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
          </div>
  );
}
