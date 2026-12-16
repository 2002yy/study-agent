"""Test-startup isolation from a developer's production ``.env`` file.

``src.llm_client`` intentionally calls ``load_dotenv()`` at import time for the
real application.  A test process must not inherit that behavior: the project
root in this workspace may contain a live ``.env`` with paid providers enabled
or provider keys present.  This guard runs before any business module is
imported and both sets an explicit environment flag and makes python-dotenv's
file loader a no-op for the rest of the test process.
"""
from __future__ import annotations

import os
from typing import Any

DOTENV_DISABLE_ENV = "STUDY_AGENT_DISABLE_DOTENV"


def disable_dotenv_loading() -> None:
    """Prevent python-dotenv from loading a project ``.env`` in this process."""

    os.environ[DOTENV_DISABLE_ENV] = "1"
    try:
        import dotenv
    except ModuleNotFoundError:
        return

    def _disabled_for_tests(*_args: Any, **_kwargs: Any) -> bool:
        return False

    _disabled_for_tests.__name__ = "_dotenv_disabled_for_tests"
    dotenv.load_dotenv = _disabled_for_tests
