# ADR 0015: Local Ollama Dual-Model VRAM Strategy & Non-Blocking Embedding Indexer

- **Status:** Accepted
- **Date:** 2026-12-06
- **Related ADRs:** `0014-unified-ticket-context-and-offline-first-ollama.md`

---

## Context

T-Notes runs multimodal OCR, structured JSON handoff generation (`qwen3.5:4b`), and background semantic note indexing (`qwen3-embedding:0.6b`) alongside interactive PySide6 rich-text editing. Running both models on constrained local GPUs with varying `num_ctx` across features causes Ollama KV-cache reallocation thrashing, model evictions, or UI thread stalls.

## Decision

1. **Single Runtime Config (`OllamaRuntimeConfig` in `src/services/ai/ollama_helper.py`):**
   - **Default (`gpu16k_cpu_embed`):** Pins `qwen3.5:4b` on GPU at fixed `num_ctx=16384`, `think=False`, `temperature=0.0`, `keep_alive="15m"` across both text extraction and vision OCR, while pinning `qwen3-embedding:0.6b` to CPU (`embed_num_gpu=0`, `embed_num_ctx=2048`, `keep_alive="10m"`, `embed_batch_size=8`) so background embedding batches never evict the GPU chat model.
   - **Alternate (`dual_gpu_8k`):** Sets `qwen3.5:4b` to fixed `num_ctx=8192` and allows `qwen3-embedding:0.6b` on GPU (`embed_num_gpu=None`, `embed_batch_size=16`) for systems with more VRAM.
   - Changing `num_ctx` between chat and vision OCR within the same profile is disallowed.

2. **Persistent Event-Loop Qt Bridge (`OllamaQtBridge` in `src/services/ai/ollama_bridge.py`):**
   - Lazily starts one `_AsyncLoopThread(QThread)` owning an `asyncio` event loop so Ollama requests never run synchronously on the Qt UI thread, supports per-`task_id` cancellation and live `reconfigure()`, and shuts down cleanly in `TechPadMainWindow.closeEvent()`.

3. **Dedicated Vector Repository & Debounced Indexer:**
   - `EmbeddingRepository` (`src/repositories/embedding_repository.py`) owns all SQL on `scratchpad_embeddings` (`unit-normalized float32` BLOBs keyed by deterministic `blake2b` content hashes with stale-hash write guards and pure SQLite + NumPy cosine lookup).
   - `BackgroundEmbeddingIndexer` (`src/services/ai/embedding_indexer.py`) debounces edits (`1.5s`), backs off exponentially (`5s -> 15s -> 30s -> 60s`) when Ollama is offline, and supports Settings pause/resume (`ai_indexing_paused` and `ai_vram_profile` in `app_settings`).
   - Related Past Notes queries execute strictly against local SQLite vectors with zero Ollama dependency, preserving identical offline functionality for all core features.
