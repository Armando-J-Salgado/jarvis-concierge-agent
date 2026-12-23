"""Shared fixtures for the brain tests (see ``support_brain.py``)."""

from collections.abc import Callable

import pytest
from support_brain import FilterKit, build_filter_kit


@pytest.fixture
def make_filter_kit() -> Callable[..., FilterKit]:
    return build_filter_kit


@pytest.fixture(autouse=True)
def voice_engines_are_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never load the real Whisper or Kokoro models (plan phase 6, feature 1)."""
    monkeypatch.setenv("JARVIS_VOICE", "fake")
