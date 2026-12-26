"""Tests for CustomTitleBar and frameless MainWindow integration."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenuBar

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.custom_title_bar import CustomTitleBar
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def main_window(qapp, tmp_path):
    db_file = tmp_path / "title_bar_test.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    window = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    yield window
    try:
        window.quit_application()
    finally:
        qapp.removeEventFilter(window)
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        manager.close()


def test_frameless_and_no_qmenubar(main_window):
    assert bool(main_window.windowFlags() & Qt.FramelessWindowHint) is True
    assert isinstance(main_window.menuWidget(), CustomTitleBar)
    assert main_window.menuWidget() is main_window.title_bar
    visible_menu_bars = [mb for mb in main_window.findChildren(QMenuBar) if mb.isVisible()]
    assert visible_menu_bars == []


def test_title_bar_anatomy_and_controls(main_window):
    main_window.show()
    QApplication.processEvents()
    tb = main_window.title_bar

    assert tb.height() == 36
    assert tb.title_label.text() == "📝 T-Notes"
    assert tb.title_label.testAttribute(Qt.WA_TransparentForMouseEvents) is True
    assert tb.drag_strip.minimumWidth() >= 60

    assert tb.btn_minimize.text() == "➖"
    assert tb.btn_maximize.text() == "⬜"
    assert tb.btn_close.text() == "❌"
    assert tb.btn_minimize.toolTip()
    assert tb.btn_maximize.toolTip()
    assert tb.btn_close.toolTip()


def test_title_bar_shared_across_all_views_and_modes(main_window):
    main_window.show()
    QApplication.processEvents()
    tb = main_window.title_bar

    # 1. Default Notes workspace
    assert tb.isVisible() is True
    assert tb.drag_strip.width() >= 60

    # 2. Split View (Alt+Z)
    main_window._toggle_split_view()
    QApplication.processEvents()
    assert main_window.is_split_view_active is True
    assert tb.isVisible() is True
    assert tb.drag_strip.width() >= 60
    main_window._toggle_split_view()
    QApplication.processEvents()

    # 3. Full-page HistorySearchPage
    main_window.open_history_search_page()
    QApplication.processEvents()
    assert main_window.is_history_search_page is True
    assert tb.isVisible() is True
    assert tb.drag_strip.width() >= 60
    main_window.close_history_search_page()
    QApplication.processEvents()

    # 4. M365 Launcher workspace
    assert main_window.switch_workspace() is True
    QApplication.processEvents()
    assert main_window.is_m365_workspace is True
    assert tb.isVisible() is True
    assert tb.drag_strip.width() >= 60
    assert main_window.switch_workspace() is True
    QApplication.processEvents()

    # 5. Mini-HUD mode (Alt+T)
    main_window.toggle_mini_hud_mode()
    QApplication.processEvents()
    assert main_window.is_mini_hud is True
    assert main_window.width() <= 440
    assert tb.isVisible() is True
    assert tb.drag_strip.width() >= 60
    main_window.toggle_mini_hud_mode()
    QApplication.processEvents()


def test_title_bar_drag_and_double_click_maximize_restore(main_window, monkeypatch):
    main_window.show()
    QApplication.processEvents()
    tb = main_window.title_bar

    called = {"move": 0}
    wh = main_window.windowHandle()
    assert wh is not None

    def _fake_start_move():
        called["move"] += 1
        return True

    monkeypatch.setattr(wh, "startSystemMove", _fake_start_move)

    press_pos = tb.drag_strip.geometry().center()
    QTest.mousePress(tb, Qt.LeftButton, Qt.NoModifier, press_pos)
    QTest.mouseRelease(tb, Qt.LeftButton, Qt.NoModifier, press_pos)
    assert called["move"] == 1

    # Double-click toggles maximize/restore and updates button glyph & tooltip
    assert main_window.isMaximized() is False
    assert tb.btn_maximize.text() == "⬜"
    assert tb.btn_maximize.toolTip() == "Maximize"

    QTest.mouseDClick(tb, Qt.LeftButton, Qt.NoModifier, press_pos)
    QApplication.processEvents()
    assert main_window.isMaximized() is True
    assert tb.btn_maximize.text() == "❐"
    assert tb.btn_maximize.toolTip() == "Restore"

    QTest.mouseDClick(tb, Qt.LeftButton, Qt.NoModifier, press_pos)
    QApplication.processEvents()
    assert main_window.isMaximized() is False
    assert tb.btn_maximize.text() == "⬜"
    assert tb.btn_maximize.toolTip() == "Maximize"


def test_title_bar_close_respects_system_tray_and_f8_lifecycle(main_window, monkeypatch):
    main_window.show()
    QApplication.processEvents()
    main_window._force_quit = False
    monkeypatch.setattr(main_window.tray_icon, "isVisible", lambda: True)

    main_window.title_bar.btn_close.click()
    QApplication.processEvents()

    assert main_window.isVisible() is False
    assert main_window._shutdown_accepted is False
    assert main_window.session_service.get_settings().get("last_window_state") == "tray"

    # F8 handler restores window visibility
    main_window.toggle_window_visibility()
    QApplication.processEvents()
    assert main_window.isVisible() is True


def test_frameless_edge_resize_hit_test_and_start_system_resize(main_window, monkeypatch):
    main_window.resize(900, 650)
    main_window.show()
    QApplication.processEvents()
    w, h = main_window.width(), main_window.height()

    assert main_window._hit_test_resize_edges(QPoint(1, h // 2)) == Qt.LeftEdge
    assert main_window._hit_test_resize_edges(QPoint(w - 2, h // 2)) == Qt.RightEdge
    assert main_window._hit_test_resize_edges(QPoint(w // 2, 1)) == Qt.TopEdge
    assert main_window._hit_test_resize_edges(QPoint(w // 2, h - 2)) == Qt.BottomEdge
    assert main_window._hit_test_resize_edges(QPoint(1, 1)) == (Qt.LeftEdge | Qt.TopEdge)
    assert main_window._hit_test_resize_edges(QPoint(w - 2, 1)) == (Qt.RightEdge | Qt.TopEdge)
    assert main_window._hit_test_resize_edges(QPoint(1, h - 2)) == (Qt.LeftEdge | Qt.BottomEdge)
    assert main_window._hit_test_resize_edges(QPoint(w - 2, h - 2)) == (Qt.RightEdge | Qt.BottomEdge)
    assert main_window._hit_test_resize_edges(QPoint(w // 2, h // 2)) == Qt.Edges(0)

    wh = main_window.windowHandle()
    assert wh is not None
    captured_edges = []

    def _fake_start_resize(edges):
        captured_edges.append(edges)
        return True

    monkeypatch.setattr(wh, "startSystemResize", _fake_start_resize)

    local_pt = QPointF(w - 2, h - 2)
    global_pt = QPointF(main_window.mapToGlobal(QPoint(w - 2, h - 2)))
    ev = QMouseEvent(
        QEvent.MouseButtonPress,
        local_pt,
        global_pt,
        Qt.LeftButton,
        Qt.LeftButton,
        Qt.NoModifier,
    )
    assert main_window._handle_frameless_resize_event(main_window, ev) is True
    assert captured_edges == [Qt.RightEdge | Qt.BottomEdge]

    main_window.showMaximized()
    QApplication.processEvents()
    assert main_window._hit_test_resize_edges(QPoint(1, 1)) == Qt.Edges(0)


def test_geometry_clamped_to_available_geometry(main_window):
    main_window.show()
    QApplication.processEvents()
    screen = main_window.screen()
    assert screen is not None
    avail = screen.availableGeometry()

    main_window.move(avail.x() - 150, avail.y() - 120)
    main_window.resize(avail.width() + 250, avail.height() + 250)
    main_window._clamp_geometry_to_screen()
    QApplication.processEvents()

    geo = main_window.geometry()
    assert geo.x() >= avail.x()
    assert geo.y() >= avail.y()
    assert geo.width() <= avail.width()
    assert geo.height() <= avail.height()
    assert geo.right() <= avail.right()
    assert geo.bottom() <= avail.bottom()


def test_title_bar_opacity_left_of_minimize_and_compare_split_in_top_bar_parity(main_window):
    main_window.resize(1100, 720)
    main_window.show()
    QApplication.processEvents()

    # Main T-Notes: opacity controls sit immediately to the left of Minimize in CustomTitleBar
    tb = main_window.title_bar
    assert tb.lbl_opacity is not None
    assert tb.slider_opacity is not None
    assert tb.slider_opacity.parent() is tb
    assert tb.lbl_opacity.parent() is tb
    assert tb.lbl_opacity.geometry().right() <= tb.slider_opacity.geometry().left()
    assert tb.slider_opacity.geometry().right() <= tb.btn_minimize.geometry().left()
    tb.slider_opacity.setValue(80)
    assert round(main_window.windowOpacity(), 2) == 0.80
    assert "80%" in tb.lbl_opacity.text()
    tb.slider_opacity.setValue(100)

    # Compare Split Panes (⇄) lives in Row 2 next to Split (◫), not on the bottom status bar
    assert main_window.btn_compare_split is main_window.toolbar.btn_compare_split
    assert main_window.btn_compare_split.parent() is main_window.toolbar.secondary_toolbar
    assert main_window.btn_compare_split not in main_window.status_bar.findChildren(type(main_window.btn_compare_split))
    assert main_window.toolbar.btn_split.geometry().right() <= main_window.btn_compare_split.geometry().left()

    # Pop-up CustomTitleBar (default show_opacity_controls=False) omits opacity controls
    popup_tb = CustomTitleBar(title="Popup")
    assert popup_tb.slider_opacity is None
    assert popup_tb.lbl_opacity is None
    popup_tb.deleteLater()

    # Detached Window 1:1 parity
    main_window.create_new_tab()
    det = main_window.detach_active_ticket()
    assert det is not None
    det.resize(1000, 680)
    det.show()
    QApplication.processEvents()

    det_tb = det.title_bar
    assert det_tb.lbl_opacity is not None
    assert det_tb.slider_opacity is not None
    assert det_tb.lbl_opacity.geometry().right() <= det_tb.slider_opacity.geometry().left()
    assert det_tb.slider_opacity.geometry().right() <= det_tb.btn_minimize.geometry().left()
    det_tb.slider_opacity.setValue(75)
    assert round(det.windowOpacity(), 2) == 0.75
    assert "75%" in det_tb.lbl_opacity.text()

    assert det.btn_compare_split is det.toolbar.btn_compare_split
    assert det.btn_compare_split.parent() is det.toolbar.secondary_toolbar
    assert det.btn_compare_split not in det.status_bar.findChildren(type(det.btn_compare_split))
    assert det.toolbar.btn_split.geometry().right() <= det.btn_compare_split.geometry().left()

    det.close()
    QApplication.processEvents()
