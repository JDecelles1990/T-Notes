"""Shared TTS Ticket Reader backend adapter and process-wide coordinator."""

from __future__ import annotations

from typing import Any, Literal, Optional, Protocol, runtime_checkable

from PySide6.QtCore import QObject, QTimer, Signal

from src.core.tts_reader_state import (
    ReaderLanguage,
    SpokenTextMap,
    TabReadState,
    WordSpan,
    build_spoken_text_map,
    clamp_resume_position,
    compute_reading_progress_pct,
    next_speed_multiplier,
    resolve_reader_language,
    resolve_word_jump_target,
    resolve_word_span_at_spoken_offset,
)


@runtime_checkable
class TtsBackend(Protocol):
    """Protocol implemented by QtTtsBackend and deterministic FakeTtsBackend in tests."""

    word_spoken: Any
    utterance_finished: Any
    backend_error: Any

    def speak(self, text: str) -> None: ...
    def stop(self) -> None: ...
    def set_rate_multiplier(self, multiplier: float) -> None: ...
    def set_language(self, lang: ReaderLanguage) -> tuple[bool, str]: ...
    def is_available(self) -> bool: ...


class QtTtsBackend(QObject):
    """Lazy wrapper around PySide6.QtTextToSpeech.QTextToSpeech with EN/FR voice discovery."""

    word_spoken = Signal(int, int)
    utterance_finished = Signal()
    backend_error = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._engine: Any = None
        self._init_attempted: bool = False
        self._available: bool = False
        self._ignoring_stop: bool = False
        self._is_speaking: bool = False
        self._pending_rate: float = 0.0
        self._voice_catalog_cache: Optional[list[tuple[str, str, Any, Any]]] = None

    def _ensure_engine(self) -> bool:
        if self._init_attempted:
            return self._available
        self._init_attempted = True
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech

            engine = QTextToSpeech(self)
            engine.sayingWord.connect(self._on_saying_word)
            engine.stateChanged.connect(self._on_state_changed)
            self._engine = engine
            self._available = True
            self._engine.setRate(self._pending_rate)
        except Exception as exc:
            self._engine = None
            self._available = False
            self.backend_error.emit(f"TTS unavailable: {exc}")
        return self._available

    def _on_saying_word(self, _word: str, _utt_id: int, start: int, length: int) -> None:
        self.word_spoken.emit(int(start), int(length))

    def _on_state_changed(self, state: Any) -> None:
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech

            speaking_state = QTextToSpeech.State.Speaking
            ready_state = QTextToSpeech.State.Ready
            error_state = QTextToSpeech.State.Error
        except Exception:
            return

        if state == speaking_state:
            self._is_speaking = True
            return

        if state == error_state:
            self._is_speaking = False
            if not self._ignoring_stop:
                self.backend_error.emit("TTS playback error.")
            return

        if state == ready_state:
            was_speaking = self._is_speaking
            self._is_speaking = False
            if was_speaking and not self._ignoring_stop:
                self.utterance_finished.emit()

    def _discover_voices(self) -> list[tuple[str, str, Any, Any]]:
        if self._voice_catalog_cache is not None:
            return self._voice_catalog_cache
        if not self._ensure_engine():
            return []

        discovered: list[tuple[str, str, Any, Any]] = []
        seen: set[tuple[str, str]] = set()
        try:
            orig_locale = self._engine.locale()
            orig_voice = self._engine.voice()
            locales = list(self._engine.availableLocales() or [])
            for loc in locales:
                bcp = str(loc.bcp47Name() or "").strip()
                lower_bcp = bcp.lower().replace("_", "-")
                if not (lower_bcp.startswith("en") or lower_bcp.startswith("fr")):
                    continue
                self._engine.setLocale(loc)
                for voice in list(self._engine.availableVoices() or []):
                    v_name = str(voice.name() or "").strip()
                    v_loc_obj = voice.locale() if hasattr(voice, "locale") else loc
                    v_bcp = str(v_loc_obj.bcp47Name() or bcp).strip()
                    key = (v_name.lower(), v_bcp.lower())
                    if v_name and key not in seen:
                        seen.add(key)
                        discovered.append((v_name, v_bcp, v_loc_obj, voice))
            self._engine.setLocale(orig_locale)
            if orig_voice is not None:
                self._engine.setVoice(orig_voice)
        except Exception:
            pass

        self._voice_catalog_cache = discovered
        return discovered

    def is_available(self) -> bool:
        return self._ensure_engine()

    def set_rate_multiplier(self, multiplier: float) -> None:
        rate = max(-1.0, min(1.0, (float(multiplier) - 1.0) * 0.7))
        self._pending_rate = rate
        if self._engine is not None and self._available:
            try:
                self._engine.setRate(rate)
            except Exception:
                pass

    def set_language(self, lang: ReaderLanguage) -> tuple[bool, str]:
        target: ReaderLanguage = "FR" if str(lang).upper().startswith("FR") else "EN"
        if not self._ensure_engine():
            return (
                False,
                f"{target} voice pack not installed in Windows Settings — using default voice",
            )

        from src.core.tts_reader_state import select_best_voice_name

        catalog = self._discover_voices()
        pairs = [(v_name, v_bcp) for v_name, v_bcp, _, _ in catalog]
        best_name = select_best_voice_name(pairs, target)
        if best_name is None:
            return (
                False,
                f"{target} voice pack not installed in Windows Settings — using default voice",
            )

        for v_name, v_bcp, v_loc_obj, voice in catalog:
            if v_name == best_name:
                try:
                    self._engine.setLocale(v_loc_obj)
                    self._engine.setVoice(voice)
                    return True, v_bcp
                except Exception:
                    break

        return (
            False,
            f"{target} voice pack not installed in Windows Settings — using default voice",
        )

    def speak(self, text: str) -> None:
        if not text:
            return
        if not self._ensure_engine():
            return
        self._ignoring_stop = True
        try:
            self._engine.stop()
        except Exception:
            pass
        finally:
            self._ignoring_stop = False

        try:
            self._is_speaking = True
            self._engine.say(text)
        except Exception as exc:
            self._is_speaking = False
            self.backend_error.emit(f"TTS playback failed: {exc}")

    def stop(self) -> None:
        if self._engine is None or not self._available:
            self._is_speaking = False
            return
        self._ignoring_stop = True
        self._is_speaking = False
        try:
            self._engine.stop()
        except Exception:
            pass
        finally:
            self._ignoring_stop = False


class TtsReaderCoordinator(QObject):
    """Single process-wide TTS coordinator enforcing per-tab memory and single-speaker arbitration."""

    state_changed = Signal(object, str)  # (scratchpad_id, status)

    def __init__(
        self,
        backend: Optional[TtsBackend] = None,
        *,
        scratchpad_service: Any = None,
        company_service: Any = None,
        settings_service: Any = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.backend: TtsBackend = backend if backend is not None else QtTtsBackend(self)
        self.scratchpad_service = scratchpad_service
        self.company_service = company_service
        self.settings_service = settings_service

        self._tab_states: dict[int | str, TabReadState] = {}
        self._tab_voice_notices: dict[int | str, str] = {}
        self._active_tab_id: Optional[int | str] = None
        self._active_editor: Any = None
        self._active_full_map: Optional[SpokenTextMap] = None
        self._active_utterance_map: Optional[SpokenTextMap] = None
        self._seen_real_word_boundary: bool = False
        self._fallback_word_idx: int = 0

        self._fallback_start_timer = QTimer(self)
        self._fallback_start_timer.setSingleShot(True)
        self._fallback_start_timer.setInterval(500)
        self._fallback_start_timer.timeout.connect(self._start_fallback_pacing)

        self._fallback_tick_timer = QTimer(self)
        self._fallback_tick_timer.setSingleShot(True)
        self._fallback_tick_timer.timeout.connect(self._on_fallback_word_tick)

        self.backend.word_spoken.connect(self._on_word_spoken)
        self.backend.utterance_finished.connect(self._on_utterance_finished)
        self.backend.backend_error.connect(self._on_backend_error)

    def set_services(
        self,
        *,
        scratchpad_service: Any = None,
        company_service: Any = None,
        settings_service: Any = None,
    ) -> None:
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        if company_service is not None:
            self.company_service = company_service
        if settings_service is not None:
            self.settings_service = settings_service

    def get_tab_state(self, scratchpad_id: int | str) -> Optional[TabReadState]:
        return self._tab_states.get(scratchpad_id)

    def get_voice_notice(self, scratchpad_id: int | str) -> str:
        return self._tab_voice_notices.get(scratchpad_id, "")

    def is_tab_reader_active(self, scratchpad_id: int | str) -> bool:
        state = self._tab_states.get(scratchpad_id)
        return state is not None and state.status in ("playing", "paused")

    def is_tab_paused(self, scratchpad_id: int | str) -> bool:
        state = self._tab_states.get(scratchpad_id)
        return state is not None and state.status == "paused"

    def _stop_fallback_timers(self) -> None:
        self._fallback_start_timer.stop()
        self._fallback_tick_timer.stop()

    def _schedule_next_fallback_tick(self, speed_multiplier: float) -> None:
        interval_ms = max(120, int(round(60000.0 / (165.0 * max(0.5, float(speed_multiplier))))))
        self._fallback_tick_timer.start(interval_ms)

    def _start_fallback_pacing(self) -> None:
        if self._seen_real_word_boundary or self._active_tab_id is None:
            return
        state = self._tab_states.get(self._active_tab_id)
        if state is None or state.status != "playing":
            return
        utt_map = self._active_utterance_map
        if utt_map is None or not utt_map.words:
            return
        self._fallback_word_idx = 0
        self._apply_word_span(self._active_tab_id, self._active_editor, utt_map.words[0], paused=False)
        self._fallback_word_idx = 1
        if self._fallback_word_idx < len(utt_map.words):
            self._schedule_next_fallback_tick(state.speed_multiplier)

    def _on_fallback_word_tick(self) -> None:
        if self._seen_real_word_boundary or self._active_tab_id is None:
            return
        state = self._tab_states.get(self._active_tab_id)
        if state is None or state.status != "playing":
            return
        utt_map = self._active_utterance_map
        if utt_map is None or self._fallback_word_idx >= len(utt_map.words):
            return
        span = utt_map.words[self._fallback_word_idx]
        self._apply_word_span(self._active_tab_id, self._active_editor, span, paused=False)
        self._fallback_word_idx += 1
        if self._fallback_word_idx < len(utt_map.words):
            self._schedule_next_fallback_tick(state.speed_multiplier)

    def _resolve_initial_language(
        self,
        scratchpad_id: int | str,
        text_sample: str,
    ) -> ReaderLanguage:
        company: Optional[dict] = None
        if self.scratchpad_service is not None and self.company_service is not None:
            try:
                ticket = self.scratchpad_service.get_ticket(scratchpad_id) or {}
                cid = str(ticket.get("company_id") or "").strip()
                if cid and hasattr(self.company_service, "get_company"):
                    company = self.company_service.get_company(cid)
                if company is None:
                    client_name = str(ticket.get("client_name") or "").strip()
                    if client_name:
                        company = self.company_service.get_company_by_name(client_name)
            except Exception:
                company = None
        return resolve_reader_language(company, text_sample, pref_default="EN")

    def _apply_backend_language(
        self,
        scratchpad_id: int | str,
        lang: ReaderLanguage,
    ) -> str:
        voice_found, info = self.backend.set_language(lang)
        notice = "" if voice_found else str(info or "")
        self._tab_voice_notices[scratchpad_id] = notice
        return notice

    def _wire_editor_pill(self, editor: Any) -> Any:
        if editor is None or not hasattr(editor, "ensure_tts_pill"):
            return None
        pill = editor.ensure_tts_pill()
        if not pill.property("_tts_coord_wired"):
            pill.setProperty("_tts_coord_wired", True)
            pill.play_pause_clicked.connect(
                lambda e=editor: self.toggle_play_pause(e.scratchpad_id, e)
            )
            pill.speed_clicked.connect(
                lambda e=editor: self.cycle_speed(e.scratchpad_id, e)
            )
            pill.language_clicked.connect(
                lambda e=editor: self.toggle_language(e.scratchpad_id, e)
            )
            pill.stop_clicked.connect(
                lambda e=editor: self.stop(e.scratchpad_id, e)
            )
        return pill

    def _sync_pill(
        self,
        scratchpad_id: int | str,
        editor: Any,
        *,
        full_map: Optional[SpokenTextMap] = None,
    ) -> None:
        if editor is None:
            return
        state = self._tab_states.get(scratchpad_id)
        if state is None or state.status == "idle":
            if getattr(editor, "_tts_pill", None) is not None:
                editor._tts_pill.update_state(
                    status="idle",
                    progress_pct=0,
                    speed_multiplier=1.0,
                    language="EN",
                )
            return

        pill = self._wire_editor_pill(editor)
        if pill is None:
            return

        tmap = full_map
        if tmap is None:
            doc_text = editor.toPlainText()
            tmap = build_spoken_text_map(doc_text, state.range_start, state.range_end)

        pct = compute_reading_progress_pct(tmap, state.current_doc_pos)
        pill.update_state(
            status=state.status,
            progress_pct=pct,
            speed_multiplier=state.speed_multiplier,
            language=state.language,
            voice_notice=self._tab_voice_notices.get(scratchpad_id, ""),
        )

    def _apply_word_span(
        self,
        scratchpad_id: int | str,
        editor: Any,
        span: WordSpan,
        *,
        paused: bool,
    ) -> None:
        state = self._tab_states.get(scratchpad_id)
        if state is None:
            return
        state.current_doc_pos = span.doc_start
        state.current_word_len = max(1, span.doc_end - span.doc_start)
        if editor is not None and hasattr(editor, "set_tts_highlight"):
            editor.set_tts_highlight(span.doc_start, span.doc_end, paused=paused)
        self._sync_pill(
            scratchpad_id,
            editor,
            full_map=self._active_full_map if scratchpad_id == self._active_tab_id else None,
        )

    def _pause_active_internal(self) -> None:
        self._stop_fallback_timers()
        if self._active_tab_id is None:
            return
        prev_id = self._active_tab_id
        prev_ed = self._active_editor
        prev_state = self._tab_states.get(prev_id)
        self.backend.stop()
        self._active_tab_id = None
        self._active_editor = None
        self._active_full_map = None
        self._active_utterance_map = None
        self._seen_real_word_boundary = False

        if prev_state is not None and prev_state.status == "playing":
            prev_state.status = "paused"
            if prev_ed is not None:
                if prev_state.current_word_len > 0 and hasattr(prev_ed, "set_tts_highlight"):
                    prev_ed.set_tts_highlight(
                        prev_state.current_doc_pos,
                        prev_state.current_doc_pos + prev_state.current_word_len,
                        paused=True,
                    )
                self._sync_pill(prev_id, prev_ed)
            self.state_changed.emit(prev_id, "paused")

    def _start_speaking_range(
        self,
        scratchpad_id: int | str,
        editor: Any,
        *,
        mode: Literal["selection", "ticket"],
        range_start: int,
        range_end: int,
        start_doc_pos: int,
        language: ReaderLanguage,
        speed_multiplier: float,
    ) -> bool:
        full_doc_text = editor.toPlainText()
        full_map = build_spoken_text_map(full_doc_text, range_start, range_end)
        if not full_map.words:
            return False

        utt_map = build_spoken_text_map(full_doc_text, start_doc_pos, range_end)
        if not utt_map.words:
            return False

        # Arbitrate single speaker across all tabs and windows
        if self._active_tab_id is not None and (
            self._active_tab_id != scratchpad_id or self._active_editor is not editor
        ):
            self._pause_active_internal()
        else:
            self._stop_fallback_timers()
            self.backend.stop()

        first_word = utt_map.words[0]
        state = TabReadState(
            scratchpad_id=scratchpad_id,
            mode=mode,
            range_start=full_map.range_start,
            range_end=full_map.range_end,
            current_doc_pos=first_word.doc_start,
            current_word_len=max(1, first_word.doc_end - first_word.doc_start),
            status="playing",
            speed_multiplier=speed_multiplier,
            language=language,
        )
        self._tab_states[scratchpad_id] = state
        self._active_tab_id = scratchpad_id
        self._active_editor = editor
        self._active_full_map = full_map
        self._active_utterance_map = utt_map
        self._seen_real_word_boundary = False
        self._fallback_word_idx = 0

        self._apply_backend_language(scratchpad_id, language)
        self.backend.set_rate_multiplier(speed_multiplier)

        if hasattr(editor, "set_tts_highlight"):
            editor.set_tts_highlight(first_word.doc_start, first_word.doc_end, paused=False)
        self._sync_pill(scratchpad_id, editor, full_map=full_map)
        self.state_changed.emit(scratchpad_id, "playing")

        self.backend.speak(utt_map.spoken_text)
        self._fallback_start_timer.start()
        return True

    def read_selection(
        self,
        scratchpad_id: int | str,
        editor: Any,
        sel_start: int,
        sel_end: int,
    ) -> bool:
        full_doc_text = editor.toPlainText()
        s_map = build_spoken_text_map(full_doc_text, sel_start, sel_end)
        if not s_map.words:
            return False

        existing = self._tab_states.get(scratchpad_id)
        speed = existing.speed_multiplier if existing is not None else 1.0
        lang = self._resolve_initial_language(scratchpad_id, s_map.spoken_text)
        if hasattr(editor, "reset_tts_scroll_pause"):
            editor.reset_tts_scroll_pause()
        return self._start_speaking_range(
            scratchpad_id,
            editor,
            mode="selection",
            range_start=s_map.range_start,
            range_end=s_map.range_end,
            start_doc_pos=s_map.words[0].doc_start,
            language=lang,
            speed_multiplier=speed,
        )

    def read_whole_ticket(
        self,
        scratchpad_id: int | str,
        editor: Any,
        *,
        from_start: bool = True,
    ) -> bool:
        full_doc_text = editor.toPlainText()
        doc_len = len(full_doc_text.replace("\u2029", "\n"))
        existing = self._tab_states.get(scratchpad_id)

        if not from_start and existing is not None and existing.status == "paused":
            resume_pos, clamped_end = clamp_resume_position(full_doc_text, existing)
            if hasattr(editor, "reset_tts_scroll_pause"):
                editor.reset_tts_scroll_pause()
            return self._start_speaking_range(
                scratchpad_id,
                editor,
                mode=existing.mode,
                range_start=max(0, min(existing.range_start, clamped_end)),
                range_end=clamped_end,
                start_doc_pos=resume_pos,
                language=existing.language,
                speed_multiplier=existing.speed_multiplier,
            )

        t_map = build_spoken_text_map(full_doc_text, 0, doc_len)
        if not t_map.words:
            return False

        speed = existing.speed_multiplier if existing is not None else 1.0
        lang = self._resolve_initial_language(scratchpad_id, t_map.spoken_text)
        if hasattr(editor, "reset_tts_scroll_pause"):
            editor.reset_tts_scroll_pause()
        return self._start_speaking_range(
            scratchpad_id,
            editor,
            mode="ticket",
            range_start=0,
            range_end=doc_len,
            start_doc_pos=t_map.words[0].doc_start,
            language=lang,
            speed_multiplier=speed,
        )

    def toggle_play_pause(self, scratchpad_id: int | str, editor: Any) -> None:
        state = self._tab_states.get(scratchpad_id)
        if state is None or state.status == "idle":
            return

        if state.status == "playing":
            self._stop_fallback_timers()
            if self._active_tab_id == scratchpad_id:
                self.backend.stop()
                self._active_tab_id = None
                self._active_editor = None
                self._active_full_map = None
                self._active_utterance_map = None
            state.status = "paused"
            if editor is not None and state.current_word_len > 0 and hasattr(editor, "set_tts_highlight"):
                editor.set_tts_highlight(
                    state.current_doc_pos,
                    state.current_doc_pos + state.current_word_len,
                    paused=True,
                )
            self._sync_pill(scratchpad_id, editor)
            self.state_changed.emit(scratchpad_id, "paused")
            return

        # Resume from clamped position
        full_doc_text = editor.toPlainText()
        resume_pos, clamped_end = clamp_resume_position(full_doc_text, state)
        clamped_start = max(0, min(state.range_start, clamped_end))
        self._start_speaking_range(
            scratchpad_id,
            editor,
            mode=state.mode,
            range_start=clamped_start,
            range_end=clamped_end,
            start_doc_pos=resume_pos,
            language=state.language,
            speed_multiplier=state.speed_multiplier,
        )

    def cycle_speed(self, scratchpad_id: int | str, editor: Any) -> float:
        state = self._tab_states.get(scratchpad_id)
        if state is None:
            return 1.0
        new_speed = next_speed_multiplier(state.speed_multiplier)
        state.speed_multiplier = new_speed
        if state.status == "playing":
            full_doc_text = editor.toPlainText()
            resume_pos, clamped_end = clamp_resume_position(full_doc_text, state)
            clamped_start = max(0, min(state.range_start, clamped_end))
            self._start_speaking_range(
                scratchpad_id,
                editor,
                mode=state.mode,
                range_start=clamped_start,
                range_end=clamped_end,
                start_doc_pos=resume_pos,
                language=state.language,
                speed_multiplier=new_speed,
            )
        else:
            self._sync_pill(scratchpad_id, editor)
        return new_speed

    def toggle_language(self, scratchpad_id: int | str, editor: Any) -> ReaderLanguage:
        state = self._tab_states.get(scratchpad_id)
        if state is None:
            return "EN"
        new_lang: ReaderLanguage = "FR" if state.language == "EN" else "EN"
        state.language = new_lang
        if state.status == "playing":
            full_doc_text = editor.toPlainText()
            resume_pos, clamped_end = clamp_resume_position(full_doc_text, state)
            clamped_start = max(0, min(state.range_start, clamped_end))
            self._start_speaking_range(
                scratchpad_id,
                editor,
                mode=state.mode,
                range_start=clamped_start,
                range_end=clamped_end,
                start_doc_pos=resume_pos,
                language=new_lang,
                speed_multiplier=state.speed_multiplier,
            )
        else:
            self._apply_backend_language(scratchpad_id, new_lang)
            self._sync_pill(scratchpad_id, editor)
        return new_lang

    def jump_to_doc_pos(
        self,
        scratchpad_id: int | str,
        editor: Any,
        clicked_doc_pos: int,
    ) -> bool:
        if not self.is_tab_reader_active(scratchpad_id):
            return False
        state = self._tab_states.get(scratchpad_id)
        if state is None:
            return False
        target = resolve_word_jump_target(editor.toPlainText(), clicked_doc_pos, state)
        if target is None:
            return False
        _jump_start, range_end, mode, word = target
        if hasattr(editor, "reset_tts_scroll_pause"):
            editor.reset_tts_scroll_pause()
        range_start = state.range_start if mode == "selection" else 0
        return self._start_speaking_range(
            scratchpad_id,
            editor,
            mode=mode,
            range_start=range_start,
            range_end=range_end,
            start_doc_pos=word.doc_start,
            language=state.language,
            speed_multiplier=state.speed_multiplier,
        )

    def stop(self, scratchpad_id: int | str, editor: Any = None) -> None:
        if self._active_tab_id == scratchpad_id:
            self._stop_fallback_timers()
            self.backend.stop()
            self._active_tab_id = None
            self._active_editor = None
            self._active_full_map = None
            self._active_utterance_map = None
            self._seen_real_word_boundary = False

        self._tab_states.pop(scratchpad_id, None)
        self._tab_voice_notices.pop(scratchpad_id, None)
        if editor is not None:
            if hasattr(editor, "clear_tts_highlight"):
                editor.clear_tts_highlight()
            if getattr(editor, "_tts_pill", None) is not None:
                editor._tts_pill.update_state(
                    status="idle",
                    progress_pct=0,
                    speed_multiplier=1.0,
                    language="EN",
                )
        self.state_changed.emit(scratchpad_id, "idle")

    def on_tab_deactivated(self, scratchpad_id: int | str, editor: Any = None) -> None:
        if scratchpad_id is None:
            return
        state = self._tab_states.get(scratchpad_id)
        if state is not None and state.status == "playing":
            if self._active_tab_id == scratchpad_id:
                self._pause_active_internal()
            else:
                state.status = "paused"
                if editor is not None and state.current_word_len > 0 and hasattr(editor, "set_tts_highlight"):
                    editor.set_tts_highlight(
                        state.current_doc_pos,
                        state.current_doc_pos + state.current_word_len,
                        paused=True,
                    )
                if editor is not None:
                    self._sync_pill(scratchpad_id, editor)
                self.state_changed.emit(scratchpad_id, "paused")

    def on_tab_activated(self, scratchpad_id: int | str, editor: Any) -> None:
        if editor is None or scratchpad_id is None:
            return
        state = self._tab_states.get(scratchpad_id)
        if state is None or state.status == "idle":
            if hasattr(editor, "clear_tts_highlight"):
                editor.clear_tts_highlight()
            if getattr(editor, "_tts_pill", None) is not None:
                editor._tts_pill.update_state(
                    status="idle",
                    progress_pct=0,
                    speed_multiplier=1.0,
                    language="EN",
                )
            return

        self._wire_editor_pill(editor)
        full_doc_text = editor.toPlainText()
        resume_pos, clamped_end = clamp_resume_position(full_doc_text, state)
        clamped_start = max(0, min(state.range_start, clamped_end))
        tmap = build_spoken_text_map(full_doc_text, clamped_start, clamped_end)
        if tmap.words:
            # Find snapped word span for exact highlight length
            word_len = state.current_word_len
            for span in tmap.words:
                if span.doc_start == resume_pos:
                    word_len = max(1, span.doc_end - span.doc_start)
                    break
            state.current_doc_pos = resume_pos
            state.current_word_len = word_len
            if hasattr(editor, "set_tts_highlight"):
                editor.set_tts_highlight(
                    resume_pos,
                    resume_pos + word_len,
                    paused=(state.status == "paused"),
                )
        self._sync_pill(scratchpad_id, editor, full_map=tmap)

    def pause_for_window(self, window: Any) -> None:
        if self._active_editor is not None and self._active_editor.window() is window:
            self._pause_active_internal()

    def pause_all(self) -> None:
        if self._active_tab_id is not None:
            self._pause_active_internal()

    def shutdown(self) -> None:
        self._stop_fallback_timers()
        self.backend.stop()
        self._active_tab_id = None
        self._active_editor = None
        self._active_full_map = None
        self._active_utterance_map = None
        self._seen_real_word_boundary = False

    def _on_word_spoken(self, spoken_start: int, spoken_length: int) -> None:
        if self._active_tab_id is None or self._active_utterance_map is None:
            return
        state = self._tab_states.get(self._active_tab_id)
        if state is None or state.status != "playing":
            return
        self._seen_real_word_boundary = True
        self._stop_fallback_timers()
        span = resolve_word_span_at_spoken_offset(
            self._active_utterance_map, spoken_start, spoken_length
        )
        if span is not None:
            self._apply_word_span(self._active_tab_id, self._active_editor, span, paused=False)

    def _on_utterance_finished(self) -> None:
        self._stop_fallback_timers()
        if self._active_tab_id is None:
            return
        finished_id = self._active_tab_id
        finished_ed = self._active_editor
        self._active_tab_id = None
        self._active_editor = None
        self._active_full_map = None
        self._active_utterance_map = None
        self._seen_real_word_boundary = False
        self._tab_states.pop(finished_id, None)
        self._tab_voice_notices.pop(finished_id, None)
        if finished_ed is not None:
            if hasattr(finished_ed, "clear_tts_highlight"):
                finished_ed.clear_tts_highlight()
            if getattr(finished_ed, "_tts_pill", None) is not None:
                finished_ed._tts_pill.update_state(
                    status="idle",
                    progress_pct=0,
                    speed_multiplier=1.0,
                    language="EN",
                )
        self.state_changed.emit(finished_id, "idle")

    def _on_backend_error(self, message: str) -> None:
        if self._active_tab_id is None:
            return
        if self._active_editor is not None:
            win = self._active_editor.window()
            if win is not None and hasattr(win, "status_bar") and win.status_bar is not None:
                win.status_bar.showMessage(message, 4000)
        self._pause_active_internal()
