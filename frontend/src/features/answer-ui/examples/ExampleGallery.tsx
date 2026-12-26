/// <reference types="vite/client" />
import { Braces, Waves, X, Crown, Map, Film } from "lucide-react";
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
    id: "spring-motion", label: "弹簧振子", icon: Waves,
    title: "弹簧经过中点，为什么速度最快？",
    summary: "拖动小球或时间线。蓝色箭头表示速度，橙色箭头表示弹力。",
    context: "理想水平弹簧无阻尼，质量 1 kg，周期 4 s，x = A cos φ。向右为正。",
    load: () => import("./spring-motion.html?raw"),
  },
  {
    id:"xiangqi", label:"中国象棋", icon:Crown, title:"中国象棋对弈与复盘",
    summary:"红黑双方轮流点选棋子和落点。也可以载入示范开局，逐手推演。",
    context:"我正在复盘中国象棋。", load:() => import("./xiangqi.html?raw"),
  },
  {
    id:"harbor", label:"游戏攻略", icon:Map, title:"雾港撤离",
    summary:"点亮起的地点前进，点走过的地点回退。试试怎样在六分钟内带人撤离。",
    context:"原创游戏《雾港撤离》。初始6分钟、3电量、2船体。船坞拿绳，南桥省时但损失船体。到闸后救人需绳、3分钟和2电量，电动离开需1分钟2电量，手摇需3分钟。",
    load:() => import("./fog-harbor.html?raw"),
  },
  { id:"film", label:"影视解读", icon:Film },
];

export function suggestedExample(input: string) {
  if (/不要|不想|仅用文字|只用文字|纯文字|国际象棋/.test(input)) return;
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
