"""§71C-3a production read adequacy: is this read worth escalating?

The §46 characterization classified reads with extra signals (HTML size, local
extractor yields) that the runtime does not have. Production only sees the
reader payload, so this module freezes the decision that actually matters for
escalation:

    ok                  enough text, no shell/anti-bot signature
    read_failed         the reader itself failed
    anti_bot_or_error   challenge/interstitial markers in the text
    js_shell            an "enable javascript"-style shell
    short_doc           less text than a real document

The §46 tool imports these constants so measurement and production cannot drift.
This module decides nothing else: it is a gate for *starting one escalation*,
not an evidence judgement - extraction, support and the Gate keep that
authority.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping
from urllib.parse import urlsplit

SHORT_CHAR_THRESHOLD = 800

JS_SHELL_MARKERS = (
    "enable javascript",
    "javascript is required",
    "please turn on javascript",
    "noscript",
)

ANTI_BOT_MARKERS = (
    "captcha",
    "access denied",
    "are you a robot",
    "unusual traffic",
    "just a moment",
    "checking your browser",
)

ADEQUATE_SHAPE = "ok"
FAILED_SHAPE = "read_failed"
SHORT_DOC_SHAPE = "short_doc"
JS_SHELL_SHAPE = "js_shell"
ANTI_BOT_SHAPE = "anti_bot_or_error"
BLOCKED_SHAPES = frozenset({JS_SHELL_SHAPE, ANTI_BOT_SHAPE})

#: Read outcomes are the evidence-eligibility decision; adequacy is the
#: separate "should we escalate this read?" hint. A short document is a hint
#: to keep reading, never a reason to discard an otherwise valid body.
READ_FAILED = "failed"
READ_EMPTY = "empty"
READ_UNUSABLE = "unusable"
READ_USABLE = "usable"


def is_not_found_shell(payload: Mapping[str, Any]) -> bool:
    """Recognize short error landings, not articles discussing HTTP status codes."""
    if payload.get("kind", "web_page") != "web_page":
        return False
    body = str(payload.get("content") or "").strip()
    if not body or len(body) > SHORT_CHAR_THRESHOLD:
        return False
    title = str(payload.get("title") or "").strip()
    marker = re.match(r"^(?:error\s*)?404(?!\d)", title, re.I) or re.search(
        r"/404(?:\.html?)?/?(?:[?#]|$)", str(payload.get("url") or ""), re.I,
    )
    if not marker:
        return False
    return bool(re.match(
        r"^(?:error\s*)?(?:404[\s,，:：.!！\-]*)?"
        r"(?:(?:您|你)(?:所)?访问的(?:页面|网页)(?:已经|已)?(?:不见了|不存在|找不到了|走丢)"
        r"|(?:page\s+)?not\s+found(?:[.!]?\s*(?:\n|$))|页面不存在[。！!]?(?:\s|$)|$)",
        body, re.I,
    ))


def is_verification_shell(text: str) -> bool:
    """Match a short standalone interstitial, including its waiting state."""
    if len(text) > 512:
        return False
    compact = "".join(text.split())
    return bool(re.fullmatch(
        r"(?:[a-zA-Z0-9.-]+)?正在进行安全验证[。…]*"
        r"本网站使用安全服务防护恶意自动程序[。.]?"
        r"在验证您不是自动程序期间[，,]?将显示此页面[。.]?"
        r"(?:验证成功[。.]?)?(?:正在等待[a-zA-Z0-9.-]+响应[。.…]*)?",
        compact,
    ))


def _truthy(value: Any) -> bool:
    return value is True or str(value).strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class ReadAdequacy:
    """Shape plus the two numbers behind it; purely descriptive."""

    shape: str
    chars: int
    adequate: bool

    def to_dict(self) -> dict[str, Any]:
        return {"shape": self.shape, "chars": self.chars, "adequate": self.adequate}


def classify_reader_result(result: Mapping[str, Any] | None) -> ReadAdequacy:
    """Classify one production reader payload (never raises)."""

    payload = result if isinstance(result, Mapping) else {}
    text = str(payload.get("content") or "")
    chars = len(text)
    if payload.get("ok") is not True:
        return ReadAdequacy(shape=FAILED_SHAPE, chars=chars, adequate=False)
    lowered = text.lower()
    if any(marker in lowered for marker in JS_SHELL_MARKERS):
        return ReadAdequacy(shape=JS_SHELL_SHAPE, chars=chars, adequate=False)
    if is_not_found_shell(payload) or is_verification_shell(text) or any(marker in lowered for marker in ANTI_BOT_MARKERS):
        return ReadAdequacy(shape=ANTI_BOT_SHAPE, chars=chars, adequate=False)
    if chars < SHORT_CHAR_THRESHOLD:
        return ReadAdequacy(shape=SHORT_DOC_SHAPE, chars=chars, adequate=False)
    return ReadAdequacy(shape=ADEQUATE_SHAPE, chars=chars, adequate=True)


def classify_read_outcome(result: Mapping[str, Any] | None) -> str:
    """Decide whether a read result may enter the evidence path.

    This is deliberately *not* ``classify_reader_result``: a short document is
    a hint that more reading may help, not proof that the body is unusable.
    Only a failed read, an empty body, a JS/anti-bot shell or an explicit
    ``answer_eligible=False`` refusal is unusable as evidence.
    """

    payload = result if isinstance(result, Mapping) else {}
    if not _truthy(payload.get("ok")):
        return READ_FAILED
    body = str(payload.get("content") or payload.get("readme") or "")
    if not body.strip():
        return READ_EMPTY
    if payload.get("answer_eligible") is False or payload.get("read_usable") is False:
        return READ_UNUSABLE
    kind = str(payload.get("kind") or "web_page")
    if kind != "web_page":
        return READ_USABLE
    if classify_reader_result(payload).shape in BLOCKED_SHAPES:
        return READ_UNUSABLE
    return READ_USABLE


def classify_video_page(payload: Mapping[str, Any], requested_url: str) -> dict[str, Any]:
    """Page text from a video watch URL is an observation, not a transcript."""
    try:
        source = urlsplit(str(payload.get("url") or requested_url))
    except ValueError:
        return dict(payload)
    host = (source.hostname or "").removeprefix("www.")
    if (
        payload.get("ok") is True
        and ((host == "bilibili.com" and source.path.startswith("/video/"))
             or (host == "youtube.com" and source.path == "/watch"))
    ):
        return {
            **payload,
            "ok": False,
            "content": "",
            "page_text_chars": len(str(payload.get("content") or "")),
            "content_kind": "video_page_text",
            "answer_eligible": False,
            "error": "video_content_not_available",
            "error_code": "video_content_not_available",
        }
    return dict(payload)


def reader_shape(result: Mapping[str, Any] | None) -> str:
    return classify_reader_result(result).shape


def is_adequate(result: Mapping[str, Any] | None) -> bool:
    return classify_reader_result(result).adequate


__all__ = [
    "ADEQUATE_SHAPE",
    "ANTI_BOT_MARKERS",
    "ANTI_BOT_SHAPE",
    "BLOCKED_SHAPES",
    "FAILED_SHAPE",
    "JS_SHELL_MARKERS",
    "JS_SHELL_SHAPE",
    "READ_EMPTY",
    "READ_FAILED",
    "READ_UNUSABLE",
    "READ_USABLE",
    "ReadAdequacy",
    "SHORT_CHAR_THRESHOLD",
    "SHORT_DOC_SHAPE",
    "classify_read_outcome",
    "classify_reader_result",
    "is_adequate",
    "reader_shape",
]
