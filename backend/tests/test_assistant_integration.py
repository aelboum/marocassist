"""Phase 4 integration tests: assistant platform wiring (work package A).

Real PostgreSQL 16 and Redis 7, real SaaS-OS (see test_integration.py):
new tenants hold the assistant and AI permissions, and a tenant provisioned
before Phase 4 receives them through grant migration 0003, applied the way
an operator applies it (`apply_permission_grant_migrations`).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_integration import _new_user, _workspace

pytestmark = pytest.mark.integration

ISSUER = "http://zitadel.localhost:8081"
# A fixed identity, so a second run against the same database finds the
# operator the first run enrolled (an identical bootstrap changes nothing).
OPERATOR_SUBJECT = "test-platform-operator-phase-4"


@pytest.fixture(scope="module")
def app() -> FastAPI:
    from marocassist.migrate import migrate

    migrate()
    from marocassist.app import create_app

    return create_app()


@pytest.fixture(scope="module")
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _phase_4_pairs() -> tuple[tuple[str, str], ...]:
    from marocassist.permissions import OWNER_AI_PERMISSIONS, PHASE_4_PERMISSIONS

    return PHASE_4_PERMISSIONS + OWNER_AI_PERMISSIONS


def _owner_holds(tenant_id: uuid.UUID) -> set[tuple[str, str]]:
    from saas_os.core.rbac import get_permission, get_role_permission, list_roles

    from marocassist.permissions import OWNER_ROLE, ROLE_PERMISSIONS

    role = next(r for r in list_roles(tenant_id) if r.name == OWNER_ROLE)
    held: set[tuple[str, str]] = set()
    for resource, action in ROLE_PERMISSIONS[OWNER_ROLE]:
        permission = get_permission(resource, action)
        if permission is not None and get_role_permission(tenant_id, role.id, permission.id):
            held.add((resource, action))
    return held


def _make_pre_phase_4(tenant_id: uuid.UUID) -> None:
    """Remove the Phase 4 grants from the owner role, as a tenant provisioned
    before Phase 4 has them. Test set-up only: the database owner role,
    outside any product path."""
    from sqlalchemy import create_engine, text

    engine = create_engine(os.environ["MIGRATIONS_DATABASE_URL"])
    try:
        with engine.begin() as connection:
            for resource, action in _phase_4_pairs():
                connection.execute(
                    text(
                        "DELETE FROM core.role_permissions rp USING core.roles r, "
                        "core.permissions p WHERE rp.role_id = r.id AND rp.permission_id = p.id "
                        "AND r.tenant_id = :tenant AND r.name = 'owner' "
                        "AND p.resource = :resource AND p.action = :action"
                    ),
                    {"tenant": tenant_id, "resource": resource, "action": action},
                )
    finally:
        engine.dispose()


def _operator() -> uuid.UUID:
    from saas_os.core.authority.caller import SystemAuthority, SystemCaller
    from saas_os.core.platform_authority import (
        OperatorIdentity,
        PlatformPermission,
        bootstrap_platform_owner,
    )

    result = bootstrap_platform_owner(
        OperatorIdentity(issuer=ISSUER, subject=OPERATOR_SUBJECT),
        [PlatformPermission.AUTHORITY_MANAGE, PlatformPermission.PERMISSION_GRANT_APPLY],
        caller=SystemCaller(SystemAuthority.PLATFORM_BOOTSTRAP),
        reason="Integration test operator for permission grant migrations",
    )
    return result.user_id


def test_a_new_tenant_owner_holds_the_assistant_and_ai_permissions(client: TestClient) -> None:
    _user, headers = _new_user()
    tenant = uuid.UUID(_workspace(client, headers))

    held = _owner_holds(tenant)
    assert set(_phase_4_pairs()) <= held
    assert ("ai.budget", "manage") not in held
    assert ("ai.credential", "manage") not in held


def test_grant_migration_0003_upgrades_a_tenant_provisioned_before_phase_4(
    client: TestClient,
) -> None:
    from saas_os.core import audit_log
    from saas_os.core.authority.caller import UserCaller
    from saas_os.core.permission_grants import apply_permission_grant_migrations

    from marocassist.permissions import GRANT_NAMESPACE, PERMISSION_GRANT_MIGRATIONS

    _user, headers = _new_user()
    tenant = uuid.UUID(_workspace(client, headers))
    _make_pre_phase_4(tenant)
    assert not set(_phase_4_pairs()) & _owner_holds(tenant)

    operator = UserCaller(_operator())

    def run() -> object:
        return apply_permission_grant_migrations(
            PERMISSION_GRANT_MIGRATIONS,
            namespace=GRANT_NAMESPACE,
            caller=operator,
            reason="Phase 4 integration test",
            tenant_ids=[tenant],
            apply=True,
        )

    (result,) = run().tenants  # type: ignore[attr-defined]
    assert result.error is None
    assert result.migrations_applied == len(PERMISSION_GRANT_MIGRATIONS)
    assert result.grants_added == len(_phase_4_pairs())
    assert set(_phase_4_pairs()) <= _owner_holds(tenant)
    actions = [entry.action for entry in audit_log.list(tenant)]
    assert "permission_grant_migration.apply" in actions

    # A second run finds every migration in the tenant's ledger.
    (again,) = run().tenants  # type: ignore[attr-defined]
    assert again.migrations_already_applied == len(PERMISSION_GRANT_MIGRATIONS)
    assert again.grants_added == 0
