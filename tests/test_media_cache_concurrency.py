"""Cross-run media section/cache ownership regressions."""
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event
from types import SimpleNamespace

import pytest

from src.web import audio_read, media_cache, video_read

URL = "https://www.bilibili.com/video/BV1Va4y167wd"


def test_independent_workspaces_and_atomic_publication(tmp_path, monkeypatch):
    cache = tmp_path / "section.json"
    first = media_cache.new_media_work(cache)
    second = media_cache.new_media_work(cache)
    assert first != second
    shutil.rmtree(first)
    assert second.is_dir()
    media_cache.atomic_write_json(cache, {"old": True})
    def fail_replace(source, target):
        assert json.loads(source.read_text(encoding="utf-8")) == {"new": True}
        assert json.loads(target.read_text(encoding="utf-8")) == {"old": True}
        raise OSError("replace failed")
    monkeypatch.setattr(media_cache.os, "replace", fail_replace)
    with pytest.raises(OSError):
        media_cache.atomic_write_json(cache, {"new": True})
    assert json.loads(cache.read_text(encoding="utf-8")) == {"old": True}
    assert not list(tmp_path.glob("*.tmp"))


def test_distinct_sections_can_overlap_and_registry_is_reclaimed(tmp_path):
    barrier = Barrier(2, timeout=5)
    def task(name):
        with media_cache.media_section(tmp_path / name, time.monotonic() + 10) as ok:
            assert ok
            barrier.wait()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(task, "a.json")
        b = pool.submit(task, "b.json")
        a.result(timeout=10)
        b.result(timeout=10)
    assert not media_cache._SECTIONS


def test_waiter_expires_without_releasing_owner(tmp_path):
    cache = tmp_path / "a.json"
    with media_cache.media_section(cache, time.monotonic() + 10) as owner:
        assert owner
        with media_cache.media_section(cache, time.monotonic() + .02) as waiter:
            assert not waiter
        assert len(media_cache._SECTIONS) == 1
        assert next(iter(media_cache._SECTIONS.values()))[0].locked()
    assert not media_cache._SECTIONS


def test_same_audio_section_reuses_first_publication(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDY_AGENT_MEDIA_CACHE", str(tmp_path))
    entered, release, waiting = Event(), Event(), Event()
    calls = []
    original = media_cache.media_section
    @contextmanager
    def observed(cache, deadline):
        if entered.is_set():
            waiting.set()
        with original(cache, deadline) as ok:
            yield ok
    monkeypatch.setattr(audio_read, "media_section", observed)
    def fetch(url, timeout, max_bytes):
        calls.append(url)
        entered.set()
        assert release.wait(5)
        return b"ID3", url, "audio/mpeg", ""
    monkeypatch.setattr(audio_read, "_fetch_audio", fetch)
    monkeypatch.setattr(audio_read, "_trim_to_wav", lambda source, work, *a:
                        {"path": work / "clip.wav"})
    monkeypatch.setattr(audio_read, "_transcribe_media", lambda *a, **kw: {
        "rows": [{"start": 0, "end": 2, "text": "speech"}],
    })
    url = "https://cdn.example.com/a.mp3"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(audio_read.read_audio, url, timeout=20)
        try:
            assert entered.wait(5)
            second = pool.submit(audio_read.read_audio, url, timeout=20)
            assert waiting.wait(5)
        finally:
            release.set()
        assert first.result(timeout=5)["ok"]
        assert second.result(timeout=5)["cached"]
    assert calls == [url]
    assert not list(tmp_path.glob("*.work-*"))
    assert not media_cache._SECTIONS


def test_ocr_waiter_upgrades_speech_without_retranscribing(monkeypatch, tmp_path):
    monkeypatch.setattr(video_read, "_cache_root", lambda: tmp_path)
    entered, release, waiting = Event(), Event(), Event()
    original = media_cache.media_section
    @contextmanager
    def observed(cache, deadline):
        if entered.is_set():
            waiting.set()
        with original(cache, deadline) as ok:
            yield ok
    monkeypatch.setattr(video_read, "media_section", observed)
    calls = []
    monkeypatch.setattr(video_read, "_run", lambda *a, **kw:
        SimpleNamespace(returncode=0, stdout='{"title":"T"}', stderr=""))
    def subtitles(*a, **kw):
        calls.append("speech")
        entered.set()
        assert release.wait(5)
        return [{"start": 0, "end": 2, "text": "speech"}]
    monkeypatch.setattr(video_read, "_transcript_from_subtitles", subtitles)
    monkeypatch.setattr(video_read, "_download_section", lambda target, work, *a, **kw:
        {"path": work / "clip.mp4"})
    def ocr(*a, **kw):
        calls.append("ocr")
        return {"ok": True, "segments": [{"start": 0, "end": 2, "text": "caption"}]}
    monkeypatch.setattr(video_read, "_ocr_media", ocr)
    with ThreadPoolExecutor(max_workers=2) as pool:
        speech = pool.submit(video_read.read_video, URL, max_seconds=60, timeout=20)
        try:
            assert entered.wait(5)
            upgrade = pool.submit(video_read.read_video, URL, max_seconds=60,
                                  timeout=20, include_ocr=True)
            assert waiting.wait(5)
        finally:
            release.set()
        assert speech.result(timeout=5)["ok"]
        assert upgrade.result(timeout=5)["ocr"]["ok"]
    cached = video_read.read_video(URL, max_seconds=60)
    assert cached["cached"] and cached["ocr"]["ok"]
    assert calls == ["speech", "ocr"]
    assert not media_cache._SECTIONS


def test_failed_ocr_upgrade_does_not_replace_success(tmp_path):
    cache = tmp_path / "section.json"
    original = {"transcript": [{"start": 0, "end": 2, "text": "speech"}],
                "ocr": {"ok": True}}
    media_cache.atomic_write_json(cache, original)
    video_read._store_ocr(cache, {"ok": False, "error_code": "video_ocr_timeout"})
    assert json.loads(cache.read_text(encoding="utf-8")) == original
