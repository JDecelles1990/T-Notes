"""Locked-VRAM Ollama async runtime configuration and helper."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Type, TypeVar

import httpx
import ollama
from pydantic import BaseModel

from src.services.ai.schemas import ScreenshotOcrResult

TModel = TypeVar("TModel", bound=BaseModel)

PROFILE_GPU16K_CPU_EMBED = "gpu16k_cpu_embed"
PROFILE_DUAL_GPU_8K = "dual_gpu_8k"
VALID_VRAM_PROFILES = (PROFILE_GPU16K_CPU_EMBED, PROFILE_DUAL_GPU_8K)


@dataclass(frozen=True)
class OllamaRuntimeConfig:
    """Single source of truth for Ollama model names, timeouts, and VRAM options."""

    profile: str = PROFILE_GPU16K_CPU_EMBED
    host: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen3.5:4b"
    chat_num_ctx: int = 16384
    chat_think: bool = False
    chat_temperature: float = 0.0
    chat_keep_alive: str = "15m"
    embed_model: str = "qwen3-embedding:0.6b"
    embed_num_gpu: Optional[int] = 0
    embed_num_ctx: int = 2048
    embed_keep_alive: str = "10m"
    embed_batch_size: int = 8
    connect_timeout_sec: float = 2.0
    read_timeout_sec: float = 60.0

    @classmethod
    def from_profile(
        cls,
        profile: str,
        host: str = "http://127.0.0.1:11434",
    ) -> "OllamaRuntimeConfig":
        """Builds a locked VRAM runtime configuration from a named profile."""
        normalized = (profile or "").strip().lower()
        clean_host = (host or "http://127.0.0.1:11434").strip().rstrip("/") or "http://127.0.0.1:11434"
        if normalized == PROFILE_DUAL_GPU_8K:
            return cls(
                profile=PROFILE_DUAL_GPU_8K,
                host=clean_host,
                chat_num_ctx=8192,
                embed_num_gpu=None,
                embed_batch_size=16,
            )
        return cls(
            profile=PROFILE_GPU16K_CPU_EMBED,
            host=clean_host,
            chat_num_ctx=16384,
            embed_num_gpu=0,
            embed_batch_size=8,
        )


def _extract_chat_content(response: Any) -> str:
    if isinstance(response, dict):
        message = response.get("message") or {}
        if isinstance(message, dict):
            return str(message.get("content") or "")
        return str(getattr(message, "content", "") or "")
    message = getattr(response, "message", None)
    if message is None:
        return ""
    if isinstance(message, dict):
        return str(message.get("content") or "")
    return str(getattr(message, "content", "") or "")


def _extract_embeddings(response: Any) -> List[List[float]]:
    raw = response.get("embeddings") if isinstance(response, dict) else getattr(response, "embeddings", None)
    if not raw:
        return []
    return [[float(v) for v in vec] for vec in raw]


class OllamaHelper:
    """Async wrapper over ollama.AsyncClient enforcing locked context/VRAM invariants."""

    def __init__(
        self,
        config: Optional[OllamaRuntimeConfig] = None,
        client: Optional[Any] = None,
    ) -> None:
        self.config = config or OllamaRuntimeConfig.from_profile(PROFILE_GPU16K_CPU_EMBED)
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            timeout = httpx.Timeout(
                self.config.read_timeout_sec,
                connect=self.config.connect_timeout_sec,
            )
            self._client = ollama.AsyncClient(host=self.config.host, timeout=timeout)
        return self._client

    def reconfigure(self, new_config: OllamaRuntimeConfig) -> None:
        """Replaces runtime configuration and forces client re-creation if no mock client is bound."""
        self.config = new_config
        self._client = None

    async def is_available(self) -> bool:
        """Non-throwing liveness check against the local Ollama daemon."""
        try:
            client = self._get_client()
            await asyncio.wait_for(client.list(), timeout=self.config.connect_timeout_sec)
            return True
        except Exception:
            return False

    async def extract(
        self,
        prompt: str,
        schema: Type[TModel],
        system_prompt: str = "",
    ) -> TModel:
        """Runs structured JSON extraction against the chat model at locked num_ctx."""
        messages = []
        if system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        messages.append({"role": "user", "content": prompt})

        client = self._get_client()
        response = await client.chat(
            model=self.config.chat_model,
            messages=messages,
            format=schema.model_json_schema(),
            think=self.config.chat_think,
            keep_alive=self.config.chat_keep_alive,
            options={
                "num_ctx": self.config.chat_num_ctx,
                "temperature": self.config.chat_temperature,
            },
        )
        content = _extract_chat_content(response).strip()
        return schema.model_validate_json(content)

    async def extract_from_image(
        self,
        image_bytes: bytes,
        schema: Type[TModel] = ScreenshotOcrResult,
        prompt: str = (
            "Extract all readable text, error codes, and dialog messages from this "
            "technical screenshot, and summarize the issue in one concise sentence."
        ),
        system_prompt: str = (
            "You are a precise MSP helpdesk OCR extractor. Preserve exact error codes, "
            "hex codes, timestamps, URLs, and paths. Return strictly valid JSON matching the schema."
        ),
    ) -> TModel:
        """Runs multimodal vision OCR/extraction using the identical locked chat num_ctx."""
        if not image_bytes:
            raise ValueError("Image payload is empty.")

        messages = []
        if system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        messages.append(
            {
                "role": "user",
                "content": prompt,
                "images": [bytes(image_bytes)],
            }
        )

        client = self._get_client()
        response = await client.chat(
            model=self.config.chat_model,
            messages=messages,
            format=schema.model_json_schema(),
            think=self.config.chat_think,
            keep_alive=self.config.chat_keep_alive,
            options={
                "num_ctx": self.config.chat_num_ctx,
                "temperature": self.config.chat_temperature,
            },
        )
        content = _extract_chat_content(response).strip()
        return schema.model_validate_json(content)

    async def embed(self, texts: Sequence[str]) -> List[List[float]]:
        """Generates dense embeddings while respecting locked CPU/GPU placement options."""
        cleaned = [str(t) for t in texts if str(t).strip()]
        if not cleaned:
            return []

        options: dict[str, Any] = {"num_ctx": self.config.embed_num_ctx}
        if self.config.embed_num_gpu is not None:
            options["num_gpu"] = self.config.embed_num_gpu

        client = self._get_client()
        response = await client.embed(
            model=self.config.embed_model,
            input=cleaned,
            keep_alive=self.config.embed_keep_alive,
            options=options,
        )
        return _extract_embeddings(response)
