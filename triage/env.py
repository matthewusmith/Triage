"""One-time loading of the .env file, shared by everything that reads settings from the
environment (the Anthropic client, and the model/concurrency overrides in
triage.config). Existing environment variables always win over .env values --
load_dotenv() does not override -- so a value exported in the shell beats the file."""

from __future__ import annotations

from dotenv import load_dotenv

_loaded = False


def load_env() -> None:
    global _loaded
    if not _loaded:
        load_dotenv()
        _loaded = True
