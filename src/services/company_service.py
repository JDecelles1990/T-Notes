"""Shared MSP Company Service bridging Edit Ticket Metadata, Company Directory, and M365 Launcher."""

from __future__ import annotations

import json
from typing import Any, Callable, Optional
from uuid import uuid4

from src.core.company_csv_importer import CsvImportPlan
from src.core.contacts_model import CompanyContact
from src.repositories.company_contact_repository import CompanyContactRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.services.m365_company_service import domain as validate_domain, guid as validate_guid, utc_now

METADATA_OVERVIEW_KEYS = (
    "licensing_summary",
    "defender_ca_notes",
    "authorized_approvers",
    "vip_users",
    "escalation_rules",
    "contact_name",
    "contact_email",
    "contact_phone",
)
METADATA_ENV_KEYS = (
    "ninja_org",
    "halopsa_id",
    "cipp_ref",
    "keeper_folder_ref",
    "vpn_info",
    "onprem_servers",
    "firewall_isp",
    "backup_platform",
)
ALL_METADATA_KEYS = METADATA_OVERVIEW_KEYS + METADATA_ENV_KEYS


class CompanyService:
    """Single source of truth for MSP company profiles persisted in m365_companies."""

    def __init__(
        self,
        repo: M365CompanyRepository,
        m365_directory: Optional[Any] = None,
        contact_repo: Optional[CompanyContactRepository] = None,
    ) -> None:
        self.repo = repo
        self.m365_directory = m365_directory
        self.contact_repo = contact_repo or CompanyContactRepository(repo.db)
        self._listeners: list[Callable[[], None]] = []

    def add_listener(self, callback: Callable[[], None]) -> None:
        """Registers a callback invoked whenever companies are created, updated, or deleted."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[], None]) -> None:
        """Unregisters a previously registered company change callback."""
        self._listeners = [cb for cb in self._listeners if cb is not callback]

    def notify_changed(self) -> None:
        """Notifies all registered listeners that the company list changed."""
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass

    def _sync_m365_directory(self) -> None:
        if self.m365_directory is not None and hasattr(self.m365_directory, "reload_from_repository"):
            self.m365_directory.reload_from_repository()

    def list_companies(
        self,
        search_query: str = "",
        *,
        vip_only: bool = False,
        m365_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Returns persisted companies sorted alphabetically (case-insensitive)."""
        return self.repo.list_companies(
            search_query=search_query,
            vip_only=vip_only,
            m365_only=m365_only,
        )

    def list_tickets_for_company(
        self,
        company_name: str,
        scratchpad_service: Any,
        *,
        company_id: str = "",
    ) -> dict[str, list[dict[str, Any]]]:
        """Returns active and archived tickets linked to company_id / company_name via ScratchpadService."""
        cleaned = (company_name or "").strip()
        cid = (company_id or "").strip()
        if (not cleaned and not cid) or scratchpad_service is None:
            return {"active": [], "archived": []}
        if hasattr(scratchpad_service, "get_tickets_for_company"):
            tickets = scratchpad_service.get_tickets_for_company(company_id=cid, client_name=cleaned)
        else:
            tickets = scratchpad_service.get_tickets_by_client(cleaned)
        active = [t for t in tickets if (t.get("status") or "active") != "archived"]
        archived = [t for t in tickets if (t.get("status") or "") == "archived"]
        return {"active": active, "archived": archived}

    def get_company(self, company_id: str) -> Optional[dict[str, Any]]:
        """Returns one company record by ID, or None if not found."""
        if not company_id:
            return None
        return self.repo.get_company(str(company_id))

    def get_company_by_name(self, name: str) -> Optional[dict[str, Any]]:
        """Returns one company record matching name case-insensitively, or None."""
        cleaned = (name or "").strip()
        if not cleaned:
            return None
        return self.repo.get_company_by_name(cleaned)

    def find_company_by_lookup_key(self, key_type: str, value: str) -> Optional[dict[str, Any]]:
        """Looks up a company profile by normalized ('tenant_id' | 'domain', value)."""
        cleaned = (value or "").strip().lower().rstrip(".")
        if not key_type or not cleaned:
            return None
        if key_type == "tenant_id":
            return self.repo.get_company_by_tenant_id(cleaned)
        if key_type == "domain":
            return self.repo.find_company_by_domain(cleaned)
        return None

    @staticmethod
    def _normalize_optional_m365(
        primary_domain: str,
        tenant_id: str,
        onmicrosoft_domain: str = "",
    ) -> tuple[str, str, str]:
        dom = (primary_domain or "").strip()
        tid = (tenant_id or "").strip()
        onms = (onmicrosoft_domain or "").strip()
        if dom:
            dom = validate_domain(dom)
        if tid:
            tid = validate_guid(tid)
        if onms:
            onms = validate_domain(onms)
        return dom, tid, onms

    @staticmethod
    def _merge_metadata(
        incoming: Optional[dict[str, Any]],
        *,
        existing: Optional[dict[str, Any]] = None,
        contact_name: str = "",
        contact_email: str = "",
        contact_phone: str = "",
    ) -> str:
        merged: dict[str, str] = {}
        if isinstance(existing, dict):
            for key in ALL_METADATA_KEYS:
                val = existing.get(key)
                if isinstance(val, str) and val.strip():
                    merged[key] = val.strip()
        if isinstance(incoming, dict):
            for key in ALL_METADATA_KEYS:
                if key in incoming:
                    val = str(incoming.get(key) or "").strip()
                    if val:
                        merged[key] = val
                    else:
                        merged.pop(key, None)
        for key, val in (
            ("contact_name", contact_name),
            ("contact_email", contact_email),
            ("contact_phone", contact_phone),
        ):
            clean_val = (val or "").strip()
            if clean_val:
                merged[key] = clean_val
            elif key in merged and incoming is None:
                merged.pop(key, None)
        return json.dumps(merged, ensure_ascii=False, sort_keys=True)

    def create_company(
        self,
        name: str,
        *,
        shortcode: str = "",
        language: str = "FR-CA",
        primary_domain: str = "",
        onmicrosoft_domain: str = "",
        tenant_id: str = "",
        identity_mode: str = "",
        contact_name: str = "",
        contact_email: str = "",
        contact_phone: str = "",
        notes: str = "",
        is_vip: bool = False,
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Validates and creates a new company profile (tenant/domain optional for ticket clients)."""
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Company name is required.")

        existing_name = self.repo.get_company_by_name(clean_name)
        if existing_name is not None:
            raise ValueError(f"A company named '{existing_name['display_name']}' already exists.")

        clean_domain, clean_tenant, clean_onms = self._normalize_optional_m365(
            primary_domain, tenant_id, onmicrosoft_domain
        )
        if clean_tenant:
            existing_tenant = self.repo.get_company_by_tenant_id(clean_tenant)
            if existing_tenant is not None:
                raise ValueError(
                    f"Tenant ID '{clean_tenant}' is already assigned to '{existing_tenant['display_name']}'."
                )

        c_name = (contact_name or (metadata or {}).get("contact_name", "") or "").strip()
        c_email = (contact_email or (metadata or {}).get("contact_email", "") or "").strip()
        c_phone = (contact_phone or (metadata or {}).get("contact_phone", "") or "").strip()
        meta_json = self._merge_metadata(
            metadata,
            contact_name=c_name,
            contact_email=c_email,
            contact_phone=c_phone,
        )

        now = utc_now()
        saved = self.repo.upsert_msp_company(
            {
                "company_id": str(uuid4()),
                "display_name": clean_name,
                "shortcode": (shortcode or "").strip(),
                "language": (language or "FR-CA").strip() or "FR-CA",
                "tenant_id": clean_tenant,
                "primary_domain": clean_domain,
                "onmicrosoft_domain": clean_onms,
                "identity_mode": (identity_mode or "").strip(),
                "preferred_cloud": "Global",
                "contact_name": c_name,
                "contact_email": c_email,
                "contact_phone": c_phone,
                "notes": (notes or "").strip(),
                "metadata_json": meta_json,
                "is_vip": bool(is_vip),
                "created_at": now,
                "updated_at": now,
            }
        )
        self._sync_m365_directory()
        self.notify_changed()
        return saved

    def update_company(
        self,
        company_id: str,
        *,
        name: Optional[str] = None,
        shortcode: Optional[str] = None,
        language: Optional[str] = None,
        primary_domain: Optional[str] = None,
        onmicrosoft_domain: Optional[str] = None,
        tenant_id: Optional[str] = None,
        identity_mode: Optional[str] = None,
        contact_name: Optional[str] = None,
        contact_email: Optional[str] = None,
        contact_phone: Optional[str] = None,
        notes: Optional[str] = None,
        is_vip: Optional[bool] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Updates an existing company profile while enforcing uniqueness invariants."""
        existing = self.repo.get_company(str(company_id))
        if existing is None:
            raise ValueError("Company profile not found.")

        new_name = (name if name is not None else existing["display_name"]).strip()
        if not new_name:
            raise ValueError("Company name is required.")

        dup_name = self.repo.get_company_by_name(new_name)
        if dup_name is not None and dup_name["company_id"] != existing["company_id"]:
            raise ValueError(f"A company named '{dup_name['display_name']}' already exists.")

        raw_domain = primary_domain if primary_domain is not None else existing["primary_domain"]
        raw_tenant = tenant_id if tenant_id is not None else existing["tenant_id"]
        raw_onms = onmicrosoft_domain if onmicrosoft_domain is not None else existing.get("onmicrosoft_domain", "")
        clean_domain, clean_tenant, clean_onms = self._normalize_optional_m365(
            raw_domain, raw_tenant, raw_onms
        )

        if clean_tenant:
            dup_tenant = self.repo.get_company_by_tenant_id(clean_tenant)
            if dup_tenant is not None and dup_tenant["company_id"] != existing["company_id"]:
                raise ValueError(
                    f"Tenant ID '{clean_tenant}' is already assigned to '{dup_tenant['display_name']}'."
                )

        c_name = (
            contact_name
            if contact_name is not None
            else (metadata["contact_name"] if isinstance(metadata, dict) and "contact_name" in metadata else existing["contact_name"])
        ).strip()
        c_email = (
            contact_email
            if contact_email is not None
            else (metadata["contact_email"] if isinstance(metadata, dict) and "contact_email" in metadata else existing["contact_email"])
        ).strip()
        c_phone = (
            contact_phone
            if contact_phone is not None
            else (metadata["contact_phone"] if isinstance(metadata, dict) and "contact_phone" in metadata else existing["contact_phone"])
        ).strip()

        meta_json = self._merge_metadata(
            metadata,
            existing=existing.get("metadata") or {},
            contact_name=c_name,
            contact_email=c_email,
            contact_phone=c_phone,
        )

        saved = self.repo.upsert_msp_company(
            {
                "company_id": existing["company_id"],
                "display_name": new_name,
                "shortcode": (shortcode if shortcode is not None else existing.get("shortcode", "")).strip(),
                "language": (language if language is not None else existing.get("language", "FR-CA")).strip() or "FR-CA",
                "tenant_id": clean_tenant,
                "primary_domain": clean_domain,
                "onmicrosoft_domain": clean_onms,
                "identity_mode": (identity_mode if identity_mode is not None else existing.get("identity_mode", "")).strip(),
                "preferred_cloud": existing.get("preferred_cloud", "Global"),
                "contact_name": c_name,
                "contact_email": c_email,
                "contact_phone": c_phone,
                "notes": (notes if notes is not None else existing["notes"]).strip(),
                "metadata_json": meta_json,
                "is_vip": bool(is_vip if is_vip is not None else existing["is_vip"]),
                "created_at": existing["created_at"],
                "updated_at": utc_now(),
            }
        )
        self._sync_m365_directory()
        self.notify_changed()
        return saved

    def delete_company(self, company_id: str) -> None:
        """Deletes a company profile safely without touching or deleting any tickets."""
        existing = self.repo.get_company(str(company_id))
        if existing is None:
            raise ValueError("Company profile not found.")
        self.repo.delete_company(existing["company_id"])
        self._sync_m365_directory()
        self.notify_changed()

    def list_company_contacts(self, company_id: str) -> list[CompanyContact]:
        """Returns all normalized multi-role contacts for a company ID."""
        if not company_id:
            return []
        return self.contact_repo.list_for_company(str(company_id))

    def list_contacts_by_company_name(self, client_name: str) -> list[CompanyContact]:
        """Returns all normalized multi-role contacts matching a company name."""
        comp = self.get_company_by_name(client_name)
        if comp is None:
            return []
        return self.contact_repo.list_for_company(str(comp["company_id"]))

    def get_company_contact(self, contact_id: int) -> Optional[CompanyContact]:
        """Retrieves one company contact record by ID."""
        return self.contact_repo.get_by_id(contact_id)

    def save_company_contact(self, contact: CompanyContact) -> CompanyContact:
        """Validates and persists a multi-role company contact, notifying listeners."""
        saved = self.contact_repo.upsert(contact)
        self.notify_changed()
        return saved

    def delete_company_contact(self, contact_id: int) -> bool:
        """Deletes a company contact while preserving ticket snapshots, notifying listeners."""
        deleted = self.contact_repo.delete(contact_id)
        if deleted:
            self.notify_changed()
        return deleted

    def apply_csv_import_plan(self, plan: CsvImportPlan) -> dict[str, int]:
        """Atomically applies a validated CsvImportPlan and broadcasts a single refresh signal."""
        skipped_count = len(plan.skipped_rows)
        if not plan.to_create and not plan.to_update:
            return {"created": 0, "updated": 0, "skipped": skipped_count}

        now = utc_now()
        batch_rows: list[dict[str, Any]] = []
        created_count = 0
        updated_count = 0

        for item in plan.to_create:
            clean_domain, clean_tenant, clean_onms = self._normalize_optional_m365(
                item.primary_domain,
                item.tenant_id,
                item.onmicrosoft_domain,
            )
            meta_json = self._merge_metadata(
                item.metadata,
                contact_name=item.contact_name,
                contact_email=item.contact_email,
                contact_phone=item.contact_phone,
            )
            batch_rows.append(
                {
                    "company_id": str(uuid4()),
                    "display_name": item.display_name.strip(),
                    "shortcode": item.shortcode.strip(),
                    "language": (item.language or "FR-CA").strip() or "FR-CA",
                    "tenant_id": clean_tenant,
                    "primary_domain": clean_domain,
                    "onmicrosoft_domain": clean_onms,
                    "identity_mode": item.identity_mode.strip(),
                    "preferred_cloud": "Global",
                    "contact_name": item.contact_name.strip(),
                    "contact_email": item.contact_email.strip(),
                    "contact_phone": item.contact_phone.strip(),
                    "notes": item.notes.strip(),
                    "metadata_json": meta_json,
                    "is_vip": bool(item.is_vip),
                    "created_at": now,
                    "updated_at": now,
                }
            )
            created_count += 1

        for upd in plan.to_update:
            existing = self.repo.get_company(upd.company_id)
            if existing is None:
                skipped_count += 1
                continue

            fu = upd.field_updates
            raw_domain = fu.get("primary_domain") if not existing.get("primary_domain") else existing.get("primary_domain", "")
            raw_tenant = fu.get("tenant_id") if not existing.get("tenant_id") else existing.get("tenant_id", "")
            raw_onms = (
                fu.get("onmicrosoft_domain")
                if not existing.get("onmicrosoft_domain")
                else existing.get("onmicrosoft_domain", "")
            )
            clean_domain, clean_tenant, clean_onms = self._normalize_optional_m365(
                str(raw_domain or ""),
                str(raw_tenant or ""),
                str(raw_onms or ""),
            )

            existing_meta = existing.get("metadata") or {}
            safe_meta_updates: dict[str, str] = {}
            for key, val in upd.metadata_updates.items():
                if key in ALL_METADATA_KEYS and not str(existing_meta.get(key) or "").strip():
                    safe_meta_updates[key] = str(val).strip()

            c_name = existing.get("contact_name", "") or str(fu.get("contact_name") or "")
            c_email = existing.get("contact_email", "") or str(fu.get("contact_email") or "")
            c_phone = existing.get("contact_phone", "") or str(fu.get("contact_phone") or "")
            meta_json = self._merge_metadata(
                safe_meta_updates,
                existing=existing_meta,
                contact_name=c_name,
                contact_email=c_email,
                contact_phone=c_phone,
            )

            batch_rows.append(
                {
                    "company_id": existing["company_id"],
                    "display_name": existing["display_name"],
                    "shortcode": existing.get("shortcode", "") or str(fu.get("shortcode") or ""),
                    "language": (existing.get("language", "") or str(fu.get("language") or "FR-CA")).strip() or "FR-CA",
                    "tenant_id": clean_tenant,
                    "primary_domain": clean_domain,
                    "onmicrosoft_domain": clean_onms,
                    "identity_mode": existing.get("identity_mode", "") or str(fu.get("identity_mode") or ""),
                    "preferred_cloud": existing.get("preferred_cloud", "Global"),
                    "contact_name": c_name.strip(),
                    "contact_email": c_email.strip(),
                    "contact_phone": c_phone.strip(),
                    "notes": existing.get("notes", "") or str(fu.get("notes") or ""),
                    "metadata_json": meta_json,
                    "is_vip": bool(existing.get("is_vip", False) or fu.get("is_vip", False)),
                    "created_at": existing["created_at"],
                    "updated_at": now,
                }
            )
            updated_count += 1

        if batch_rows:
            self.repo.batch_upsert_msp_companies(batch_rows)
            self._sync_m365_directory()
            self.notify_changed()

        return {
            "created": created_count,
            "updated": updated_count,
            "skipped": skipped_count,
        }
