import { useLayoutEffect, useRef, useState, type RefObject } from "react";

export function DraftPreview({composer, input, suffix, accept}: {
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
    return () => { observer?.disconnect(); field.removeEventListener("scroll", sync); };
  }, [composer, input, suffix]);
  return <>
    <div ref={mirror} aria-hidden="true" style={{position:"absolute", overflow:"hidden",
      pointerEvents:"none", userSelect:"none", color:"transparent", visibility:clipped ? "hidden" : "visible"}}>
      {input}<span style={{color:"#818791"}}>{suffix}</span>
    </div>
    <button type="button" aria-label={"接受补全 " + suffix} onPointerDown={e => e.preventDefault()}
      onClick={accept} style={{gridColumn:"1 / -1", gridRow:4, justifySelf:"start", background:"transparent",
        border:0, color:"#536574", fontSize:13, minHeight:32, cursor:"pointer", overflowWrap:"anywhere"}}>
      {clipped ? suffix + " · " : ""}接受补全 <kbd>Tab</kbd>
    </button>
  </>;
}
