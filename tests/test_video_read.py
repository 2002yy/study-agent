from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from src.web import video_read
from src.web.tool_evidence import tool_source_items, trusted_tool_calls

URL = "https://www.bilibili.com/video/BV1Va4y167wd"


def test_a_bvid_is_taken_from_the_url():
    assert video_read._bvid(URL) == "BV1Va4y167wd"
    assert video_read._bvid("https://b23.tv/BV1Va4y167wd") == "BV1Va4y167wd"
    assert video_read._bvid("https://example.com/watch") == ""


def test_the_part_is_taken_from_the_url():
    assert video_read._part(URL) == 1
    assert video_read._part(URL + "?p=3") == 3
    assert video_read._part(URL + "?page=2") == 2


def test_vtt_cues_keep_their_timestamps():
    text = (
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.500\n第一句\n\n"
        "00:00:03.500 --> 00:00:06.000\n第二句\n"
    )
    rows = video_read._parse_vtt(text)
    assert rows == [
        {"start": 1.0, "end": 3.5, "text": "第一句"},
        {"start": 3.5, "end": 6.0, "text": "第二句"},
    ]


def test_vtt_inline_markup_is_stripped():
    text = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n<c>rust</c><00:00:01.000><c> memory</c>\n"
    assert video_read._parse_vtt(text) == [
        {"start": 0.0, "end": 2.0, "text": "rust memory"},
    ]


def test_a_cached_transcript_is_reused(monkeypatch, tmp_path):
    # Cache/subtitle-only paths must not even attempt compute admission.
    monkeypatch.setattr(video_read, "_media_compute_budget", lambda *_:
        (_ for _ in ()).throw(AssertionError("unexpected compute admission")))
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    cached = {
        "ok": True, "kind": "video", "url": URL, "video_id": "BV1Va4y167wd",
        "part": 1, "title": "T", "method": "sensevoice",
        "transcript": [{"start": 0, "end": 1, "text": "缓存"}], "chars": 2,
        "scope": {"start": 0, "seconds": 60, "may_be_partial": True},
    }
    (tmp_path / "bili-BV1Va4y167wd-p1-0-60.json").write_text(
        json.dumps(cached, ensure_ascii=False), encoding="utf-8"
    )
    result = video_read.read_video(URL, max_seconds=60)
    assert result["cached"] is True
    assert result["transcript"][0]["text"] == "缓存"
    assert result["content"] == "[00:00] 缓存"
    # Same shape as video_study.py's transcript.json.
    assert result["segments"] == result["transcript"]
    assert result["text"] == "缓存"


def test_the_cache_keeps_full_text_and_caps_only_the_output(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    rows = [{"start": 0, "end": 1, "text": "字" * 400},
            {"start": 1, "end": 2, "text": "词" * 400}]
    (tmp_path / "bili-BV1Va4y167wd-p1-0-60.json").write_text(
        json.dumps({"ok": True, "kind": "video", "url": URL,
                    "video_id": "BV1Va4y167wd", "part": 1, "method": "sensevoice",
                    "transcript": rows, "scope": {"start": 0, "seconds": 60}},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    small = video_read.read_video(URL, max_chars=500, max_seconds=60)
    large = video_read.read_video(URL, max_chars=1000, max_seconds=60)
    assert len(small["transcript"]) == 1
    assert small["scope"]["chars_truncated"] is True
    assert small["scope"]["may_be_partial"] is True
    assert len(large["transcript"]) == 2
    assert large["scope"]["chars_truncated"] is False
    # The second read must not reuse the first read's truncation.
    assert sum(len(row["text"]) for row in large["transcript"]) == 800


def test_subtitles_are_clipped_to_a_zero_start_window(monkeypatch, tmp_path):
    # Cache/subtitle-only paths must not even attempt compute admission.
    monkeypatch.setattr(video_read, "_media_compute_budget", lambda *_:
        (_ for _ in ()).throw(AssertionError("unexpected compute admission")))
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)

    def fake_run(args, timeout):
        if "--dump-single-json" in args:
            return SimpleNamespace(
                returncode=0, stderr="",
                stdout=json.dumps({
                    "title": "T", "duration": 300,
                    "subtitles": {"zh-CN": [{"ext": "vtt"}]},
                }),
            )
        if "--write-subs" in args:
            target = args[args.index("-o") + 1]
            Path(target + ".zh-CN.vtt").write_text(
                "WEBVTT\n\n00:00:10.000 --> 00:00:12.000\n前六十秒\n\n"
                "00:02:00.000 --> 00:02:02.000\n两分钟以后\n",
                encoding="utf-8",
            )
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(video_read, "_run", fake_run)
    result = video_read.read_video(URL, max_seconds=60, timeout=30)
    assert result["ok"] is True
    assert [row["text"] for row in result["transcript"]] == ["前六十秒"]
    assert result["transcript"][0]["start"] == 10.0


def test_a_different_part_does_not_hit_the_first_part_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    (tmp_path / "bili-BV1Va4y167wd-p1-0-60.json").write_text(
        json.dumps({"ok": True, "kind": "video", "url": URL,
                    "video_id": "BV1Va4y167wd", "part": 1, "method": "sensevoice",
                    "transcript": [{"start": 0, "end": 1, "text": "第一P"}],
                    "scope": {"start": 0, "seconds": 60}}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        video_read, "_run",
        lambda args, timeout: SimpleNamespace(returncode=1, stdout="", stderr="blocked"),
    )
    result = video_read.read_video(URL + "?p=2", max_seconds=60)
    assert result.get("cached") is not True
    assert result["ok"] is False


def test_a_tiny_budget_is_not_inflated(monkeypatch):
    monkeypatch.setattr(video_read, "_run", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("must not start work with no budget")))
    result = video_read.read_video(URL, timeout=2)
    assert result["error_code"] == "video_no_budget"


def test_an_unsupported_host_fails_closed():
    result = video_read.read_video("https://example.com/video/1", max_seconds=60)
    assert result["ok"] is False
    assert result["error_code"] == "video_unsupported"


def test_the_transcript_stops_at_the_character_cap():
    rows = [{"start": 0, "end": 1, "text": "字" * 6}, {"start": 1, "end": 2, "text": "字" * 6}]
    kept = video_read._trim(rows, 8)
    assert [len(row["text"]) for row in kept] == [6]


def test_punctuation_only_asr_is_not_evidence_even_from_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    monkeypatch.setattr(video_read, "_run", lambda *a: SimpleNamespace(returncode=0, stdout="{}"))
    monkeypatch.setattr(video_read, "_download_section", lambda *a, **k: {"path": tmp_path / "v"})
    monkeypatch.setattr(video_read, "_transcribe_media", lambda *a: {
        "rows": [{"start": t, "end": t + 20, "text": "。"} for t in (0, 20, 40)],
    })
    for _ in range(2):
        result = video_read.read_video(URL)
        assert not result["ok"] and result["error_code"] == "video_no_transcript"
        monkeypatch.setattr(video_read, "_run", lambda *a: None)
    monkeypatch.setattr(video_read, "_ocr_media", lambda *a: {
        "ok": True, "segments": [{"start": 1, "text": "按下 A"}],
    })
    assert "按下 A" in video_read.read_video(URL, include_ocr=True)["content"]


def test_video_errors_do_not_publish_downloader_stderr(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    monkeypatch.setattr(video_read, "_run", lambda *a: SimpleNamespace(
        returncode=1, stdout="", stderr="signed URL ?buvid=private",
    ))
    result = video_read.read_video(URL)
    assert result["error_code"] == "video_unavailable"
    assert "private" not in str(result)
    download = video_read._download_section(URL, tmp_path, 0, 60, video=True, deadline=float("inf"))
    assert "private" not in str(download)


def test_ocr_is_returned_as_a_separate_source(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    monkeypatch.setattr(
        video_read, "_run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stderr="",
            stdout=json.dumps({"title": "T", "duration": 300}),
        ),
    )
    monkeypatch.setattr(video_read, "_download_section", lambda *a, **k: {"path": tmp_path / "clip.mp4"})
    monkeypatch.setattr(video_read, "_transcribe_media", lambda *a, **k: {
        "rows": [{"start": 0, "end": 20, "text": "语音内容"}],
    })
    monkeypatch.setattr(video_read, "_ocr_media", lambda *a, **k: {
        "ok": True, "source": "ocr", "engine": "rapidocr",
        "segments": [{"start": 0, "end": 3, "text": "原神"}],
        "text": "原神", "samples": 1,
    })
    result = video_read.read_video(URL, max_seconds=60, include_ocr=True)
    assert result["transcript"][0]["text"] == "语音内容"
    assert result["ocr"]["segments"][0]["text"] == "原神"
    assert result["sources"] == {"speech": "sensevoice", "ocr": "ocr"}
    assert result["content"].startswith("[画面字幕 OCR]\n[00:00] 原神")
    assert "[00:00] 语音内容" in result["content"]


def test_metadata_uses_only_a_share_of_the_budget():
    assert video_read._meta_timeout(240) == 90
    assert video_read._meta_timeout(60) == 24
    assert video_read._meta_timeout(8) == 8


def test_ocr_timestamps_are_moved_to_video_time(monkeypatch, tmp_path):
    import time as _time
    from src.web import video_skill

    monkeypatch.setattr(video_skill, "ocr_transcript", lambda *a, **k: {
        "ok": True, "segments": [
            {"start": 0, "end": 3, "text": "片内 0 秒"},
            {"start": 30, "end": 33, "text": "片内 30 秒"},
        ],
        "text": "片内",
    })
    result = video_read._ocr_media(
        tmp_path / "clip.mp4", tmp_path, 180, 60, _time.monotonic() + 30
    )
    assert [row["start"] for row in result["segments"]] == [180.0, 210.0]


def test_cached_speech_is_kept_when_ocr_is_added(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    (tmp_path / "bili-BV1Va4y167wd-p1-0-60.json").write_text(
        json.dumps({"ok": True, "kind": "video", "url": URL,
                    "video_id": "BV1Va4y167wd", "part": 1, "method": "sensevoice",
                    "transcript": [{"start": 0, "end": 20, "text": "已有语音"}],
                    "chars": 4, "scope": {"start": 0, "seconds": 60}},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(video_read, "_download_section", lambda *a, **k: {"path": tmp_path / "clip.mp4"})
    monkeypatch.setattr(video_read, "_ocr_media", lambda *a, **k: {
        "ok": True, "segments": [{"start": 0, "end": 3, "text": "OCR"}], "text": "OCR",
    })
    monkeypatch.setattr(
        video_read, "_transcribe_media",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("the cached speech must not be transcribed again")
        ),
    )
    result = video_read.read_video(URL, max_seconds=60, include_ocr=True)
    assert result["transcript"][0]["text"] == "已有语音"
    assert result["ocr"]["segments"][0]["text"] == "OCR"
    assert result["sources"] == {"speech": "sensevoice", "ocr": "ocr"}


def test_rolling_auto_caption_duplicates_are_collapsed():
    rows = [
        {"start": 0.1, "end": 1.0, "text": "same line"},
        {"start": 1.0, "end": 2.0, "text": "same line"},
        {"start": 2.0, "end": 3.0, "text": "next line"},
    ]
    assert video_read._dedupe_cues(rows) == [
        {"start": 0.1, "end": 2.0, "text": "same line"},
        {"start": 2.0, "end": 3.0, "text": "next line"},
    ]


def test_youtube_ids_are_parsed():
    assert video_read._youtube_id("https://www.youtube.com/watch?v=aircAruvnKk") == "aircAruvnKk"
    assert video_read._youtube_id("https://youtu.be/aircAruvnKk") == "aircAruvnKk"
    assert video_read._youtube_id("https://example.com/v/1") == ""


def test_youtube_prefers_manual_and_labels_machine_tracks():
    original = {"language": "en", "subtitles": {"en": [{}], "zh-CN": [{}]},
                "automatic_captions": {}}
    assert video_read._youtube_track(original) == {"kind": "manual", "language": "en"}
    translated_manual = {"language": "en", "subtitles": {"zh-CN": [{}]},
                         "automatic_captions": {}}
    assert video_read._youtube_track(translated_manual) == {
        "kind": "manual_translated", "language": "zh-CN"
    }
    translated = {"language": "en", "subtitles": {},
                  "automatic_captions": {"zh-CN": [{}]}}
    assert video_read._youtube_track(translated) == {
        "kind": "auto_translated", "language": "zh-CN"
    }
    original_auto = {"language": "en", "subtitles": {},
                     "automatic_captions": {"en": [{}]}}
    assert video_read._youtube_track(original_auto) == {"kind": "auto", "language": "en"}
    # A machine-translated track must not outrank the original language.
    mixed = {"language": "en", "subtitles": {},
             "automatic_captions": {"zh-Hans": [{}], "en": [{}]}}
    assert video_read._youtube_track(mixed) == {"kind": "auto", "language": "en"}


def test_youtube_without_subtitles_never_downloads_media(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)

    def fake_run(args, timeout):
        if "--dump-single-json" in args:
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
                "title": "T", "duration": 100, "subtitles": {}, "automatic_captions": {},
            }))
        raise AssertionError("must not download audio or video")

    monkeypatch.setattr(video_read, "_run", fake_run)
    result = video_read.read_video("https://www.youtube.com/watch?v=aircAruvnKk")
    assert result["ok"] is False
    assert result["error_code"] == "video_no_subtitles"


def test_youtube_subtitles_respect_the_window(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)

    def fake_run(args, timeout):
        if "--dump-single-json" in args:
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
                "title": "T", "duration": 300, "language": "en",
                "subtitles": {"en": [{"ext": "vtt"}]}, "automatic_captions": {},
            }))
        if "--write-subs" in args:
            target = args[args.index("-o") + 1]
            Path(target + ".en.vtt").write_text(
                "WEBVTT\n\n00:00:10.000 --> 00:00:12.000\n前六十秒\n\n"
                "00:02:00.000 --> 00:02:02.000\n两分钟以后\n",
                encoding="utf-8",
            )
            return SimpleNamespace(returncode=0, stderr="", stdout="")
        raise AssertionError("unexpected command")

    monkeypatch.setattr(video_read, "_run", fake_run)
    result = video_read.read_video(
        "https://www.youtube.com/watch?v=aircAruvnKk", max_seconds=60, timeout=30
    )
    assert result["ok"] is True
    assert result["platform"] == "youtube"
    assert result["subtitle_type"] == "manual"
    assert [row["text"] for row in result["transcript"]] == ["前六十秒"]
    second = video_read.read_video(
        "https://www.youtube.com/watch?v=aircAruvnKk", max_seconds=60, timeout=30
    )
    assert second["cached"] is True


def test_a_video_read_is_citable_evidence():
    calls = [
        {"name": "web_search", "result": {
            "status": "ok", "results": [{"title": "video", "url": URL}],
        }},
        {"name": "web_read", "arguments": {"url": URL, "mode": "video"}, "result": {
            "ok": True, "kind": "video", "url": URL, "method": "sensevoice",
            "content": "[00:00] 正文",
            "transcript": [{"start": 0, "end": 20, "text": "正文"}],
        }},
    ]
    assert len(trusted_tool_calls(calls)) == 2
    items = tool_source_items(calls)
    assert any(item["url"] == URL for item in items)


def test_long_video_start_is_not_silently_clamped_to_one_hour(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    cached = {
        "ok": True, "kind": "video", "url": URL, "method": "subtitle",
        "transcript": [{"start": 5401, "end": 5403, "text": "九十分钟后"}],
        "scope": {"start": 5400, "seconds": 60, "may_be_partial": True},
    }
    (tmp_path / "bili-BV1Va4y167wd-p1-5400-60.json").write_text(
        json.dumps(cached, ensure_ascii=False), encoding="utf-8"
    )
    result = video_read.read_video(URL, start_seconds=5400, max_seconds=60)
    assert result["cached"] is True
    assert result["scope"]["start"] == 5400
    assert result["transcript"][0]["start"] == 5401
    assert video_read.read_video(URL, start_seconds=86401)["error_code"] == "video_invalid_start"


def test_asr_failure_does_not_discard_successful_requested_ocr(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    monkeypatch.setattr(video_read, "_run", lambda *a: SimpleNamespace(
        returncode=0, stdout=json.dumps({"duration": 60, "title": "Silent tutorial"})
    ))
    monkeypatch.setattr(video_read, "_transcript_from_subtitles", lambda *a: None)
    monkeypatch.setattr(video_read, "_download_section", lambda *a, **k: {
        "path": tmp_path / "clip.mp4",
    })
    monkeypatch.setattr(video_read, "_transcribe_media", lambda *a: {
        "error_code": "video_asr_unavailable", "error": "ASR not installed",
    })
    monkeypatch.setattr(video_read, "_ocr_media", lambda *a: {
        "ok": True, "segments": [{"start": 12, "end": 13, "text": "Add geometry node"}],
    })
    result = video_read.read_video(URL, max_seconds=60, include_ocr=True)
    assert result["ok"] is True
    assert result["transcript"] == []
    assert result["speech_error"]["error_code"] == "video_asr_unavailable"
    assert result["sources"] == {"speech": "", "ocr": "ocr"}
    assert result["scope"]["may_be_partial"] is True
    assert "[00:12] Add geometry node" in result["content"]
    assert "[语音转写]" not in result["content"]

    # Reuse the partial OCR result when requested, but never present it as
    # a successful speech-only cache hit.
    cached = video_read.read_video(URL, max_seconds=60, include_ocr=True)
    assert cached["cached"] is True
    assert cached["content"] == result["content"]
    assert cached["speech_error"] == result["speech_error"]
    speech_only = video_read.read_video(URL, max_seconds=60)
    assert speech_only["ok"] is False
    assert speech_only["error_code"] == "video_asr_unavailable"


def test_empty_speech_with_ocr_failure_remains_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    monkeypatch.setattr(video_read, "_run", lambda *a: SimpleNamespace(
        returncode=0, stdout="{}"
    ))
    monkeypatch.setattr(video_read, "_transcript_from_subtitles", lambda *a: None)
    monkeypatch.setattr(video_read, "_download_section", lambda *a, **k: {
        "path": tmp_path / "clip.mp4",
    })
    monkeypatch.setattr(video_read, "_transcribe_media", lambda *a: {"rows": []})
    monkeypatch.setattr(video_read, "_ocr_media", lambda *a: {
        "ok": False, "error_code": "video_no_budget",
    })
    result = video_read.read_video(URL, max_seconds=60, include_ocr=True)
    assert not result["ok"]
    assert result["error_code"] == "video_no_transcript"
