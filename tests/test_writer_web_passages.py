import json

import pytest

from src.web.video_read import _content
from tests.test_optional_research import dispatch as dispatch, _tool_call, _text_only
from tests.test_optional_research import stored_research as stored_research
from tests.test_research_video_timeline import URL as VIDEO

FIRST, LAST = "anchor P201 early evidence", "anchor Q307 later correction"
WEB = "https://example.org/article"
COMMUNITY = "https://example.org/post"
BODY = "Intro " * 300 + "\n\n" + "alpha " * 770 + FIRST + " beta" * 1750 + LAST + " end" * 1400


def video():
    transcript = [{"start": i, "end": i + 1, "text": "ordinary speech " * 5} for i in range(220)]
    transcript[127]["text"] = FIRST
    ocr = {"ok": True, "segments": [
        {"start": i, "end": i + 1, "text": "ordinary caption " * 3} for i in range(100)
    ]}
    ocr["segments"][84]["text"] = LAST
    return dict(ok=True, kind="video", url=VIDEO, method="subtitle", transcript=transcript,
                ocr=ocr, content=_content(transcript, ocr))


@pytest.mark.parametrize("mode,action", [
    ("auto", "research_recall"), ("comments", "research_recall"),
    ("comments", "research_find"), ("video", "video_timeline"),
])
def test_chat_keeps_two_passages_for_the_writer(dispatch, stored_research, monkeypatch, mode, action):
    gateway = dispatch.service.dependencies.resolve_web_tools.__self__.gateway
    url = {"video": VIDEO, "comments": COMMUNITY, "auto": WEB}[mode]
    def read(url, **kwargs):
        dispatch.reads.append(url)
        if mode == "video":
            return video()
        return dict(ok=True, url=url, method=mode, content=BODY)
    monkeypatch.setattr(gateway, "read", read)
    monkeypatch.setenv("WEB_TOOL_CONTEXT_MAX_CHARS", "5000")
    args = dict(url=url, mode=mode, max_chars=30000)
    if mode == "video":
        args.update(include_ocr=True, video_seconds=240)
    if mode == "comments":
        args.update(comment_page=2)
    lookup = []
    if action == "research_recall":
        lookup = [dict(read_id="R01", offset=BODY.index(t)-200, max_chars=500) for t in (FIRST, LAST)]
    if action == "research_find":
        lookup = [dict(read_id="R01", query="anchor")]
    if action == "video_timeline":
        lookup = [dict(url=url, kind=k, start_seconds=t, end_seconds=t+1)
                  for k, t in (("transcript", 127), ("ocr", 84))]
    reply = f"可查看[来源]({url})。"
    dispatch.model.responses.extend([
        _tool_call("web_read", json.dumps(args)),
        *[_tool_call(action, json.dumps(item)) for item in lookup],
        _text_only(reply), _text_only(reply),
    ])
    response = dispatch.client.post("/chat", json=dict(
        user_input=f"请查阅并解释前后变化 {url}", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200 and dispatch.reads == [url]
    assert dispatch.model.calls == len(lookup) + 3
    messages = [m["messages"] for m in dispatch.model.requests]
    results = [json.loads([m["content"] for m in page if m["role"] == "tool"][-1])
               for page in messages[2:-1]]
    assert all(t in str(results) for t in (FIRST, LAST))
    assert [r["name"] for r in response.json()["rag"]["web_tools"]["calls"]] == ["web_read"]
    writer = str(messages[-1])
    assert FIRST in writer and LAST in writer
    if mode == "video":
        assert "OCR" in writer and "01:24" in writer and "02:07" in writer
    from src.application.research_continuity import selected_answer_trace

    data = response.json()
    run = stored_research.repository.list_by_owner_turn(data["turn_id"])[0]
    recovered = selected_answer_trace(run, question=f"请查阅并解释前后变化 {url}",
                                      thread_id=data["session_id"], turn_id=data["turn_id"])
    assert recovered.structured_delivery
    block = recovered.context_block()
    assert FIRST in block and LAST in block
    assert "token" not in str(data["rag"]["web_tools"]["structured_delivery"])


def delivery(payload):
    from src.web.delivered_passages import delivered_views
    message = {"role": "tool", "tool_call_id": "c", "content": json.dumps(payload)}
    return delivered_views([message], 2, {"c"})


def page():
    return dict(ok=True, url=WEB, read_id="R01", content=BODY, read_usable=True)


def recall(start, length=500, **extra):
    return dict(ok=True, kind="recall", read_id="R01", url=WEB, offset=start,
                content=BODY[start:start+length], **extra)


@pytest.mark.parametrize("flags", [{"cross_task": True}, {"answer_eligible": False},
                                    {"read_usable": False}, {"_compressed": True}, {"error": "failure"}])
def test_ineligible_or_compacted_does_not_restore_a_passage(flags):
    from src.web.delivered_passages import page_passages

    assert delivery(recall(0, **flags)) == []
    assert page_passages(dict(page(), **flags), delivery(recall(0))) == ([], [])


@pytest.mark.parametrize("change", [dict(url=COMMUNITY), dict(read_id="R02"), dict(content="changed page")])
def test_delivery_cannot_supply_a_different_page_or_version(change):
    from src.web.delivered_passages import page_passages

    assert page_passages(dict(page(), **change), delivery(recall(0))) == ([], [])


def test_partial_overlap_and_blank_lines_keep_raw_offsets_and_avoid_duplicate_quotes():
    from src.web.answer_evidence import assemble_answer_evidence

    start = BODY.index(FIRST)
    events = delivery(recall(start - 100)) + delivery(recall(start - 200)) * 2
    src = dict(name="web_read", arguments={"url": WEB}, result=page())
    block = assemble_answer_evidence([src], limit=3500, structured_delivery=events)
    assert block.count(FIRST) == 1 and len(block) <= 3500
    assert assemble_answer_evidence([], structured_delivery=events) == ""


@pytest.mark.parametrize("reverse", [True, False])
def test_narrow_find_excerpts_show_hits_not_only_preceding_context(reverse):
    from src.tools.research_find import find_passages
    from src.web.answer_evidence import assemble_answer_evidence

    data = page()
    events = [row for query in (FIRST, LAST) for row in delivery(find_passages([data], {"query": query}))]
    src = dict(name="web_read", arguments={"url": WEB}, result=data)
    block = assemble_answer_evidence([src], limit=1000, structured_delivery=events[::-1] if reverse else events)
    assert len(block) <= 1000 and FIRST in block and LAST in block


def test_same_url_separate_comment_pages_only_the_matching_read_gets_focus():
    from src.web.answer_evidence import assemble_answer_evidence

    calls = [dict(name="web_read", arguments=dict(url=WEB, mode="comments", comment_page=i),
                  result=dict(page(), read_id=f"R0{i}", content=BODY+str(i))) for i in (1, 2)]
    projected = {}
    events = delivery(dict(recall(BODY.index(LAST) - 100), read_id="R02"))
    assemble_answer_evidence(calls, limit=3000, structured_delivery=events, projected=projected)
    assert LAST in projected[WEB, "R02"] and LAST not in projected[WEB, "R01"]


def timeline_events(data):
    from src.tools.research_video_timeline import VideoTimeline

    timeline = VideoTimeline()
    timeline.record("web_read", data)
    return delivery(timeline.inspect(dict(url=VIDEO, kind="ocr", start_seconds=84, end_seconds=85)))


def test_selected_late_ocr_reaches_grounding_with_one_source_but_no_automatic_support():
    from src.application.chat_research_publication import _tool_read_validation_plan
    from src.tools.web_agent import WebToolTrace

    data = dict(video(), read_id="R01", read_usable=True)
    assert LAST not in data["content"]
    events = timeline_events(data)
    call = dict(name="web_read", arguments=dict(url=VIDEO, include_ocr=True), result=data)
    trace = WebToolTrace(calls=(call,), require_discovery=False, structured_delivery=tuple(events))
    row, = _tool_read_validation_plan(trace, "question")["evidence_rows"]
    assert LAST in row["grounding_text"] and "画面文字 OCR" in row["grounding_text"]
    assert row["strength"] == "" and row["relation"] == "read"
    assert LAST not in str(events) and "token" not in str(trace.to_dict()["structured_delivery"])
    data["ocr"]["segments"][84]["text"] = "another version"
    assert LAST not in trace.context_block()
    assert LAST not in _tool_read_validation_plan(trace, "question")["evidence_rows"][0]["grounding_text"]


def test_unselected_and_visual_rows_never_supply_an_ocr_or_speech_passage():
    from src.web.delivered_passages import page_passages
    from src.tools.research_video_timeline import VideoTimeline
    from tests.test_research_video_timeline import NOTE

    data = dict(video(), read_id="R01", read_usable=True)
    timeline = VideoTimeline()
    timeline.record("research_visual_note", NOTE)
    assert delivery(timeline.inspect(dict(url=VIDEO))) == []
    events = timeline_events(data)
    for change in ({"url": VIDEO.replace("p=1", "p=2")}, {"read_id": "R02"},
                   {"cross_task": True}, {"ocr": None}, {"read_usable": False}):
        assert page_passages(dict(data, **change), events) == ([], [])
    assert page_passages(data, []) == ([], [])


def test_keyword_recall_preserves_match_when_the_share_is_narrow():
    from tests.test_research_passages import gate, read
    from src.web.answer_evidence import assemble_answer_evidence

    g = gate("release notes")
    src = read(1, BODY)
    g.seed_from_calls([src])
    events = []
    for term in (FIRST, LAST):
        result = g("research_recall", {"read_id": "R01", "query": term})
        assert term in result["content"]
        events.extend(delivery(result))
    block = assemble_answer_evidence([src], limit=1000, structured_delivery=events)
    assert FIRST in block and LAST in block


def test_rejected_video_never_adds_a_time_location_to_the_grounding_text():
    from src.application.chat_research_publication import _tool_read_validation_plan
    from src.tools.web_agent import WebToolTrace

    data = dict(video(), read_id="R01", read_usable=True)
    call = dict(name="web_read", arguments=dict(url=VIDEO, include_ocr=True), result=data)
    trace = WebToolTrace(calls=(call,), evidence_calls=(), require_discovery=False,
                         structured_delivery=tuple(timeline_events(data)))
    assert not trace.context_block()
    plan = _tool_read_validation_plan(trace, "question")
    assert LAST not in str(plan)


@pytest.mark.parametrize("first_selected", [False, True])
def test_later_recall_survives_identical_page_reads(first_selected):
    from src.web.answer_evidence import assemble_answer_evidence

    calls = [dict(name="web_read", arguments=dict(url=WEB), result=dict(page(), read_id=rid))
             for rid in ("R01", "R02")]
    events = delivery(recall(BODY.index(FIRST))) if first_selected else []
    events += delivery(dict(recall(BODY.index(LAST)), read_id="R02"))
    projected = {}
    block = assemble_answer_evidence(calls, limit=3000, structured_delivery=events, projected=projected)
    assert LAST in block and LAST in projected[WEB, "R02"]
    assert len(block) <= 3000
    if first_selected:
        assert FIRST in projected[WEB, "R01"]
