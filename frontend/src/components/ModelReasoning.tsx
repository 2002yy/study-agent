import { ChevronDown } from "lucide-react";

function reasoningLabel(reasoningMs: number | undefined, thinkingNow: boolean): string {
  if (typeof reasoningMs === "number" && reasoningMs > 0) {
    return `思考 ${Math.max(1, Math.round(reasoningMs / 1000))} 秒`;
  }
  return thinkingNow ? "思考中…" : "思考";
}

/** OpenCode-style collapsed thinking disclosure: hidden until the summary is clicked. */
export function ModelReasoning({
  text,
  reasoningMs,
  thinkingNow = false,
  className = "",
}: {
  text: string;
  reasoningMs?: number;
  thinkingNow?: boolean;
  className?: string;
}) {
  if (!text.trim()) return null;
  return (
    <details className={`model-reasoning${className ? ` ${className}` : ""}`}>
      <summary>
        <span>{reasoningLabel(reasoningMs, thinkingNow)}</span>
        <ChevronDown aria-hidden className="reasoning-chevron" size={14} />
      </summary>
      <div>{text}</div>
    </details>
  );
}
