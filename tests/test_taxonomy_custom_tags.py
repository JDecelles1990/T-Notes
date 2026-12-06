"""Offscreen regression tests for + Add Tag, custom taxonomy persistence, validation, deletion, and History filter sync."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from src.database.connection import DatabaseManager
from src.database.history_fts import get_ticket_taxonomy, list_taxonomy_nodes
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.ui.components.history_search_page import HistorySearchPage
from src.ui.dialogs.archive_taxonomy_dialog import EditTicketTaxonomyDialog, persist_taxonomy_assignments


def test_edit_ticket_taxonomy_add_tag_validation_persistence_and_delete(qapp, tmp_path):
    """Verifies + Add Tag UI, blank/duplicate validation, category placement, SQLite persistence, and delete."""
    db_path = tmp_path / "taxonomy_custom.db"
    db_mgr = DatabaseManager(db_path)
    init_database(db_mgr)
    conn = db_mgr.get_connection()
    repo = ScratchpadRepository(db_mgr)
    img_service = ImageService(ImageRepository(db_mgr))
    service = ScratchpadService(repo, img_service)

    tid = repo.create(
        "INC-5501",
        "Northwind",
        "Custom Tag Persistence Ticket",
        "<p>Custom VPN tunnel flapping and DNS cache flush.</p>",
    )
    service.archive_ticket(tid)

    dlg = EditTicketTaxonomyDialog(
        ticket_id=tid,
        ticket_number="INC-5501",
        client_name="Northwind",
        title="Custom Tag Persistence Ticket",
        body_text="Custom VPN tunnel flapping and DNS cache flush.",
        conn=conn,
        scratchpad_service=service,
    )
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg.add_tag_btn.text() == "+ Add Tag"
        assert "Domain, Symptom, or Resolution" in dlg.add_tag_btn.toolTip()
        assert dlg.add_tag_bar.isVisible() is False

        # Open inline Add Tag bar
        dlg.add_tag_btn.click()
        qapp.processEvents()
        assert dlg.add_tag_bar.isVisible() is True

        # Blank validation
        dlg.add_tag_input.setText("   ")
        assert dlg._submit_custom_tag() is False
        assert dlg.add_tag_error_label.isVisible() is True
        assert "empty" in dlg.add_tag_error_label.text().lower()

        # Add one custom tag under each category: Domain, Symptom, Resolution
        custom_specs = [
            ("domain", "Zero Trust Gateway"),
            ("symptom", "Tunnel Flap"),
            ("resolution", "Flush DNS Cache"),
        ]
        added_slugs: dict[str, str] = {}
        for axis_key, label in custom_specs:
            if not dlg.add_tag_bar.isVisible():
                dlg.add_tag_btn.click()
            idx = dlg.add_tag_category.findData(axis_key)
            assert idx >= 0
            dlg.add_tag_category.setCurrentIndex(idx)
            dlg.add_tag_input.setText(f"  {label}  ")
            assert dlg._submit_custom_tag() is True
            assert dlg.add_tag_bar.isVisible() is False

            matching = [
                n for n in dlg.pill_selector._nodes
                if n.get("axis") == axis_key and n.get("label") == label
            ]
            assert len(matching) == 1
            slug = str(matching[0]["slug"])
            added_slugs[axis_key] = slug

            # Pill appears in matching category FlowLayout and is checked/selected
            btn = dlg.pill_selector.pill_buttons[slug]
            assert btn.isChecked() is True
            assert slug in dlg.selected_slugs()
            assert slug in dlg.pill_selector.delete_custom_buttons

            flow = dlg.pill_selector._axis_layouts[axis_key]
            flow_widgets = [flow.itemAt(i).widget() for i in range(flow.count())]
            assert dlg.pill_selector._pill_containers[slug] in flow_widgets

        # Case-insensitive duplicate validation within chosen category
        dlg.add_tag_btn.click()
        dlg.add_tag_category.setCurrentIndex(dlg.add_tag_category.findData("domain"))
        dlg.add_tag_input.setText("zero trust gateway")
        assert dlg._submit_custom_tag() is False
        assert dlg.add_tag_error_label.isVisible() is True
        assert "already exists" in dlg.add_tag_error_label.text().lower()

        # Esc cancels inline bar without rejecting dialog
        QTest.keyClick(dlg.add_tag_input, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dlg.add_tag_bar.isVisible() is False

        # Save assignments to SQLite
        saved = persist_taxonomy_assignments(conn, tid, dlg.selected_assignments(), replace_existing=True)
        saved_slugs = {str(r["slug"]) for r in saved}
        for slug in added_slugs.values():
            assert slug in saved_slugs
    finally:
        dlg.close()
        dlg.deleteLater()

    # Reload from fresh DatabaseManager (simulating app restart)
    db_mgr.close()
    db_mgr2 = DatabaseManager(db_path)
    init_database(db_mgr2)
    conn2 = db_mgr2.get_connection()
    repo2 = ScratchpadRepository(db_mgr2)
    img_service2 = ImageService(ImageRepository(db_mgr2))
    service2 = ScratchpadService(repo2, img_service2)
    page = HistorySearchPage(get_conn=lambda: conn2)
    page.scratchpad_service = service2
    try:
        nodes2 = list_taxonomy_nodes(conn2, active_only=True)
        by_slug2 = {str(n["slug"]): n for n in nodes2}
        for axis_key, slug in added_slugs.items():
            assert slug in by_slug2
            assert by_slug2[slug]["axis"] == axis_key
            assert by_slug2[slug]["is_custom"] is True

        saved2 = {str(r["slug"]) for r in get_ticket_taxonomy(conn2, tid)}
        for slug in added_slugs.values():
            assert slug in saved2

        # Filterable in HistorySearchPage under Domain, Symptom, and Resolution dropdowns
        page.refresh_and_focus()
        qapp.processEvents()
        assert page.domain_combo.findData(added_slugs["domain"]) >= 0
        assert page.symptom_combo.findData(added_slugs["symptom"]) >= 0
        assert page.resolution_combo.findData(added_slugs["resolution"]) >= 0

        page.domain_combo.setCurrentIndex(page.domain_combo.findData(added_slugs["domain"]))
        page._run_fresh_search()
        assert page.results_list.count() == 1

        # Re-open EditTicketTaxonomyDialog and delete one custom tag via quick delete button
        dlg2 = EditTicketTaxonomyDialog(
            ticket_id=tid,
            ticket_number="INC-5501",
            client_name="Northwind",
            title="Custom Tag Persistence Ticket",
            conn=conn2,
            scratchpad_service=service2,
        )
        try:
            del_slug = added_slugs["symptom"]
            assert del_slug in dlg2.pill_selector.delete_custom_buttons
            dlg2.pill_selector.delete_custom_buttons[del_slug].click()
            qapp.processEvents()
            assert del_slug not in dlg2.pill_selector.pill_buttons
            assert del_slug not in {str(n["slug"]) for n in list_taxonomy_nodes(conn2, active_only=True)}
        finally:
            dlg2.close()
            dlg2.deleteLater()
    finally:
        page.close()
        page.deleteLater()
        db_mgr2.close()
