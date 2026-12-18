import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

export function AnswerSource({ language, source }: { language: "HTML" | "SVG"; source: string }) {
  const [result, setResult] = useState("");
  useEffect(() => {
    if (!result) return;
    const timer = window.setTimeout(() => setResult(""), 2500);
    return () => window.clearTimeout(timer);
  }, [result]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(source);
      setResult("已复制");
    } catch {
      setResult("请手动复制");
    }
  }
  return <div className="answer-source">
    <div>
      <span>{language}</span>
      <button type="button" onClick={() => void copy()} aria-label={`复制 ${language} 源码`}>
        {result === "已复制" ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />}
        <span aria-live="polite">{result || "复制源码"}</span>
      </button>
    </div>
    <pre tabIndex={0}><code>{source}</code></pre>
  </div>;
}
