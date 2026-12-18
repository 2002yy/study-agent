import { Quote } from "lucide-react";
import { useEffect, useState, type RefObject } from "react";

type Props = {
  conversation: RefObject<HTMLElement | null>;
  onQuote: (text: string) => void;
};

// Keep the selection local to one rendered answer. The reader has its own
// selection handling, including source revisions and line references.
export function AnswerQuote({ conversation, onQuote }: Props) {
  const [anchor, setAnchor] = useState<{ top: number; left: number; text: string } | null>(null);
  useEffect(() => {
    const root = conversation.current;
    if (!root) return;
    const hide = () => setAnchor(null);
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") hide(); };
    function update() {
      const selection = window.getSelection();
      if (!selection?.rangeCount || selection.isCollapsed) return hide();
      const range = selection.getRangeAt(0);
      const node = range.commonAncestorContainer;
      const element = node instanceof Element ? node : node.parentElement;
      const answer = element?.closest(".message.assistant .markdown-message");
      if (!answer || !root?.contains(answer) || element?.closest("button,textarea,input,select")) return hide();
      const text = selection.toString().trim();
      if (!text || text.length > 4000) return hide();
      const rect = range.getBoundingClientRect();
      const bounds = root.getBoundingClientRect();
      if (rect.bottom <= bounds.top || rect.top >= bounds.bottom) return hide();
      const left = Math.min(bounds.right - 112, Math.max(bounds.left + 4, rect.left + rect.width / 2 - 54));
      const top = rect.top > bounds.top + 50 ? rect.top - 48 : Math.min(rect.bottom + 5, bounds.bottom - 46);
      setAnchor({top, left, text});
    }
    document.addEventListener("selectionchange", update);
    document.addEventListener("keydown", escape);
    root.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      document.removeEventListener("selectionchange", update);
      document.removeEventListener("keydown", escape);
      root.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
    };
  }, [conversation]);

  if (!anchor) return null;
  return <button type="button" className="answer-quote" style={{top:anchor.top, left:anchor.left}}
    onMouseDown={event => event.preventDefault()}
    onClick={() => {
      window.getSelection()?.removeAllRanges();
      setAnchor(null);
      onQuote(anchor.text);
    }}>
    <Quote size={15} aria-hidden/>引用追问
  </button>;
}
