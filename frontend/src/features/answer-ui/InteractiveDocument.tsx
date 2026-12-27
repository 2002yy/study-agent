import { useEffect, useId, useMemo, useRef, useState } from "react";
import { AnswerSource } from "../../components/AnswerSource";
import { ArrowUpRight, CodeXml, Ellipsis, GitBranch, PanelsTopLeft, ScanLine, History, Maximize2, Minimize2, RotateCcw, Square, Play } from "lucide-react";
import { interactiveFollowup, makeInteractiveDocument, stateText, type InteractiveCard } from "./interactiveRuntime";
import { parseLayoutDiagnostics } from "./layoutDiagnostics";
import { formatRepairFeedback, type RepairIssue } from "./repairFeedback";
import { loadInteractiveState, saveInteractiveState } from "../../api";
import { loadThreeSource } from "./threeSource";
import "./interactiveDocument.css";

export function InteractiveDocument({ card, onDraft, onRestoreBase, sessionId, exampleContext }: { exampleContext?: string; card: InteractiveCard; onDraft?: (prompt: string, repair?: { id: string; revision: number }) => void; onRestoreBase?: (target: { id: string; revision: number; title: string }) => void; sessionId?: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const missingCanvasScript = useMemo(() => {
    const template = window.document.createElement("template");
    template.innerHTML = card.html;
    const content = template.content;
    return content.querySelector("canvas") && content.querySelector("button,input") &&
      !Array.from(content.querySelectorAll("script")).some(script => script.textContent?.trim());
  }, [card.html]);
  const instance = useId();
  const [generation, setGeneration] = useState(0);
  const [running, setRunning] = useState(true);
  const [showTools, setShowTools] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [height, setHeight] = useState(360);
  const [status, setStatus] = useState("正在准备交互…");
  const [error, setError] = useState("");
  const [diagnostics, setDiagnostics] = useState<RepairIssue[] | null>(null);
  const [diagnosticStatus, setDiagnosticStatus] = useState("");
  const diagnosticTimer = useRef<number | null>(null);
  const [state, setState] = useState<string | null>(null);
  const [savedState, setSavedState] = useState<{ state: Record<string, unknown>; revision: number } | null>(null);
  const [restoreNote, setRestoreNote] = useState("");
  const seenInitialRef = useRef(false);
  const generationRef = useRef(0);
  const saveTimerRef = useRef<number | null>(null);
  const saveInFlightRef = useRef(false);
  const queuedSaveRef = useRef<{ snapshot: Record<string, unknown>; generation: number } | null>(null);
  const restorePendingRef = useRef(false);
  const restoreTimerRef = useRef<number | null>(null);
  const channel = `${instance}:${generation}`;
  const needsThree = card.capabilities?.includes("three") === true;
  const [threeSource, setThreeSource] = useState<string | null>(null);
  useEffect(() => {
    if (!needsThree) { setThreeSource(null); return; }
    let cancelled = false;
    loadThreeSource().then(source => { if (!cancelled) setThreeSource(source); })
      .catch(() => { if (!cancelled) { setError("本地 Three.js 能力加载失败，请重新运行。"); setStatus("交互未能运行"); } });
    return () => { cancelled = true; };
  }, [needsThree, generation]);
  const document = useMemo(() => needsThree && !threeSource ? null : makeInteractiveDocument(card.html, channel, needsThree ? ["three"] : undefined, threeSource ?? undefined), [card.html, channel, needsThree, threeSource]);
  const cancelPendingSave = () => {
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = null;
  };
  const writeSnapshot = (snapshot: Record<string, unknown>, generation: number) => {
    if (!sessionId || generationRef.current !== generation) return;
    saveInFlightRef.current = true;
    saveInteractiveState(sessionId!, card.id, card.revision, snapshot)
      .then(result => setSavedState({ state: result.state, revision: result.revision }))
      .catch(() => {})
      .finally(() => {
        saveInFlightRef.current = false;
        const queued = queuedSaveRef.current;
        queuedSaveRef.current = null;
        // One write at a time, latest wins: an older request finishing late can
        // never land after a newer value has already been captured.
        if (queued) writeSnapshot(queued.snapshot, queued.generation);
      });
  };
  const cancelRestoreWait = () => {
    if (restoreTimerRef.current !== null) window.clearTimeout(restoreTimerRef.current);
    restoreTimerRef.current = null;
    restorePendingRef.current = false;
  };
  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    loadInteractiveState(sessionId, card.id, card.revision)
      .then(snapshot => { if (!cancelled) setSavedState({ state: snapshot.state, revision: snapshot.revision }); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [sessionId, card.id, card.revision]);
  useEffect(() => () => { cancelPendingSave(); cancelRestoreWait(); if (diagnosticTimer.current !== null) window.clearTimeout(diagnosticTimer.current); }, []);
  useEffect(() => {
    if (!running || !document) return;
    const receive = (event: MessageEvent) => {
      if (!frame.current || event.source !== frame.current.contentWindow || event.origin !== "null") return;
      const data: unknown = event.data;
      if (!data || typeof data !== "object" || !("channel" in data) || data.channel !== channel || !("type" in data) || !("value" in data)) return;
      if (data.type === "state") {
        const text = stateText(data.value);
        if (text) {
          setState(text);
          if (restorePendingRef.current) {
            restorePendingRef.current = false;
            if (restoreTimerRef.current !== null) window.clearTimeout(restoreTimerRef.current);
            restoreTimerRef.current = null;
            setRestoreNote("已恢复上次状态。");
          }
          if (!seenInitialRef.current) {
            // Only the first publish after mount/restart is the document's own
            // initial state. Later publishes are user actions even when the
            // value happens to equal the initial one again.
            seenInitialRef.current = true;
            return;
          }
          if (sessionId) {
            const scheduledFor = generationRef.current;
            const snapshot = JSON.parse(text) as Record<string, unknown>;
            cancelPendingSave();
            saveTimerRef.current = window.setTimeout(() => {
              saveTimerRef.current = null;
              if (generationRef.current !== scheduledFor) return;
              if (saveInFlightRef.current) {
                queuedSaveRef.current = { snapshot, generation: scheduledFor };
                return;
              }
              writeSnapshot(snapshot, scheduledFor);
            }, 800);
          }
          if (restorePendingRef.current) {
            restorePendingRef.current = false;
            if (restoreTimerRef.current !== null) window.clearTimeout(restoreTimerRef.current);
            restoreTimerRef.current = null;
            setRestoreNote("已恢复上次状态。");
          }
        }
      }
      if (data.type === "height" && typeof data.value === "number" && Number.isFinite(data.value)) setHeight(Math.min(720, Math.max(180, data.value + 2)));
      if (data.type === "ready") setStatus("可交互");
      if (data.type === "restore_unavailable") {
        cancelRestoreWait();
        setRestoreNote("这个版本没有实现状态恢复，只能从初始状态重新操作。");
      }
      if (data.type === "error" && typeof data.value === "string") { setError(data.value.slice(0, 500)); setStatus("部分交互未能运行"); }
      if (data.type === "diagnostics") {
        if (diagnosticTimer.current !== null) window.clearTimeout(diagnosticTimer.current);
        const measured = parseLayoutDiagnostics(data.value);
        setDiagnostics(measured);
        setDiagnosticStatus(measured ? "已收到页面自报的排版线索（未经独立核验）" : "读取排版数据失败；无法判断排版是否合格。");
      }
    };
    window.addEventListener("message", receive);
    const timer = window.setTimeout(() => setStatus(current => current === "正在准备交互…" ? "界面未就绪，可重新运行或请模型修复" : current), 8000);
    return () => { window.removeEventListener("message", receive); window.clearTimeout(timer); };
  }, [channel, running, sessionId, card.id, card.revision, document]);
  const restart = () => {
    // A rebuilt document is a new generation: drop pending writes for the old
    // one and let its first publish count as initial state again.
    cancelPendingSave();
    cancelRestoreWait();
    queuedSaveRef.current = null;
    seenInitialRef.current = false;
    generationRef.current += 1;
    setRestoreNote("");
    setState(null);
    setError("");
    if (diagnosticTimer.current !== null) window.clearTimeout(diagnosticTimer.current);
    setDiagnostics(null); setDiagnosticStatus("");
    setStatus("正在准备交互…");
    setRunning(true);
    setGeneration(n => n + 1);
  };
  const restoreSavedState = () => {
    if (!savedState) return;
    cancelRestoreWait();
    restorePendingRef.current = true;
    restoreTimerRef.current = window.setTimeout(() => {
      restoreTimerRef.current = null;
      if (!restorePendingRef.current) return;
      restorePendingRef.current = false;
      setRestoreNote("已发送恢复请求，但界面没有回报状态。");
    }, 1500);
    setRestoreNote("");
    frame.current?.contentWindow?.postMessage({ channel, type: "restore", value: savedState.state }, "*");
  };
  if (missingCanvasScript) return <div className="interactive-document">
    <h3>{card.title}</h3>
    <p role="alert">这份模拟器缺少绘图脚本，调整控件不会更新画布。</p>
    {onDraft && card.revision < 999 && <button type="button" onClick={() =>
      onDraft(`请修复「${card.title}」第 ${card.revision} 版。补齐内联脚本，完成初始绘图、参数变化重绘、暂停和重置，保留原有假设与控件。请返回完整可运行版本。`,
        { id: card.id, revision: card.revision })}>补全模拟器草稿</button>}
    <details><summary>查看原始代码</summary><pre>{card.html}</pre></details>
  </div>;
  const question = exampleContext && state ? JSON.parse(state)?.追问 : null;
  return <div className={`interactive-document${expanded ? " is-expanded" : ""}`}>
    {!exampleContext && <div className="interactive-toolbar">
      <h3><PanelsTopLeft size={20} aria-hidden />{card.title}</h3>
      <div className="interactive-tools">
        <button type="button" aria-label="重置" onClick={restart} title="恢复初始状态"><RotateCcw size={17} /></button>
        <button type="button" title={running ? "停止" : "运行"} aria-label={running ? "停止" : "运行"} onClick={() => { if (running) setRunning(false); else restart(); }}>
          {running ? <Square size={15} /> : <Play size={16} />}
        </button>
        <button type="button" title={expanded ? "收起" : "展开"} aria-label={expanded ? "收起" : "展开"} aria-pressed={expanded} onClick={() => setExpanded(value => !value)}>
          {expanded ? <Minimize2 size={17} /> : <Maximize2 size={17} />}
        </button>
      </div>
    </div>}
    <p className="interactive-summary">{card.summary}</p>
    {!exampleContext && <div role="status" className="interactive-status" data-ready={!error && running && status === "可交互"}>
      {error ? "部分交互未能运行" : running ? status : "已停止"}
    </div>}
    {running ? document ? <iframe key={channel} ref={frame} title={`${card.title}，版本 ${card.revision}，交互画布`} sandbox="allow-scripts" referrerPolicy="no-referrer" allow="camera 'none'; microphone 'none'; geolocation 'none'; clipboard-read 'none'; clipboard-write 'none'" srcDoc={document} style={{ height: expanded ? "min(78vh, 1000px)" : height }} /> : <p role="status">{error ? "本地 3D 能力未就绪。" : "正在加载本地 3D 能力…"}</p>
      : <p className="interactive-stopped">交互已停止。文字说明和当前状态仍然保留。</p>}
    {error ? <p className="interactive-error" role="alert">{error}</p> : null}
    <div className="interactive-footer">
      <button type="button" className="interactive-continue"
        aria-label={error && !exampleContext ? "请模型修复" : "带着当前状态继续问"} title="把当前观察填入追问草稿" disabled={!onDraft || (!!exampleContext && typeof question !== "string")} onClick={() => {
        if (exampleContext) {
          onDraft?.(`${exampleContext}\n${question}`);
          return;
        }
        const prompt = interactiveFollowup(card, state, error);
        if (error) onDraft?.(prompt, { id: card.id, revision: card.revision });
        else onDraft?.(prompt);
      }}>{error && !exampleContext ? "请模型修复" : exampleContext ? "带着当前状态继续问" : "继续追问"}<ArrowUpRight size={16} /></button>
      {savedState && savedState.revision === card.revision ? (
        <button type="button" className="interactive-restore" onClick={restoreSavedState}><History size={14} /><span>恢复上次状态</span></button>
      ) : null}
      {savedState && savedState.revision !== card.revision ? (
        <span className="interactive-restore-note" role="status">上次状态属于版本 {savedState.revision}，不能直接恢复到版本 {card.revision}。</span>
      ) : null}
      {restoreNote ? <span className="interactive-restore-note" role="status">{restoreNote}</span> : null}
      <span className="interactive-hint">{exampleContext ? "本地范例 · 追问只填入草稿" : error ? "修复只填入草稿" : "追问只填入草稿 · AI 生成，请核对结果"}</span>
      {!exampleContext && <button type="button" className="interactive-more" title="版本、源码与排版检查"
        aria-label="更多交互操作" aria-controls={instance} aria-expanded={showTools} onClick={() => setShowTools(value => !value)}>
        <Ellipsis size={19} />
      </button>}
    </div>
    <div id={instance} className="interactive-meta" hidden={!exampleContext && !showTools}>
      {!exampleContext && <span className="interactive-version">版本 {card.revision}</span>}
      {!exampleContext && <button type="button" className="interactive-restore" disabled={!onRestoreBase} onClick={() => onRestoreBase?.({ id: card.id, revision: card.revision, title: card.title })} title="从这一版的源码重新开始"><GitBranch size={16} />以此版本为基础继续</button>}
      <details className="interactive-source"><summary><CodeXml size={16} aria-hidden/> 查看 HTML 源码</summary>
        <AnswerSource language="HTML" source={card.html} />
      </details>
      {!exampleContext && <details className="interactive-inspector">
        <summary><ScanLine size={16} aria-hidden />状态与排版检查</summary>
        <p>当前参数可随追问发送，刷新后从初始状态开始。</p>
        <pre>{state ? JSON.stringify(JSON.parse(state), null, 2) : "尚未提供状态"}</pre>
        <section aria-label="界面排版检查">
          <p>页面内测量属于自报数据，可被生成脚本影响；只能用于定位疑似问题，不构成独立验收。</p>
          <button type="button" disabled={!running || !document} onClick={() => {
            setDiagnostics(null); setDiagnosticStatus("正在收集页面自报线索…");
            if (diagnosticTimer.current !== null) window.clearTimeout(diagnosticTimer.current);
            diagnosticTimer.current = window.setTimeout(() => {
              setDiagnostics(null); setDiagnosticStatus("未收到页面自报线索；无法判断是否合格。");
            }, 3000);
            frame.current?.contentWindow?.postMessage({ channel, type: "diagnose" }, "*");
          }}>检查排版</button>
          {diagnosticStatus ? <p role="status">{diagnosticStatus}</p> : null}
          {diagnostics ? diagnostics.length ? <>
            <p>页面自报 {diagnostics.length} 项疑似排版问题（尚未独立确认）：</p>
            <ul>{diagnostics.map((issue, index) => <li key={index}>{issue.elementId} · {issue.checkId}：实测 {issue.measured?.toFixed(1)} {issue.unit}，阈值 {issue.threshold} {issue.unit}</li>)}</ul>
            <button type="button" disabled={!onDraft || card.revision >= 999} onClick={() => onDraft?.(formatRepairFeedback(card, diagnostics) + "\n页面自报时的参数与观察（未经独立核验）：" + (state ?? "尚未提供，请保留原始参数。"), { id: card.id, revision: card.revision })}>生成修复草稿</button>
          </> : <p>页面未报告所覆盖项目的异常；自报结果可能被脚本伪造，不能视为排版通过或任务正确。</p> : null}
        </section>
      </details>}
    </div>
  </div>;
}
