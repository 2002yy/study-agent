"""Shared offline tool-loop client patch; individual fakes stay independent."""

from types import SimpleNamespace


def patch_client(monkeypatch, completions) -> None:
    monkeypatch.setattr(
        "src.llm_client.get_client",
        lambda **_kwargs: SimpleNamespace(
            chat=SimpleNamespace(completions=completions)
        ),
    )
    monkeypatch.setattr(
        "src.llm_client.get_model_name",
        lambda *_args, **_kwargs: "test-model",
    )
