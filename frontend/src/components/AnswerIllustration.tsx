import { Expand, Minus, Plus, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { AnswerSource } from "./AnswerSource";
import "./answerIllustration.css";

// Render only a static image, never mount model XML as application DOM.
function staticImage(source: string) {
  if (source.length > 60000 || /<!|<\?|&(?:#|\w+;)|url\s*\(|\\/i.test(source)) return null;
  const xml = new DOMParser().parseFromString(source, "image/svg+xml");
  const root = xml.documentElement;
  if (root.tagName !== "svg" || !root.hasAttribute("viewBox") || xml.querySelector("parsererror")) return null;
  const box = root.getAttribute("viewBox")!.trim().split(/[\s,]+/).map(Number);
  if (box.length !== 4 || !box.every(Number.isFinite) || box[2] <= 0 || box[3] <= 0) return null;
  const nodes = xml.querySelectorAll("*");
  if (nodes.length > 600) return null;
  for (const node of nodes) {
    if (!/^(svg|g|title|desc|text|tspan|rect|circle|ellipse|line|polyline|polygon|path)$/.test(node.tagName)) return null;
    for (const attr of node.getAttributeNames()) {
      if (!/^(xmlns|viewBox|width|height|x|y|dx|dy|[xy][12]|c[xy]|r[xy]?|d|points|transform|opacity|fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|stroke-dasharray|font-size|font-weight|font-family|text-anchor|dominant-baseline)$/.test(attr)) return null;
    }
  }
  if (root.hasAttribute("xmlns") && root.namespaceURI !== "http://www.w3.org/2000/svg") return null;
  const markup = root.hasAttribute("xmlns") ? source : source.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"');
  return { url: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(markup),
    ratio: box[2] / box[3], description: root.querySelector("desc")?.textContent,
    title: root.querySelector("title")?.textContent || "回答示意图" };
}

export function AnswerIllustration({ source }: { source: string }) {
  const [failed, setFailed] = useState(false);
  const image = useMemo(() => staticImage(source), [source]);
  const [zoom, setZoom] = useState(1);
  const dialog = useRef<HTMLDialogElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  if (!image || failed) return <pre><code>{source}</code></pre>;

  function scale(next: number) {
    const el = viewport.current;
    if (!el) return;
    const x = (el.scrollLeft + el.clientWidth / 2) / el.scrollWidth;
    const y = (el.scrollTop + el.clientHeight / 2) / el.scrollHeight;
    setZoom(next);
    requestAnimationFrame(() => {
      el.scrollLeft = x * el.scrollWidth - el.clientWidth / 2;
      el.scrollTop = y * el.scrollHeight - el.clientHeight / 2;
    });
  }

  return <figure className="answer-illustration">
    <button type="button" className="illustration-preview" aria-label={`放大查看${image.title}`}
      aria-haspopup="dialog" onClick={() => dialog.current?.showModal()}>
      <img src={image.url} alt={image.title} onError={() => setFailed(true)} />
      <Expand size={17} aria-hidden />
    </button>
    <figcaption>{image.title}</figcaption>
    <details><summary>查看 SVG 源码</summary><AnswerSource language="SVG" source={source} /></details>
    <dialog ref={dialog} aria-label={image.title} onClose={() => setZoom(1)} className="illustration-viewer">
      <header>
        <strong>{image.title}</strong>
        <button type="button" aria-label="缩小" disabled={zoom <= 1} onClick={() => scale(zoom - .5)}><Minus size={17}/></button>
        <button type="button" aria-label="适应窗口" title="适应窗口" onClick={() => scale(1)}>{zoom * 100}%</button>
        <button type="button" aria-label="放大" disabled={zoom >= 4} onClick={() => scale(zoom + .5)}><Plus size={17}/></button>
        <button type="button" aria-label="关闭示意图" onClick={() => dialog.current?.close()}><X size={18}/></button>
      </header>
      <div ref={viewport} tabIndex={0} aria-label="示意图，可滚动查看" role="region">
        <img alt={image.description || ""} src={image.url} style={{
          width: `min(${100 * zoom}cqw, ${100 * image.ratio * zoom}cqh)`,
        }}/>
      </div>
    </dialog>
  </figure>;
}
