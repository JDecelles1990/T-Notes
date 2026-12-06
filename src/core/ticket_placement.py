"""Pure-Python 4-pane ticket placement and neighbor-anchored return registry."""

from dataclasses import dataclass
from typing import Optional

MAIN_LEFT = "main_left"
MAIN_SPLIT = "main_split"
DETACHED_LEFT = "detached_left"
DETACHED_SPLIT = "detached_split"
UNASSIGNED = "unassigned"

ALL_SLOTS = (MAIN_LEFT, MAIN_SPLIT, DETACHED_LEFT, DETACHED_SPLIT)
DETACHED_SLOTS = (DETACHED_LEFT, DETACHED_SPLIT)


@dataclass(frozen=True)
class TicketLocationEntry:
    """Snapshot row describing one non-archived ticket inside the 4-pane picker."""

    scratchpad_id: int
    title: str
    slot: str
    is_pane_active: bool
    is_dirty: bool


def _format_ticket_entry_title(ticket: dict) -> str:
    t_num = str(ticket.get("ticket_number", "") or "").strip()
    client = str(ticket.get("client_name", "") or "").strip()
    title = str(ticket.get("title", "") or "").strip()
    prefix = f"#{t_num}" if t_num and not t_num.startswith("#") else (t_num or f"#{ticket.get('id', '')}")
    detail = " / ".join(part for part in (client, title) if part)
    return f"{prefix} — {detail}" if detail else prefix


@dataclass(frozen=True)
class DetachmentOrigin:
    """Captures a ticket's original pane, index, and immediate neighbors on detachment."""

    scratchpad_id: int
    origin_pane: str
    origin_index: int
    left_neighbor_id: Optional[int]
    right_neighbor_id: Optional[int]


class TicketPlacementManager:
    """Enforces single-owner pane placement and computes neighbor-anchored dock targets."""

    def __init__(self) -> None:
        self._slots: dict[int, str] = {}
        self._origins: dict[int, DetachmentOrigin] = {}

    def set_slot(self, scratchpad_id: int, slot: str) -> None:
        """Assigns scratchpad_id to exactly one slot (single-owner invariant)."""
        if slot not in ALL_SLOTS:
            raise ValueError(f"Unsupported workspace slot: {slot!r}")
        self._slots[scratchpad_id] = slot

    def get_slot(self, scratchpad_id: int) -> Optional[str]:
        return self._slots.get(scratchpad_id)

    def get_origin(self, scratchpad_id: int) -> Optional[DetachmentOrigin]:
        return self._origins.get(scratchpad_id)

    def remove_ticket(self, scratchpad_id: int) -> None:
        """Removes tracking for closed, archived, or deleted tickets."""
        self._slots.pop(scratchpad_id, None)
        self._origins.pop(scratchpad_id, None)

    def record_detachment(
        self,
        scratchpad_id: int,
        origin_pane: str,
        ordered_pane_ids: list[int],
        target_slot: str = DETACHED_LEFT,
    ) -> DetachmentOrigin:
        """Records origin index and left/right neighbors before moving ticket to detached slot."""
        if origin_pane not in (MAIN_LEFT, MAIN_SPLIT):
            raise ValueError(f"Unsupported origin pane: {origin_pane!r}")
        if target_slot not in DETACHED_SLOTS:
            raise ValueError(f"Unsupported detached target slot: {target_slot!r}")

        if scratchpad_id in ordered_pane_ids:
            idx = ordered_pane_ids.index(scratchpad_id)
            left_neighbor_id = ordered_pane_ids[idx - 1] if idx > 0 else None
            right_neighbor_id = ordered_pane_ids[idx + 1] if idx + 1 < len(ordered_pane_ids) else None
        else:
            idx = len(ordered_pane_ids)
            left_neighbor_id = ordered_pane_ids[-1] if ordered_pane_ids else None
            right_neighbor_id = None

        origin = DetachmentOrigin(
            scratchpad_id=scratchpad_id,
            origin_pane=origin_pane,
            origin_index=idx,
            left_neighbor_id=left_neighbor_id,
            right_neighbor_id=right_neighbor_id,
        )
        self._origins[scratchpad_id] = origin
        self.set_slot(scratchpad_id, target_slot)
        return origin

    def resolve_return_target(
        self,
        scratchpad_id: int,
        current_main_left_ids: list[int],
        current_main_split_ids: list[int],
        is_split_open: bool,
    ) -> tuple[str, int]:
        """Resolves (target_pane, insert_index) using neighbor anchors with safe clamping.

        When a ticket originated in ``main_split`` and Split View is closed upon docking back,
        it docks cleanly into ``main_left`` rather than unexpectedly reopening Split View.
        """
        origin = self._origins.get(scratchpad_id)
        if origin is None:
            return MAIN_LEFT, len(current_main_left_ids)

        if origin.origin_pane == MAIN_SPLIT and is_split_open:
            target_pane = MAIN_SPLIT
            target_ids = current_main_split_ids
        else:
            target_pane = MAIN_LEFT
            target_ids = current_main_left_ids

        if origin.left_neighbor_id is not None and origin.left_neighbor_id in target_ids:
            return target_pane, target_ids.index(origin.left_neighbor_id) + 1
        if origin.right_neighbor_id is not None and origin.right_neighbor_id in target_ids:
            return target_pane, target_ids.index(origin.right_neighbor_id)
        clamped = max(0, min(origin.origin_index, len(target_ids)))
        return target_pane, clamped

    def record_dock(self, scratchpad_id: int, target_pane: str) -> None:
        """Marks ticket docked back into a main workspace pane and clears detachment origin."""
        if target_pane not in (MAIN_LEFT, MAIN_SPLIT):
            raise ValueError(f"Unsupported dock target pane: {target_pane!r}")
        self.set_slot(scratchpad_id, target_pane)
        self._origins.pop(scratchpad_id, None)

    @staticmethod
    def _is_archived_ticket(ticket: dict) -> bool:
        if str(ticket.get("status", "active")).lower() == "archived":
            return True
        if ticket.get("archived") in (1, True) or bool(ticket.get("is_archived")):
            return True
        return False

    @classmethod
    def build_four_pane_directory(
        cls,
        active_scratchpads: list[dict],
        main_left_ids: list[int],
        main_left_active_id: Optional[int],
        main_split_ids: list[int],
        main_split_active_id: Optional[int],
        main_split_open: bool,
        detached_left_ids: list[int],
        detached_left_active_id: Optional[int],
        detached_split_ids: list[int],
        detached_split_active_id: Optional[int],
        dirty_ids: set[int],
    ) -> dict[str, list[TicketLocationEntry]]:
        """Groups non-archived active tickets into ordered sections across all 4 workspace panes."""
        ticket_map: dict[int, dict] = {}
        for t in active_scratchpads:
            if cls._is_archived_ticket(t):
                continue
            tid = t.get("id")
            if tid is not None:
                ticket_map[int(tid)] = t

        def _make_section(ordered_ids: list[int], slot: str, active_id: Optional[int]) -> list[TicketLocationEntry]:
            entries: list[TicketLocationEntry] = []
            seen: set[int] = set()
            for sid in ordered_ids:
                if sid in seen or sid not in ticket_map:
                    continue
                seen.add(sid)
                entries.append(
                    TicketLocationEntry(
                        scratchpad_id=sid,
                        title=_format_ticket_entry_title(ticket_map[sid]),
                        slot=slot,
                        is_pane_active=(sid == active_id),
                        is_dirty=(sid in dirty_ids),
                    )
                )
            return entries

        main_left_entries = _make_section(main_left_ids, MAIN_LEFT, main_left_active_id)
        main_split_entries = (
            _make_section(main_split_ids, MAIN_SPLIT, main_split_active_id)
            if (main_split_open or bool(main_split_ids))
            else []
        )
        detached_left_entries = _make_section(detached_left_ids, DETACHED_LEFT, detached_left_active_id)
        detached_split_entries = _make_section(detached_split_ids, DETACHED_SPLIT, detached_split_active_id)

        assigned_ids = {
            e.scratchpad_id
            for section in (
                main_left_entries,
                main_split_entries,
                detached_left_entries,
                detached_split_entries,
            )
            for e in section
        }
        unassigned_entries = [
            TicketLocationEntry(
                scratchpad_id=sid,
                title=_format_ticket_entry_title(t),
                slot=UNASSIGNED,
                is_pane_active=False,
                is_dirty=(sid in dirty_ids),
            )
            for sid, t in ticket_map.items()
            if sid not in assigned_ids
        ]

        return {
            MAIN_LEFT: main_left_entries,
            MAIN_SPLIT: main_split_entries,
            DETACHED_LEFT: detached_left_entries,
            DETACHED_SPLIT: detached_split_entries,
            UNASSIGNED: unassigned_entries,
        }
