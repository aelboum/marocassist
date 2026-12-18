"""Turning the AI assistant on and off for a tenant (Phase 4, work package B;
architecture report section 5.6, ADR-0008).

The only product module that imports `saas_os.inference.settings` (AST test
in tests/test_unit.py). Every settings call uses the requesting user's own
caller (`UserCaller`; the owner role holds `ai.policy:manage`, decision
P4-D2) and fixed values: no route passes user input to these functions, so
the user cannot set anything the product does not offer (gap G-4).

Each settings function commits and audits on its own (`ai.policy.*` tenant
audit rows), so the order makes every failure fail closed:

- **Enable:** preferences, use-case grant, destination grants, policy on,
  then the consent row. Any failure turns the policy off again before the
  error is raised, so the policy is never left on without a consent.
- **Disable:** policy off first, then the consent row. If turning the policy
  off fails, the consent is not withdrawn and the request fails; the user
  can retry.
- **Every assistant request** (`ai_status`, and the message route in work
  package E) checks the consent and the policy together and turns a policy
  that is on without a current consent off (self-healing).

Destinations come from the operator's allow-list
(`MAROCASSIST_AI_DESTINATIONS`). SaaS-OS grants destinations per tenant and
per model (gap G-2, upstream U-12), so `reconcile_destinations` grants
allow-listed models the tenant lacks and disables granted models that left
the list, with the user's caller, on the user's own request.

Logs carry reason codes, provider keys and model ids only: never a user id,
a tenant id, consent text or question text.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Literal

from saas_os.core.authority import UserCaller
from saas_os.inference.settings import (
    AIConfigurationNotFoundError,
    AITenantPolicyError,
    TenantAIPolicyView,
    grant_destination,
    grant_use_case,
    read_tenant_ai_policy,
    set_tenant_ai_policy,
    set_tenant_ai_preferences,
)

from marocassist.accounts.profile import (
    AI_ASSISTANT_PURPOSE,
    AI_ASSISTANT_VERSION,
    check_consent_change,
    read_consents,
    set_consent,
)
from marocassist.assistant.gateway import USE_CASE_NAME
from marocassist.config import AIDestination, get_ai_settings

logger = logging.getLogger(__name__)

# Tenant data-handling requirements (decision P4-D3). SaaS-OS matches them
# against what the operator declared for each provider; a provider that
# declared nothing fails every requirement. SaaS-OS residency tags are
# lower case, so the design's "EU" is the tag `eu`.
ALLOWED_RESIDENCY: tuple[str, ...] = ("eu",)
MAX_RETENTION_DAYS = 30
EXCLUDE_TRAINING_USE = True
# Evidence is `none`; the question and history are `tenant_data`;
# `sensitive` is never granted (architecture report section 5.2).
CLASSIFICATIONS: tuple[str, ...] = ("none", "tenant_data")

AIState = Literal["on", "off", "consent_outdated", "unavailable"]


class AIUnavailableError(Exception):
    """No allow-listed destination could be granted to the tenant (none is
    configured, or SaaS-OS refused every one). Nothing is left on."""


@dataclass(frozen=True)
class AIStatus:
    state: AIState
    consent_granted: bool
    consent_version: str
    policy_enabled: bool


def _turn_policy_off(tenant_id: uuid.UUID, caller: UserCaller) -> None:
    """Best effort, used on a failure path: a second failure is logged and
    the original error is the one raised."""
    try:
        set_tenant_ai_policy(tenant_id, enabled=False, caller=caller)
    except Exception as exc:  # noqa: BLE001 -- never mask the original failure
        logger.error("assistant_ai_policy_off_failed", extra={"error_type": type(exc).__name__})


def _granted(policy: TenantAIPolicyView) -> set[AIDestination]:
    return {
        AIDestination(d.provider_key, d.model_id)
        for d in policy.destinations
        if d.use_case == USE_CASE_NAME and d.enabled
    }


def reconcile_destinations(tenant_id: uuid.UUID, caller: UserCaller) -> int:
    """Make the tenant's destination grants for the assistant equal the
    allow-list: grant what is missing, disable what left the list. Returns
    how many allow-listed destinations the tenant holds afterwards. A
    destination SaaS-OS refuses (not in the catalogue, or not eligible) is
    logged with its reason codes and skipped."""
    allowed = get_ai_settings().destinations
    granted = _granted(read_tenant_ai_policy(tenant_id, caller=caller))
    held = 0
    for destination in allowed:
        if destination in granted:
            held += 1
            continue
        try:
            grant_destination(
                tenant_id,
                use_case=USE_CASE_NAME,
                provider_key=destination.provider_key,
                model_id=destination.model_id,
                classifications=CLASSIFICATIONS,
                caller=caller,
            )
        except AITenantPolicyError as exc:
            logger.warning(
                "assistant_ai_destination_refused",
                extra={
                    "provider_key": destination.provider_key,
                    "model_id": destination.model_id,
                    "reason": exc.reason,
                    "blocked_by": list(exc.blocked_by),
                },
            )
            continue
        except AIConfigurationNotFoundError:
            logger.warning(
                "assistant_ai_destination_unknown",
                extra={"provider_key": destination.provider_key, "model_id": destination.model_id},
            )
            continue
        held += 1
    for destination in sorted(granted - set(allowed), key=lambda d: (d.provider_key, d.model_id)):
        grant_destination(
            tenant_id,
            use_case=USE_CASE_NAME,
            provider_key=destination.provider_key,
            model_id=destination.model_id,
            classifications=CLASSIFICATIONS,
            enabled=False,
            caller=caller,
        )
    return held


def enable_ai(user_id: uuid.UUID, tenant_id: uuid.UUID, *, version: str) -> None:
    """Grant the `ai_assistant` consent and turn AI on, in the fail-closed
    order. Raises `ConsentRefusedError` or `NotOnboardedError` before any
    change, `AIUnavailableError` when no destination can be granted, and any
    SaaS-OS error as is; in every failure case the policy is off."""
    check_consent_change(tenant_id, AI_ASSISTANT_PURPOSE, granted=True, version=version)
    if not get_ai_settings().destinations:
        raise AIUnavailableError
    caller = UserCaller(user_id)
    try:
        set_tenant_ai_preferences(
            tenant_id,
            allowed_residency=ALLOWED_RESIDENCY,
            max_retention_days=MAX_RETENTION_DAYS,
            exclude_training_use=EXCLUDE_TRAINING_USE,
            caller=caller,
        )
        grant_use_case(
            tenant_id, use_case=USE_CASE_NAME, classifications=CLASSIFICATIONS, caller=caller
        )
        if reconcile_destinations(tenant_id, caller) == 0:
            raise AIUnavailableError
        set_tenant_ai_policy(tenant_id, enabled=True, caller=caller)
        set_consent(user_id, tenant_id, AI_ASSISTANT_PURPOSE, granted=True, version=version)
    except BaseException:
        _turn_policy_off(tenant_id, caller)
        raise


def disable_ai(user_id: uuid.UUID, tenant_id: uuid.UUID, *, version: str) -> None:
    """Turn AI off, then withdraw the consent."""
    check_consent_change(tenant_id, AI_ASSISTANT_PURPOSE, granted=False, version=version)
    set_tenant_ai_policy(tenant_id, enabled=False, caller=UserCaller(user_id))
    set_consent(user_id, tenant_id, AI_ASSISTANT_PURPOSE, granted=False, version=version)


def ai_status(user_id: uuid.UUID, tenant_id: uuid.UUID) -> AIStatus:
    """The tenant's assistant state for the UI. Turns a policy that is on
    without a current consent off (self-healing)."""
    caller = UserCaller(user_id)
    row = next((c for c in read_consents(tenant_id) if c.purpose == AI_ASSISTANT_PURPOSE), None)
    granted = row is not None and row.granted
    current = granted and row is not None and row.version == AI_ASSISTANT_VERSION
    enabled = read_tenant_ai_policy(tenant_id, caller=caller).enabled
    if enabled and not current:
        logger.warning("assistant_ai_policy_without_consent_turned_off")
        set_tenant_ai_policy(tenant_id, enabled=False, caller=caller)
        enabled = False
    state: AIState
    if current and enabled:
        state = "on"
    elif not get_ai_settings().destinations:
        state = "unavailable"
    elif granted and not current:
        state = "consent_outdated"
    else:
        state = "off"
    return AIStatus(
        state=state,
        consent_granted=current,
        consent_version=AI_ASSISTANT_VERSION,
        policy_enabled=enabled,
    )


def ensure_ai_on(user_id: uuid.UUID, tenant_id: uuid.UUID) -> AIState:
    """Checked before every question: `ai_status` (which turns a policy
    that is on without a current consent off), then the destination grants
    reconciled with the allow-list (gap G-2). `unavailable` when no
    allow-listed destination is held afterwards."""
    state = ai_status(user_id, tenant_id).state
    if state != "on":
        return state
    if reconcile_destinations(tenant_id, UserCaller(user_id)) == 0:
        return "unavailable"
    return "on"
