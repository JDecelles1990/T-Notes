# Full-Text Search (FTS5) & Indexing

## 1. Overview
Technicians often need to search across hundreds of archived tickets to locate past solutions, specific error codes (e.g. `0x80070005`), device hostnames, or user accounts.

T-Notes implements an SQLite **FTS5** (Full-Text Search 5) virtual table connected to `scratchpads` via content synchronization triggers. This enables millisecond query execution across ticket numbers, client names, subjects, and note bodies.

---

## 2. Virtual Table Definition

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS scratchpad_fts USING fts5(
    ticket_number,
    client_name,
    title,
    content_html,
    content='scratchpads',
    content_rowid='id'
);
```

- **External Content Table (`content='scratchpads'`):** The FTS table does not duplicate text storage; it indexes data directly from `scratchpads`, keeping the `.db` file compact.
- **Indexed Columns:**
  - `ticket_number`: Ticket identifier.
  - `client_name`: Client / department name.
  - `title`: Subject / short summary.
  - `content_html`: Note body text and markup.

---

## 3. Automatic Synchronization Triggers

Because `scratchpad_fts` uses external content, three database triggers maintain real-time synchronization on every insert, delete, or update in `scratchpads`:

```sql
-- 1. After Insert: Add new record to FTS index
CREATE TRIGGER IF NOT EXISTS scratchpads_ai AFTER INSERT ON scratchpads BEGIN
  INSERT INTO scratchpad_fts(rowid, ticket_number, client_name, title, content_html)
  VALUES (new.id, new.ticket_number, coalesce(new.client_name, ''), coalesce(new.title, ''), coalesce(new.content_html, ''));
END;

-- 2. After Delete: Remove deleted record from FTS index
CREATE TRIGGER IF NOT EXISTS scratchpads_ad AFTER DELETE ON scratchpads BEGIN
  INSERT INTO scratchpad_fts(scratchpad_fts, rowid, ticket_number, client_name, title, content_html)
  VALUES('delete', old.id, old.ticket_number, coalesce(old.client_name, ''), coalesce(old.title, ''), coalesce(old.content_html, ''));
END;

-- 3. After Update: Remove old token entries and re-index updated text
CREATE TRIGGER IF NOT EXISTS scratchpads_au AFTER UPDATE ON scratchpads BEGIN
  INSERT INTO scratchpad_fts(scratchpad_fts, rowid, ticket_number, client_name, title, content_html)
  VALUES('delete', old.id, old.ticket_number, coalesce(old.client_name, ''), coalesce(old.title, ''), coalesce(old.content_html, ''));
  INSERT INTO scratchpad_fts(rowid, ticket_number, client_name, title, content_html)
  VALUES (new.id, new.ticket_number, coalesce(new.client_name, ''), coalesce(new.title, ''), coalesce(new.content_html, ''));
END;
```

---

## 4. Query Construction & Sanitization

User search input is sanitized and formatted in `ScratchpadRepository.search()`:

### Tokenization & Prefix Matching
To provide real-time suggestions as the technician types in the History Drawer:
1. Special characters and FTS punctuation (quotes, asterisks, parentheses) are stripped or replaced with whitespace to avoid `OperationalError: syntax error`.
2. Each word token is enclosed in quotes and appended with a wildcard prefix operator `*`:
   ```python
   # Example: user types "acme dns"
   sanitized = "".join(ch if ch.isalnum() else " " for ch in clean_query).strip()
   tokens = sanitized.split()
   fts_query = " ".join(f'"{t}"*' for t in tokens)
   # Result: '"acme"* "dns"*'
   ```

### Execution Query
```sql
SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status, s.tab_order, s.created_at, s.updated_at
FROM scratchpads s
JOIN scratchpad_fts f ON s.id = f.rowid
WHERE scratchpad_fts MATCH ? AND s.status = ?
ORDER BY s.updated_at DESC
LIMIT 100;
```

### Resilient Fallback
If an unexpected FTS syntax error occurs (e.g. malformed inputs), the repository gracefully catches `sqlite3.OperationalError` and falls back to a standard SQL `LIKE %...%` query across all columns, ensuring the search UI never crashes.

---

## 5. Virtual Table Migration & Index Rebuilding

When migrating schemas or importing historical scratchpad databases:
- **Legacy Schema Collision:** Early versions of T-Notes declared `content_text` in the FTS virtual table definition. When transitioning to full HTML notes (`content_html`), calling SQLite's native index rebuild `INSERT INTO scratchpad_fts(scratchpad_fts) VALUES('rebuild')` failed with `sqlite3.OperationalError: no such column: T.content_text` because SQLite attempted to evaluate the underlying shadow table against obsolete column definitions.
- **Automated Detection & Migration:** In `src/database/migrations.py`:
  ```python
  fts_row = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'scratchpad_fts';").fetchone()
  if fts_row and "content_text" in fts_row[0]:
      conn.execute("DROP TRIGGER IF EXISTS scratchpads_ai;")
      conn.execute("DROP TRIGGER IF EXISTS scratchpads_ad;")
      conn.execute("DROP TRIGGER IF EXISTS scratchpads_au;")
      conn.execute("DROP TABLE IF EXISTS scratchpad_fts;")
      # Re-creates scratchpad_fts with content_html and sets up new triggers
  ```
- **Index Rebuild:** After table structure validation, `INSERT INTO scratchpad_fts(scratchpad_fts) VALUES('rebuild');` is executed within a guarded block, re-indexing all existing tickets without downtime or loss of note content.

---

## 6. Versioned History Search (`history_tickets_fts`, `src/database/history_fts.py`)

To support ranked full-text history search across large multi-client ticket archives:

- **Diacritics & Prefix Indexing:** `history_tickets_fts` uses `tokenize='unicode61 remove_diacritics 2'` (accent-insensitive matching such as `reseau` -> `réseau`) and `prefix='2 3'` external content linked to `scratchpads` (`ticket_number`, `client_name`, `title`, `tags`, `content_html`), gated by `PRAGMA user_version = 3` (with automatic `*.pre_fts_migration.bak` backups on existing non-empty file databases).
- **FTS5 Query Sanitization (`sanitize_fts5_query`):** Preserves closed double-quoted phrases while quoting individual tokens with trailing `*` so hyphenated ticket IDs (`INC-40219`), Windows paths (`C:\Users\jdoe`), colons (`error:0x80070005`), stray quotes, and boolean operators (`AND`, `OR`, `NOT`) never trigger FTS syntax errors (supporting `OR` when joining distinct non-boolean terms or `match_any=True`).
- **Weighted `bm25()` Ranking & Taxonomy Facets (`search_history`):** Supports archived-only filtering by client, optional `boost_client` scoring boost, inclusive `archived_at` date ranges, multi-axis `taxonomy_slugs` intersection (`domain` / `symptom` / `resolution`), `relevance` (`bm25(..., 10.0, 5.0, 4.0, 2.0, 1.0)`) vs. `date` sorting, pagination (`limit`/`offset` + total count), and HTML-safe `snippet()` extraction wrapping matches in `<b>...</b>` while stripping QTextDocument `<head><style>` boilerplate and escaping literal angle brackets.
- **3-Axis Bilingual Taxonomy & Alias Suggestion (`taxonomy_seed.json`):** `seed_taxonomy_nodes()` upserts hierarchical `domain` (`<=2` levels), `symptom`, and `resolution` nodes with English/French-Canadian aliases (`boite partagee`, `ecran bleu`, `imprimante`, etc.), while `assign_ticket_taxonomy()`, `get_ticket_taxonomy()`, and `suggest_taxonomy_for_text()` support multi-axis tagging and bilingual auto-suggestion.
- **Optional Local Semantic Layer & Hybrid RRF (`src/database/semantic_search.py`):** Upgrades to `PRAGMA user_version = 4` with `ticket_embeddings` (`ON DELETE CASCADE`, `float32` L2-normalized BLOBs), `build_semantic_card()`, pluggable `EmbeddingProvider` (`OllamaEmbeddingProvider` targeting `127.0.0.1:11434` with `/api/embed` + `/api/embeddings` 404 fallback, and deterministic `FakeEmbeddingProvider`), thread-safe `EmbeddingIndexWorker` (`QThread` opening its own WAL connection with SHA-256 `content_hash` incremental skips), and `search_history_hybrid()` merging FTS5 and cosine similarity via Reciprocal Rank Fusion (`1/(60+rank)`) across the exact same SQL filters with silent Exact FTS5 fallback when offline or disabled.
- **Layer Access:** Exposed through `ScratchpadRepository` and `ScratchpadService` (`search_history()`, `search_history_hybrid()`, `find_similar_tickets()`, `list_archived_clients()`, `find_related_history()`, `list_taxonomy_nodes()`, `assign_ticket_taxonomy()`, `get_ticket_taxonomy()`, `suggest_taxonomy_for_text()`).

---

## 7. Screenshot Vision OCR Index (`scratchpad_images_ocr_fts`)

To make pasted troubleshooting screenshots searchable without altering `scratchpads_fts` or blocking screenshot paste:

- **Companion Virtual Table:** `scratchpad_images_ocr_fts USING fts5(ocr_summary, ocr_text, content='scratchpad_images', content_rowid='id', tokenize='unicode61 remove_diacritics 2', prefix='2 3')` created idempotently in `_migrate_screenshot_ocr_fts()` (`src/database/migrations.py`).
- **Cascade & Sync Triggers:** `scratchpad_images_ocr_ai`, `scratchpad_images_ocr_ad`, and `scratchpad_images_ocr_au` keep FTS entries synchronized across `INSERT`, `UPDATE OF ocr_summary, ocr_text`, explicit image deletion, and parent scratchpad `ON DELETE CASCADE`.
- **Combined History Search (`search_history()` & `ScratchpadRepository.search()`):** Merges `history_tickets_fts` matches with `scratchpad_images_ocr_fts` matches (plus `instr()` substring fallback for numeric fragments inside error codes such as `50076` inside `AADSTS50076`), deduplicates by `scratchpad_id`, preserves all status/client/date/taxonomy filters and hybrid RRF scores, and populates `HistorySearchResult.matched_in_screenshot` and `HistorySearchResult.ocr_snippet` for `HistorySearchPage` (`Ctrl+Shift+F`) and `HistoryDrawer` (`Alt+H`) to render the `🖼️ Screenshot Match` badge across both Main T-Notes and `DetachedTicketWindow`.


