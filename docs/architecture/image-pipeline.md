# Image Pipeline & Media Architecture

## 1. Overview
IT troubleshooting requires capturing log outputs, configuration windows, and error dialogs using screenshots (`Win + Shift + S`). Without compression, clipboard screenshots are stored as uncompressed 32-bit ARGB bitmaps (often 8–15 MB per capture), causing rapid database bloat.

T-Notes implements an optimized media pipeline that:
- Automatically intercepts clipboard pastes and drag-and-drop image files.
- Compresses images to JPEG with an 85% quality factor, preserving console font legibility while reducing payload sizes by 80–90%.
- Registers images directly into `QTextDocument` resource caches using an internal URI scheme (`image://local/<uuid>.jpg`).
- Synchronizes images with SQLite BLOB storage, automatically pruning unreferenced/deleted images.

---

## 2. Image Ingestion Lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor Tech as Technician
    participant Ed as TechPadEditor
    participant Svc as ImageService
    participant Doc as QTextDocument
    participant DB as SQLite (scratchpad_images)

    Tech->>Ed: Pastes screenshot (Win+Shift+S / Ctrl+V) or drops image
    Ed->>Ed: insertFromMimeData() catches QMimeData
    Ed->>Svc: create_embedded_image(source, quality=85)
    Svc->>Svc: Convert ARGB to RGB & Compress via QBuffer/Pillow
    Svc->>Svc: Generate UUID (e.g. 550e8400.jpg)
    Svc-->>Ed: Returns (image_name, resource_url, jpeg_bytes, qimage)
    Ed->>Ed: Cache jpeg_bytes in in_memory_images[name]
    Ed->>Doc: addResource(ImageResource, QUrl("image://local/..."), qimage)
    Ed->>Ed: textCursor().insertImage("image://local/...")
    Note over Ed,DB: Debounce period expires (1500ms)
    Ed->>Svc: sync_scratchpad_images(scratchpad_id, html, in_memory_images)
    Svc->>Svc: Extract all image://local/ references in HTML
    Svc->>DB: INSERT / UPDATE active images as BLOBs
    Svc->>DB: DELETE unreferenced images (Garbage Collection)
    Ed->>Ed: Clear in_memory_images cache
```

---

## 3. Step-by-Step Breakdown

### Step 1: MIME Capture & Clipboard Interception
In `TechPadEditor`:
- Overrides `canInsertFromMimeData()` to accept images, URLs, and text.
- Overrides `insertFromMimeData()`:
  - If `source.hasImage()` is true (e.g., from `Win + Shift + S`), extracts `source.imageData()` as a `QImage`.
  - If `source.hasUrls()` is true, checks for local image file extensions (`.png`, `.jpg`, `.jpeg`, `.bmp`, `.gif`, `.webp`) and reads raw binary bytes.

### Step 2: JPEG Compression (Quality = 85)
In `ImageService`:
- If an alpha channel exists (`qimage.hasAlphaChannel()`), the image is composited against a clean white background to avoid transparent black artifacts when converting to JPEG.
- Compresses the image data into a `QByteArray` using Qt's `QBuffer` with `"JPEG"` format and quality `85`.
- Pillow (`PIL.Image`) is used as an additional fallback for arbitrary raw image byte buffers.

### Step 3: Resource Registration (`image://local/<uuid>.jpg`)
- A unique identifier is generated: `image_name = f"{uuid.uuid4().hex}.jpg"`.
- The resource URL is formed: `image://local/<uuid>.jpg`.
- Registered into the editor's document via:
  ```python
  document.addResource(QTextDocument.ImageResource, QUrl("image://local/<uuid>.jpg"), qimage)
  ```
- Inserted into the text flow via `cursor.insertImage("image://local/<uuid>.jpg")`.

### Step 4: Database Persistence & Garbage Collection
- During auto-save, `ImageService.sync_scratchpad_images()` parses the current HTML using regex (`src=["\']image://local/([^"\'>\s]+)["\']`).
- Any newly inserted images present in the document are written to `scratchpad_images` as binary BLOBs.
- **Garbage Collection:** Any previously stored image BLOB that is no longer referenced in the HTML (i.e. the technician pressed backspace and deleted the screenshot) is automatically deleted from `scratchpad_images`:
  ```sql
  DELETE FROM scratchpad_images
  WHERE scratchpad_id = ? AND image_name NOT IN (?, ?, ...);
  ```
  This guarantees that deleting screenshots from notes immediately reclaims database space.

---

## 4. Performance & Size Impact

| Capture Type | Raw Clipboard Size | Compressed JPEG (85%) | Reduction |
| :--- | :--- | :--- | :--- |
| Full 1080p Screenshot | ~8.3 MB (ARGB32) | ~180 KB – 320 KB | **~96%** |
| 4K Monitor Window Snip | ~16.5 MB (ARGB32) | ~450 KB – 750 KB | **~95%** |
| Terminal / CLI Error Snip | ~2.1 MB (ARGB32) | ~60 KB – 120 KB | **~94%** |

---

## 5. Image Export & Clipboard Copy (Context Menu)

When right-clicking directly on any embedded image in `TechPadEditor`:
- **Image Hit Detection (`_get_image_at_pos`):** Resolves the character format under cursor (and adjacent character positions) to verify `fmt.isImageFormat()`, retrieving the associated `QImage` directly from `QTextDocument.resource()`.
- **`📋 Copy Image`:** Copies raw uncompressed pixel data into the system clipboard via `QApplication.clipboard().setImage(qimage)`, enabling instantaneous pasting (`Ctrl+V`) into Slack, Teams, Outlook, Jira, or Paint.
- **`💾 Save Image As...`:** Prompts standard `QFileDialog.getSaveFileName` for PNG or JPEG export. If the user saves as JPEG, the original stored JPEG bytes are written directly without generational quality loss from re-compression.

---

## 6. Multi-Selection & Rich Text Clipboard Export (Base64 Embedding)

When users copy highlighted content containing both text, formatting, colors, and embedded images:
- **Challenge:** Qt's native `createMimeDataFromSelection()` generates HTML containing internal URI references (`<img src="image://local/<uuid>.jpg">`). External applications (Microsoft Word, Outlook, Teams, Slack, Google Docs, Chrome, etc.) cannot resolve `image://local/` and will fail to display or drop the images.
- **Solution (`_enrich_html_with_base64_images`):**
  1. `TechPadEditor.createMimeDataFromSelection()` intercepts the HTML clipboard payload.
  2. Parses all `<img>` tags and matches internal image resource names against `in_memory_images`, the database repository `scratchpad_images`, or `document().resource()`.
  3. Replaces internal references with self-contained **Base64 Data URIs** (`data:image/jpeg;base64,...`).
  4. Preserves all font colors, backgrounds, code blocks, and headings.
  5. If an image is selected alone without text, also provides raw bitmap data via `mime_data.setImageData(first_qimage)` for bitmap-only paste targets (e.g. Paint).
  6. Replaces the Unicode object replacement character `\uFFFC` in plain-text with `[Screenshot]` for clean terminal or Notepad pasting.
- **Full Note Copy (`copy_formatted_note`):** Clicking `📋 Copy Note` on the ribbon or pressing `Ctrl+Shift+C` packages the entire active document with Base64-embedded images and rich styles onto the clipboard.




## 7. Interactive Image Resizing & Proportional Scaling (Normal & Split Views)

`TechPadEditor` supports complete, interactive image resizing across both normal full-width editor panes and narrower Split View side panels:

### 7.1 Resizing Methods
1. **Interactive Visual Drag Resizing:**
   - **Selection Outline & Corner Handle:** Clicking an embedded image highlights it with an accent blue selection border (`#007acc`) and a bottom-right corner resize handle.
   - **Hover Feedback:** Hovering over the corner handle displays `Qt.SizeFDiagCursor` (`↘`).
   - **Live Drag Preview:** Dragging the handle draws a real-time dashed preview box (`#60a5fa`) with a high-contrast pill badge displaying target dimensions (e.g. `480 × 270 px`).
   - **Aspect Ratio Locking:** Dragging maintains proportional aspect ratio by default. Holding `Shift` unconstrains the aspect ratio.
   - **Smooth Execution:** The format is finalized on mouse release, preventing layout jitter and collapsing changes into a single undo step.
2. **Context Menu Quick Resize (`📏 Quick Resize`):**
   - **Fit to Pane Width:** Computes available pane width (`viewport().width() - 24`). In Split View sidebar, this scales the image down to fit the side panel without horizontal scrollbars; in normal view, it scales to fit the main window.
   - **Presets:** `100% (Original Size)`, `75%`, `50%`, `25%`.
3. **Image Editor Studio Window (`🖼️ Image Editor` / Double-Click):**
   - Double-clicking an image (or right-clicking → `📐 Resize & Annotate Image...`) opens the modal `Image Editor` (`ResizeImageDialog` / `ImageEditorDialog`), maximized by default, across Main T-Notes, Split View, Active Ticket Sidebar, and `DetachedTicketWindow`.
   - **Two-Row Refined Cyber Neon Aurora Toolbar:**
     - **Row 1 (`#annotationToolbar`):** All 13 tools (`↖️` Select, `✏️` Pen, `🖍️` Highlighter, `📏` Line, `➡️` Arrow, `⭕` Circle, `🔲` Rectangle, `🔤` Text, `①` Numbered Step, `🕶️` PII Redact, `🔦` Spotlight, `✂️` Crop, `🧪` Eyedropper), `⟳` Rotate 90°, Undo/Redo/Reset, conditional `🔥` Burn-in Redactions, `📋` Copy Image (`Ctrl+Shift+C`), `💾` Save As (`Ctrl+Shift+S`), Fullscreen (`F11`), Inspector toggle (`F9`), `OK` (`Ctrl+Enter`), and `Cancel` (`Esc`).
     - **Row 2 (`#contextOptionsToolbar`):** Always-visible color swatches + custom picker (`🎨`), contextual active-tool controls (stroke widths/dashed/opacity, arrow single/double head, shape fill/corner radius, text font/mono/bold/box/bg, step counter, redaction blur/pixelate/solid + strength, spotlight shape/dim, crop aspect/apply), plus zoom (`➖`, `%`, `➕`, `Fit` `Ctrl+0`, `1:1` `Ctrl+1`) and toggleable blueprint grid (`⊞` / `G`, off by default).
   - **Collapsible Tabbed Right Inspector (`#cyberInspectorPanel`):**
     - **Layers Tab (`LayersPanelWidget`):** Top-to-bottom layer stack with visibility eye, lock toggle, drag reorder, z-order buttons (`Ctrl+]`/`Ctrl+[`/`Ctrl+Shift+]`/`Ctrl+Shift+[`), and delete.
     - **Image & Resize Tab:** Whole-image Rotate 90° CW/CCW & Flip H/V (transforming existing annotations along with pixels), Canvas Padding & Border controls, Reset Crop/Transforms, exact `Width`/`Height` spinboxes with aspect ratio lock, and presets (`25%`, `50%`, `75%`, `100%`, `Fit to Pane Width`).
   - **Inline On-Canvas Text Editing (`_InlineTextOverlay`):** Dragging or clicking with `T` (or double-clicking placed text) edits directly over the screenshot with live font size, Sans/Mono (`Consolas`), Bold, Callout Box, and dark BG preview (`Ctrl+Enter` or click outside commits; `Esc` cancels). Single-letter tool keys are suppressed while any text input or spinbox has focus.
   - **Interactive Crop (`K`), Multi-Select & Smart Clipboard:** Crop supports 8 handles (including outward drag to expand canvas padding), aspect presets (`Free`, `16:9`, `4:3`, `1:1`), rule-of-thirds guides, and dimmed mask. Select mode supports `Shift+Click` & rubber-band marquee multi-select, multi-move/nudge/delete/duplicate (`Ctrl+D`), and smart `Ctrl+V` (pastes external clipboard screenshots as movable/resizable `TYPE_IMAGE` overlay layers or internal copied vector annotations).
   - **Pro Zoom & Pan:** Cursor-centered `Ctrl+Wheel` zoom (`25%–800%`), distinct `Fit` (`Ctrl+0`) vs true `1:1` actual pixels (`Ctrl+1`), and `Space+Drag` / middle-click / right-click pan.
   - **Full Dark & Light Mode Parity + Close Safety:** Clean neutral dark/light studio backdrop, subtle aurora chrome respecting `VisualEffectsConfig.image_editor_neon_enabled`, layered `Esc` (inline text → crop → selection → dirty-close confirmation), and persisted tool defaults (`img_editor_*`) in `app_settings`.
4. **Keyboard Deletion:**
   - Pressing `Delete` or `Backspace` while an image is selected immediately deletes the screenshot from the document.

### 7.2 Persistence & HTML Fidelity
- Resized dimensions are serialized natively by Qt as HTML attributes (`<img src="image://local/<uuid>.jpg" width="W" height="H" />`).
- Re-opening tickets, switching tabs, and restoring session states preserves exact dimensions.
- Copying rich notes (`📋 Copy Note`) embeds Base64 data with matching `width` and `height` attributes so external applications render scaled images.

### 7.3 Visual Annotation & Non-Destructive Pipeline
- **Lazy Non-Destructive Storage (`scratchpad_images`):** Unedited screenshots store only `image_data` (85% JPEG). On the first edit, the pristine JPEG bytes are lazily saved verbatim into `original_image_data` alongside versioned `edit_state_json` (`schema_version = 1`, transforms + vector/image layers) inside the atomic `save_content_with_images` transaction. Subsequent edits reuse the stored `original_image_data` bytes without re-compression.
- **Compositing Pass Order:** `_regenerate_current_image()` builds `_base_image` from `_pristine_image` + `ImageTransformState` (rotate/flip/crop/padding/border) → applies visible `TYPE_REDACT` regions (Pillow GaussianBlur / mosaic pixelate / solid blackout) reading live pixels → renders one unified non-double-darkening spotlight dimming scrim (`render_spotlights`) → renders all other visible layers in exact z-order so arrows, steps, and text pop above the dim.
- **Explicit Burn-In Redactions (`🔥`):** Permanently bakes `_base_image` + visible `TYPE_REDACT` items into `_pristine_image`, removes redact layers, resets transforms, and clears undo/redo history so unredacted pixels cannot be recovered while leaving arrows/shapes/text editable.
- **Storage Synchronization:** When confirmed via `OK`:
  1. Baked image is compressed into JPEG (85% quality) and cached in `editor.in_memory_images[raw_name]`.
  2. Non-destructive `{"original_image_data": ..., "edit_state_json": ...}` is cached in `editor.in_memory_image_edits[raw_name]` and cleared ONLY after a committed `SaveReceipt`.
  3. The `QTextDocument` resource cache is refreshed under `image://local/<raw_name>` and `<raw_name>`, and `editor.content_modified` triggers debounced auto-save.

---

## Atomic note save and cache ownership

The Notes save path extracts the `image://local/<name>` reference set and snapshots
the pending JPEG cache. HTML, referenced JPEGs and orphan cleanup commit in one
repository transaction. A reference must resolve to this ticket's existing BLOB
or its pending cache; another ticket's image never satisfies it. The independent
`sync_scratchpad_images` helper is retained for existing callers but is not used
by `ScratchpadService.save_content`. Failure preserves the original cache and
document. Only a committed receipt for the current editor revision clears them.

---

## 8. On-Demand Screenshot Vision OCR (`qwen3.5:4b` → `scratchpad_images_ocr_fts`)

- **Instant Paste & 85% JPEG Storage Preserved:** Clipboard screenshot capture (`Win+Shift+S` / `Ctrl+V`) and 85% JPEG compression/BLOB storage remain 100% free of LLM calls and untouched on paste.
- **Right-Click Context Trigger (`TechPadEditor`):** Right-clicking any embedded `image://local/` image in either Main T-Notes or `DetachedTicketWindow` offers **`🔎 Index Screenshot Text (Ollama OCR)`** (or **`🔎 View / Re-Index Screenshot OCR`** when already indexed) with zero HTTP calls during menu construction.
- **In-Memory Downscaling & Native Ollama Runtime:** `ollama_action_service.extract_screenshot_ocr()` (`screenshot_vision_ocr` action spec in `src/core/ollama_actions.py`) resizes images larger than `1600 px` on the longest edge in memory via Pillow (`LANCZOS`) without altering the stored database JPEG BLOB, and calls native `http://127.0.0.1:11434/api/chat` (`model="qwen3.5:4b"`, `think=False`, `stream=False`, `options={"num_ctx": 16384, "temperature": 0.0}`, static `system` prompt, `ScreenshotOcrResult` JSON schema).
- **Non-Destructive Preview & Undoable Caption (`ScreenshotOcrDialog`):** Displays saved/scanned caption and verbatim extracted text without mutating editor HTML. Users can manually **📋 Copy OCR Text**, **📥 Insert Caption Below Image** (inserted directly after the image inside a single `beginEditBlock()` / `endEditBlock()` for 1-step `Ctrl+Z` undo with reset `QTextCharFormat`), or **🔄 Re-Scan with Ollama**. When indexed, optional background `EmbeddingRepository` hashing includes the stored OCR text so `qwen3-embedding:0.6b` (CPU) can refresh similarity vectors cleanly.
