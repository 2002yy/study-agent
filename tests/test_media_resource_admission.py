"""Process-local admission for local speech and OCR computation."""
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from types import SimpleNamespace

import pytest

from src.web import audio_read, video_read, video_skill


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    for name in ("STUDY_AGENT_ASR_PYTHON", "STUDY_AGENT_SENSEVOICE"):
        path = tmp_path / name
        path.touch()
        monkeypatch.setenv(name, str(path))


def test_audio_asr_and_video_ocr_share_compute_slot(monkeypatch, tmp_path, runtime):
    lock = Lock()
    waiting = Event()

    class Slot:
        def acquire(self, *, timeout):
            if lock.locked():
                waiting.set()
            return lock.acquire(timeout=timeout)

        def release(self):
            lock.release()

    monkeypatch.setattr(video_read, "_MEDIA_COMPUTE_SLOT", Slot())
    started, release, ocr_started = Event(), Event(), Event()

    def run(args, **kwargs):
        assert lock.locked()
        assert "--language" in args and args[-1] == "auto"
        started.set()
        assert release.wait(5)
        out = Path(args[args.index("--out-dir") + 1])
        out.mkdir(parents=True)
        (out / "transcript-asr.json").write_text(
            json.dumps([{"start": 1, "end": 2, "text": "speech"}]), encoding="utf-8"
        )
        return SimpleNamespace(stderr="", returncode=0)

    def ocr(*args, **kwargs):
        assert lock.locked()
        ocr_started.set()
        return {"ok": True, "segments": [{"start": 1, "end": 2, "text": "caption"}]}

    monkeypatch.setattr(video_skill.subprocess, "run", run)
    monkeypatch.setattr(video_skill, "ocr_transcript", ocr)
    deadline = time.monotonic() + 20
    with ThreadPoolExecutor(max_workers=2) as pool:
        asr = pool.submit(audio_read._transcribe_media, tmp_path / "audio.wav",
                          tmp_path / "a", 10, deadline, language="auto")
        try:
            assert started.wait(5)
            optical = pool.submit(video_read._ocr_media, tmp_path / "clip.mp4",
                                  tmp_path / "b", 20, 30, deadline)
            assert waiting.wait(5)
            assert not ocr_started.is_set()
        finally:
            release.set()
        assert asr.result(timeout=5)["rows"][0]["start"] == 11
        assert optical.result(timeout=5)["segments"][0]["start"] == 21
    assert ocr_started.is_set()
    assert not lock.locked()


@pytest.mark.parametrize("elapsed, acquired, expected", [
    (2.0, True, 8.0),
    (7.0, False, 0.0),
    (7.5, True, 0.0),
])
def test_compute_wait_consumes_budget(monkeypatch, elapsed, acquired, expected):
    clock = [100.0]
    released = []

    class Slot:
        def acquire(self, *, timeout):
            assert timeout == 7.0
            clock[0] += elapsed
            return acquired

        def release(self):
            released.append(True)

    monkeypatch.setattr(video_read, "_MEDIA_COMPUTE_SLOT", Slot())
    monkeypatch.setattr(video_read, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    with video_read._media_compute_budget(110) as remaining:
        assert remaining == expected
    assert released == ([True] if acquired else [])


def test_expired_compute_never_starts_asr_or_ocr(monkeypatch, tmp_path, runtime):
    def forbidden(*a, **kw):
        raise AssertionError("no compute should start")

    monkeypatch.setattr(video_skill.subprocess, "run", forbidden)
    monkeypatch.setattr(video_skill, "ocr_transcript", forbidden)
    deadline = time.monotonic()
    assert video_read._transcribe_media(tmp_path / "a", tmp_path, 0, deadline)[
        "error_code"] == "video_no_budget"
    assert video_read._ocr_media(tmp_path / "b", tmp_path, 0, 10, deadline)[
        "error_code"] == "video_no_budget"


@pytest.mark.parametrize("error", [RuntimeError("failed"), subprocess.TimeoutExpired("asr", 3)])
def test_asr_failure_releases_compute_slot(monkeypatch, tmp_path, runtime, error):
    lock = Lock()
    monkeypatch.setattr(video_read, "_MEDIA_COMPUTE_SLOT", lock)

    def broken(*args, **kwargs):
        assert lock.locked()
        raise error

    monkeypatch.setattr(video_skill.subprocess, "run", broken)
    with pytest.raises(type(error)):
        video_read._transcribe_media(tmp_path / "a", tmp_path, 0, time.monotonic() + 10)
    assert not lock.locked()
    monkeypatch.setattr(video_skill, "ocr_transcript", lambda *a, **kw: {
        "ok": False, "error_code": "video_ocr_timeout",
    })
    assert video_read._ocr_media(tmp_path / "b", tmp_path, 0, 10, time.monotonic() + 10)[
        "error_code"] == "video_ocr_timeout"
    assert not lock.locked()
