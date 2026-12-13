"""Offline unit tests for TicketContextBuilder and TicketContext."""

from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import (
    TicketContextBuilder,
    TicketContextRequest,
)


def test_sanitizes_image_uris_and_task_links_and_remaps_selection():
    raw_text = (
        "Screenshot: image://local/123e4567-e89b-12d3-a456-426614174000.jpg\n"
        "task://toggle [ ] Check DNS\n"
        "task://toggle?id=2 [✔] Cleared Outlook cache\n"
        "L'utilisateur ne reçoit pas ses courriels."
    )
    selected = "L'utilisateur ne reçoit pas ses courriels."
    raw_start = raw_text.index(selected)
    raw_end = raw_start + len(selected)

    builder = TicketContextBuilder(TechToolsService)
    ctx = builder.build(
        TicketContextRequest(
            ticket_id="42",
            title="INC-1001 — Contoso — Mail sync",
            plain_text=raw_text,
            selection_text=selected,
            selection_start=raw_start,
            selection_end=raw_end,
            elapsed_seconds=905,
        )
    )

    assert "image://local/" not in ctx.clean_text
    assert "[image]" in ctx.clean_text
    assert "task://toggle" not in ctx.clean_text
    assert ctx.clean_text[ctx.selection_start : ctx.selection_end] == selected
    assert ctx.elapsed_minutes == 15
    assert ctx.checklist_done == ("Cleared Outlook cache",)
    assert ctx.checklist_open == ("Check DNS",)


def test_extracts_all_triage_pills_and_entities_verbatim():
    text = (
        "PASS FAIL WARN INFO RESOLVED BLOCKED WAITING P1 VIP PASS\n"
        "UPN: alice@contoso.com, bob@contoso.com\n"
        "GUID: 123e4567-e89b-12d3-a456-426614174000\n"
        "Host: 10.20.30.40\n"
        "Ref: INC-4821 and SR-9002\n"
        "URL: https://portal.azure.com/#view/diag\n"
    )
    ctx = TicketContextBuilder(TechToolsService).build(
        TicketContextRequest(
            ticket_id="77",
            title="INC-4821",
            plain_text=text,
        )
    )

    assert ctx.triage_pills == (
        "PASS",
        "FAIL",
        "WARN",
        "INFO",
        "RESOLVED",
        "BLOCKED",
        "WAITING",
        "P1",
        "VIP",
    )
    tokens = ctx.preserved_tokens()
    assert "alice@contoso.com" in tokens
    assert "123e4567-e89b-12d3-a456-426614174000" in tokens
    assert "10.20.30.40" in tokens
    assert "INC-4821" in tokens
    assert "SR-9002" in tokens
    assert "https://portal.azure.com/#view/diag" in tokens


def test_builder_works_without_tech_tools_service():
    ctx = TicketContextBuilder(None).build(
        TicketContextRequest(
            ticket_id="1",
            title="Offline check",
            plain_text="[x] Done step\n[ ] Open step",
        )
    )
    assert ctx.entities == {}
    assert ctx.preserved_tokens() == []
    assert ctx.checklist_done == ("Done step",)
    assert ctx.checklist_open == ("Open step",)


def test_to_translation_window_and_to_summary_block_respect_bounds():
    prefix = "X" * 3000
    target = "Mot de passe expiré."
    suffix = "Y" * 3000
    full_text = f"{prefix}{target}{suffix}"
    start = len(prefix)
    end = start + len(target)

    ctx = TicketContextBuilder(TechToolsService).build(
        TicketContextRequest(
            ticket_id="9",
            title="INC-999 — Auth",
            plain_text=full_text,
            selection_text=target,
            selection_start=start,
            selection_end=end,
            elapsed_seconds=1800,
            split_pane_title="KB-12",
            split_pane_text="image://local/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee Split ref",
            last_m365_summary="Get-MgUser: AccountEnabled=True",
        )
    )

    window = ctx.to_translation_window(radius=250)
    assert "[SELECTED TEXT]" in window
    assert "INC-999 — Auth" in window
    assert len(window) < 700

    digest = ctx.to_summary_block(max_body_chars=600)
    assert "Ticket Title: INC-999 — Auth" in digest
    assert "Billable Time: 30 min" in digest
    assert "...[truncated middle]..." in digest
    assert "Latest M365 Diagnostic:\nGet-MgUser: AccountEnabled=True" in digest
    assert "Reference Split Pane (KB-12):\n[image] Split ref" in digest
