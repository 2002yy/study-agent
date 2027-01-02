"""Navigation over actual structured GitHub results, not a second evidence store.

The full original response is rehydrated into existing durable tool traces.
Local navigation returns untrusted slices; only original calls are admitted.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from src.web.github_thread_excerpts import thread_view
from src.web.link_discovery import question_terms


RESEARCH_RESULT_TOOL = {
    "type": "function",
    "function": {
        "name": "research_result",
        "description": (
            "Inspect previously retrieved structured GitHub results locally. "
            "Omit result_id to list records, or specify a G-prefixed result_id "
            "and JSON Pointer path (e.g. /files/2/patch, /results). "
            "Page lists, object fields or string characters with offset and limit. "
            "No new network request. Returned slices are not independent evidence."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "result_id": {"type": "string"},
                "path": {"type": "string", "description": "JSON Pointer; empty is root."},
                "query": {"type": "string", "description": "Filter record inventory by metadata; with result_id, search literal text within the selected path."},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12000},
            },
            "additionalProperties": False,
        },
    },
}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _pointer(parent: str, key: Any) -> str:
    return parent + "/" + str(key).replace("~", "~0").replace("/", "~1")


def _strings(value: Any, path: str):
    """Iterate original scalar strings without flattening or inventing paths."""
    stack = [(path, value)]
    while stack:
        location, node = stack.pop()
        if isinstance(node, str):
            yield location, node
        elif isinstance(node, dict):
            stack.extend((_pointer(location, key), child) for key, child in reversed(list(node.items())))
        elif isinstance(node, list):
            stack.extend((_pointer(location, index), node[index]) for index in range(len(node) - 1, -1, -1))


def _find(value: Any, path: str, query: str, offset: int, limit: int) -> dict[str, Any]:
    if len(query) > 500:
        return {"ok": False, "error": "query must be at most 500 characters"}
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    total = 0
    items = []
    for location, text in _strings(value, path):
        for hit in pattern.finditer(text):
            if offset <= total < offset + limit:
                start = max(0, hit.start() - 180)
                end = min(len(text), hit.end() + 240)
                items.append({"path": location, "match_offset": hit.start(), "match_end": hit.end(),
                              "excerpt_offset": start, "excerpt": text[start:end]})
            total += 1
    return {"type": "matches", "total": total, "items": items,
            "next_offset": offset + len(items) if offset + len(items) < total else None}


def _describe(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return {"type": "object", "size": len(value), "keys": list(value)[:30]}
    if isinstance(value, list):
        return {"type": "array", "size": len(value)}
    if isinstance(value, str):
        return {"type": "string", "size": len(value), "preview": value[:300]}
    return {"type": "scalar", "value": value}


class StructuredArchive:
    def __init__(self) -> None:
        self.records: dict[str, dict[str, Any]] = {}

    def record(self, name: str, arguments: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        if not name.startswith("github_") or not result.get("ok") or result.get("error"):
            return result
        original = {k: v for k, v in result.items() if k not in {"archive_id", "archive_preview", "resumed"}}
        key = "G" + hashlib.sha256(_json([name, arguments, original]).encode("utf-8")).hexdigest()[:20]
        full = {**original, "archive_id": key}
        self.records[key] = {"tool": name, "arguments": dict(arguments), "result": full}
        return full

    def preview(self, result: dict[str, Any], *, max_chars: int = 12000, question: str = "") -> dict[str, Any]:
        key = str(result.get("archive_id") or "")
        if key not in self.records or len(_json(result)) <= max_chars:
            return result
        # Do not pretend the preview is the full response. Keep provenance and
        # expose all omitted fields through JSON Pointer navigation.
        fields = {
            name: result[name] for name in (
                "ok", "archive_id", "url", "html_url", "repository", "repo_url",
                "ref", "sha", "commit_sha", "base_sha", "head_sha", "truncated",
                "provider_status", "changed_files", "file_count", "read_failure_count",
            ) if name in result and not isinstance(result[name], (dict, list))
        }
        paths = result.get("unread_paths")
        failures = result.get("read_failures")
        if isinstance(failures, list) and failures:
            fields["read_failure_count"] = len(failures)
            paths = [item.get("path") for item in failures[:8] if isinstance(item, dict)]
        if isinstance(paths, list) and paths:
            fields["unread_paths"] = [path[:240] for path in paths[:8] if isinstance(path, str)]
        pagination = result.get("pagination")
        files = pagination.get("files") if isinstance(pagination, dict) else None
        if isinstance(files, dict) and isinstance(files.get("stop_reason"), str):
            fields["files_stop_reason"] = files["stop_reason"]
        preview = {
            **fields, "archive_preview": True,
            "fields": {name: _describe(value) for name, value in list(result.items())[:40]},
            "field_count": len(result),
            "recall_hint": f"Full retrieved payload stored as {key}; use research_result.",
        }
        if self.records[key]["tool"] in {"github_pr", "github_issue"}:
            # Trade redundant field descriptions for text, without enlarging the preview.
            limit = min(max_chars, len(_json(preview)))
            compact = {**preview, "fields": {
                name: _describe(result[name]) for name in (
                    "files", "comments", "issue_comments", "inline_comments", "reviews",
                ) if name in result
            }, "keys": list(result)[:64], "title": str(result.get("title") or "")[:180]}
            view = thread_view(result, sorted(question_terms(question)), limit - len(_json(compact)))
            if view["excerpts"] and len(_json({**compact, **view})) <= limit:
                return {**compact, **view}
        return preview

    def hydrate(self, result: dict[str, Any]) -> dict[str, Any]:
        record = self.records.get(str(result.get("archive_id") or ""))
        if record is None:
            return result
        full = dict(record["result"])
        if result.get("resumed"):
            full["resumed"] = True
        return full

    def inspect(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            offset = max(0, int(arguments.get("offset", 0)))
            requested = max(1, min(12000, int(arguments.get("limit", 12))))
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid offset or limit"}
        key = str(arguments.get("result_id") or "")
        if not key:
            query = str(arguments.get("query") or "").casefold()
            rows = [
                {"result_id": ident, "tool": record["tool"], "arguments": record["arguments"],
                 "fields": list(record["result"])}
                for ident, record in self.records.items()
            ]
            rows = [row for row in rows if not query or query in _json(row).casefold()]
            items = rows[offset:offset + min(requested, 30)]
            return {"ok": True, "kind": "research_result", "total": len(rows), "items": items,
                    "next_offset": offset + len(items) if offset + len(items) < len(rows) else None}
        record = self.records.get(key)
        if record is None:
            return {"ok": False, "error": "unknown result_id"}
        value: Any = record["result"]
        path = str(arguments.get("path") or "")
        if path and not path.startswith("/"):
            return {"ok": False, "error": "path must be a JSON Pointer"}
        try:
            for segment in path.split("/")[1:]:
                part = segment.replace("~1", "/").replace("~0", "~")
                if isinstance(value, list):
                    if not part.isdecimal():
                        raise ValueError("invalid index")
                    value = value[int(part)]
                elif isinstance(value, dict):
                    value = value[part]
                else:
                    raise ValueError("not a container")
        except (KeyError, IndexError, ValueError):
            return {"ok": False, "error": "path not found"}
        response = {"ok": True, "kind": "research_result", "result_id": key, "path": path}
        query = str(arguments.get("query") or "").strip()
        if query:
            return {**response, **_find(value, path, query, offset, min(requested, 20))}
        if isinstance(value, str):
            limit = requested if "limit" in arguments else 8000
            page = value[offset:offset + limit]
            return {**response, "type": "string", "total": len(value), "offset": offset,
                    "text": page, "next_offset": offset + len(page) if offset + len(page) < len(value) else None}
        if isinstance(value, (dict, list)):
            entries = list(value.items()) if isinstance(value, dict) else list(enumerate(value))
            items = [
                {"key": k, **_describe(v)}
                for k, v in entries[offset:offset + min(requested, 30)]
            ]
            return {**response, "type": "object" if isinstance(value, dict) else "array",
                    "total": len(entries), "items": items,
                    "next_offset": offset + len(items) if offset + len(items) < len(entries) else None}
        return {**response, "type": "scalar", "value": value}
