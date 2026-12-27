import { useLayoutEffect, useRef, useState, type RefObject } from "react";

import "./draftPreview.css";

export function DraftPreview({composer, input, suffix, accept, settings}: {
  settings?: () => void;
  composer: RefObject<HTMLTextAreaElement | null>; input: string; suffix: string; accept: () => void;
}) {
  const mirror = useRef<HTMLDivElement>(null);
  const [clipped, setClipped] = useState(false);
  useLayoutEffect(() => {
    const field = composer.current;
    const layer = mirror.current;
    if (!field || !layer) return;
    const sync = () => {
      const css = getComputedStyle(field);
      Object.assign(layer.style, {
        left: field.offsetLeft + field.clientLeft + "px", top: field.offsetTop + field.clientTop + "px",
        width: field.clientWidth + "px", height: field.clientHeight + "px", padding: css.padding,
        font: css.font, lineHeight: css.lineHeight, letterSpacing: css.letterSpacing,
        whiteSpace: "pre-wrap", overflowWrap: "break-word", boxSizing: "border-box",
      });
      layer.scrollTop = field.scrollTop;
      setClipped(layer.scrollHeight > layer.clientHeight + field.scrollTop + 1);
    };
    sync();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    observer?.observe(field);
    field.addEventListener("scroll", sync);
    document.fonts?.addEventListener("loadingdone", sync);
    return () => {
      observer?.disconnect();
      field.removeEventListener("scroll", sync);
      document.fonts?.removeEventListener("loadingdone", sync);
    };
  }, [composer, input, suffix]);
  return <>
    <div ref={mirror} aria-hidden="true" style={{position:"absolute", overflow:"hidden",
      pointerEvents:"none", userSelect:"none", color:"transparent", visibility:clipped ? "hidden" : "visible"}}>
      {input}<span className={input ? undefined : "draft-touch-preview"}
        onClick={input ? undefined : accept} style={{color:"#818791"}}>{suffix}</span>
    </div>
    <div className="draft-actions" onPointerDown={event => event.preventDefault()}>
      <button type="button" aria-label={"接受补全 " + suffix} onClick={accept}>
        {clipped ? suffix + " · " : ""}
        <span className="draft-key"><kbd>Tab</kbd> 填入草稿</span>
        <span className="draft-touch">点按填入</span> · 不发送
      </button>
      {settings && <button type="button" onClick={settings}>预测设置</button>}
    </div>
  </>;
}
