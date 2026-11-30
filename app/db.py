"""Database repository abstraction with Supabase and in-memory implementations."""

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Protocol
from uuid import UUID, uuid4

from fastapi import Depends
from supabase import Client, create_client

from app.config import Settings, get_settings
from app.schemas import LeadRecord, LeadSource, LeadStatus


class LeadRepository(Protocol):
    """Persistence interface for leads."""

    def get_by_id(self, lead_id: UUID) -> LeadRecord | None: ...
    def get_by_phone(self, phone: str) -> LeadRecord | None: ...
    def create(self, payload: dict[str, Any]) -> LeadRecord: ...
    def update(self, lead_id: UUID, fields: dict[str, Any]) -> LeadRecord: ...
    def list_leads(
        self,
        *,
        status: LeadStatus | None,
        source: LeadSource | None,
        limit: int,
        offset: int,
    ) -> tuple[list[LeadRecord], int]: ...


class SupabaseLeadRepository:
    """Supabase PostgREST repository for the public.leads table."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def get_by_id(self, lead_id: UUID) -> LeadRecord | None:
        res = (
            self._client.table("leads")
            .select("*")
            .eq("id", str(lead_id))
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return LeadRecord.model_validate(res.data[0])

    def get_by_phone(self, phone: str) -> LeadRecord | None:
        res = (
            self._client.table("leads")
            .select("*")
            .eq("phone", phone)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return LeadRecord.model_validate(res.data[0])

    def create(self, payload: dict[str, Any]) -> LeadRecord:
        res = self._client.table("leads").insert(payload).execute()
        return LeadRecord.model_validate(res.data[0])

    def update(self, lead_id: UUID, fields: dict[str, Any]) -> LeadRecord:
        res = (
            self._client.table("leads")
            .update(fields)
            .eq("id", str(lead_id))
            .execute()
        )
        return LeadRecord.model_validate(res.data[0])

    def list_leads(
        self,
        *,
        status: LeadStatus | None,
        source: LeadSource | None,
        limit: int,
        offset: int,
    ) -> tuple[list[LeadRecord], int]:
        query = self._client.table("leads").select("*", count="exact")
        if status is not None:
            query = query.eq("status", status.value)
        if source is not None:
            query = query.eq("source", source.value)

        res = (
            query.order("created_at", desc=True)
            .order("id", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        items = [LeadRecord.model_validate(row) for row in (res.data or [])]
        total = res.count if res.count is not None else len(items)
        return items, total


class InMemoryLeadRepository:
    """In-memory repository used by automated tests."""

    def __init__(self) -> None:
        self._rows: dict[UUID, dict[str, Any]] = {}

    def get_by_id(self, lead_id: UUID) -> LeadRecord | None:
        row = self._rows.get(lead_id)
        return LeadRecord.model_validate(row) if row else None

    def get_by_phone(self, phone: str) -> LeadRecord | None:
        for row in self._rows.values():
            if row["phone"] == phone:
                return LeadRecord.model_validate(row)
        return None

    def create(self, payload: dict[str, Any]) -> LeadRecord:
        now = datetime.now(timezone.utc)
        lead_id = uuid4()
        row = {
            "id": lead_id,
            "name": payload["name"],
            "phone": payload["phone"],
            "email": payload.get("email"),
            "source": payload["source"],
            "budget": payload.get("budget"),
            "looking_for": payload.get("looking_for"),
            "status": payload.get("status", LeadStatus.NEW.value),
            "notes": payload.get("notes", []),
            "created_at": now,
            "updated_at": now,
        }
        self._rows[lead_id] = row
        return LeadRecord.model_validate(row)

    def update(self, lead_id: UUID, fields: dict[str, Any]) -> LeadRecord:
        row = self._rows[lead_id]
        row.update(fields)
        row["updated_at"] = datetime.now(timezone.utc)
        return LeadRecord.model_validate(row)

    def list_leads(
        self,
        *,
        status: LeadStatus | None,
        source: LeadSource | None,
        limit: int,
        offset: int,
    ) -> tuple[list[LeadRecord], int]:
        filtered = [
            row
            for row in self._rows.values()
            if (status is None or row["status"] == status.value)
            and (source is None or row["source"] == source.value)
        ]
        filtered.sort(key=lambda r: (r["created_at"], str(r["id"])), reverse=True)
        total = len(filtered)
        page = filtered[offset : offset + limit]
        return [LeadRecord.model_validate(r) for r in page], total


@lru_cache
def _get_supabase_client(url: str, key: str) -> Client:
    return create_client(url, key)


def get_lead_repository(
    settings: Settings = Depends(get_settings),
) -> LeadRepository:
    """Dependency providing the Supabase repository in production."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured."
        )
    client = _get_supabase_client(
        settings.supabase_url, settings.supabase_service_role_key
    )
    return SupabaseLeadRepository(client)
