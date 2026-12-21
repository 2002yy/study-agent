from __future__ import annotations

from src.application.runtime_repository import (
    get_learner_model_service,
    get_learning_resume_service,
)


def test_learning_resume_service_factory_exposes_cache_reset() -> None:
    assert callable(get_learning_resume_service.cache_clear)


def test_learner_model_service_factory_exposes_cache_reset() -> None:
    assert callable(get_learner_model_service.cache_clear)


def test_reset_clears_original_cache_even_when_factory_is_replaced(monkeypatch) -> None:
    from src.application import runtime_repository as runtime

    original = runtime.get_session_attachment_service
    before = original()
    with monkeypatch.context() as patch:
        patch.setattr(runtime, "get_session_attachment_service", lambda: None)
        runtime.reset_runtime_repository_cache()
    after = original()
    assert after is not before
    assert after.repository is not before.repository
    assert original() is after
