"""Pure-Python shared execution lock preventing concurrent live M365 PowerShell runs across windows."""

import threading
from typing import Optional

OWNER_MAIN = "main"
OWNER_DETACHED = "detached"

_OWNER_LABELS = {
    OWNER_MAIN: "Main T-Notes",
    OWNER_DETACHED: "Detached Window",
}


class M365ExecutionCoordinator:
    """Coordinates live M365 script runs across Main T-Notes and DetachedTicketWindow."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.active_owner: Optional[str] = None
        self.active_operation: Optional[str] = None
        self.is_synthetic: bool = False

    def try_acquire(
        self,
        owner: str,
        operation_name: str,
        *,
        is_synthetic: bool = False,
    ) -> tuple[bool, str]:
        """Attempts to acquire execution rights for ``owner``.

        Synthetic/offline runs are non-conflicting and never block or get blocked by a live run.
        Live runs require exclusive ownership until released.
        """
        if is_synthetic:
            return True, ""

        with self._lock:
            if self.active_owner is None or self.active_owner == owner:
                self.active_owner = owner
                self.active_operation = operation_name
                self.is_synthetic = False
                return True, ""

            holder_label = _OWNER_LABELS.get(self.active_owner, self.active_owner)
            op_info = f" ({self.active_operation})" if self.active_operation else ""
            msg = (
                f"A live M365 script{op_info} is currently running in {holder_label}. "
                "Wait for completion or run in Synthetic mode."
            )
            return False, msg

    def release(self, owner: str) -> None:
        """Releases the live execution lock if held by ``owner``."""
        with self._lock:
            if self.active_owner == owner:
                self.active_owner = None
                self.active_operation = None
                self.is_synthetic = False

    def force_release_owner(self, owner: str) -> None:
        """Unconditionally clears any lock held by ``owner`` during window teardown."""
        self.release(owner)
