import { AnswerSource } from "./AnswerSource";
import { AnswerTable } from "./AnswerTable";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { isValidElement, useMemo, type ReactNode } from "react";
import { proseLanguage } from "../utils/proseLanguage";
import { AnswerIllustration } from "./AnswerIllustration";
import { AnswerCardView } from "../features/answer-ui/AnswerCardView";
import { ConsentImage } from "./ConsentImage";
import { safeLinkUrl, splitAnswerContent } from "../features/answer-ui/answerUiProtocol";

// Stable component identities keep consent, image dialogs and sorting across parent renders.
function InlineImage({ src, alt }: { src?: string; alt?: string }) {
  return <ConsentImage key={src} src={src} alt={alt} zoomable />;
}

function inlineText(children: ReactNode): string {
  if (typeof children === "string") return children;
  if (Array.isArray(children)) return children.map(inlineText).join("");
  if (isValidElement<{ children?: ReactNode }>(children) && children.type !== "code") {
    return inlineText(children.props.children);
  }
  return "";
}

function proseBlock(Tag: "p" | "h1" | "h2" | "h3" | "h4" | "h5" | "h6") {
  return function ProseBlock({ children }: { children?: ReactNode }) {
    return <Tag dir="auto" lang={proseLanguage(inlineText(children))}>{children}</Tag>;
  };
}

const Paragraph = proseBlock("p");
const headings = {
  h1: proseBlock("h1"), h2: proseBlock("h2"), h3: proseBlock("h3"),
  h4: proseBlock("h4"), h5: proseBlock("h5"), h6: proseBlock("h6"),
};

// Preserve the model's words and formatting. Only explicit, short notes get a tint.
function AnswerParagraph({ children }: { children?: ReactNode }) {
  if (typeof children !== "string" || children.length > 400) return <Paragraph>{children}</Paragraph>;
  const match = children.match(/(?:^|(?<=[。！？]))(图中[^。！？\n]{1,100}仅作对照。?|(?:计算假设|假设|口径说明|说明)[：:][^\n]{1,160})$/);
  if (!match) return <Paragraph>{children}</Paragraph>;
  return <>{match.index ? <Paragraph>{children.slice(0,match.index)}</Paragraph> : null}<p className="answer-assumption">{match[1]}</p></>;
}

export function MarkdownMessage({ content, interactive = false, streaming = false, stopped = false, generation, onDraft, onRestoreBase, sessionId, onSource }: {
  onSource?: (url: string) => void;
  content: string; interactive?: boolean; streaming?: boolean; stopped?: boolean; generation?: unknown; onDraft?: (prompt: string, repair?: { id: string; revision: number }) => void;
  onRestoreBase?: (target: { id: string; revision: number; title: string }) => void;
  sessionId?: string;
}) {
  const status = generation && typeof generation === "object" && "status" in generation ? generation.status : "unknown";
  const notices: Record<string, string> = {
    output_limit: "本次回答达到输出长度上限，内容可能尚未完整。",
    timeout: "生成请求超时，已保留收到的内容。",
    connection_error: "连接中断，已保留收到的内容。",
    cancelled: "已停止生成，已保留收到的内容。",
    provider_blocked: "模型服务未能提供完整内容。",
  };
  const notice = typeof status === "string" ? notices[status] : undefined;
  const parts = useMemo(() => interactive ? splitAnswerContent(content, streaming)
    : [{ kind: "markdown" as const, content, key: 0 }], [content, interactive, streaming]);
  return (
    <div className="markdown-message">
      {interactive && !streaming && notice ? <p role="status">{notice}</p> : null}
      {parts.map(part => part.kind === "card"
        ? <AnswerCardView key={`${part.key}:${JSON.stringify(part.card)}`} card={part.card} onDraft={onDraft} onRestoreBase={onRestoreBase} sessionId={sessionId} />
        : part.kind === "pending" && stopped ? <section key={part.key} aria-label="未完成的交互内容"><p>生成已停止，交互内容尚未完成，未运行。</p><details><summary>查看未完成内容</summary><pre>{content}</pre></details></section>
        : part.kind === "pending" ? <div className="answer-pending" role="status" key={part.key}>正在准备交互内容…</div>
        : part.kind === "html-source" ? <section className="answer-card" key={part.key} aria-label="尚未运行的网页源码">
          <p>这段内容是网页源码，尚未作为交互界面运行。</p>
          <button type="button" disabled={!onDraft} onClick={() => onDraft?.("请把刚才的网页源码生成为可运行的交互界面，保留核心功能与参数。使用 study-ui 代码块中的 interactive JSON，html 字段放精简、自包含且完整的页面；不要再返回普通 html 代码块。")}>生成可运行界面</button>
          <details className="interactive-source"><summary>查看网页源码</summary><AnswerSource language="HTML" source={part.source} /></details>
        </section>
        : part.kind === "incomplete" ? <section className="answer-card" key={part.key} aria-label="未完成的交互内容"><p>{status === "completed" ? "模型已结束回答，但交互格式不完整，暂时无法运行。" : "交互内容未完整生成，暂时无法运行。前面的文字仍然可以阅读。"}</p><button type="button" disabled={!onDraft} onClick={() => onDraft?.("刚才的交互界面没有完整生成，请给出精简、自包含的完整版本，保留原来的核心功能与参数。")}>生成完整界面</button><details className="interactive-source"><summary>查看未完成内容</summary><pre>{part.content}</pre></details></section>
        : (
      <ReactMarkdown
        key={part.key}
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _node, ...props }) => {
            const url = safeLinkUrl(props.href);
            return <a {...props} target="_blank" rel="noreferrer noopener"
              onClick={interactive && url && onSource ? event => {
                if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                onSource(url);
              } : undefined} />;
          },
          pre: ({ children }) => interactive && !streaming && !stopped &&
            isValidElement<{className?: string; children?: string}>(children) &&
            children.props.className === "language-svg" && typeof children.props.children === "string"
              ? <AnswerIllustration source={children.props.children} />
              : <pre>{children}</pre>,
          ...headings,
          p: interactive && !streaming ? AnswerParagraph : Paragraph,
          table: interactive && !streaming ? AnswerTable : "table",
          img: interactive && !streaming && !stopped ? InlineImage : ConsentImage
        }}
      >
        {part.content}
      </ReactMarkdown>
      ))}
      {interactive && !streaming && status === "output_limit" && !parts.some(part => part.kind === "incomplete" || part.kind === "html-source") && onDraft
        ? <button type="button" onClick={() => onDraft("请只用文字继续刚才未完成的说明，避免重复已完成的内容。")}>继续未完成的说明</button> : null}
    </div>
  );
}
