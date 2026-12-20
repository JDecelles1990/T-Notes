"""Pure-Python Similar Solved Tickets ranking (FTS5 + Entity Boost + Hybrid RRF) and 2-bullet recap."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any, Optional, Sequence

from src.services.snippet_sanitizer import sanitize_preview_snippet
from src.services.ticket_context_builder import TicketContext

_IMAGE_MARKER_RE = re.compile(r"\[image\]", re.IGNORECASE)
_TRIAGE_BOILERPLATE_RE = re.compile(
    r"\b(?:PASS|FAIL|WARN|INFO|RESOLVED|BLOCKED|WAITING|P1|VIP)\b"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_ERROR_CODE_RE = re.compile(
    r"\b(?:0x[0-9A-Fa-f]{4,16}|AADSTS\d{4,6}|ERR_[A-Z0-9_]{2,}|HTTP\s*[45]\d{2}|[45]\d{2}\s+(?:Unauthorized|Forbidden|Timeout))\b",
    re.IGNORECASE,
)
_TICKET_ID_RE = re.compile(r"\b(?:INC|REQ|CHG|PRB|SR|TKT)-\d+\b", re.IGNORECASE)
_CHECKLIST_DONE_RE = re.compile(r"^\s*(?:[-*]\s*)?\[[xX✓✔]\]\s+(.+)$")
_RESOLVED_PASS_LINE_RE = re.compile(r"\b(?:RESOLVED|PASS)\b", re.IGNORECASE)
_FR_HINT_RE = re.compile(
    r"[àâäéèêëîïôöùûüç]|\b(?:courriel|mot de passe|utilisateur|réseau|imprimante|boîte|problème|erreur|connexion|résolu|client)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "have", "has", "was",
        "were", "are", "not", "but", "you", "your", "user", "ticket", "issue",
        "error", "client", "please", "check", "checked", "notes", "note",
        "les", "des", "une", "pour", "avec", "dans", "sur", "est", "pas", "qui",
        "que", "aux", "par", "plus", "sans", "sous", "chez",
    }
)


@dataclass(frozen=True)
class SimilarTicketMatch:
    ticket_id: str
    title: str
    updated_at: str
    snippet: str
    score: float
    match_reasons: tuple[str, ...]
    mode: str  # "hybrid_rrf" | "offline_fts"
    is_resolved: bool


@dataclass
class _CandidateRecord:
    ticket_id: str
    title: str
    updated_at: str
    snippet: str
    haystack: str
    is_resolved: bool
    has_resolved_badge: bool
    match_type: str = "exact"


class SimilarTicketsService:
    """Finds similar solved/archived tickets via FTS5 + entity boost + optional Ollama RRF."""

    def __init__(
        self,
        history_search_service: Any,
        ollama_client: Any = None,
        *,
        embed_model: str = "qwen3-embedding:0.6b",
    ) -> None:
        self._history = history_search_service
        self._ollama = ollama_client
        self._embed_model = (embed_model or "qwen3-embedding:0.6b").strip() or "qwen3-embedding:0.6b"

    @staticmethod
    def _strip_boilerplate(text: str) -> str:
        if not text:
            return ""
        cleaned = _IMAGE_MARKER_RE.sub(" ", text)
        cleaned = _TRIAGE_BOILERPLATE_RE.sub(" ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def _meaningful_char_count(cls, context: TicketContext) -> int:
        title_clean = cls._strip_boilerplate(context.title)
        body_clean = cls._strip_boilerplate(context.clean_text)
        combined = re.sub(r"[^A-Za-z0-9\u00C0-\u017F]+", "", f"{title_clean}{body_clean}")
        return len(combined)

    @classmethod
    def _extract_match_signals(cls, context: TicketContext) -> tuple[set[str], set[str]]:
        """Return (exact_tokens_lower, email_domains_lower) from context title, body, and entities."""
        exact: set[str] = set()
        domains: set[str] = set()

        combined = f"{context.title}\n{context.clean_text}"
        for tok in context.preserved_tokens():
            t = tok.strip()
            if not t:
                continue
            low = t.lower()
            exact.add(low)
            if "@" in low:
                _, _, dom = low.partition("@")
                if dom:
                    domains.add(dom)

        for dom in _EMAIL_RE.findall(combined):
            domains.add(dom.lower())
        for full_email in re.findall(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", combined):
            exact.add(full_email.lower())
        for ip in _IPV4_RE.findall(combined):
            exact.add(ip.lower())
        for err in _ERROR_CODE_RE.findall(combined):
            exact.add(re.sub(r"\s+", " ", err.strip().lower()))
        for tkt in _TICKET_ID_RE.findall(combined):
            exact.add(tkt.lower())

        # Remove current ticket_id from entity match tokens so self-reference isn't boosted
        if context.ticket_id:
            exact.discard(str(context.ticket_id).strip().lower())
        return exact, domains

    @classmethod
    def _build_query(cls, context: TicketContext) -> str:
        """Build a clean OR-joined FTS5 query from title, entities, and salient body terms."""
        ordered_terms: list[str] = []
        seen: set[str] = set()

        def _add_term(raw: str) -> None:
            t = raw.strip().strip('"\'`.,;:()[]{}<>')
            if len(t) < 2:
                return
            low = t.lower()
            if low in _STOPWORDS or low in seen:
                return
            seen.add(low)
            ordered_terms.append(t)

        # 1. Exact entity literals and domains
        exact_tokens, domains = cls._extract_match_signals(context)
        for tok in sorted(exact_tokens):
            _add_term(tok)
        for dom in sorted(domains):
            _add_term(dom)

        # 2. Title words
        title_clean = cls._strip_boilerplate(context.title)
        for word in re.findall(r"[A-Za-z0-9\u00C0-\u017F._:-]{2,}", title_clean):
            _add_term(word)

        # 3. Salient body terms
        body_clean = cls._strip_boilerplate(context.clean_text[:1500])
        for word in re.findall(r"[A-Za-z0-9\u00C0-\u017F._:-]{3,}", body_clean):
            _add_term(word)
            if len(ordered_terms) >= 14:
                break

        return " OR ".join(ordered_terms[:14])

    def compute_signature(self, context: TicketContext) -> str:
        """Return a short deterministic SHA-256 digest of ticket identity, title, entities, and body."""
        tokens = ",".join(context.preserved_tokens()[:20])
        raw = "\n".join(
            [
                str(context.ticket_id or "").strip(),
                (context.title or "").strip(),
                tokens,
                (context.clean_text or "")[:1500],
            ]
        )
        return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:16]

    @staticmethod
    def _unpack_results(raw: Any) -> list[Any]:
        if raw is None:
            return []
        if isinstance(raw, tuple) and len(raw) >= 1 and isinstance(raw[0], (list, tuple)):
            return list(raw[0])
        if isinstance(raw, (list, tuple)):
            return list(raw)
        return []

    @staticmethod
    def _normalize_candidate(item: Any) -> Optional[_CandidateRecord]:
        if isinstance(item, dict):
            tid_val = item.get("id") if item.get("id") is not None else item.get("ticket_id")
            if tid_val is None:
                return None
            tid = str(tid_val).strip()
            t_num = str(item.get("ticket_number", "") or "").strip()
            client = str(item.get("client") or item.get("client_name") or "").strip()
            raw_title = str(item.get("title", "") or "").strip()
            title = f"#{t_num} — {raw_title}" if (t_num and t_num not in raw_title) else (raw_title or (f"#{t_num}" if t_num else f"Ticket {tid}"))
            if client and client.lower() not in title.lower():
                title = f"{title} ({client})"
            updated_at = str(item.get("archived_at") or item.get("updated_at") or "").strip()
            raw_snip = str(item.get("snippet") or item.get("snippet_html") or item.get("content_html") or "")
            snippet = sanitize_preview_snippet(raw_snip, max_len=180)
            tags = str(item.get("tags", "") or "")
            status = str(item.get("status", "") or "").lower()
            explicit_resolved = bool(item.get("is_resolved", False))
            has_resolved_badge = bool(
                explicit_resolved or "RESOLVED" in tags.upper() or "RESOLVED" in raw_snip.upper()
            )
            is_resolved = bool(has_resolved_badge or status == "archived")
            haystack = " ".join([t_num, client, raw_title, tags, raw_snip, snippet]).lower()
            match_type = str(item.get("match_type", "exact") or "exact")
            return _CandidateRecord(
                ticket_id=tid,
                title=title,
                updated_at=updated_at,
                snippet=snippet,
                haystack=haystack,
                is_resolved=is_resolved,
                has_resolved_badge=has_resolved_badge,
                match_type=match_type,
            )

        # Object (e.g., HistorySearchResult)
        tid_val = getattr(item, "id", None)
        if tid_val is None:
            tid_val = getattr(item, "ticket_id", None)
        if tid_val is None:
            return None
        tid = str(tid_val).strip()
        t_num = str(getattr(item, "ticket_number", "") or "").strip()
        client = str(getattr(item, "client", "") or getattr(item, "client_name", "") or "").strip()
        raw_title = str(getattr(item, "title", "") or "").strip()
        title = f"#{t_num} — {raw_title}" if (t_num and t_num not in raw_title) else (raw_title or (f"#{t_num}" if t_num else f"Ticket {tid}"))
        if client and client.lower() not in title.lower():
            title = f"{title} ({client})"
        updated_at = str(getattr(item, "archived_at", "") or getattr(item, "updated_at", "") or "").strip()
        raw_snip = str(getattr(item, "snippet_html", "") or getattr(item, "snippet", "") or "")
        snippet = sanitize_preview_snippet(raw_snip, max_len=180)
        tags = str(getattr(item, "tags", "") or "")
        status = str(getattr(item, "status", "") or "").lower()
        explicit_resolved = bool(getattr(item, "is_resolved", False))
        has_resolved_badge = bool(
            explicit_resolved or "RESOLVED" in tags.upper() or "RESOLVED" in raw_snip.upper()
        )
        # HistorySearchResult comes from archived history tables
        is_resolved = bool(has_resolved_badge or status == "archived" or hasattr(item, "archived_at"))
        haystack = " ".join([t_num, client, raw_title, tags, raw_snip, snippet]).lower()
        match_type = str(getattr(item, "match_type", "exact") or "exact")
        return _CandidateRecord(
            ticket_id=tid,
            title=title,
            updated_at=updated_at,
            snippet=snippet,
            haystack=haystack,
            is_resolved=is_resolved,
            has_resolved_badge=has_resolved_badge,
            match_type=match_type,
        )

    def _query_fts(self, query: str, limit: int) -> list[_CandidateRecord]:
        if not query or self._history is None:
            return []
        raw = None
        if hasattr(self._history, "search_history"):
            raw = self._history.search_history(query, sort_by="relevance", limit=limit)
        elif hasattr(self._history, "search_tickets"):
            raw = self._history.search_tickets(query, status="archived")
        out: list[_CandidateRecord] = []
        for item in self._unpack_results(raw):
            rec = self._normalize_candidate(item)
            if rec is not None:
                out.append(rec)
        return out

    def _query_hybrid(
        self,
        query: str,
        embed_text: str,
        limit: int,
    ) -> tuple[list[_CandidateRecord], bool]:
        """Run Tier 2 Ollama embed + existing search_history_hybrid RRF; returns (records, used_semantic)."""
        if (
            self._ollama is None
            or self._history is None
            or not hasattr(self._history, "search_history_hybrid")
            or not self._ollama.is_online()
        ):
            return [], False

        vec = self._ollama.embed(
            embed_text[:1500],
            model=self._embed_model,
            num_ctx=2048,
            timeout=10.0,
        )
        if not vec:
            return [], False

        raw = self._history.search_history_hybrid(
            query,
            mode="smart",
            query_vector=vec,
            model_id=self._embed_model,
            limit=limit,
        )
        recs: list[_CandidateRecord] = []
        has_semantic = False
        for item in self._unpack_results(raw):
            rec = self._normalize_candidate(item)
            if rec is not None:
                recs.append(rec)
                if rec.match_type in ("semantic", "both"):
                    has_semantic = True
        return recs, has_semantic

    def find_similar(
        self,
        context: TicketContext,
        *,
        limit: int = 5,
        use_semantic: bool = True,
    ) -> list[SimilarTicketMatch]:
        """Find top similar resolved/archived tickets via FTS5 + Entity Boost + optional Hybrid RRF."""
        if limit <= 0 or self._meaningful_char_count(context) < 12:
            return []

        query = self._build_query(context)
        if not query:
            return []

        active_id = str(context.ticket_id or "").strip()
        candidate_limit = max(limit * 3, 10)

        # Tier 1: Offline FTS5
        fts_records = [
            rec for rec in self._query_fts(query, candidate_limit) if rec.ticket_id != active_id
        ]

        # Tier 2: Online Hybrid RRF (best-effort, silent fallback to Tier 1)
        hybrid_records: list[_CandidateRecord] = []
        mode = "offline_fts"
        if use_semantic and self._ollama is not None:
            clean_body = self._strip_boilerplate(context.clean_text)
            embed_text = f"{context.title}\n{clean_body}".strip()[:1500]
            try:
                raw_hybrid, has_semantic = self._query_hybrid(query, embed_text, candidate_limit)
                hybrid_records = [rec for rec in raw_hybrid if rec.ticket_id != active_id]
                if hybrid_records and (has_semantic or any(rec.match_type != "exact" for rec in hybrid_records)):
                    mode = "hybrid_rrf"
            except Exception:
                hybrid_records = []
                mode = "offline_fts"

        if not fts_records and not hybrid_records:
            return []

        exact_tokens, domains = self._extract_match_signals(context)
        fts_ranks: dict[str, tuple[int, _CandidateRecord]] = {}
        for idx, rec in enumerate(fts_records, start=1):
            if rec.ticket_id not in fts_ranks:
                fts_ranks[rec.ticket_id] = (idx, rec)

        hybrid_ranks: dict[str, tuple[int, _CandidateRecord]] = {}
        if mode == "hybrid_rrf":
            for idx, rec in enumerate(hybrid_records, start=1):
                if rec.ticket_id not in hybrid_ranks:
                    hybrid_ranks[rec.ticket_id] = (idx, rec)

        all_ids = list(dict.fromkeys([*fts_ranks.keys(), *hybrid_ranks.keys()]))
        scored: list[SimilarTicketMatch] = []
        k = 60.0

        for tid in all_ids:
            fts_entry = fts_ranks.get(tid)
            hyb_entry = hybrid_ranks.get(tid)
            base_rec = hyb_entry[1] if hyb_entry is not None else fts_entry[1]  # type: ignore[index]

            score = 0.0
            reasons: list[str] = []

            if fts_entry is not None:
                score += 1.0 / (k + fts_entry[0])
                reasons.append("FTS5")

            if hyb_entry is not None:
                hyb_rec = hyb_entry[1]
                if hyb_rec.match_type in ("semantic", "both") or fts_entry is None:
                    score += 1.0 / (k + hyb_entry[0])
                    reasons.append("Semantic")

            # Deterministic entity-overlap boost
            exact_overlap = any(tok in base_rec.haystack for tok in exact_tokens)
            domain_overlap = any(dom in base_rec.haystack for dom in domains)
            if exact_overlap:
                score += 0.025
                reasons.append("Entity")
            elif domain_overlap:
                score += 0.015
                reasons.append("Entity")

            if base_rec.has_resolved_badge:
                score += 0.010
                reasons.append("RESOLVED")
            elif base_rec.is_resolved:
                score += 0.005

            scored.append(
                SimilarTicketMatch(
                    ticket_id=tid,
                    title=base_rec.title,
                    updated_at=base_rec.updated_at,
                    snippet=base_rec.snippet,
                    score=round(score, 6),
                    match_reasons=tuple(dict.fromkeys(reasons)),
                    mode=mode,
                    is_resolved=base_rec.is_resolved,
                )
            )

        scored.sort(key=lambda m: (-m.score, m.updated_at, m.ticket_id))
        return scored[:limit]

    @staticmethod
    def _detect_language(context: TicketContext) -> str:
        sample = f"{context.title}\n{context.clean_text[:600]}"
        return "fr" if _FR_HINT_RE.search(sample) else "en"

    @staticmethod
    def _offline_extract_recap(past_plain_text: str) -> str:
        lines = [ln.strip() for ln in (past_plain_text or "").splitlines() if ln.strip()]
        if not lines:
            return "• Cause: Past ticket had no recorded note body.\n• Fix: Review ticket metadata."

        extracted: list[str] = []
        seen: set[str] = set()
        for ln in lines:
            m_done = _CHECKLIST_DONE_RE.match(ln)
            if m_done:
                item = m_done.group(1).strip()
                if item and item.lower() not in seen:
                    seen.add(item.lower())
                    extracted.append(f"• Fix: [x] {item}")
                continue
            if _RESOLVED_PASS_LINE_RE.search(ln):
                cleaned = re.sub(r"\s+", " ", ln).strip()
                if cleaned.lower() not in seen:
                    seen.add(cleaned.lower())
                    extracted.append(f"• Fix: {cleaned}")

        if extracted:
            return "\n".join(extracted[:3])

        tail = lines[-3:]
        return "\n".join(f"• Fix: {ln}" for ln in tail)

    def summarize_resolution(
        self,
        active_context: TicketContext,
        past_title: str,
        past_plain_text: str,
    ) -> tuple[str, str]:
        """Return (summary_text, engine) comparing active ticket with a past resolved ticket."""
        lang = self._detect_language(active_context)
        if self._ollama is not None and self._ollama.is_online():
            lang_name = "French (FR-CA)" if lang == "fr" else "English"
            system_prompt = (
                "You are an MSP L2/L3 technician assistant. Compare the active ticket problem with the "
                "past resolved ticket and respond with AT MOST 2 concise bullets using exact labels:\n"
                "• Cause: <one concise line>\n"
                "• Fix: <one concise line>\n"
                f"Respond in {lang_name}. Preserve commands, paths, domains, and error codes verbatim. "
                "Never invent facts or steps not present in the past ticket."
            )
            user_prompt = (
                f"Active Ticket: {active_context.title}\n"
                f"Active Problem:\n{active_context.clean_text[:1200]}\n\n"
                f"Past Resolved Ticket: {past_title}\n"
                f"Past Notes:\n{(past_plain_text or '')[:2200]}"
            )
            try:
                reply = self._ollama.chat(
                    system_prompt,
                    user_prompt,
                    num_ctx=4096,
                    temperature=0.1,
                )
                bullets = [ln.strip() for ln in reply.splitlines() if ln.strip()][:2]
                if bullets:
                    return "\n".join(bullets), "ollama"
            except Exception:
                pass

        return self._offline_extract_recap(past_plain_text), "offline_extract"
