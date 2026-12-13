"""Pure-Python FR-to-EN translation service (Ollama context-aware Tier 1 + Argos offline Tier 2)."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import time
from typing import Optional, Union

from src.core.paths import get_app_data_dir
from src.services.ollama_client import OllamaClient, THINK_BLOCK_RE
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import (
    TicketContext,
    TicketContextBuilder,
    TicketContextRequest,
)

_LOCAL_IMAGE_RE = re.compile(
    r"image://local/[0-9a-fA-F-]+(?:\.[a-zA-Z0-9]+)?",
    re.IGNORECASE,
)

_SYSTEM_PROMPT = (
    "You are a bilingual IT helpdesk and Microsoft 365 translator. "
    "Translate ONLY the text inside <selection>...</selection> from Quebec French into clear, "
    "concise technical English. Use <context>...</context> strictly for terminology and tone "
    "disambiguation—never translate or repeat context outside <selection>. "
    "Preserve all tokens in <preserved_tokens>...</preserved_tokens> as well as all UPNs, email "
    "addresses, GUIDs, IP addresses, ticket numbers, PowerShell commands, URLs, file paths, "
    "error codes, and bullet/list formatting verbatim. "
    "Return ONLY the translated English text without commentary or quotes."
)


@dataclass(frozen=True)
class TranslationResult:
    """Result payload produced by TranslationService."""

    translated_text: str
    engine: str
    used_context: bool
    elapsed_ms: int


class TranslationService:
    """Two-tier FR-to-EN translator: local context-aware Ollama with offline Argos fallback."""

    def __init__(
        self,
        ollama: Optional[OllamaClient] = None,
        models_dir: Optional[Path] = None,
        *,
        ollama_url: str = "http://127.0.0.1:11434",
        ollama_model: str = "qwen3.5:4b",
        health_ttl_sec: float = 10.0,
    ) -> None:
        if ollama is not None:
            self._ollama = ollama
            self.ollama_url = ollama.base_url
            self.ollama_model = ollama.model
        else:
            self.ollama_url = (ollama_url or "http://127.0.0.1:11434").rstrip("/")
            self.ollama_model = ollama_model or "qwen3.5:4b"
            self._ollama = OllamaClient(
                base_url=self.ollama_url,
                model=self.ollama_model,
                health_ttl_sec=health_ttl_sec,
            )
        self.models_dir = (
            Path(models_dir)
            if models_dir is not None
            else (get_app_data_dir() / "models" / "argos")
        )
        self._context_builder = TicketContextBuilder(TechToolsService)

    def is_ollama_online(self, force: bool = False) -> bool:
        """Probes Ollama /api/tags with 0.8s timeout and TTL caching."""
        return self._ollama.is_online(force=force)

    @staticmethod
    def _sanitize_context_text(text: str) -> str:
        if not text:
            return ""
        return _LOCAL_IMAGE_RE.sub("[image]", text)

    def _build_context_window(
        self,
        ticket_title: str,
        full_text: str,
        selection_start: int,
        selection_end: int,
        radius: int = 800,
    ) -> str:
        """Builds a bounded context snippet centered around the selected span."""
        text = full_text or ""
        n = len(text)
        start = max(0, min(int(selection_start), n))
        end = max(start, min(int(selection_end), n))

        before = self._sanitize_context_text(text[max(0, start - radius) : start]).strip()
        after = self._sanitize_context_text(text[end : min(n, end + radius)]).strip()
        clean_title = self._sanitize_context_text(ticket_title or "").strip()

        parts: list[str] = []
        if clean_title:
            parts.append(f"Ticket: {clean_title}")
        if before and after:
            parts.append(f"{before} [SELECTED TEXT] {after}")
        elif before:
            parts.append(f"{before} [SELECTED TEXT]")
        elif after:
            parts.append(f"[SELECTED TEXT] {after}")
        else:
            parts.append("[SELECTED TEXT]")
        return "\n".join(parts)

    def _translate_context_with_ollama(
        self,
        context: TicketContext,
        *,
        use_context: bool = True,
    ) -> tuple[str, bool]:
        window = context.to_translation_window(radius=800) if use_context else ""
        preserved = context.preserved_tokens()
        has_context = bool(use_context and (window.strip() or preserved))

        prompt_parts: list[str] = []
        if use_context and window.strip():
            prompt_parts.append(f"<context>\n{window}\n</context>")
        if use_context and preserved:
            prompt_parts.append(
                "<preserved_tokens>\n" + "\n".join(preserved) + "\n</preserved_tokens>"
            )
        prompt_parts.append(f"<selection>\n{context.selection_text}\n</selection>")
        user_prompt = "\n\n".join(prompt_parts)

        raw = self._ollama.chat(
            _SYSTEM_PROMPT,
            user_prompt,
            num_ctx=4096,
            temperature=0.1,
        )
        cleaned = THINK_BLOCK_RE.sub("", raw or "").strip()
        if not cleaned:
            raise ValueError("Empty translation returned by Ollama")
        return cleaned, has_context

    def _translate_with_argos(self, selected_text: str) -> str:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        os.environ["ARGOS_PACKAGES_DIR"] = str(self.models_dir)
        try:
            import argostranslate.translate as argos_translate
        except ImportError as exc:
            raise RuntimeError(
                "Offline translation requires the 'argostranslate' package and the FR->EN pack. "
                "Install argostranslate and open Settings -> Download Offline FR->EN Pack (or start local Ollama)."
            ) from exc

        try:
            translated = argos_translate.translate(selected_text, "fr", "en")
        except Exception as exc:
            raise RuntimeError(
                "Offline FR->EN translation package is missing or failed to load. "
                "Open Settings -> Download Offline FR->EN Pack (or start local Ollama)."
            ) from exc

        if not translated or not translated.strip():
            raise RuntimeError(
                "Offline FR->EN translation returned empty text. Verify the FR->EN pack is installed in Settings."
            )
        return translated

    def ensure_argos_fr_en_installed(self) -> bool:
        """Downloads and installs the Argos FR->EN offline model into models_dir if missing."""
        self.models_dir.mkdir(parents=True, exist_ok=True)
        os.environ["ARGOS_PACKAGES_DIR"] = str(self.models_dir)
        try:
            import argostranslate.package as argos_package
        except ImportError as exc:
            raise RuntimeError(
                "The 'argostranslate' library is not installed in the Python environment."
            ) from exc

        installed = argos_package.get_installed_packages()
        if any(
            getattr(pkg, "from_code", "") == "fr" and getattr(pkg, "to_code", "") == "en"
            for pkg in installed
        ):
            return True

        argos_package.update_package_index()
        available = argos_package.get_available_packages()
        match = next(
            (
                pkg
                for pkg in available
                if getattr(pkg, "from_code", "") == "fr" and getattr(pkg, "to_code", "") == "en"
            ),
            None,
        )
        if match is None:
            raise RuntimeError("Argos package index does not list a downloadable fr->en model.")
        download_path = match.download()
        argos_package.install_from_path(download_path)
        return True

    def translate_fr_to_en(
        self,
        context_or_text: Union[TicketContext, str, None] = None,
        ticket_title: str = "",
        ticket_full_text: str = "",
        selection_start: int = 0,
        selection_end: int = 0,
        use_context: bool = True,
        *,
        context: Optional[TicketContext] = None,
        selected_text: Optional[str] = None,
    ) -> TranslationResult:
        """Translates French selected text to technical English using Ollama or Argos fallback."""
        if context is not None:
            resolved_ctx = context
        elif isinstance(context_or_text, TicketContext):
            resolved_ctx = context_or_text
        else:
            raw_selected = (
                selected_text
                if selected_text is not None
                else (context_or_text if isinstance(context_or_text, str) else "")
            )
            if not raw_selected or not raw_selected.strip():
                return TranslationResult(
                    translated_text=raw_selected,
                    engine="none",
                    used_context=False,
                    elapsed_ms=0,
                )
            resolved_ctx = self._context_builder.build(
                TicketContextRequest(
                    ticket_id="",
                    title=ticket_title,
                    plain_text=ticket_full_text,
                    selection_text=raw_selected,
                    selection_start=selection_start,
                    selection_end=selection_end,
                )
            )

        if not resolved_ctx.selection_text or not resolved_ctx.selection_text.strip():
            return TranslationResult(
                translated_text=resolved_ctx.selection_text,
                engine="none",
                used_context=False,
                elapsed_ms=0,
            )

        t0 = time.monotonic()

        # Tier 1: Local context-aware Ollama
        if self.is_ollama_online():
            try:
                translated, used_ctx = self._translate_context_with_ollama(
                    resolved_ctx,
                    use_context=use_context,
                )
                elapsed_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
                return TranslationResult(
                    translated_text=translated,
                    engine="ollama",
                    used_context=used_ctx,
                    elapsed_ms=elapsed_ms,
                )
            except Exception:
                self._ollama.mark_offline()

        # Tier 2: Offline Python Argos fallback
        translated = self._translate_with_argos(resolved_ctx.selection_text)
        elapsed_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return TranslationResult(
            translated_text=translated,
            engine="argos",
            used_context=False,
            elapsed_ms=elapsed_ms,
        )
