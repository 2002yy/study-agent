"""Deterministic working-context compression for the model-directed loop.

Every round appends its tool results to the transcript, so a long research run
sends all previously read page bodies again on each paid call. OpenCode's
threshold compaction and Codex's history compaction solve the same problem.
This implementation stays deterministic:

* the original system/user messages are never rewritten;
* autonomous research removes superseded states and duplicate passages
  on the wire without changing the source transcript;
* lossy compression is used only after crossing the caller's budget;
* the most recent rounds keep their read bodies. An explicit snippet
  budget can shorten search previews while preserving candidate identities;
* older tool results become a stable summary (url, status, size, digest-sized
  excerpt) that still answers "what did this call return";
* identity and usability fields (source_id, read_id, kind, answer eligibility,
  page completeness) survive even when the excerpt is dropped, so citations
  and evidence judgments remain possible after compression;
* superseded research-state blocks collapse to a one-line note.

Raw results are already durable in the run trace, so shrinking the transcript
does not lose evidence.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from src.research_snippets import SnippetFocus, search_query

STATE_NOTE = "【早期研究状态已由最新状态块替代】"
_SUMMARY_KEYS = (
    "ok",
    "status",
    "url",
    "final_url",
    "title",
    "method",
    "kind",
    "source_id",
    "read_id",
    "content_reference",
    "offset",
    "end_offset",
    "next_offset",
    "stored_chars",
    "full_chars",
    "read_usable",
    "answer_eligible",
    "cross_task",
    "content_kind",
    "chars",
    "chars_total",
    "page_count",
    "pages_with_text",
    "error",
    "error_code",
    "reason",
    "adequacy_reason",
    "truncated",
    "content_truncated",
    "readme_truncated",
    "read",
    "total",
    "may_be_partial",
    "subtitle_type",
)


@dataclass(frozen=True)
class ResearchDraft:
    """Writer input plus the literal passages included on this request only."""

    text: str
    projected: dict[tuple[str, str], str]
    passages: dict[tuple[str, str], tuple[int, str]] = field(default_factory=dict)


def _eligible_read(message: dict[str, Any]) -> dict[str, Any] | None:
    try:
        result = json.loads(message["content"])
    except (KeyError, TypeError, ValueError):
        return None
    if (not isinstance(result, dict) or result.get("ok") is not True or result.get("cross_task")
            or result.get("answer_eligible") is False or result.get("read_usable") is False):
        return None
    return result


def restore_passages(
    messages: list[dict[str, Any]], passages: dict[tuple[str, str], tuple[int, str]],
) -> list[dict[str, Any]]:
    """Restore missing excerpts only on the matching tool's wire copy."""
    if not passages:
        return messages
    pending = dict(passages)
    targets: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
    for i, message in enumerate(messages):
        if message.get("role") != "tool":
            continue
        result = _eligible_read(message)
        if result is None:
            continue
        key = str(result.get("url") or ""), str(result.get("read_id") or "")
        if key not in pending:
            continue
        start, text = pending[key]
        body = str(result.get("content") or result.get("excerpt") or "")
        base = result.get("offset", 0)
        if isinstance(base, int) and base <= start and body.startswith(text, start - base):
            del pending[key]
        else:
            targets[key] = i, result
    if not pending.keys() & targets.keys():
        return messages
    wire = list(messages)
    for key, (start, text) in pending.items():
        if key in targets:
            i, result = targets[key]
            result["cached_passage"] = {"offset": start, "text": text}
            wire[i] = {**wire[i], "content": json.dumps(result, ensure_ascii=False)}
    return wire


def _tool_pairs(messages: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    # Tool IDs are scoped to one assistant turn.
    functions: dict[str, dict[str, Any]] = {}
    tools = []
    for row in messages:
        if row.get("role") == "assistant":
            functions = {
                call["id"]: call["function"]
                for call in (row.get("tool_calls") or ())
                if isinstance(call, dict) and isinstance(call.get("id"), str)
                and isinstance(call.get("function"), dict)
            }
        elif row.get("role") == "tool":
            tools.append((row, functions.get(str(row.get("tool_call_id")), {})))
    return tools


def _tool_rows(messages: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str | None]]:
    return [(row, fn.get("name")) for row, fn in _tool_pairs(messages)]


def recent_recall_passages(
    transcript: list[dict[str, Any]], priority: dict[tuple[str, str], tuple[int, str]],
) -> dict[tuple[str, str], tuple[int, str]]:
    """Keep short samples of explicit recalls, never beyond what was returned."""
    recent: dict[tuple[str, str], tuple[int, str]] = {}
    for row, name in reversed(_tool_rows(transcript)):
        if name != "research_recall":
            continue
        data = _eligible_read(row)
        if data is None:
            continue
        start, body = data.get("offset"), data.get("content")
        key = str(data.get("url") or ""), str(data.get("read_id") or "")
        if (not key[0] or not re.fullmatch(r"R[0-9]{1,8}", key[1]) or key in priority
                or type(start) is not int or start < 0 or not isinstance(body, str) or not body.strip()):
            continue
        recent.setdefault(key, (start, body[:240]))
        if len(recent) == 6:
            break
    return recent


def visible_read_hint(messages: list[dict[str, Any]], *, compact: bool = False) -> str:
    """Index literal text left on this request, never the hydrated archive."""
    spans: dict[str, list[tuple[int, int]]] = {}
    draft = set()
    for row, name in reversed(_tool_rows(messages)):
        if name not in {"web_read", "research_recall"}:
            continue
        data = _eligible_read(row)
        if data is None:
            continue
        rid = data.get("read_id")
        if not isinstance(rid, str) or not re.fullmatch(r"R[0-9]{1,8}", rid):
            continue
        if rid not in spans and len(spans) >= 10:
            continue
        if data.get("content_reference") == "draft_evidence":
            draft.add(rid)
            spans.setdefault(rid, [])
        body = data.get("excerpt" if data.get("_compressed") else "content")
        pieces = [(data.get("offset", 0 if name == "web_read" else None), body)]
        pin = data.get("cached_passage")
        if isinstance(pin, dict):
            pieces.append((pin.get("offset"), pin.get("text")))
        for start, text in pieces:
            if type(start) is int and 0 <= start < 10**9 and isinstance(text, str) and text.strip():
                spans.setdefault(rid, []).append((start, start + len(text)))
    entries = []
    for rid, ranges in spans.items():
        merged: list[tuple[int, int]] = []
        for left, right in sorted(ranges):
            if merged and left <= merged[-1][1]:
                left, end = merged.pop()
                right = max(end, right)
            merged.append((left, right))
        labels = [f"{a}:{b}" for a, b in merged[:3]]
        if rid in draft:
            labels.append("draft")
        entries.append(f"{rid}=" + ",".join(labels))
    if not entries:
        return ""
    if compact:
        return "Visible now [start:end), reuse: " + " ".join(entries[:6])
    return ("Visible now (partial index, start:end exclusive, draft=excerpt in draft): "
            + " ".join(entries) + ". Reuse these. Recall missing offsets or recheck if needed.")


def shorten_search_previews(
    messages: list[dict[str, Any]], limit: int, *, question: str = "",
    originals: dict[tuple[int, int], str] | None = None,
) -> list[dict[str, Any]]:
    """Reduce only discovery snippets on a disposable copy. Preserve links, reads and explicit recalls."""
    wire = list(messages)
    positions = {id(row): i for i, row in enumerate(messages)}
    for row, fn in _tool_pairs(messages):
        if fn.get("name") != "web_search":
            continue
        try:
            result = json.loads(row["content"])
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(result, dict) or not isinstance(result.get("results"), list):
            continue
        changed = False
        focus = SnippetFocus(search_query(fn), question)
        for i, item in enumerate(result["results"]):
            text = item.get("snippet") if isinstance(item, dict) else None
            if isinstance(text, str) and len(text) > limit:
                if limit:
                    original = originals.get((id(row), i), text) if originals else text
                    item["snippet"] = focus.excerpt(original, limit)
                else:
                    item.pop("snippet")
                changed = True
        if changed:
            wire[positions[id(row)]] = {**row, "content": json.dumps(result, ensure_ascii=False, separators=(",", ":"))}
    return wire


def research_messages(
    transcript: list[dict[str, Any]], state_indexes: Sequence[int],
    projected: dict[tuple[str, str], str],
    *, snippet_budget: int | None = None, question: str = "",
    originals: dict[tuple[int, int], str] | None = None,
) -> list[dict[str, Any]]:
    """Trim redundant input, preserving the tool protocol and original trace."""
    from src.web.answer_evidence import normalize_evidence_text

    stale = set(state_indexes[:-1])
    messages = [dict(row) for i, row in enumerate(transcript) if i not in stale]
    tools = _tool_pairs(messages)
    later_ranges: dict[tuple[str, str], list[tuple[int, str]]] = {}
    find_pages: set[str] = set()
    searches = []
    previews: set[tuple[str, str]] = set()
    snippet_chars = 0
    for row, fn in reversed(tools):
        name = fn.get("name")
        if name not in ("web_search", "web_read", "research_recall", "research_find"):
            continue
        try:
            result = json.loads(row["content"])
        except (KeyError, ValueError, TypeError):
            continue
        if not isinstance(result, dict):
            continue
        if name == "research_find":
            # Keep the latest complete match page. An identical query can
            # return new hits or different eligibility after a fresh read.
            if result.get("ok") is not True or not result.get("items"):
                continue
            if row["content"] not in find_pages:
                find_pages.add(row["content"])
                continue
            result.pop("items")
            result["content_reference"] = "later_tool_result"
        elif name == "web_search":
            # Ranking traces are for audit. Keep candidates and failures.
            candidates = result.get("results")
            if not isinstance(candidates, list):
                continue
            urls = [r.get("url") for r in candidates if isinstance(r, dict) and r.get("url")]
            if urls and result.get("ranked_urls") == urls:
                result.pop("ranked_urls")
            if urls:
                result.pop("merge_traces", None)
                # A single successful query can occur five times in the gateway
                # record. Keep the actual query, any rewrites and real retries.
                adopted = result.get("adopted_query")
                if result.get("status") == "ok" and isinstance(adopted, str) and adopted:
                    for field_name in ("raw_query", "canonical_query"):
                        if result.get(field_name) == adopted:
                            result.pop(field_name)
                    for field_name in ("query_variants", "attempted_queries"):
                        if result.get(field_name) == [adopted]:
                            result.pop(field_name)
            for item in candidates:
                if not isinstance(item, dict):
                    continue
                link, snippet = item.get("url"), item.get("snippet")
                if not (isinstance(link, str) and link and isinstance(snippet, str) and snippet):
                    continue
                if (link, snippet) in previews:
                    item.pop("snippet")
                previews.add((link, snippet))
            if snippet_budget is not None:
                searches.append((row, result, search_query(fn)))
                snippet_chars += sum(
                    len(json.dumps(item["snippet"], ensure_ascii=True))
                    for item in candidates if isinstance(item, dict) and isinstance(item.get("snippet"), str)
                )
                continue
        else:
            url = result.get("url")
            read_id = result.get("read_id")
            body = result.get("content")
            if not (
                isinstance(url, str) and url and isinstance(read_id, str) and read_id
                and isinstance(body, str) and body.strip() and result.get("ok") is True
            ):
                continue
            start = result.get("offset", 0)
            if (type(start) is not int or start < 0 or result.get("cross_task")
                    or result.get("answer_eligible") is False or result.get("read_usable") is False):
                continue
            key = (url, read_id)
            passage = projected.get(key)
            later = later_ranges.setdefault(key, [])
            if passage and normalize_evidence_text(body) in passage:
                reference = "draft_evidence"
            elif any(base <= start and text.startswith(body, start - base) for base, text in later):
                reference = "later_tool_result"
            else:
                # Keep the newest requested range intact. An older recall can
                # give up matching edges without splicing unrelated passages.
                # The trace and its original paging cursor remain untouched.
                if name == "research_recall" and later:
                    end = start + len(body)
                    for base, text in later:
                        left, right = max(start, base), min(end, base + len(text))
                        if left >= right or body[left - start:right - start] != text[left - base:right - base]:
                            continue
                        if left == start:
                            body, start = body[right - start:], right
                        elif right == end:
                            body, end = body[:left - start], left
                    if body != result["content"]:
                        result.update(offset=start, end_offset=end, content=body)
                        if not body:
                            result.pop("content")
                            result["content_reference"] = "later_tool_result"
                        row["content"] = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
                later.append((start, body))
                continue
            result.pop("content")
            result["content_reference"] = reference
        row["content"] = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    # Spend scarce input on bodies before candidate snippets. Retain every
    # title, URL and provider error, even in the most recent search batch.
    for row, result, query in searches:
        if snippet_budget is not None and snippet_chars > snippet_budget:
            focus = SnippetFocus(query, question)
            for i, item in enumerate(result["results"]):
                if isinstance(item, dict) and isinstance(item.get("snippet"), str) and len(item["snippet"]) > 200:
                    if originals is not None:
                        originals[id(row), i] = item["snippet"]
                    item["snippet"] = focus.excerpt(item["snippet"], 200)
        row["content"] = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    return messages


def transcript_chars(transcript: Sequence[dict[str, Any]]) -> int:
    # Include private protocol fields in working size without editing them.
    return sum(len(str(m.get("content") or "")) + len(str(m.get("reasoning_content") or "")) for m in transcript)


def _summarize(content: str, excerpt_chars: int, *, catalog_search: bool = False) -> str:
    try:
        payload = json.loads(content)
    except (TypeError, ValueError, json.JSONDecodeError):
        return json.dumps(
            {"_compressed": True, "excerpt": str(content)[:excerpt_chars]},
            ensure_ascii=False,
        )
    if not isinstance(payload, dict):
        return json.dumps(
            {"_compressed": True, "excerpt": str(content)[:excerpt_chars]},
            ensure_ascii=False,
        )
    summary: dict[str, Any] = {
        key: payload[key] for key in _SUMMARY_KEYS if key in payload
    }
    # Keep the handle and source identity through both working-context
    # compression and the final affordability check.
    if payload.get("archive_id") or payload.get("kind") == "research_result":
        for key in ("archive_id", "archive_preview", "result_id", "path", "repository",
                    "commit_sha", "number", "provider_status", "changed_files", "file_count",
                    "files_stop_reason", "read_failure_count"):
            if key in payload and not isinstance(payload[key], (dict, list)):
                summary[key] = payload[key]
    results = payload.get("results")
    if isinstance(results, list):
        # Old search batches already have a searchable local index. Leave a
        # direct lead and the count, without displacing original passages.
        limit = 1 if catalog_search else 5
        summary["results"] = [
            {
                "title": str(item.get("title") or "")[:120],
                "url": str(item.get("url") or item.get("link") or "")[:300],
            }
            for item in results[:limit]
            if isinstance(item, dict)
        ]
        summary["results_total"] = len(results)
        if catalog_search and len(results) > limit:
            summary["content_reference"] = "research_catalog"
    entries = payload.get("entries")
    if isinstance(entries, list):
        # Directory listings are an index, not evidence: keep the newest names
        # so a later round can still choose a file to read.
        summary["entries"] = [
            {
                key: str(item.get(key))[:200]
                for key in ("name", "path", "type")
                if item.get(key)
            }
            for item in entries[:5]
            if isinstance(item, dict)
        ]
        summary["entries_total"] = len(entries)
    errors = payload.get("provider_errors")
    if isinstance(errors, list):
        summary["provider_errors"] = [str(value)[:200] for value in errors[:3]]
    body = payload.get("content") or payload.get("readme")
    if isinstance(body, str) and body:
        summary["content_chars"] = len(body)
        if excerpt_chars > 0:
            summary["excerpt"] = body[:excerpt_chars]
    summary["_compressed"] = True
    return json.dumps(summary, ensure_ascii=False)


def _round_tags(transcript: Sequence[dict[str, Any]]) -> list[int]:
    """Assign each message the 1-based tool round it belongs to."""

    tags: list[int] = []
    round_index = 0
    for message in transcript:
        if message.get("role") == "assistant" and message.get("tool_calls"):
            round_index += 1
        tags.append(round_index)
    return tags


def _is_compressed(content: object) -> bool:
    text = str(content or "")
    return '"_compressed": true' in text or '"_compressed":true' in text


def compact_review_history(
    messages: list[dict[str, Any]], *, catalog: bool, compact_pages: bool = False, archive: bool = False,
) -> list[dict[str, Any]]:
    """Give the latest batch a chance to be assessed without losing its text."""
    tags = _round_tags(messages)
    latest = tags[-1] if tags else 0
    start = tags.index(latest) if tags else 0
    older = [dict(row) for row in messages[:start]]
    for row, name in _tool_rows(older):
        if name == "web_search" and catalog:
            try:
                data = json.loads(row["content"])
            except (KeyError, ValueError, TypeError):
                continue
            if not isinstance(data, dict) or not data.get("_compressed") or not data.get("results"):
                continue
            # Only retire already summarized navigation. Diagnostics and the
            # complete searchable catalog remain available to the model.
            data.pop("results")
            data["content_reference"] = "research_catalog"
        elif archive and compact_pages and name and (name.startswith("github_") or name == "research_result"):
            data = _eligible_read(row)
            if not data or data.get("error") or data.get("_compressed"):
                continue
            key = data.get("result_id" if name == "research_result" else "archive_id")
            if not re.fullmatch(r"G[0-9a-f]{20}", str(key or "")):
                continue
            data = json.loads(_summarize(row["content"], 240))
            data["content_reference"] = "research_result"
        elif name == "research_recall" or (compact_pages and name == "web_read"):
            data = _eligible_read(row)
            if not data or not isinstance(data.get("content"), str) or len(data["content"]) <= 240:
                continue
            # Only shorten earlier pages backed by a recallable read. The
            # newest tool batch still needs its first assessment intact.
            if name == "web_read" and not (
                data.get("url") and re.fullmatch(r"R[0-9]+", str(data.get("read_id") or ""))
            ):
                continue
            summary = json.loads(_summarize(row["content"], 240))
            if data.get("cached_passage"):
                summary["cached_passage"] = data["cached_passage"]
            data = summary
        else:
            continue
        row["content"] = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return older + messages[start:]


def compact_catalog_navigation(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Last resort before a budget stop. Only move indexed navigation off the wire."""
    wire = [dict(row) for row in messages]
    tags = _round_tags(wire)
    latest = tags.index(tags[-1]) if tags else 0
    older = {id(row) for row in wire[:latest]}
    for row, name in _tool_rows(wire):
        if name not in {"web_search", "web_read"}:
            continue
        try:
            data = json.loads(row["content"])
        except (KeyError, ValueError, TypeError):
            continue
        if not isinstance(data, dict) or data.get("cross_task") or data.get("answer_eligible") is False:
            continue
        if name == "web_search":
            # Even a previous, already assessed search can still be uncompressed.
            # Keep the newest batch, query, diagnostics and one direct lead.
            results = data.get("results")
            if (id(row) not in older or data.get("status") != "ok" or data.get("duplicate")
                    or not isinstance(results, list) or len(results) < 2):
                continue
            data.update(results=results[:1], results_total=len(results), content_reference="research_catalog")
        else:
            links = data.get("links")
            if (data.get("ok") is not True or data.get("read_usable") is not True
                    or not isinstance(links, list) or len(links) < 2):
                continue
            data.update(links=links[:1], links_total=len(links), links_reference="research_catalog")
        row["content"] = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return wire


def compress_working_context(
    transcript: list[dict[str, Any]],
    *,
    completed_rounds: int,
    budget: int,
    keep_rounds: int = 2,
    per_result_chars: int = 700,
    state_indexes: Sequence[int] = (),
    catalog: bool = False,
) -> dict[str, int]:
    """Compress in place; returns before/after sizes for diagnostics."""

    before = transcript_chars(transcript)
    if budget <= 0 or before <= budget:
        return {"before": before, "after": before, "compressed": 0}
    tags = _round_tags(transcript)
    # The newest state block stays authoritative; older snapshots are noise.
    for index in list(state_indexes)[:-1]:
        if 0 <= index < len(transcript):
            transcript[index]["content"] = STATE_NOTE
    cutoff = max(0, completed_rounds - max(1, keep_rounds))
    indexed = {id(row) for row, name in _tool_rows(transcript) if name == "web_search"} if catalog else set()
    compressed = 0
    for index, message in enumerate(transcript):
        if message.get("role") != "tool":
            continue
        if tags[index] > cutoff or _is_compressed(message.get("content")):
            continue
        message["content"] = _summarize(
            str(message.get("content") or ""), per_result_chars, catalog_search=id(message) in indexed,
        )
        compressed += 1
    # A run with many long pages can still exceed the budget after one pass.
    # Keep the metadata and drop the excerpt rather than growing the request.
    excess = transcript_chars(transcript) - budget
    if excess > 0:
        for index, message in enumerate(transcript):
            if message.get("role") != "tool" or tags[index] > cutoff:
                continue
            if not _is_compressed(message.get("content")):
                continue
            try:
                payload = json.loads(str(message.get("content") or ""))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and payload.pop("excerpt", None) is not None:
                shortened = json.dumps(payload, ensure_ascii=False)
                excess -= len(message["content"]) - len(shortened)
                message["content"] = shortened
                if excess <= 0:
                    break
    after = transcript_chars(transcript)
    return {"before": before, "after": after, "compressed": compressed}


__all__ = [
    "compact_catalog_navigation",
    "compact_review_history",
    "visible_read_hint",
    "recent_recall_passages",
    "shorten_search_previews",
    "ResearchDraft",
    "research_messages",
    "restore_passages",
    "STATE_NOTE",
    "compress_working_context",
    "transcript_chars",
]
