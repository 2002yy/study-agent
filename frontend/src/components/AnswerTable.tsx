import { Children, cloneElement, isValidElement, useState, type ReactNode } from "react";
import { AnswerChart } from "../features/answer-ui/AnswerChart";
import { ArrowDown, ArrowUp, ArrowUpDown, ChartColumn } from "lucide-react";

function elements(children: ReactNode) {
  return Children.toArray(children).filter(isValidElement<{ children?: ReactNode }>);
}
function plain(children: ReactNode): string {
  return Children.toArray(children).map(child => isValidElement<{ children?: ReactNode }>(child)
    ? plain(child.props.children) : String(child)).join("").trim();
}

const numericPattern = /^[-+]?\d+(?:\.\d+)?%?$/;
function sameUnit(values: string[]) {
  return values.every(value => numericPattern.test(value)
    && value.endsWith("%") === values[0].endsWith("%"));
}

const collator = new Intl.Collator("zh-CN", { numeric: true });

/** Reorder the original React rows, preserving links, formatting and cell alignment. */
export function AnswerTable({ children }: { children?: ReactNode }) {
  const [metric, setMetric] = useState(0);
  const [sort, setSort] = useState<{ column: number; direction: 1 | -1 } | null>(null);
  const [head, body] = elements(children);
  const row = elements(head?.props.children)[0];
  const headers = elements(row?.props.children);
  const rows = elements(body?.props.children);
  if (head?.type !== "thead" || body?.type !== "tbody" || !row || rows.length < 3 || rows.length > 500)
    return <table>{children}</table>;
  const ordered = rows.map(node => ({ node, value: sort ? plain(elements(node.props.children)[sort.column]?.props.children) : "" }));
  if (sort) {
    const numeric = sameUnit(ordered.map(r => r.value));
    ordered.sort((a,b) => sort.direction * (numeric
      ? parseFloat(a.value) - parseFloat(b.value) : collator.compare(a.value,b.value)));
  }
  // A numeric column must have one unit and a unique, non-empty label for each row.
  const cells = rows.length <= 40 ? ordered.map(({node}) => elements(node.props.children).map(c => plain(c.props.children))) : [];
  const labels = cells.map(row => row[0]);
  const metrics = cells.length && new Set(labels).size === cells.length && labels.every(v => v && v.length <= 60)
    ? headers.map((header,i) => ({ name:plain(header.props.children), i }))
      .filter(({name,i}) => i > 0 && name && name.length <= 100 && sameUnit(cells.map(row => row[i] ?? ""))
        && cells.every(row => Math.abs(parseFloat(row[i])) <= 1e12))
    : [];
  const selected = metrics.find(m => m.i === metric);
  return <>
  {metrics.length > 0 && <label className="answer-column-choice"><ChartColumn size={16} aria-hidden="true"/>
    <select value={selected?.i ?? 0} aria-label="选择表格列绘图" onChange={e => setMetric(Number(e.target.value))}>
      <option value={0}>按列绘图</option>
      {metrics.map(m => <option key={m.i} value={m.i}>{m.name}</option>)}
    </select>
  </label>}
  {selected && <section className="answer-card answer-card-chart" aria-label={selected.name}>
    <AnswerChart key={selected.i} card={{type:"chart",title:selected.name,view:"bar",
      unit:cells[0][metric].endsWith("%") ? "%" : undefined,
      points:cells.map(row => ({label:row[0],value:parseFloat(row[metric])}))}}/>
  </section>}
  <table className="answer-sortable">
    <thead><tr>{headers.map((cell,i) => {
      const direction = sort?.column === i ? sort.direction : null;
      const Icon = direction === 1 ? ArrowUp : direction === -1 ? ArrowDown : ArrowUpDown;
      return <th key={i} scope="col" aria-sort={!direction ? "none" : direction === 1 ? "ascending" : "descending"}>
        {cell.props.children}
        <button type="button" title={direction === -1 ? "恢复原顺序" : direction ? "降序" : "升序"}
          aria-label={plain(cell.props.children) + (direction === -1 ? "恢复原顺序" : direction ? "降序" : "升序")}
          onClick={() => setSort(direction === -1 ? null : { column:i, direction:direction ? -1 : 1 })}><Icon aria-hidden="true" size={14}/></button>
      </th>;
    })}</tr></thead>
    {cloneElement(body, {}, ordered.map(r => r.node))}
  </table></>;
}
