import { AlertTriangle, Loader2, MessageSquare, Search, Send, Sparkles } from "lucide-react";
import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { searchWechat } from "../../api";
import { ModelReasoning } from "../../components/ModelReasoning";
import { RoleAvatar } from "../../components/RoleAvatar";
import type { WechatMessageItem, WechatSearchResponse, WechatStateResponse } from "../../types";
import { displayValue } from "../../utils/format";
import { speakerToRole } from "../roles/roleCatalog";
import type { ResearchLookupResponse } from "../web-lookup/researchApi";
import "./wechatLookup.css";

export type WechatBubble = {
  speaker: string;
  roleId: string;
  text: string;
  reasoning?: string;
  reasoningMs?: number;
};

export function parseWechatMessages(content: string): WechatBubble[] {
  const blocks: WechatBubble[] = [];
  const pattern = /【([^】]+)】\s*\n?([\s\S]*?)(?=\n*【[^】]+】\s*$|\n*【[^】]+】\s*\n|$)/g;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(content)) !== null) {
    const speaker = match[1].trim();
    const text = match[2].trim();
    if (!text) {
      continue;
    }
    blocks.push({
      speaker,
      roleId: speakerToRole[speaker] ?? "",
      text,
    });
  }
  return blocks;
}

export function bubblesFromStructuredMessages(messages: WechatMessageItem[]): WechatBubble[] {
  const bubbles: WechatBubble[] = [];
  for (const item of messages) {
    const text = (item.content ?? "").trim();
    if (!text) continue;
    const reasoning = item.reasoning?.trim() ? item.reasoning : undefined;
    if (item.speaker === "群聊") {
      const parsed = parseWechatMessages(item.content);
      if (parsed.length) {
        parsed.forEach((block, index) => {
          bubbles.push({
            ...block,
            ...(index === 0 && reasoning
              ? { reasoning, reasoningMs: item.reasoning_ms }
              : {}),
          });
        });
        continue;
      }
    }
    bubbles.push({
      speaker: item.speaker,
      roleId: speakerToRole[item.speaker] ?? "",
      text,
      ...(reasoning ? { reasoning, reasoningMs: item.reasoning_ms } : {}),
    });
  }
  return bubbles;
}

function withStreamingReasoning(
  bubbles: WechatBubble[],
  wechat: WechatStateResponse | null,
): WechatBubble[] {
  const live = wechat?.streaming_reasoning?.trim();
  if (!live || !bubbles.length) return bubbles;
  let target = bubbles.length - 1;
  for (let index = bubbles.length - 1; index >= 0; index -= 1) {
    if (bubbles[index].speaker !== "用户" && bubbles[index].speaker !== "系统") {
      target = index;
      break;
    }
  }
  return bubbles.map((bubble, index) =>
    index === target
      ? { ...bubble, reasoning: live, reasoningMs: wechat?.streaming_reasoning_ms }
      : bubble,
  );
}

function lookupItemUrl(item: Record<string, unknown>): string {
  const value = item.article_url || item.canonical_url || item.resolved_link || item.link || item.url;
  return typeof value === "string" ? value : "";
}

function isLikelyArticlePageUrl(value: string): boolean {
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol)) return false;

    const path = url.pathname.toLowerCase();

    return !(
      /\.(ico|png|jpe?g|gif|webp|svg|css|js|woff2?|ttf|mp4|webm)$/i.test(path) ||
      /\/(favicon|favicons|icons?|thumbnail|thumbnails|logo)\//i.test(path)
    );
  } catch {
    return false;
  }
}

function lookupItemStatus(item: Record<string, unknown>): string {
  const status = typeof item.article_status === "string" ? item.article_status : "研究来源";
  const included = item.article_excerpt || item.article_text ? "正文已读取" : "来源已筛选";
  return `${status} · ${included}`;
}

function LookupItemCard({ item, index }: { item: Record<string, unknown>; index: number }) {
  const url = lookupItemUrl(item);
  const href = isLikelyArticlePageUrl(url) ? url : "";
  const title = displayValue(item.title) || `来源 ${index + 1}`;
  return (
    <div className="wechat-lookup-item" key={`${title}-${index}`}>
      {href ? (
        <a href={href} rel="noreferrer" target="_blank">
          {title}
        </a>
      ) : (
        <strong>{title}</strong>
      )}
      <span>
        {displayValue(item.source)} · {displayValue(item.published_at)}
      </span>
      <small>{lookupItemStatus(item)}</small>
    </div>
  );
}

function resultText(result: Record<string, unknown>): string {
  const text = result.text ?? result.content ?? result.message ?? result.preview;
  return typeof text === "string" ? text : JSON.stringify(result, null, 2);
}

function resultSpeaker(result: Record<string, unknown>): string {
  const speaker = result.speaker ?? result.role ?? result.name;
  return typeof speaker === "string" ? speaker : "群聊记录";
}

const stageLabels: Record<string, string> = {
  planned: "等待开始",
  searching: "正在广域搜索",
  assessing: "正在筛选来源",
  reading: "正在读取网页或源码",
  synthesizing: "正在整理证据",
  completed: "研究完成",
  failed: "研究失败",
  cancelled: "研究已停止",
};

function researchStateText(value: ResearchLookupResponse): string {
  const attempts = value.query_attempts.length;
  const selected = value.selected_sources.length;
  if (value.status === "cancelled") {
    return `已保留 ${selected} 个来源和 ${attempts} 次查询，可继续研究。`;
  }
  if (value.status === "failed") {
    return value.error || "研究服务暂时不可用，可重试。";
  }
  if (value.status === "partial") {
    return `已保留 ${selected} 个来源和 ${attempts} 次查询。部分结果不会自动用于下一轮聊天；可手动确认或重试补全。`;
  }
  if (value.provider_status === "empty") {
    return `当前来源未返回结果；这不代表目标不存在。已记录 ${attempts} 次查询。`;
  }
  if (value.status === "running" || value.status === "pending") {
    return `${stageLabels[value.stage] ?? value.stage} · 已记录 ${attempts} 次查询 · 采用 ${selected} 个来源`;
  }
  return `${stageLabels[value.stage] ?? value.stage} · ${value.news_items.length} 条结果 · 采用 ${selected} 个来源`;
}

export function WechatPanel({
  wechat,
  webLookup,
  useWebLookup,
  setUseWebLookup,
  wechatInput,
  setWechatInput,
  sessionId,
  onOpening,
  onReset,
  onMarkRead,
  onSendWechat,
  onStopWechat,
  isWechatBusy,
  markingRead = false,
  error,
  showModelReasoning = false,
}: {
  wechat: WechatStateResponse | null;
  webLookup: ResearchLookupResponse | null;
  useWebLookup: boolean;
  setUseWebLookup: (value: boolean) => void;
  wechatInput: string;
  setWechatInput: (value: string) => void;
  sessionId?: string;
  onOpening: () => void;
  onReset: () => void;
  onMarkRead: () => void;
  onSendWechat: (event: FormEvent) => void;
  onStopWechat?: () => void;
  isWechatBusy: boolean;
  markingRead?: boolean;
  error: string;
  showModelReasoning?: boolean;
}) {
  const [wechatSearchQuery, setWechatSearchQuery] = useState("");
  const [wechatSearch, setWechatSearch] = useState<WechatSearchResponse | null>(null);
  const [isWechatSearching, setIsWechatSearching] = useState(false);
  const [wechatSearchError, setWechatSearchError] = useState("");

  useEffect(() => {
    setWechatSearch(null);
    setWechatSearchQuery("");
  }, [wechat?.content]);

  const latestLookupItems = webLookup?.news_items.slice(0, 4) ?? [];
  const structuredBubbles =
    !isWechatBusy && wechat?.messages?.length
      ? bubblesFromStructuredMessages(wechat.messages)
      : [];
  const wechatMessages = withStreamingReasoning(
    structuredBubbles.length ? structuredBubbles : parseWechatMessages(wechat?.content ?? ""),
    wechat,
  );

  const handleWechatSearch = async (event: FormEvent) => {
    event.preventDefault();
    const keyword = wechatSearchQuery.trim();
    if (!keyword || isWechatSearching) {
      return;
    }
    setIsWechatSearching(true);
    setWechatSearchError("");
    try {
      setWechatSearch(await searchWechat(keyword, 10, sessionId));
    } catch (error) {
      setWechatSearch(null);
      setWechatSearchError(error instanceof Error ? error.message : "群聊搜索失败");
    } finally {
      setIsWechatSearching(false);
    }
  };

  return (
    <section className="panel" id="wechat">
      <div className="panel-header">
        <div>
          <h2>群聊与联网</h2>
          <span>{wechat ? `${wechat.message_count} 条消息 · 未读 ${wechat.unread_count}` : "等待 API"}</span>
        </div>
        <MessageSquare size={18} />
      </div>

      <div className="wechat-actions">
        <button className="ghost-action compact" disabled={isWechatBusy || markingRead} onClick={onOpening} type="button">
          {isWechatBusy ? <Loader2 className="spin" size={14} /> : <Sparkles size={14} />}
          生成开场
        </button>
        <button className="ghost-action compact" disabled={isWechatBusy || markingRead} onClick={onMarkRead} type="button">
          {markingRead ? "标记已读中…" : "标记已读"}
        </button>
        <button className="ghost-action compact danger" disabled={isWechatBusy || markingRead} onClick={onReset} type="button">
          新群聊
        </button>
      </div>

      {error ? (
        <div className="memory-note warn">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="wechat-thread">
        {wechatMessages.length ? (
          <div className="wechat-bubbles">
            {wechatMessages.map((message, index) => (
              <div className={`wechat-bubble ${message.roleId}`} key={`${message.speaker}-${index}`}>
                <RoleAvatar fallback={message.roleId === "user" ? "user" : "assistant"} roleId={message.roleId} />
                <div className="wechat-bubble-body">
                  <strong>{message.speaker}</strong>
                  {showModelReasoning ? (
                    <ModelReasoning
                      className="wechat-reasoning"
                      text={message.reasoning ?? ""}
                      reasoningMs={message.reasoningMs}
                      thinkingNow={isWechatBusy && index === wechatMessages.length - 1}
                    />
                  ) : null}
                  <p>{message.text}</p>
                </div>
              </div>
            ))}
          </div>
        ) : wechat?.content ? (
          <pre>{wechat.content}</pre>
        ) : (
          <div className="empty-state">还没有群聊内容。先生成开场，或直接发送一句话。</div>
        )}
      </div>

      <form className="mini-form wechat-search-form" onSubmit={handleWechatSearch}>
        <label className="field-row">
          <span>搜索群聊记录</span>
          <input
            onChange={(event) => setWechatSearchQuery(event.target.value)}
            placeholder="例如：RAG、记忆闭环、某个角色说过的话"
            value={wechatSearchQuery}
          />
        </label>
        <button className="ghost-action compact lookup-action" disabled={isWechatSearching || !wechatSearchQuery.trim()} type="submit">
          {isWechatSearching ? <Loader2 className="spin" size={14} /> : <Search size={14} />}
          搜索群聊
        </button>
      </form>

      {wechatSearch ? (
        <div className="wechat-search-result">
          <div className="memory-preview-meta">
            <strong>命中 {wechatSearch.results.length} 条</strong>
            <span>关键词：{wechatSearch.keyword}</span>
          </div>
          {wechatSearch.results.length ? (
            <div className="wechat-search-list">
              {wechatSearch.results.map((result, index) => (
                <article className="wechat-search-item" key={`${wechatSearch.keyword}-${index}`}>
                  <strong>{resultSpeaker(result)}</strong>
                  <p>{resultText(result)}</p>
                  {typeof result.line === "number" || typeof result.score === "number" ? (
                    <span>
                      {typeof result.line === "number" ? `line ${result.line}` : ""}
                      {typeof result.line === "number" && typeof result.score === "number" ? " · " : ""}
                      {typeof result.score === "number" ? `score ${result.score.toFixed(3)}` : ""}
                    </span>
                  ) : null}
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state compact">没有找到匹配记录。</div>
          )}
        </div>
      ) : null}

      {wechatSearchError ? (
        <div className="memory-note warn">
          <AlertTriangle size={15} />
          <span>{wechatSearchError}</span>
        </div>
      ) : null}

      <form className="mini-form" onSubmit={onSendWechat}>
        <textarea
          onChange={(event) => setWechatInput(event.target.value)}
          placeholder="加入群聊说一句..."
          rows={3}
          value={wechatInput}
        />
        <div className="wechat-send-actions">
          <button className="primary-action secondary" disabled={isWechatBusy || markingRead || !wechatInput.trim()} type="submit">
            {isWechatBusy ? <Loader2 className="spin" size={15} /> : <Send size={15} />}
            发送群聊
          </button>
          {isWechatBusy ? (
            <button
              className="ghost-action compact danger"
              onClick={(event) => {
                event.preventDefault();
                onStopWechat?.();
              }}
              type="button"
            >
              停止
            </button>
          ) : null}
        </div>
      </form>

      {webLookup ? (
        <div className="wechat-lookup-result lookup-result">
          <div className="memory-preview-meta">
            <strong>{webLookup.status === "partial" ? "研究得到部分可用结果" : stageLabels[webLookup.stage] ?? webLookup.stage}</strong>
            <span>{researchStateText(webLookup)}</span>
          </div>
          <label className="toggle-row">
            <input
              checked={useWebLookup}
              disabled={!(["completed", "partial"].includes(webLookup.status) && webLookup.news_items.length > 0)}
              onChange={(event) => setUseWebLookup(event.target.checked)}
              type="checkbox"
            />
            <span>仅用于下一轮单人聊天</span>
          </label>
          <details open>
            <summary>采用来源 {webLookup.selected_sources.length} 个</summary>
            <div className="wechat-lookup-list">
              {latestLookupItems.map((item, index) => (
                <LookupItemCard item={item} index={index} key={`${displayValue(item.title)}-${index}`} />
              ))}
            </div>
          </details>
        </div>
      ) : null}
    </section>
  );
}
