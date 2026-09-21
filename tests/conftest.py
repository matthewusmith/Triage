"""Keeps the suite hermetic: whatever the developer's real .env or shell says (a local
model override, a custom base URL), no test should depend on it or leak into it."""

import pytest

import triage.env

ENV_VARS_UNDER_TEST = ("TRIAGE_MODEL", "TRIAGE_MAX_CONCURRENCY", "TRIAGE_KEYWORD_PREFILTER", "ANTHROPIC_BASE_URL")


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch):
    # Pretend .env was already loaded so load_env() never reads the real file...
    monkeypatch.setattr(triage.env, "_loaded", True)
    # ...and clear anything the shell exported that would change a default.
    for name in ENV_VARS_UNDER_TEST:
        monkeypatch.delenv(name, raising=False)
