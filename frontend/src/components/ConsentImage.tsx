import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Minus, Plus, X } from "lucide-react";
import { safeImageUrl } from "../features/answer-ui/answerUiProtocol";

/** Browser-side resource consent, independent of the Agent's web-search policy.
 * No model-supplied remote URL may become an img request until explicitly approved.
 * Consent is bound to the exact URL; changing the URL cannot reuse an old approval.
 */
export function ConsentImage({ src, alt = "", zoomable = false, onFailure }: {
  src?: string;
  alt?: string;
  zoomable?: boolean;
  onFailure?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [zoom, setZoom] = useState(1);
  const [open, setOpen] = useState(false);
  const [approvedUrl, setApprovedUrl] = useState<string | null>(null);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  if (!safeImageUrl(src)) {
    return <span role="status">图片地址不可用：{alt || "未命名图片"}</span>;
  }
  if (failedUrl === src) {
    return <span role="status">图片暂时无法显示：{alt || "未命名图片"}</span>;
  }
  // Local packaged assets are controlled by this app. All remote HTTPS URLs,
  // including URLs authored by a model in Markdown, require a user click.
  const isLocalAsset = src.startsWith("/assets/");
  if (!isLocalAsset && approvedUrl !== src) {
    const hostname = new URL(src).hostname;
    return (
      <span className="answer-external-image-consent">
        <span>外部图片来自 {hostname}。点击后才会向该网站发送请求。</span>
        <button type="button" onClick={e => { e.preventDefault(); e.stopPropagation(); setApprovedUrl(src); }}>加载外部图片</button>
      </span>
    );
  }
  const image = <img src={src} alt={alt} loading="lazy" referrerPolicy="no-referrer"
    onError={() => { setFailedUrl(src); onFailure?.(); }} />;
  if (!zoomable) return image;
  return <>
    <button type="button" className="image-zoom" aria-label={`放大图片 ${alt}`} onClick={e => {
      e.preventDefault();
      e.stopPropagation();
      setOpen(true);
      dialog.current?.showModal();
    }}>{image}</button>
    {createPortal(<dialog className="image-detail" aria-label={alt || "图片详情"} ref={dialog}
      onClick={e => e.stopPropagation()} onClose={() => { setOpen(false); setZoom(1); }}>
      <div>
        <button type="button" aria-label="缩小" disabled={zoom === 1} onClick={() => setZoom(zoom - 1)}><Minus size={18}/></button>
        <output>{zoom}×</output>
        <button type="button" aria-label="放大" disabled={zoom === 4} onClick={() => setZoom(zoom + 1)}><Plus size={18}/></button>
        <button type="button" aria-label="关闭图片" onClick={() => dialog.current?.close()}><X size={18}/></button>
      </div>
      {open && <div className="image-pan" tabIndex={0}><img src={src} alt={alt} referrerPolicy="no-referrer"
        style={{width: zoom*100+"%", height: zoom*100+"%"}}/></div>}
    </dialog>, document.body)}
  </>;
}
