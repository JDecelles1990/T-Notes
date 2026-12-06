"""Local-first Ollama AI engine package for T-Notes."""

from src.services.ai.embedding_indexer import BackgroundEmbeddingIndexer
from src.services.ai.ollama_bridge import OllamaQtBridge
from src.services.ai.ollama_helper import (
    OllamaHelper,
    OllamaRuntimeConfig,
    PROFILE_DUAL_GPU_8K,
    PROFILE_GPU16K_CPU_EMBED,
)
from src.services.ai.schemas import ScreenshotOcrResult, TicketHandoff

__all__ = [
    "BackgroundEmbeddingIndexer",
    "OllamaHelper",
    "OllamaQtBridge",
    "OllamaRuntimeConfig",
    "PROFILE_DUAL_GPU_8K",
    "PROFILE_GPU16K_CPU_EMBED",
    "ScreenshotOcrResult",
    "TicketHandoff",
]
