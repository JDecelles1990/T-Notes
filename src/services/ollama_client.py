import json
import re
import time
import urllib.error
import urllib.request
from typing import Any, Optional

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3.5:4b",
        health_ttl_sec: float = 10.0,
    ) -> None:
        self.base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or "qwen3.5:4b"
        self._health_ttl_sec = health_ttl_sec
        self._last_check: Optional[float] = None
        self._online = False

    def is_online(self, force: bool = False) -> bool:
        now = time.monotonic()
        if (
            not force
            and self._last_check is not None
            and (now - self._last_check) < self._health_ttl_sec
        ):
            return self._online
        req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=0.8) as resp:
                self._online = resp.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            self._online = False
        self._last_check = now
        return self._online

    def mark_offline(self) -> None:
        self._online = False
        self._last_check = time.monotonic()

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        json_schema: Optional[dict[str, Any]] = None,
        num_ctx: int = 4096,
        temperature: float = 0.1,
        timeout: float = 25.0,
    ) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "think": False,
            "options": {"temperature": temperature, "num_ctx": num_ctx},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_schema is not None:
            body["format"] = json_schema

        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError):
            self.mark_offline()
            raise

        raw = payload.get("message", {}).get("content", "")
        cleaned = THINK_BLOCK_RE.sub("", raw).strip()
        if not cleaned:
            raise ValueError("Empty content returned by Ollama")
        return cleaned