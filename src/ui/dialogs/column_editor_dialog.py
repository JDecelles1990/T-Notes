"""Cyber Neon Aurora Column Editor dialog (Alt+C) with MSP/PowerShell presets and live preview."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.core.bookmarks_and_column_ops import (
    COLUMN_EDITOR_PRESETS,
    ColumnTransformSpec,
    apply_column_transform,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs


class ColumnEditorDialog(QDialog):
    """Modal Notepad++-style Column Editor for prefix/suffix, wrapping, and sequential numbering."""

    def __init__(
        self,
        lines: list[str],
        *,
        protected_indices: Optional[set[int]] = None,
        is_selection_scope: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._lines = list(lines)
        self._protected_indices = set(protected_indices or ())
        self._is_selection_scope = bool(is_selection_scope)
        self._theme_mode = "dark"

        self.setWindowTitle("🧱 Column Editor (Alt+C)")
        self.setMinimumSize(540, 520)
        self.resize(580, 590)
        self.setModal(True)

        self._setup_ui()
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        self.apply_theme(get_global_visual_effects_config().theme_mode)
        install_cyber_popup_chrome(self, title="🧱 Column Editor (Alt+C)")
        self._update_preview()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(10)

        # Scope Banner
        total = len(self._lines)
        scope_text = (
            f"Applying to {total} selected line{'s' if total != 1 else ''}"
            if self._is_selection_scope
            else f"Applying to all {total} line{'s' if total != 1 else ''} in ticket"
        )
        scope_row = QHBoxLayout()
        self.lbl_scope = QLabel(scope_text, self)
        self.lbl_scope.setStyleSheet("color: #67e8f9; font-weight: 700; font-size: 10pt;")
        scope_row.addWidget(self.lbl_scope)
        scope_row.addStretch(1)

        if self._protected_indices:
            p_count = len(self._protected_indices)
            self.lbl_protected = QLabel(
                f"🛡️ {p_count} image/table line{'s' if p_count != 1 else ''} preserved",
                self,
            )
            self.lbl_protected.setStyleSheet(
                "background: rgba(251, 191, 36, 0.16); color: #fcd34d; "
                "border: 1px solid rgba(251, 191, 36, 0.45); border-radius: 4px; "
                "padding: 2px 8px; font-size: 8.5pt; font-weight: 600;"
            )
            scope_row.addWidget(self.lbl_protected)
        layout.addLayout(scope_row)

        # 1-Click MSP / PowerShell Presets Bar
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.preset_buttons: dict[str, QPushButton] = {}
        for key, label in (
            ("ps_single_array", "PS '...' Array"),
            ("ps_double_array", 'PS "..." Array'),
            ("csv_list", "CSV ,"),
            ("bullet_list", "- Bullets"),
            ("numbered_steps", "1. Steps"),
        ):
            btn = QPushButton(label, self)
            btn.setObjectName(f"btnPreset_{key}")
            btn.clicked.connect(lambda checked=False, k=key: self.apply_preset(k))
            preset_row.addWidget(btn)
            self.preset_buttons[key] = btn
        layout.addLayout(preset_row)

        # Mode Selector
        mode_row = QHBoxLayout()
        self.rb_mode_text = QRadioButton("Text Mode (Prefix / Suffix)", self)
        self.rb_mode_number = QRadioButton("Number Mode (Sequential Numbering)", self)
        self.rb_mode_text.setChecked(True)
        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.rb_mode_text)
        self.mode_group.addButton(self.rb_mode_number)
        mode_row.addWidget(self.rb_mode_text)
        mode_row.addWidget(self.rb_mode_number)
        mode_row.addStretch(1)
        layout.addLayout(mode_row)

        # Text / Shared Affix Group
        self.affix_group = QGroupBox("Prefix, Suffix & Block Wrapper", self)
        affix_form = QFormLayout(self.affix_group)
        affix_form.setSpacing(6)

        self.txt_prefix = QLineEdit(self.affix_group)
        self.txt_prefix.setPlaceholderText("e.g. '  or  -   or  SRV-")
        affix_form.addRow("Prefix:", self.txt_prefix)

        self.txt_suffix = QLineEdit(self.affix_group)
        self.txt_suffix.setPlaceholderText("e.g. ',  or  . ")
        affix_form.addRow("Suffix:", self.txt_suffix)

        wrap_row = QHBoxLayout()
        wrap_row.setSpacing(8)
        self.txt_wrap_prefix = QLineEdit(self.affix_group)
        self.txt_wrap_prefix.setPlaceholderText("Opening line (e.g. @()")
        self.txt_wrap_suffix = QLineEdit(self.affix_group)
        self.txt_wrap_suffix.setPlaceholderText("Closing line (e.g. ))")
        wrap_row.addWidget(self.txt_wrap_prefix)
        wrap_row.addWidget(self.txt_wrap_suffix)
        affix_form.addRow("Block Wrapper:", wrap_row)

        opts_row = QHBoxLayout()
        opts_row.setSpacing(12)
        self.chk_skip_empty = QCheckBox("Skip Empty Lines", self.affix_group)
        self.chk_skip_empty.setChecked(True)
        self.chk_trim_first = QCheckBox("Trim Lines First", self.affix_group)
        self.chk_strip_last_comma = QCheckBox("Strip Trailing Comma on Last Line", self.affix_group)
        opts_row.addWidget(self.chk_skip_empty)
        opts_row.addWidget(self.chk_trim_first)
        opts_row.addWidget(self.chk_strip_last_comma)
        affix_form.addRow("Options:", opts_row)
        layout.addWidget(self.affix_group)

        # Number Mode Controls
        self.number_group = QGroupBox("Sequential Numbering", self)
        num_form = QFormLayout(self.number_group)
        num_form.setSpacing(6)

        num_spins = QHBoxLayout()
        num_spins.setSpacing(8)
        self.spin_start = QSpinBox(self.number_group)
        self.spin_start.setRange(-999999, 999999)
        self.spin_start.setValue(1)
        self.spin_step = QSpinBox(self.number_group)
        self.spin_step.setRange(-99999, 99999)
        self.spin_step.setValue(1)
        self.spin_zero_pad = QSpinBox(self.number_group)
        self.spin_zero_pad.setRange(0, 10)
        self.spin_zero_pad.setValue(0)
        num_spins.addWidget(QLabel("Start:", self.number_group))
        num_spins.addWidget(self.spin_start)
        num_spins.addWidget(QLabel("Step:", self.number_group))
        num_spins.addWidget(self.spin_step)
        num_spins.addWidget(QLabel("Zero-Pad:", self.number_group))
        num_spins.addWidget(self.spin_zero_pad)
        num_form.addRow("Sequence:", num_spins)

        num_combos = QHBoxLayout()
        num_combos.setSpacing(8)
        self.combo_base = QComboBox(self.number_group)
        self.combo_base.addItem("Decimal", "dec")
        self.combo_base.addItem("Hex (a-f)", "hex")
        self.combo_base.addItem("HEX (A-F)", "HEX")
        self.combo_position = QComboBox(self.number_group)
        self.combo_position.addItem("Prefix", "prefix")
        self.combo_position.addItem("Suffix", "suffix")
        num_combos.addWidget(QLabel("Format:", self.number_group))
        num_combos.addWidget(self.combo_base, 1)
        num_combos.addWidget(QLabel("Position:", self.number_group))
        num_combos.addWidget(self.combo_position, 1)
        num_form.addRow("Formatting:", num_combos)

        self.number_group.setEnabled(False)
        layout.addWidget(self.number_group)

        # Live Preview
        preview_lbl = QLabel("Live Preview (first 10 lines):", self)
        preview_lbl.setStyleSheet("color: #94a3b8; font-size: 9pt; font-weight: 600;")
        layout.addWidget(preview_lbl)

        self.preview_edit = QPlainTextEdit(self)
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setFixedHeight(120)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(9)
        self.preview_edit.setFont(mono)
        layout.addWidget(self.preview_edit)

        # Dialog Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_apply = QPushButton("Apply", self)
        self.btn_apply.setObjectName("btnPrimary")
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_apply)
        layout.addLayout(btn_row)

        # Connect live preview signals
        self.rb_mode_text.toggled.connect(self._on_mode_toggled)
        self.txt_prefix.textChanged.connect(self._update_preview)
        self.txt_suffix.textChanged.connect(self._update_preview)
        self.txt_wrap_prefix.textChanged.connect(self._update_preview)
        self.txt_wrap_suffix.textChanged.connect(self._update_preview)
        self.chk_skip_empty.toggled.connect(self._update_preview)
        self.chk_trim_first.toggled.connect(self._update_preview)
        self.chk_strip_last_comma.toggled.connect(self._update_preview)
        self.spin_start.valueChanged.connect(self._update_preview)
        self.spin_step.valueChanged.connect(self._update_preview)
        self.spin_zero_pad.valueChanged.connect(self._update_preview)
        self.combo_base.currentIndexChanged.connect(self._update_preview)
        self.combo_position.currentIndexChanged.connect(self._update_preview)

        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

    def _on_mode_toggled(self, text_mode_checked: bool) -> None:
        self.number_group.setEnabled(not text_mode_checked)
        self._update_preview()

    def apply_preset(self, preset_key: str) -> None:
        spec = COLUMN_EDITOR_PRESETS.get(preset_key)
        if spec is None:
            return
        if spec.mode == "number":
            self.rb_mode_number.setChecked(True)
        else:
            self.rb_mode_text.setChecked(True)
        self.txt_prefix.setText(spec.prefix)
        self.txt_suffix.setText(spec.suffix)
        self.txt_wrap_prefix.setText(spec.wrap_block_prefix)
        self.txt_wrap_suffix.setText(spec.wrap_block_suffix)
        self.chk_skip_empty.setChecked(spec.skip_empty_lines)
        self.chk_trim_first.setChecked(spec.trim_lines_first)
        self.chk_strip_last_comma.setChecked(spec.strip_last_suffix_comma)
        self.spin_start.setValue(spec.start_num)
        self.spin_step.setValue(spec.step)
        self.spin_zero_pad.setValue(spec.zero_pad)
        base_idx = self.combo_base.findData(spec.number_base)
        if base_idx >= 0:
            self.combo_base.setCurrentIndex(base_idx)
        pos_idx = self.combo_position.findData(spec.number_position)
        if pos_idx >= 0:
            self.combo_position.setCurrentIndex(pos_idx)
        self._update_preview()

    def build_spec(self) -> ColumnTransformSpec:
        return ColumnTransformSpec(
            mode="number" if self.rb_mode_number.isChecked() else "text",
            prefix=self.txt_prefix.text(),
            suffix=self.txt_suffix.text(),
            start_num=self.spin_start.value(),
            step=self.spin_step.value(),
            zero_pad=self.spin_zero_pad.value(),
            number_base=str(self.combo_base.currentData() or "dec"),  # type: ignore[arg-type]
            number_position=str(self.combo_position.currentData() or "prefix"),  # type: ignore[arg-type]
            skip_empty_lines=self.chk_skip_empty.isChecked(),
            trim_lines_first=self.chk_trim_first.isChecked(),
            strip_last_suffix_comma=self.chk_strip_last_comma.isChecked(),
            wrap_block_prefix=self.txt_wrap_prefix.text(),
            wrap_block_suffix=self.txt_wrap_suffix.text(),
        )

    def _update_preview(self) -> None:
        transformed, _t_cnt, _s_cnt = apply_column_transform(
            self._lines,
            self.build_spec(),
            protected_indices=self._protected_indices,
        )
        preview_lines = transformed[:10]
        self.preview_edit.setPlainText("\n".join(preview_lines))

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._theme_mode = mode
        t = get_theme_tokens(mode)
        self.lbl_scope.setStyleSheet(f"color: {t.text_accent}; font-weight: 700; font-size: 10pt;")
        gb_qss = (
            f"QGroupBox {{ color: {t.text_heading}; font-weight: bold; "
            f"border: 1px solid {t.border_hex}; border-radius: 4px; "
            f"margin-top: 8px; padding-top: 10px; }}"
        )
        self.affix_group.setStyleSheet(gb_qss)
        self.number_group.setStyleSheet(gb_qss)
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(mode)
