/// <reference types="vite/client" />
import { Braces, Cpu, X, Crown, Map, Film } from "lucide-react";
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { InteractiveDocument } from "../InteractiveDocument";
import "./examples.css";

const FilmLesson = lazy(() => import("./FilmLesson"));
const examples = [
  {
    id: "java-pass-by-value", label: "Java 传参", icon: Braces,
    title: "Java 传参时，究竟复制了什么？",
    summary: "Box 的构造参数给字段 n 赋初值。先猜猜 a.n 会打印几，再交换两行试试。",
    context: "Java 片段中 Box(int n) 将 n 保存到字段。main 创建 Box a = new Box(1)，调用 update(a)，再打印 a.n。形参是 Box p。",
    load: () => import("./java-pass-by-value.html?raw"),
  },
  {
    id: "cpu-cache", label: "CPU 缓存", icon: Cpu,
    title: "同样的容量，为什么换种映射就能命中？",
    summary: "先访问前三个地址，再切换两路组相联。两种方案会重放相同的访问记录。",
    context: "CPU 缓存实验。8 位字节地址，4 行，每行 16 字节，初始为空。",
    load: () => import("./cache.html?raw"),
  },
  {
    id:"xiangqi", label:"中国象棋", icon:Crown, title:"中国象棋对弈与复盘",
    summary:"红黑双方轮流点选棋子和落点。也可以载入示范开局，逐手推演。",
    context:"我正在复盘中国象棋。", load:() => import("./xiangqi.html?raw"),
  },
  {
    id:"sky", label:"游戏攻略", icon:Map, title:"浮空王城 · 赤龙之契",
    summary:"在风暴前抵达龙巢。点亮起的岛屿前进，点走过的岛屿回退，试出隐藏结局。",
    context:"原创游戏《浮空王城》。初始6回合、3法力、2生命。神殿拿印，裂谷省时但扣血。结契需印记、3回合和2法力，破阵需1回合2法力，潜行需3回合。",
    load:() => import("./sky.html?raw"),
  },
  { id:"film", label:"影视解读", icon:Film },
];

export function suggestedExample(input: string) {
  if (/不要|不想|仅用文字|只用文字|纯文字|国际象棋/.test(input)) return;
  if (/CPU.?缓存|组相联|缓存映射/i.test(input)) return "CPU 缓存";
  if (/象棋/.test(input) && /下|对弈|模拟|复盘|棋盘|走子|推演/.test(input)) return "中国象棋";
  if (/攻略/.test(input) && /游戏|跳转|路线|分支/.test(input)) return "游戏攻略";
  if (/影视|电影|短片|影评/.test(input) && /ppt|幻灯片|分镜|解读/i.test(input)) return "影视解读";
}

export function ExampleGallery({ onClose, onDraft, initial }: {
  initial?: string;
  onClose: () => void;
  onDraft: (text: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, setSelected] = useState(() => examples.find(item => item.label === initial) ?? examples[0]);
  // Close while the dialog is still mounted so focus returns to the menu trigger.
  useLayoutEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  return createPortal(<dialog className="example-gallery" aria-label="交互范例"
    ref={dialog} onCancel={onClose}>
    <header>
      {examples.map(item => <button type="button" key={item.id} aria-pressed={selected === item}
        onClick={() => { setSelected(item); dialog.current?.scrollTo(0, 0); }}>
        <item.icon size={17} aria-hidden />{item.label}
      </button>)}
      <button type="button" aria-label="关闭交互范例" onClick={onClose}><X size={19}/></button>
    </header>
    {selected.load ? <Example key={selected.id} entry={selected} onDraft={onDraft} />
      : <Suspense fallback={<p role="status">载入分镜…</p>}><FilmLesson onDraft={onDraft}/></Suspense>}
    <small className="example-reset">本地范例，切换或关闭后重置进度。</small>
  </dialog>, document.body);
}

function Example({ entry, onDraft }: { entry: Extract<typeof examples[number], {load: unknown}>; onDraft: (text: string) => void }) {
  const [html, setHtml] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let cancelled = false;
    entry.load().then(file => { if (!cancelled) setHtml(file.default); })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [entry]);

  return <section className="answer-card answer-card-interactive" aria-label={entry.title}>
    <h3>{entry.title}</h3>
    {failed ? <p role="alert">范例未能载入，请重新打开。</p>
      : html ? <InteractiveDocument card={{type:"interactive",id:entry.id,title:entry.title,summary:entry.summary,revision:1,html}}
        exampleContext={entry.context} onDraft={onDraft} />
      : <p role="status">正在载入范例…</p>}
  </section>;
}
