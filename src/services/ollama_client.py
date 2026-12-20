import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional, Sequence

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_STDLIB_URLOPEN = urllib.request.urlopen
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def is_loopback_url(url: str) -> bool:
    """Return True if the URL targets a loopback host (127.0.0.1, localhost, or ::1)."""
    parsed = urllib.parse.urlparse((url or "").strip())
    host = (parsed.hostname or "").strip().lower()
    return host in _LOOPBACK_HOSTS


def normalize_ollama_base_url(base_url: str) -> str:
    """Normalize Ollama base URL: default 127.0.0.1:11434, localhost->127.0.0.1, strip /v1."""
    raw = (base_url or "http://127.0.0.1:11434").strip()
    if not raw:
        return "http://127.0.0.1:11434"
    if "://" not in raw:
        raw = f"http://{raw}"
    parsed = urllib.parse.urlparse(raw)
    scheme = parsed.scheme or "http"
    host = (parsed.hostname or "127.0.0.1").strip()
    if host.lower() == "localhost":
        host = "127.0.0.1"
    if ":" in host and not host.startswith("["):
        netloc_host = f"[{host}]"
    else:
        netloc_host = host
    try:
        port = parsed.port
    except ValueError:
        port = None
    netloc = f"{netloc_host}:{port}" if port is not None else netloc_host
    path = (parsed.path or "").rstrip("/")
    if path.lower().endswith("/v1"):
        path = path[:-3].rstrip("/")
    return urllib.parse.urlunparse((scheme, netloc, path, "", "", "")).rstrip("/")


def open_ollama_request(req: urllib.request.Request, timeout: float) -> Any:
    """Open an Ollama HTTP request, explicitly bypassing proxies for loopback URLs."""
    if is_loopback_url(req.full_url) and urllib.request.urlopen is _STDLIB_URLOPEN:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


class OllamaClientError(RuntimeError):
    """Typed service error raised when local Ollama is unreachable, timed out, or returns invalid output."""


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3.5:4b",
        health_ttl_sec: float = 10.0,
        transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    ) -> None:
        self.base_url = normalize_ollama_base_url(base_url)
        self.model = model or "qwen3.5:4b"
        self._health_ttl_sec = health_ttl_sec
        self._transport = transport
        self._last_check: Optional[float] = None
        self._online = False

    def _open(self, req: urllib.request.Request, timeout: float) -> Any:
        if self._transport is not None:
            return self._transport(req, timeout)
        return open_ollama_request(req, timeout=timeout)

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
            with self._open(req, timeout=0.8) as resp:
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
        images: Optional[Sequence[str]] = None,
        model: Optional[str] = None,
        json_schema: Optional[dict[str, Any]] = None,
        num_ctx: int = 4096,
        temperature: float = 0.1,
        timeout: float = 25.0,
    ) -> str:
        user_msg: dict[str, Any] = {"role": "user", "content": user_prompt}
        if images:
            image_list = [str(img) for img in images if img]
            if image_list:
                user_msg["images"] = image_list

        body: dict[str, Any] = {
            "model": (model or self.model or "qwen3.5:4b").strip() or "qwen3.5:4b",
            "stream": False,
            "think": False,
            "options": {"temperature": temperature, "num_ctx": num_ctx},
            "messages": [
                {"role": "system", "content": system_prompt},
                user_msg,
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
            with self._open(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError):
            self.mark_offline()
            raise

        raw = payload.get("message", {}).get("content", "")
        cleaned = THINK_BLOCK_RE.sub("", raw).strip()
        if not cleaned:
            raise ValueError("Empty content returned by Ollama")
        return cleaned

    def embed(
        self,
        text: str,
        *,
        model: str = "qwen3-embedding:0.6b",
        num_ctx: int = 2048,
        timeout: float = 10.0,
    ) -> list[float]:
        """Generate an embedding vector via Ollama (/api/embed with /api/embeddings 404 fallback)."""
        model_name = (model or "qwen3-embedding:0.6b").strip() or "qwen3-embedding:0.6b"

        def _post(path: str, body: dict[str, Any]) -> dict[str, Any]:
            req = urllib.request.Request(
                f"{self.base_url}{path}",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self._open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))

        payload: Optional[dict[str, Any]] = None
        try:
            payload = _post(
                "/api/embed",
                {"model": model_name, "input": text, "options": {"num_ctx": num_ctx}},
            )
        except urllib.error.HTTPError as err:
            if err.code != 404:
                self.mark_offline()
                raise
        except (urllib.error.URLError, TimeoutError, OSError):
            self.mark_offline()
            raise

        if payload is None:
            try:
                payload = _post(
                    "/api/embeddings",
                    {"model": model_name, "prompt": text, "options": {"num_ctx": num_ctx}},
                )
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
                self.mark_offline()
                raise

        raw_vec: Any = None
        embeddings = payload.get("embeddings")
        if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
            raw_vec = embeddings[0]
        elif isinstance(payload.get("embedding"), list):
            raw_vec = payload.get("embedding")

        if not isinstance(raw_vec, list) or not raw_vec:
            raise ValueError("Empty embedding vector returned by Ollama")
        return [float(v) for v in raw_vec]
