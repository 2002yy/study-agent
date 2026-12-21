"""Display-only projection of durable research work and steering receipts.

No model call, evidence admission, or answer publication is performed here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
import hashlib

from src.web.research.steering import (
    active_steering_entries,
    is_active_claim_engine_context,
)
from src.web.site_pool import enabled_platforms, host_of, platform_index_domain
from src.web.tool_evidence import _public_url
from src.web.research.interim_analysis import analysis_sources, interim_revision, validate_interim_analysis


def _source_excerpts(run: Any, deep: Mapping[str, Any]) -> list[dict[str, str]]:
    """Project live Deep notes backed by successful reads, never search snippets.

    These are attributed page excerpts, not synthesized or verified conclusions.
    A new snapshot removes notes invalidated by steering; no authority is written.
    """
    records = {}
    for record in run.selected_sources:
        if not isinstance(record, dict):
            continue
        assessment = record.get("assessment") or {}
        item = record.get("item") or {}
        if isinstance(assessment, dict) and isinstance(item, dict):
            records[str(assessment.get("url") or item.get("url") or "")] = record
    excerpts: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    notes = deep.get("notes")
    for note in reversed(notes[-80:] if isinstance(notes, list) else []):
        if not isinstance(note, dict) or note.get("superseded"):
            continue
        requested_url = str(note.get("url") or "")
        record = records.get(requested_url, {})
        read = record.get("read") or {}
        assessment = record.get("assessment") or {}
        if not isinstance(read, dict) or not isinstance(assessment, dict):
            continue
        if assessment.get("worth_reading") is not True or read.get("status") != "read":
            continue
        if str(read.get("ok")).lower() != "true" or read.get("error") or read.get("answer_eligible") is False:
            continue
        if read.get("requested_url") and read["requested_url"] != requested_url:
            continue
        try:
            url = _public_url(read.get("url") or requested_url) if _public_url(requested_url) else ""
        except ValueError:
            continue
        text = " ".join(str(note.get("facts") or "").split())[:280]
        question = " ".join(str(note.get("sub_question") or "").split())[:160]
        body = " ".join(str(read.get("content") or read.get("readme") or "").split())
        if not url or (url, question) in seen or not text or text not in body:
            continue
        seen.add((url, question))
        excerpts.append({
            "id": f"{run.id}:excerpt:" + hashlib.sha256(f"{url}:{text}:{question}".encode()).hexdigest()[:20],
            "url": url, "title": str(note.get("title") or url)[:160], "text": text,
            "requested_url": requested_url,
            "kind": "source_excerpt",
            "question": question,
        })
    return list(reversed(excerpts))


_STEERING_TARGET_MARKER = "；新增研究目标："


def _steering_question_text(question: str) -> str:
    """The supplement's own target, not a restatement of the original question.

    A new check is composed by the planner as
    ``<effective query>；新增研究目标：<supplement>``; only the composed tail is
    what the supplement added. Anything else is shown verbatim.
    """
    _, marker, target = question.partition(_STEERING_TARGET_MARKER)
    return (target.strip() if marker and target.strip() else question)[:160]


def _steering_effects(
    deep: Mapping[str, Any], entry_id: str, excerpts: list[dict[str, str]]
) -> dict[str, Any]:
    """Project what one supplement actually changed, from durable plan facts only.

    A supplement that never reached the plan has no questions and therefore no
    effects: an empty projection is the honest answer, never a placeholder.
    ``created`` is true only for the steering entry that created the plan task
    (``steering_ids[0]``); a task that merely gained this id predates the
    supplement and must never read as a new check. Sources are the already-read
    excerpts attributed to exactly these questions, never support. Display only.
    """
    plan = deep.get("plan")
    questions: list[dict[str, Any]] = []
    matched: list[str] = []
    for task in plan[:24] if isinstance(plan, list) else []:
        if not isinstance(task, dict) or task.get("status") in {"superseded", "cancelled"}:
            continue
        ids = [str(value) for value in task.get("steering_ids") or []]
        if entry_id not in ids:
            continue
        question = " ".join(str(task.get("sub_question") or "").split())
        if not question:
            continue
        created = ids[0] == entry_id
        text = _steering_question_text(question) if created else question[:160]
        if any(item["text"] == text for item in questions):
            continue
        questions.append({"text": text, "created": created})
        matched.append(question[:160])
        if len(questions) == 2:
            break
    sources: list[dict[str, str]] = []
    for excerpt in excerpts:
        if excerpt["question"] not in matched:
            continue
        sources.append({"title": excerpt["title"], "url": excerpt["url"]})
        if len(sources) == 2:
            break
    return {"questions": questions, "sources": sources}


def _reading_material(
    run: Any, deep: Mapping[str, Any], excerpts: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """Organize excerpts by actual plan questions; body coverage is not support."""
    excerpts = _source_excerpts(run, deep) if excerpts is None else excerpts
    plan = deep.get("plan")
    corrections = deep.get("corrections")
    old_terms = [str(change.get("old") or "").casefold() for change in
                 (corrections if isinstance(corrections, list) else []) if isinstance(change, dict)]
    excerpts = [excerpt for excerpt in excerpts if not any(
        term and term in excerpt["question"].casefold() for term in old_terms
    )]
    questions: list[str] = []
    for task in plan[:12] if isinstance(plan, list) else []:
        if not isinstance(task, dict) or task.get("status") in {"superseded", "cancelled"}:
            continue
        question = " ".join(str(task.get("sub_question") or "").split())[:160]
        if question and question not in questions and not any(term and term in question.casefold() for term in old_terms):
            questions.append(question)
    # Reserve one slot per question before filling spare slots. A comparison
    # must not hide one side simply because the other side has more sources.
    selected: list[dict[str, str]] = []
    for question in questions:
        matching = [excerpt for excerpt in excerpts if excerpt["question"] == question]
        if matching:
            selected.append(matching[-1])
        if len(selected) == 3:
            break
    for excerpt in reversed(excerpts):
        if len(selected) == 3:
            break
        if excerpt not in selected:
            selected.append(excerpt)
    covered = {excerpt["question"] for excerpt in excerpts}
    return {
        "findings": selected,
        "reading_gaps": [question for question in questions if question not in covered][:3],
        "interim_analysis": _interim_projection(deep, excerpts),
    }


def _interim_projection(deep: Mapping[str, Any], excerpts: list[dict[str, str]]) -> dict[str, Any] | None:
    candidate = deep.get("interim_analysis")
    if not isinstance(candidate, dict) or candidate.get("revision") != interim_revision(dict(deep)):
        return None
    sources = analysis_sources([{
        "url": excerpt["requested_url"], "facts": excerpt["text"],
        "sub_question": excerpt["question"], "title": excerpt["title"],
    } for excerpt in excerpts])
    analysis = validate_interim_analysis(candidate, sources)
    if analysis is None:
        return None
    canonical = {source["source_id"]: next((
        excerpt["url"] for excerpt in excerpts
        if excerpt["requested_url"] == source["url"] and excerpt["question"] == source["question"]
    ), source["url"]) for source in sources}
    return {"status": "provisional", "text": analysis["text"], "citations": [{
        "url": canonical[citation["source_id"]], "title": citation["title"], "quote": citation["quote"],
    } for citation in analysis["citations"]]}


def steering_supported(context: Mapping[str, Any]) -> bool:
    if context.get("run_kind") == "autonomous_research":
        return context.get("autonomous_supplements") is True
    return (
        is_active_claim_engine_context(context)
        or context.get("research_mode") == "deep"
    )


def _platform_search_feedback(calls: Any) -> str:
    """Describe attempted searches without promoting their snippets to evidence."""
    platforms = enabled_platforms()
    outcomes = {
        "results_found": "找到候选链接",
        "no_results": "没有找到可用链接",
        "providers_returned_no_results": "没有找到可用链接",
        "domain_constraint_rejected_results": "结果均不在指定域名",
        "unexpected_search_page": "跳转到了非搜索页",
        "login_required": "需要登录",
        "human_action_required": "遇到需要人工处理的验证",
        "timeout": "超时",
        "connection_failed": "连接失败",
        "unresponsive_engines": "上游搜索引擎未响应",
        "invalid_json": "响应格式无效",
        "unexpected_content_type": "响应类型异常",
        "http_status": "HTTP 请求失败",
        "search_budget_exhausted": "搜索时间用尽",
        "no_search_provider_enabled": "未启用搜索提供方",
    }
    providers = {
        "searxng": "SearXNG", "deepseek": "DeepSeek Search", "browse": "Browse",
        "browse_sites": "Browse", "browser_bing": "Browse Bing",
        "bing_rss": "Bing RSS", "duckduckgo_html": "DuckDuckGo",
        "community_browser": "Browse 社区搜索",
    }
    statuses: list[str] = []
    for call in calls:
        if call.get("name") != "web_search":
            continue
        arguments = call.get("arguments", {})
        result = call["result"]
        key = arguments.get("site_key", "")
        site = platforms.get(key)
        domain = platform_index_domain(key)
        site_status: dict[str, Any] = next(iter(result.get("site_outcomes", [])), {})
        via = site_status.get("via")
        if site and via == "site":
            channel = f"{site.label}（站内搜索）"
        elif site and via and via == site.search_via:
            channel = f"{site.label}（{site.search_via} 同域索引）"
        else:
            used = [providers[p] for p in result.get("providers_attempted", []) if p in providers]
            if key and site:
                channel = f"{site.label}（站点入口）"
            elif domain:
                channel = f"{domain}（同域索引）"
            elif used:
                channel = "通用检索"
            else:
                continue
            if used:
                channel += "／" + " → ".join(used)
        status = outcomes.get(result.get("reason"), "检索不可用")
        failed = [
            f"{providers[row['provider']]} {outcomes.get(row.get('reason'), '失败')}"
            for row in result.get("provider_outcomes", [])
            if row.get("provider") in providers and row.get("status") == "failed"
        ]
        statuses.append(f"{channel} {status}" + (f"（{'、'.join(failed)}）" if failed else ""))
    read_reasons = {
        "video_content_not_available": "只取得视频页面文本，未读取字幕或视频内容",
        "rendered_body_unavailable": "已取得网页，未提取到渲染后的正文",
        "outside_platform_scope": "读取结果超出指定平台",
    }
    for call in [item for item in calls if item.get("name") == "web_read"][-6:]:
        result = call["result"]
        url = str(result.get("url") or call.get("arguments", {}).get("url") or "")
        if not _public_url(url):
            continue
        host = host_of(url)
        code = result.get("error")
        if code not in read_reasons:
            code = result.get("error_code") or result.get("adequacy_reason")
        if result.get("ok") and result.get("answer_eligible") is not False:
            statuses.append(f"{host} 已取得可供核对的页面正文")
        elif code in read_reasons:
            statuses.append(f"{host} {read_reasons[code]}")
        else:
            statuses.append(f"{host} 未取得可用于作答的正文")
    if not statuses:
        return ""
    return ("本轮检索和读取信息，仅用于说明访问和覆盖情况。"
            + "；".join(dict.fromkeys(statuses))
            + "。只用实际读到且相关的资料回答；资料不足时明确说明。")


def steering_answer_call(query: str, supplements: Any) -> dict[str, Any]:
    """Keep user requirements separate from evidence, including after restart."""
    return {"name": "research_steering", "arguments": {}, "result": {
        "authority": "user_task_requirements_not_evidence",
        "effective_query": query,
        "entries": [{"content": item["content"], "delivered": bool(item.get("delivered_in_round"))}
                    for item in supplements],
    }}


def steering_answer_instruction(calls: Any, original: str) -> str:
    """Carry task changes and search status into synthesis instructions."""
    calls = tuple(calls)
    search_feedback = _platform_search_feedback(calls)
    if search_feedback:
        original = "\n\n".join(filter(None, (original, search_feedback)))
    metadata: dict[str, Any] = next(
        (
            call.get("result", {})
            for call in calls
            if call.get("name") == "research_steering"
        ),
        {},
    )
    if metadata.get(
        "authority"
    ) != "user_task_requirements_not_evidence" or not metadata.get("entries"):
        return original

    def label(entry):
        if entry.get("delivered"):
            return "已交给研究器，仅按实际取得的证据回答"
        return "已执行补查" if entry.get("executed") else "本轮未执行，不得声称已完成"

    text = "\n".join(f"- {label(entry)}：{entry.get('content', '')}" for entry in metadata["entries"])
    return f"{original}\n\n用户在本轮研究期间更新了任务要求（不是事实证据）：\n当前问题：{metadata.get('effective_query', '')}\n{text}\n回答必须遵守更新后的问题；资料不足的新增范围必须明确说明。".strip()


def deep_steering_status(item: Mapping[str, Any], *, active: bool) -> str:
    """Map one durable receipt to its honest user-visible state.

    ``applied`` means the constraint entered the authoritative plan (the plan
    was revised), while ``executing`` additionally requires a real search/read
    action to have happened.  A terminal run whose constraint was incorporated
    but never executed is still ``applied`` — the run-level partial warning, not
    the receipt, carries the "not executed" fact.
    """

    if item.get("delivered_in_round") is not None:
        return "delivered"
    executed = item.get("executed_in_round") is not None
    incorporated = item.get("incorporated_in_round") is not None
    if executed and active:
        return "executing"
    if executed or incorporated:
        return "applied"
    return "pending" if active else "late"


def interaction_event(run: Any) -> dict[str, Any]:
    context = run.research_context if isinstance(run.research_context, dict) else {}
    deep = context.get("deep") or {}
    if not isinstance(deep, dict):
        deep = {}
    active = run.status in {"pending", "running"}
    excerpts = _source_excerpts(run, deep)
    receipts = [
        {"id": item["id"], "content": item.get("content", ""), "status": item["status"]}
        for item in active_steering_entries(context)
    ]
    for item in deep.get("steering", []):
        if not isinstance(item, dict):
            continue
        entry_id = item.get("id") or f"{item.get('received_at', '')}:{item.get('content', '')}"
        receipt = {
            "id": entry_id,
            "content": item.get("content", ""),
            "status": deep_steering_status(item, active=active),
        }
        effects = _steering_effects(deep, str(entry_id), excerpts)
        if effects["questions"] or effects["sources"]:
            receipt["effects"] = effects
        receipts.append(receipt)
    blocks: list[dict[str, str]] = []
    for step in deep.get("steps", []):
        if not isinstance(step, dict) or not step.get("text"):
            continue
        # Existing Deep steps are already durable, bounded process summaries.
        blocks.append(
            {
                "block_id": f"{run.id}:step:"
                + hashlib.sha256(
                    f"{step.get('at', '')}:{step.get('kind', '')}:{step['text']}".encode()
                ).hexdigest()[:20],
                "text": str(step["text"])[:300],
            }
        )
    queries = len(run.query_attempts)
    sources = len(run.selected_sources)
    text = {
        "searching": f"正在检索资料，已执行 {queries} 次查询；找到的链接还需要阅读和核对。",
        "assessing": f"正在筛选 {sources} 个候选来源，确认哪些值得继续阅读。",
        "reading": "正在读取候选来源的正文；读取成功仍不代表已支持结论。",
        "synthesizing": "正在整理已读资料，检查差异和仍缺少的信息。",
        "gating": "正在核对答案与来源，尚未核验的内容不会作为正式结论发布。",
        "cancelled": "研究已停止，已完成的过程记录保留。",
        "failed": "本轮研究未能完成，请查看错误或补充更明确的条件。",
        "completed": "本轮研究执行已结束，结论与来源以回答中的核验结果为准。",
    }.get(run.stage)
    if text:
        blocks.append(
            {"block_id": f"{run.id}:{run.stage}:{queries}:{sources}", "text": text}
        )
    return {
        "steering_supported": steering_supported(context),
        "supplement_operation_id": (
            getattr(run, "active_operation_id", None) if context.get("autonomous_supplements") and active else None
        ),
        "steering": receipts,
        "narration": blocks[-12:],
        **_reading_material(run, deep, excerpts),
        "budget_extension": "configured"
        if isinstance(deep.get("incremental_budget"), dict)
        else "not_configured",
    }
