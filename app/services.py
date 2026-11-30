"""Domain logic for lead creation, deduplication, and status transitions."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from app.db import LeadRepository
from app.schemas import LeadCreate, LeadRecord, LeadStatus, LeadUpdate

ALLOWED_STATUS_TRANSITIONS: dict[LeadStatus, set[LeadStatus]] = {
    LeadStatus.NEW: {LeadStatus.CONTACTED, LeadStatus.QUALIFIED, LeadStatus.CLOSED_LOST},
    LeadStatus.CONTACTED: {
        LeadStatus.QUALIFIED,
        LeadStatus.CLOSED_WON,
        LeadStatus.CLOSED_LOST,
    },
    LeadStatus.QUALIFIED: {LeadStatus.CLOSED_WON, LeadStatus.CLOSED_LOST},
    LeadStatus.CLOSED_WON: set(),
    LeadStatus.CLOSED_LOST: {LeadStatus.CONTACTED},
}


class LeadNotFoundError(Exception):
    """Raised when a requested lead ID does not exist."""


class InvalidStatusTransitionError(Exception):
    """Raised when a requested status transition violates the workflow rules."""


def _make_note(text: str, kind: str = "agent") -> dict[str, Any]:
    return {
        "text": text,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
    }


def create_or_merge_lead(
    repo: LeadRepository, payload: LeadCreate
) -> tuple[LeadRecord, bool]:
    """Create a new lead, or merge into an existing lead with the same phone number."""
    existing = repo.get_by_phone(payload.phone)
    if existing is None:
        notes = [_make_note(payload.notes, kind="agent")] if payload.notes else []
        created = repo.create(
            {
                "name": payload.name,
                "phone": payload.phone,
                "email": payload.email,
                "source": payload.source.value,
                "budget": payload.budget,
                "looking_for": payload.looking_for,
                "status": LeadStatus.NEW.value,
                "notes": notes,
            }
        )
        return created, False

    merged_notes = [n.model_dump(mode="json") for n in existing.notes]
    merged_notes.append(
        _make_note(
            f"Duplicate submission received from {payload.source.value}.",
            kind="system",
        )
    )
    if payload.notes:
        merged_notes.append(_make_note(payload.notes, kind="agent"))

    updates: dict[str, Any] = {"notes": merged_notes}
    if existing.email is None and payload.email is not None:
        updates["email"] = payload.email
    if existing.budget is None and payload.budget is not None:
        updates["budget"] = payload.budget
    if existing.looking_for is None and payload.looking_for is not None:
        updates["looking_for"] = payload.looking_for

    updated = repo.update(existing.id, updates)
    return updated, True


def update_lead(
    repo: LeadRepository, lead_id: UUID, payload: LeadUpdate
) -> LeadRecord:
    """Validate and apply status transitions and/or new agent notes."""
    existing = repo.get_by_id(lead_id)
    if existing is None:
        raise LeadNotFoundError(f"Lead '{lead_id}' not found.")

    updates: dict[str, Any] = {}

    if payload.status is not None and payload.status != existing.status:
        allowed = ALLOWED_STATUS_TRANSITIONS[existing.status]
        if payload.status not in allowed:
            allowed_list = sorted(s.value for s in allowed)
            raise InvalidStatusTransitionError(
                f"Cannot transition lead from '{existing.status.value}' to "
                f"'{payload.status.value}'. Allowed next statuses: {allowed_list or 'none (terminal state)'}."
            )
        updates["status"] = payload.status.value

    if payload.note is not None:
        notes = [n.model_dump(mode="json") for n in existing.notes]
        notes.append(_make_note(payload.note, kind="agent"))
        updates["notes"] = notes

    if not updates:
        return existing

    return repo.update(lead_id, updates)
