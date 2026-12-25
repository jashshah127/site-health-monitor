"""The one place the app calls a language model. Everything it writes is checked before it's shown (see notes.check_note)."""

from __future__ import annotations

import os

import requests

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-6"


def call_claude(system: str, user: str, api_key: str, model: str | None = None, timeout: int = 30, max_tokens: int = 600) -> str:
    """Send one message and return the text of the reply. Raises on network, auth or quota errors."""
    resp = requests.post(
        API_URL,
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={
            "model": model or os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL),
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return "".join(b.get("text", "") for b in resp.json().get("content", []) if b.get("type") == "text").strip()
