"""HTTP routes of the knowledge module (Phase 3 WP D; search architecture
section 7).

Every route is tenant-scoped (`/v1/tenants/{tenant_id}/knowledge/...`)
although the knowledge is global: SaaS-OS `require_permission` then does
authentication, tenant resolution (member or the same 404), the per-tenant
rate limit and RBAC, so no parallel tenant-less authorisation path exists.
No route accepts API keys yet; the Copilot extension gets knowledge access
in Phase 4, if at all.

- Reads need `marocassist.knowledge:read` and write nothing.
- `POST /reports` needs `marocassist.knowledge:report` and a user session.

Privacy (security review section 4): search queries are neither stored nor
logged. Search is a `POST` with the query in the JSON body, never in the
URL: access logs, trace spans (`http.target`) and the edge log the URL with
its query string. This module never logs a query, and the response does not
echo it back. The other reads carry only ids and codes in their URLs.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from saas_os.api.context import RequestContext, RequestPrincipal
from saas_os.api.dependencies import require_permission
from saas_os.api.errors import not_found, service_unavailable

from marocassist.knowledge import catalogue, reports
from marocassist.knowledge.fts import SearchTimeout
from marocassist.permissions import KNOWLEDGE, READ, REPORT

router = APIRouter(prefix="/v1/tenants/{tenant_id}/knowledge", tags=["knowledge"])

_read = require_permission(KNOWLEDGE, READ)
_report = require_permission(KNOWLEDGE, REPORT)

Lang = Literal["nl", "fr", "ar", "en"]
Kind = Literal["procedure", "explanation", "faq"]
ITEM_ID = r"^[a-z0-9][a-z0-9.-]{1,79}$"
CONSULATE = r"^[a-z0-9-]{2,32}$"
FACT_KEY = r"^[a-z0-9_]+(\.[a-z0-9_]+)+$"
SERVICE = r"^[a-z0-9_]{2,40}$"
# The pipeline keeps the first 256 characters; longer input is refused
# rather than silently cut far from what the user typed.
MAX_QUERY_CHARS = 1000
RETRY_AFTER_SECONDS = 2

ConsulateParam = Annotated[str | None, Query(pattern=CONSULATE)]


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: str = Field(max_length=MAX_QUERY_CHARS)
    lang: Lang = "nl"
    consulate: str | None = Field(default=None, pattern=CONSULATE)
    kind: list[Kind] | None = Field(default=None, max_length=3)
    service: str | None = Field(default=None, pattern=SERVICE)


class ReportIn(BaseModel):
    # Free text is deliberately not accepted (it could hold personal data).
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(pattern=ITEM_ID)
    reason_code: reports.ReasonCode


class ReportOut(BaseModel):
    report_id: uuid.UUID
    created_at: datetime


def _timeout() -> HTTPException:
    return service_unavailable(RETRY_AFTER_SECONDS)


@router.post("/search", response_model=catalogue.SearchOut)
def search(body: SearchIn, _context: RequestContext = Depends(_read)) -> catalogue.SearchOut:
    """A read despite the method: nothing is written. POST keeps the query
    out of every URL and log line."""
    try:
        return catalogue.search(
            body.q,
            lang=body.lang,
            consulate=body.consulate,
            kinds=body.kind,
            service=body.service,
        )
    except SearchTimeout:
        raise _timeout() from None


@router.get("/items/{item_id}", response_model=catalogue.ItemOut)
def read_item(
    item_id: Annotated[str, Path(pattern=ITEM_ID)],
    lang: Lang | None = None,
    _context: RequestContext = Depends(_read),
) -> catalogue.ItemOut:
    try:
        return catalogue.get_item(item_id, lang=lang)
    except catalogue.ItemNotFoundError:
        raise not_found("item") from None
    except SearchTimeout:
        raise _timeout() from None


@router.get("/facts/{fact_key}", response_model=catalogue.FactOut)
def read_fact(
    fact_key: Annotated[str, Path(pattern=FACT_KEY, max_length=120)],
    consulate: ConsulateParam = None,
    _context: RequestContext = Depends(_read),
) -> catalogue.FactOut:
    try:
        fact = catalogue.get_fact(fact_key, consulate=consulate)
    except SearchTimeout:
        raise _timeout() from None
    if fact is None:
        raise not_found("fact")
    return fact


@router.get("/services", response_model=list[catalogue.ServiceOut])
def read_services(
    lang: Lang | None = None,
    _context: RequestContext = Depends(_read),
) -> list[catalogue.ServiceOut]:
    try:
        return catalogue.list_services(lang=lang)
    except SearchTimeout:
        raise _timeout() from None


@router.get("/services/{service_key}", response_model=catalogue.ServiceOut)
def read_service(
    service_key: Annotated[str, Path(pattern=SERVICE)],
    lang: Lang | None = None,
    _context: RequestContext = Depends(_read),
) -> catalogue.ServiceOut:
    try:
        service = catalogue.get_service(service_key, lang=lang)
    except SearchTimeout:
        raise _timeout() from None
    if service is None:
        raise not_found("service")
    return service


@router.get("/consulates", response_model=list[catalogue.ConsulateOut])
def read_consulates(
    lang: Lang | None = None,
    _context: RequestContext = Depends(_read),
) -> list[catalogue.ConsulateOut]:
    try:
        return catalogue.list_consulates(lang=lang)
    except SearchTimeout:
        raise _timeout() from None


@router.get("/consulates/{code}", response_model=catalogue.ConsulateOut)
def read_consulate(
    code: Annotated[str, Path(pattern=CONSULATE)],
    lang: Lang | None = None,
    _context: RequestContext = Depends(_read),
) -> catalogue.ConsulateOut:
    try:
        consulate = catalogue.get_consulate(code, lang=lang)
    except SearchTimeout:
        raise _timeout() from None
    if consulate is None:
        raise not_found("consulate")
    return consulate


@router.post("/reports", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
def create_report(
    body: ReportIn,
    response: Response,
    context: RequestContext = Depends(_report),
) -> ReportOut:
    if context.principal is not RequestPrincipal.USER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
    try:
        reportable = catalogue.item_is_reportable(body.item_id)
    except SearchTimeout:
        raise _timeout() from None
    if not reportable:
        raise not_found("item")
    result = reports.create_report(context.tenant_id, body.item_id, body.reason_code)
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return ReportOut(report_id=result.report_id, created_at=result.created_at)
