/// <reference types="vite/client" />
import { Braces, Waves, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { InteractiveDocument } from "../InteractiveDocument";
import "./examples.css";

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
];

export function ExampleGallery({ onClose, onDraft }: {
  onClose: () => void;
  onDraft: (text: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, setSelected] = useState(examples[0]);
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
        onClick={() => setSelected(item)}>
        <item.icon size={17} aria-hidden />{item.label}
      </button>)}
      <button type="button" aria-label="关闭交互范例" onClick={onClose}><X size={19}/></button>
    </header>
    <Example key={selected.id} entry={selected} onDraft={onDraft} />
  </dialog>, document.body);
}

function Example({ entry, onDraft }: { entry: typeof examples[number]; onDraft: (text: string) => void }) {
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
