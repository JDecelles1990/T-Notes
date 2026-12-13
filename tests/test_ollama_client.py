"""Offline unit tests for shared pure-Python OllamaClient."""

import json
import urllib.error
from unittest.mock import patch

import pytest

from src.services.ollama_client import OllamaClient


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def test_is_online_uses_ttl_cache_and_force_bypass():
    client = OllamaClient(base_url="http://127.0.0.1:11434/", health_ttl_sec=10.0)
    assert client.base_url == "http://127.0.0.1:11434"
    calls: list[tuple[str, float]] = []

    def _fake_urlopen(req, timeout=None):
        calls.append((req.full_url, timeout))
        return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        assert client.is_online() is True
        assert client.is_online() is True  # Cached hit
        assert len(calls) == 1
        assert calls[0] == ("http://127.0.0.1:11434/api/tags", 0.8)

        assert client.is_online(force=True) is True
        assert len(calls) == 2


def test_mark_offline_invalidates_cache_on_chat_timeout():
    client = OllamaClient(health_ttl_sec=60.0)
    calls = {"tags": 0, "chat": 0}

    def _flaky_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            calls["tags"] += 1
            return _FakeHTTPResponse({"models": []})
        calls["chat"] += 1
        raise TimeoutError("timed out")

    with patch("urllib.request.urlopen", side_effect=_flaky_urlopen):
        assert client.is_online() is True
        with pytest.raises(TimeoutError):
            client.chat("sys", "user")
        # Cache should now report offline immediately without hitting /api/tags
        assert client.is_online() is False
        assert calls == {"tags": 1, "chat": 1}


def test_is_online_handles_url_error_cleanly():
    client = OllamaClient(health_ttl_sec=10.0)
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("refused")):
        assert client.is_online() is False


def test_chat_strips_think_blocks_and_forwards_schema():
    client = OllamaClient(model="qwen3.5:4b")
    captured: list[dict] = []
    schema = {
        "type": "object",
        "required": ["subject"],
        "properties": {"subject": {"type": "string"}},
    }

    def _fake_urlopen(req, timeout=None):
        captured.append({"url": req.full_url, "timeout": timeout, "body": json.loads(req.data.decode("utf-8"))})
        return _FakeHTTPResponse(
            {"message": {"content": "<THINK>internal chain</THINK>\n{\"subject\": \"VPN fixed\"}"}}
        )

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        out = client.chat(
            "system prompt",
            "user prompt",
            json_schema=schema,
            num_ctx=8192,
            temperature=0.2,
            timeout=30.0,
        )

    assert out == '{"subject": "VPN fixed"}'
    assert "<THINK>" not in out
    body = captured[0]["body"]
    assert captured[0]["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured[0]["timeout"] == 30.0
    assert body["stream"] is False
    assert body["think"] is False
    assert body["options"] == {"temperature": 0.2, "num_ctx": 8192}
    assert body["format"] == schema


def test_chat_raises_value_error_on_empty_or_think_only_output():
    client = OllamaClient()

    def _fake_urlopen(req, timeout=None):
        return _FakeHTTPResponse({"message": {"content": "<think>only thoughts</think>   "}})

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        with pytest.raises(ValueError, match="Empty content"):
            client.chat("sys", "user")
