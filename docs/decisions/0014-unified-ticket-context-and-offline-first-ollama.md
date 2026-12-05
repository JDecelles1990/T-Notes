# ADR 0014: Unified TicketContextBuilder, Shared OllamaClient, and Offline-First Context Features

- **Status:** Proposed
- **Date:** 2026-12-05
- **Related ADRs:** `0003-global-event-filtering-for-shortcuts.md`, `0005-interactive-checklists-and-tab-progress.md`, `0006-side-by-side-split-view.md`, `0008-m365-workspace-foundation.md`

---

## Context

T-Notes already captures high-signal operational metadata inside the active ticket workspace: tab titles, `TechToolsService` entities (UPNs, emails, GUIDs, IPv4s, ticket IDs, URLs), interactive checklists (`task://toggle`), triage status pills, billable stopwatch time, Split View reference notes (`Alt+Z`), FTS5 history, and read-only M365 diagnostic output (`Alt+F8`).

Adding context-aware workflows (translation, bilingual summaries, similar-ticket recall, M365 recommendations, adaptive checklists, and PII scrubbing) independently would duplicate `QTextDocument` parsing, scatter Ollama HTTP calls across UI modules, risk blocking the PySide6 event loop, and break whenever Ollama is offline.

We need a single pure-Python context contract and two-tier execution model that preserves T-Notes' layered architecture, multi-tenant MSP safety, and instant offline usability.

---

## Decision

### 1. Unified Context Snapshot Pipeline (`src/services/ticket_context_builder.py`)
All context-driven features consume one immutable snapshot rather than scraping widgets directly:

1. **Synchronous UI Snapshot (`TicketContextRequest`):** `MainWindow.capture_active_ticket_request()` reads raw plain text, selection offsets, title, stopwatch seconds, Split View text, and per-ticket M365 output on the UI thread.
2. **Off-Thread Normalization (`TicketContextBuilder.build()`):** Runs in pure Python (zero PySide6/SQL imports) inside `QThreadPool` workers. It strips `image://local/<uuid>` and `task://toggle` artifacts, remaps selection bounds, extracts checklist done/open items and triage pills, and delegates entity extraction to `TechToolsService`.
3. **Bounded Prompt Views (`TicketContext`):** Exposes `preserved_tokens()`, `to_translation_window(radius=800)`, and `to_summary_block(max_body_chars=4500)` so every local LLM prompt stays fast and bounded.

### 2. Shared Local LLM Transport (`src/services/ollama_client.py`)
A single stdlib `urllib.request` client governs all local Ollama calls:

- **Fast Health Probe:** `is_online()` caches `GET /api/tags` (`0.8s` timeout) for a short TTL (`10s`). Any chat/embed timeout or transport error calls `mark_offline()` immediately so rapid retries fall back without delay.
- **Deterministic Generation Defaults:** `chat()` targets `qwen3.5:4b` with `stream=False`, `think=False`, low temperature (`0.1`–`0.2`), explicit `num_ctx` (`4096`–`8192`), optional JSON schema via `format`, and defensive `<think>...</think>` stripping.
- **VRAM Hygiene:** `embed()` targets `qwen3-embedding:0.6b` with `num_ctx=2048` to avoid evicting the GPU-resident chat model during background similarity lookups.

### 3. Five Context-Powered Offline-First Workflows
Every feature implements **Tier 1 (Offline Deterministic Python)** first and layers **Tier 2 (Local Ollama)** as a transparent enhancement behind identical output dataclasses:

| # | Feature & Services | UI Entry / Shortcut | Tier 1: Offline Python (Always Works) | Tier 2: Local Ollama Enhancement | Key Safety Guard |
|---|---|---|---|---|---|
| **1** | **FR → EN Selection Translation** (`translation_service.py`) | `🌐` / `Ctrl+Alt+T` (`Shift+Click` appends) | Local `argostranslate` (`fr→en` models in `%APPDATA%\T-Notes\models\argos`) | `qwen3.5:4b` using `±800` char ticket window + `preserved_tokens()` | Stale-selection check (copies to clipboard if edited in flight); single-step `Ctrl+Z` undo |
| **2** | **Bilingual Summary Formatter** (`summary_formatter_service.py`) | `Ctrl+Alt+M` | Deterministic EN/FR structured template (title, pills, checklists, time) | Structured JSON (`internal_psa`, `escalation_l2`, `client_en/fr/bilingual`) | Forbids inventing unverified steps; identical Copy & `mailto:` output contract |
| **3** | **Similar Solved Tickets** (`similar_tickets_service.py`) | `🧭 Similar` (right History drawer) / `Ctrl+Alt+S` | FTS5 + entity-overlap & `RESOLVED` boost; checklist/pill offline recap | Hybrid RRF (`qwen3-embedding:0.6b`) + on-demand `✨` 2-bullet cause/fix recap | Excludes active `ticket_id`; pauses when drawer hidden; monotonic `request_seq` guard |
| **4** | **M365 Suggester & Diagnosis Loop** (`m365_suggester_service.py`, `m365_diagnosis_service.py`) | `⚡` / `Ctrl+Alt+D` & `🩺` Insert Diagnosis Note | Bilingual EN/FR symptom rules + deterministic `PASS/FAIL/WARN/INFO` summary | `qwen3.5:4b` reranker + root-cause diagnosis note linked to `last_m365_summary` | Strict catalog ID & UPN whitelist; never auto-executes; per-`ticket_id` cache + `[Synthetic]` tag |
| **5** | **Adaptive Next-Step Checklist & PII Scrubber** (`next_steps_service.py`, `pii_scrubber_service.py`) | `☑️` / `Ctrl+Alt+Shift+L` & `🛡️` / `Ctrl+Alt+P` | Bilingual MSP playbook deduplicated against done/open `[ ]` items; numbered regex PII redactor | Non-redundant next steps + KB article polish of already-scrubbed text | Native `task://toggle` batch undo; deterministic PII scrub strictly runs *before* any Ollama call |

### 4. Hard Architectural Invariants
- **Layer Separation:** Zero raw SQL in `src/ui/`; zero PySide6 or SQLite imports in the service modules above.
- **UI Responsiveness:** All network, embedding, Argos, and inference work executes on `QThreadPool.globalInstance()` via `QRunnable` workers.
- **Multi-Tenant Isolation:** M365 diagnostic records are keyed strictly by `ticket_id`; async workers verify `ticket_id` and `request_seq` before mutating any `QTextDocument`.
- **M365 Contract Integrity:** `scripts/m365/` and manifest SHA-256 digests (`25/25`) remain read-only and untouched.

---

## Consequences

### Positive
- One shared context model and one health-cached Ollama client eliminate duplicated parsing and HTTP error handling across five major workflows.
- T-Notes stays 100% functional on air-gapped endpoints or when Ollama is stopped, with zero silent failures or UI freezes.
- Pure-Python services enable fast, deterministic, zero-network `pytest` coverage alongside offscreen `QTextDocument` undo/guard tests.

### Trade-offs & Mitigations
- **Argos Packaging Footprint:** `argostranslate` (`ctranslate2` + `sentencepiece`) adds binary weight to PyInstaller builds. *Mitigation:* Lazy-import `argostranslate` to protect startup time and store `.argosmodel` packs in `%APPDATA%\T-Notes\models\argos` rather than `dist\T-Notes\`.
- **Shortcut Density:** Five new shortcuts (`Ctrl+Alt+T`, `Ctrl+Alt+S`, `Ctrl+Alt+D`, `Ctrl+Alt+Shift+L`, `Ctrl+Alt+P`) must coexist cleanly with existing bindings (`Alt+T`, `Ctrl+Shift+T`, `Alt+H`, `Alt+F8`, `Ctrl+Alt+L`). *Mitigation:* Centralize registration in `src/core/` event filtering and keep `README.md` synchronized per `GEMINI.md`.

---

## Verification Checklist
- [ ] Pure-Python unit tests + offscreen `QTextDocument` guard tests pass (`$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -q`).
- [ ] M365 contract audit passes (`python -B docs/contracts/m365/validation/validate_contract.py` — `25/25`).
- [ ] `README.md` Keyboard Shortcuts table updated with all new bindings.
- [ ] `docs/index.md`, `docs/features/editor-and-formatting.md`, and `docs/features/history-and-archive.md` updated.
- [ ] Two-state smoke test completed against a sandbox copy of `techpad.db` (Ollama stopped, then Ollama running with `qwen3.5:4b` and `qwen3-embedding:0.6b`).