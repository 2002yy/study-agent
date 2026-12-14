import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChartBar, ChartLine, Check, Copy, Maximize2, MessageCirclePlus, X } from "lucide-react";
import { MoreActions } from "../../components/MoreActions";
import { chartDelta, chartRows, type ChartCard } from "./answerUiProtocol";

type Props = { card: ChartCard; onDraft?: (prompt: string) => void };

export function AnswerChart({ card, onDraft }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const asking = useRef(false);
  const [expanded, expand] = useState(false);
  const [mode, setMode] = useState(card.view ?? "bar");
  const [index, select] = useState(0);
  const [hover, preview] = useState<number | null>(null);
  const [copy, setCopy] = useState("");
  const plot = useRef<HTMLDivElement>(null);
  const expandButton = useRef<HTMLButtonElement>(null);
  const [width, setWidth] = useState(650);
  useLayoutEffect(() => {
    const node = plot.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const update = () => setWidth(Math.max(260, Math.min(710, node.clientWidth)));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    return () => observer.disconnect();
  }, [mode, expanded]);
  useEffect(() => {
    if (!copy) return;
    const timer = window.setTimeout(() => setCopy(""), 3000);
    return () => window.clearTimeout(timer);
  }, [copy]);
  const { comparison, points } = card;
  const current = points[index];
  const rows = chartRows(card);
  const delta = current.baseline === undefined ? null : chartDelta(current.value, current.baseline);
  const unit = card.unit ?? "";
  const values = points.flatMap(p => p.baseline === undefined ? [p.value] : [p.value, p.baseline]);
  const scaled = mode === "line" && Math.min(...values) !== Math.max(...values);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const magnitude = 10 ** Math.floor(Math.log10((high - low) / 4));
  const tick = [1, 2, 2.5, 5, 10].map(n => n * magnitude).find(n => n >= (high - low) / 4);
  const min = scaled && tick ? Math.floor(low / tick) * tick : Math.min(0, low);
  const upper = scaled && tick ? Math.ceil(high / tick) * tick : Math.max(0, high);
  const max = upper === min ? min + 1 : upper;
  const range = max - min;
  const intervals = scaled && tick ? Math.max(1, Math.round(range / tick)) : 4;
  const position = (value: number) => (value - min) / range * 100;
  const end = width - 36;
  const step = (end - 76) / (points.length - 1);
  const labelWidth = Math.max(...points.map(p => Math.min(5, p.label.length))) * 13 + 10;
  const interval = Math.max(1, Math.ceil(labelWidth / step));
  const showLabel = (i: number) => i === 0 || i === points.length - 1 || (i % interval === 0 && i + interval < points.length);
  const x = (i: number) => 76 + i * step;
  const y = (v: number) => 227 - position(v) * 2.1;
  const series = comparison ? ["value", "baseline"] as const : ["value"] as const;
  const active = hover ?? index;
  const prompt = comparison
    ? `请解释「${card.title}」的这组差异（${rows[index]}），列出依据和假设。`
    : `请解释「${card.title}」中「${current.label}」的 ${current.value}${unit} 是怎么得到的，列出依据和假设。`;

  async function copyData() {
    try {
      await navigator.clipboard.writeText([card.title, ...rows].join("\n"));
      setCopy("已复制数据");
    } catch { setCopy("复制失败，请从完整数据表中选取"); }
  }

  const body = <>
    <div className="chart-heading">
      <h3>{card.title}</h3>
      <div className="chart-actions">
        <button type="button" title="复制图表数据" aria-label="复制图表数据" onClick={copyData}>
          {copy === "已复制数据" ? <Check aria-hidden="true" size={17}/> : <Copy aria-hidden="true" size={17}/>}
        </button>
        <button type="button" ref={expandButton} title={expanded ? "关闭大图" : "放大图表"} aria-label={expanded ? "关闭大图" : "放大图表"}
          onClick={() => {
            if (expanded) dialog.current?.close();
            else { dialog.current?.showModal(); expand(true); }
          }}>{expanded ? <X aria-hidden="true" size={18}/> : <Maximize2 aria-hidden="true" size={17}/>}</button>
        {!comparison && <MoreActions label="图表类型">
          <button type="button" aria-pressed={mode === "bar"} onClick={() => setMode("bar")}><ChartBar aria-hidden="true" size={16}/>条形图</button>
          <button type="button" aria-pressed={mode === "line"} onClick={() => setMode("line")}><ChartLine aria-hidden="true" size={16}/>折线图</button>
        </MoreActions>}
      </div>
    </div>
    {copy && <small role="status" className={copy === "已复制数据" ? "visually-hidden" : ""}>{copy}</small>}
    <div className="chart-key">
      {comparison && <><span>{comparison.current}</span><span>{comparison.baseline}</span></>}
      {unit && <small>单位：{unit}</small>}
    </div>
    {mode === "bar" ? <ul className="answer-bars" aria-label={`${card.title}，条形图`}>
      {card.points.map((point, index) => <li key={index}>
        <span className="answer-bar-label">{point.label}</span>
        <span className="answer-bar-track" aria-hidden="true">
          <span className="answer-bar-zero" style={{ left: `${position(0)}%` }} />
          <span className="answer-bar-fill" style={{ left: `${Math.min(position(0), position(point.value))}%`, width: `${Math.abs(point.value) / range * 100}%` }} />
        </span>
        <span className="answer-bar-value">{point.value.toLocaleString()}</span>
      </li>)}
    </ul> : <div className="answer-chart-scroll" role="region" aria-label="折线图画布" tabIndex={0}>
      <div className="chart-plot" ref={plot} onPointerLeave={() => preview(null)}>
        <svg viewBox={`0 0 ${width} 265`} role="img" aria-label={`${card.title}，折线图，${points.length} 项；完整数值在下方表格`}>
          {Array.from({length: intervals+1}, (_,i) => {
            const value = min + range * i / intervals;
            const label = String(Number(value.toPrecision(8)));
            return <g key={i}>
              <line x1="76" x2={end} y1={y(value)} y2={y(value)} className="answer-grid"/>
              <text x="66" y={y(value)+5} textAnchor="end">{label.length > 8 ? value.toExponential(1) : label}</text>
            </g>;
          })}
          <line x1={x(active)} x2={x(active)} y1="14" y2="228" stroke="#c8d0d6"/>
          {series.map(key => <g key={key} fill={key === "value" ? "#2568ce" : "#138261"}>
            <polyline points={points.map((p,i) => `${x(i)},${y(p[key]!)}`).join(" ")}
              stroke={key === "value" ? "#2568ce" : "#138261"} strokeDasharray={key === "value" ? undefined : "6 3"} strokeWidth="2" fill="none"/>
            {points.map((p,i) => <circle key={i} cx={x(i)} cy={y(p[key]!)} r={active === i ? 5 : 3.5} stroke="white" strokeWidth="1.5"/>)}
          </g>)}
          {points.map((p,i) => <g key={i}>
            {showLabel(i) && <text x={x(i)} y="251" textAnchor="middle">{p.label.slice(0,5)}</text>}
            <rect x={x(i)-step/2} y="4" width={step} height="246" fill="transparent" cursor="pointer"
              onPointerMove={e => { if (e.pointerType === "mouse") preview(i); }}
              onClick={() => { select(i); preview(null); }}/>
          </g>)}
        </svg>
        {hover !== null && <div className="chart-tip" style={{left:x(hover)*100/width+"%", transform:x(hover) > width/2 ? "translateX(-105%)" : "translateX(5%)"}}>
          <strong>{points[hover].label}</strong>
          <span>{comparison?.current ?? "数值"}　{points[hover].value}{unit}</span>
          {comparison && <><span>{comparison.baseline}　{points[hover].baseline}{unit}</span>
            <span>差额　{chartDelta(points[hover].value, points[hover].baseline!)}{unit}</span></>}
        </div>}
      </div>
    </div>}
    {mode === "line" && <div className="answer-inspect">
      <output>{comparison && delta !== null ? <>
        <b>{current.label}</b>
        <span>{comparison.current} <b>{current.value}{unit}</b></span>
        <span>{comparison.baseline} <b>{current.baseline}{unit}</b></span>
        <strong>差额 {delta}{unit}</strong>
      </> : `${current.label} · ${current.value}${unit}`}</output>
      <input aria-label="选择数据点" style={{backgroundSize: (index * 100 / (points.length - 1)) + "% 4px"}} type="range" min={0} max={points.length-1} value={index}
        aria-valuetext={rows[index]} onChange={e => { preview(null); select(Number(e.target.value)); }}/>
      {onDraft && <button type="button" onClick={() => { if (expanded) { asking.current = true; dialog.current?.close(); } onDraft(prompt); }}><MessageCirclePlus aria-hidden="true" size={16}/>追问这个点</button>}
    </div>}
    <details className="answer-data"><summary>查看完整数据</summary>
      <table><thead><tr><th scope="col">项目</th><th scope="col">{comparison?.current ?? "数值"}{unit ? `（${unit}）` : ""}</th>
        {comparison && <><th scope="col">{comparison.baseline}</th><th scope="col">差额</th></>}</tr></thead>
        <tbody>{points.map((p,i) => <tr key={i}><td>{p.label}</td><td>{p.value}</td>
          {p.baseline !== undefined && <><td>{p.baseline}</td><td>{chartDelta(p.value, p.baseline)}</td></>}</tr>)}</tbody>
      </table>
    </details>
  </>;
  return <>
    {!expanded && body}
    <dialog ref={dialog} tabIndex={-1} aria-label={card.title} onClose={() => {
      expand(false);
      preview(null);
      if (!asking.current) requestAnimationFrame(() => expandButton.current?.focus({preventScroll:true}));
      asking.current = false;
    }}>
      {expanded && body}
    </dialog>
  </>;
}
