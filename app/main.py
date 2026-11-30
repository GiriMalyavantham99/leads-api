"""FastAPI application entrypoint and route definitions."""

from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.auth import require_api_key
from app.db import LeadRepository, get_lead_repository
from app.schemas import (
    LeadCreate,
    LeadCreateResponse,
    LeadListResponse,
    LeadRecord,
    LeadSource,
    LeadStatus,
    LeadUpdate,
)
from app.services import (
    InvalidStatusTransitionError,
    LeadNotFoundError,
    create_or_merge_lead,
    update_lead,
)

app = FastAPI(
    title="Real Estate Leads API",
    version="1.0.0",
    description="REST API for capturing, deduplicating, and managing GTA real estate leads.",
)


def _error_payload(code: str, message: str, details: object = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


@app.exception_handler(HTTPException)
async def http_exception_handler(_, exc: HTTPException) -> JSONResponse:
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        422: "VALIDATION_ERROR",
    }
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(code_map.get(exc.status_code, "HTTP_ERROR"), str(exc.detail)),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content=_error_payload(
            "VALIDATION_ERROR",
            "Request validation failed.",
            jsonable_encoder(exc.errors()),
        ),
    )


@app.get("/api/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Public liveness endpoint."""
    return {"status": "ok"}


@app.post(
    "/api/leads",
    response_model=LeadCreateResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Leads"],
    dependencies=[Depends(require_api_key)],
)
def create_lead_endpoint(
    payload: LeadCreate,
    response: Response,
    repo: LeadRepository = Depends(get_lead_repository),
) -> LeadCreateResponse:
    """Create a new lead or merge into an existing lead with the same phone number."""
    lead, is_duplicate = create_or_merge_lead(repo, payload)
    if is_duplicate:
        response.status_code = status.HTTP_200_OK
    return LeadCreateResponse(lead=lead, duplicate=is_duplicate)


@app.get(
    "/api/leads",
    response_model=LeadListResponse,
    tags=["Leads"],
    dependencies=[Depends(require_api_key)],
)
def list_leads_endpoint(
    status_filter: LeadStatus | None = Query(default=None, alias="status"),
    source_filter: LeadSource | None = Query(default=None, alias="source"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    repo: LeadRepository = Depends(get_lead_repository),
) -> LeadListResponse:
    """List leads with optional status/source filtering and bounded pagination."""
    items, total = repo.list_leads(
        status=status_filter,
        source=source_filter,
        limit=limit,
        offset=offset,
    )
    return LeadListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@app.get(
    "/api/leads/{lead_id}",
    response_model=LeadRecord,
    tags=["Leads"],
    dependencies=[Depends(require_api_key)],
)
def get_lead_endpoint(
    lead_id: UUID,
    repo: LeadRepository = Depends(get_lead_repository),
) -> LeadRecord:
    """Fetch a single lead by UUID."""
    lead = repo.get_by_id(lead_id)
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead '{lead_id}' not found.",
        )
    return lead


@app.patch(
    "/api/leads/{lead_id}",
    response_model=LeadRecord,
    tags=["Leads"],
    dependencies=[Depends(require_api_key)],
)
def update_lead_endpoint(
    lead_id: UUID,
    payload: LeadUpdate,
    repo: LeadRepository = Depends(get_lead_repository),
) -> LeadRecord:
    """Update a lead's status and/or append an agent note."""
    try:
        return update_lead(repo, lead_id, payload)
    except LeadNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidStatusTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
