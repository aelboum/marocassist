"""Product configuration (non-secret tunables).

Secrets and connection strings (`DATABASE_URL`, `REDIS_URL`, OIDC, SMTP,
...) are never read here: SaaS-OS resolves them through its own secrets
provider. This module reads only MarocAssist's own non-secret settings from
the process environment and validates them at first use. An invalid value
is an error, never a silent default.
"""

from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass
from functools import lru_cache

# Copilot pairing credential lifetime (docs/phase-1/EXTENSION_AUTH.md).
# The ceiling is hard-coded so configuration can only shorten it.
_COPILOT_KEY_TTL_DEFAULT = 8 * 60 * 60
_COPILOT_KEY_TTL_MAX = 12 * 60 * 60
_COPILOT_KEY_TTL_MIN = 5 * 60
_COPILOT_MAX_DEVICES_DEFAULT = 3
_COPILOT_MAX_DEVICES_MAX = 10
# SaaS-OS keeps a revoked device as a disabled service account (it has no
# delete), so repeated pair/revoke cycles grow the tenant's identity list.
# Every pairing ever made counts; the tenant purge removes them all.
_COPILOT_MAX_DEVICE_HISTORY_DEFAULT = 50
_COPILOT_MAX_DEVICE_HISTORY_MAX = 500
# Product limit on assistant questions per tenant (architecture report 5.5),
# on top of the SaaS-OS limiter and the AI quota.
_ASSISTANT_PER_MINUTE_DEFAULT = 10
_ASSISTANT_PER_DAY_DEFAULT = 200


# Governed AI (Phase 4, architecture report G-2 and section 5.2). The alias
# and provider-key patterns are SaaS-OS's own (`saas_os` inference
# configuration at the pin), so a value accepted here is one SaaS-OS can
# hold; a model id is at most 200 printable ASCII characters there.
_AI_ALIAS_DEFAULT = "ma-chat"
_AI_ALIAS = re.compile(r"[a-z0-9][a-z0-9._-]{0,99}")
_AI_PROVIDER_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_AI_MODEL_ID = re.compile(r"[\x21-\x7e]{1,200}")
_AI_MAX_DESTINATIONS = 8


class ConfigurationError(ValueError):
    """A MarocAssist setting is present but invalid. The message names the
    variable, never its value."""


@dataclass(frozen=True)
class ProductSettings:
    copilot_key_ttl_seconds: int
    copilot_max_devices: int
    copilot_max_device_history: int
    assistant_per_minute: int = _ASSISTANT_PER_MINUTE_DEFAULT
    assistant_per_day: int = _ASSISTANT_PER_DAY_DEFAULT


def _int_setting(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ConfigurationError(f"{name} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True)
class AIDestination:
    """One provider model a tenant may be granted (SaaS-OS
    `grant_destination(provider_key, model_id)`)."""

    provider_key: str
    model_id: str


@dataclass(frozen=True)
class AISettings:
    alias: str
    destinations: tuple[AIDestination, ...]


def _ai_destinations(name: str) -> tuple[AIDestination, ...]:
    """`provider_key/model_id` entries separated by commas. The provider key
    never contains a slash, so the first slash separates the two; the model
    id may contain further slashes. Empty means no destination is allowed,
    so AI cannot be enabled for any tenant."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return ()
    destinations: list[AIDestination] = []
    for entry in raw.split(","):
        provider_key, slash, model_id = entry.strip().partition("/")
        if not slash or not _AI_PROVIDER_KEY.fullmatch(provider_key):
            raise ConfigurationError(f"{name} entries must be provider_key/model_id")
        if not _AI_MODEL_ID.fullmatch(model_id):
            raise ConfigurationError(f"{name} has an invalid model id")
        destination = AIDestination(provider_key, model_id)
        if destination in destinations:
            raise ConfigurationError(f"{name} lists a destination twice")
        destinations.append(destination)
    if len(destinations) > _AI_MAX_DESTINATIONS:
        raise ConfigurationError(f"{name} lists more than {_AI_MAX_DESTINATIONS} destinations")
    return tuple(destinations)


@lru_cache(maxsize=1)
def get_ai_settings() -> AISettings:
    """The alias every assistant request names (`MAROCASSIST_AI_ALIAS`) and
    the allow-list of destinations tenants are granted at consent and on
    reconcile (`MAROCASSIST_AI_DESTINATIONS`). Validated at app and worker
    start-up, so a bad value stops the process instead of failing later."""
    alias_name = "MAROCASSIST_AI_ALIAS"
    alias = os.environ.get(alias_name, "").strip() or _AI_ALIAS_DEFAULT
    if not _AI_ALIAS.fullmatch(alias):
        raise ConfigurationError(f"{alias_name} is not a valid alias")
    return AISettings(
        alias=alias,
        destinations=_ai_destinations("MAROCASSIST_AI_DESTINATIONS"),
    )


def editorial_tenant_id() -> uuid.UUID:
    """The editorial tenant that receives the publishing audit rows
    (decision P3-D10) and the daily editor review report. Read by the
    knowledge loader and the worker's review job; the API never reads it."""
    name = "MAROCASSIST_EDITORIAL_TENANT_ID"
    raw = os.environ.get(name, "").strip()
    if not raw:
        raise ConfigurationError(f"{name} is required to publish knowledge")
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a UUID") from exc


@lru_cache(maxsize=1)
def get_settings() -> ProductSettings:
    return ProductSettings(
        copilot_key_ttl_seconds=_int_setting(
            "MAROCASSIST_COPILOT_KEY_TTL_SECONDS",
            _COPILOT_KEY_TTL_DEFAULT,
            _COPILOT_KEY_TTL_MIN,
            _COPILOT_KEY_TTL_MAX,
        ),
        copilot_max_devices=_int_setting(
            "MAROCASSIST_COPILOT_MAX_DEVICES",
            _COPILOT_MAX_DEVICES_DEFAULT,
            1,
            _COPILOT_MAX_DEVICES_MAX,
        ),
        copilot_max_device_history=_int_setting(
            "MAROCASSIST_COPILOT_MAX_DEVICE_HISTORY",
            _COPILOT_MAX_DEVICE_HISTORY_DEFAULT,
            1,
            _COPILOT_MAX_DEVICE_HISTORY_MAX,
        ),
        assistant_per_minute=_int_setting(
            "MAROCASSIST_ASSISTANT_PER_MINUTE", _ASSISTANT_PER_MINUTE_DEFAULT, 1, 1000
        ),
        assistant_per_day=_int_setting(
            "MAROCASSIST_ASSISTANT_PER_DAY", _ASSISTANT_PER_DAY_DEFAULT, 1, 100_000
        ),
    )
