"""Pure-Python performance heuristics and thresholds for large T-Notes documents."""

LARGE_DOCUMENT_CHAR_THRESHOLD: int = 25_000
HEAVY_DOCUMENT_CHAR_THRESHOLD: int = 60_000

LARGE_AUTOSAVE_DEBOUNCE_MS: int = 1800
HEAVY_AUTOSAVE_DEBOUNCE_MS: int = 2800

NORMAL_TELEMETRY_DEBOUNCE_MS: int = 400
LARGE_TELEMETRY_DEBOUNCE_MS: int = 750


def compute_autosave_debounce_ms(char_count: int, base_ms: int = 800) -> int:
    """Returns adaptive auto-save debounce delay in milliseconds based on document length."""
    count = max(0, int(char_count))
    base = max(0, int(base_ms))
    if count >= HEAVY_DOCUMENT_CHAR_THRESHOLD:
        return max(base, HEAVY_AUTOSAVE_DEBOUNCE_MS)
    if count >= LARGE_DOCUMENT_CHAR_THRESHOLD:
        return max(base, LARGE_AUTOSAVE_DEBOUNCE_MS)
    return base


def compute_telemetry_debounce_ms(char_count: int) -> int:
    """Returns telemetry and checklist scan coalescing interval in milliseconds."""
    count = max(0, int(char_count))
    if count >= LARGE_DOCUMENT_CHAR_THRESHOLD:
        return LARGE_TELEMETRY_DEBOUNCE_MS
    return NORMAL_TELEMETRY_DEBOUNCE_MS


def should_pause_decorative_animations(char_count: int, is_mouse_dragging: bool) -> bool:
    """Returns True when decorative repaint timers should pause to keep editing smooth."""
    return bool(is_mouse_dragging) or int(char_count) >= LARGE_DOCUMENT_CHAR_THRESHOLD
