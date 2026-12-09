"""HTTP routes of the assistant (Phase 4; architecture report section 5.5).

Every route is tenant-scoped (`/v1/tenants/{tenant_id}/assistant/...`):
SaaS-OS `require_permission` does authentication, tenant resolution (member
or the same 404), the per-tenant rate limit and RBAC. User sessions only: no
route accepts API keys in Phase 4. Turning AI on and off is the existing
consent route (`PUT /v1/tenants/{tenant_id}/consents/ai_assistant`), which
calls `assistant.consent`; no route here accepts AI settings input.

Work package B adds the status route; conversations and messages follow in
work package F.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from saas_os.api.context import RequestContext, RequestPrincipal
from saas_os.api.dependencies import require_permission
from saas_os.core.rbac import AuthorityNotAuthorizedError

from marocassist.assistant.consent import ai_status
from marocassist.permissions import ASSISTANT, READ

router = APIRouter(prefix="/v1/tenants/{tenant_id}/assistant", tags=["assistant"])

_read = require_permission(ASSISTANT, READ)


class AIStatusOut(BaseModel):
    """`state`: `on` (consent current and policy on), `off`,
    `consent_outdated` (an older consent text was accepted; the new one must
    be accepted again) or `unavailable` (the deployment offers no AI)."""

    state: Literal["on", "off", "consent_outdated", "unavailable"]
    consent_granted: bool
    consent_version: str


@router.get("/ai/status", response_model=AIStatusOut)
def get_ai_status(context: RequestContext = Depends(_read)) -> AIStatusOut:
    if context.principal is not RequestPrincipal.USER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
    try:
        current = ai_status(context.actor_id, context.tenant_id)
    except AuthorityNotAuthorizedError as exc:
        # Grant migration 0003 not applied to this tenant yet.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="ai_not_permitted"
        ) from exc
    return AIStatusOut(
        state=current.state,
        consent_granted=current.consent_granted,
        consent_version=current.consent_version,
    )
