"""Unit tests: no database, no Redis. The app is built but its lifespan
(which checks the database role) is not run."""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

BACKEND = Path(__file__).resolve().parents[1]
SRC = BACKEND / "src" / "marocassist"
PIN = "cdede956dd884fc816b234f1b546ce3b983b4efc"


# --- SaaS-OS pin -------------------------------------------------------------


def test_saas_os_is_pinned_to_the_exact_release_commit() -> None:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    deps = [d for d in project["project"]["dependencies"] if d.startswith("saas-os")]
    assert deps == [f"saas-os @ git+https://github.com/aelboum/saas-os@{PIN}"]
    assert re.fullmatch(r"[0-9a-f]{40}", deps[0].rsplit("@", 1)[1])


def test_lockfile_resolves_saas_os_to_the_same_commit() -> None:
    lock = (BACKEND / "uv.lock").read_text(encoding="utf-8")
    assert f"saas-os?rev={PIN}#{PIN}" in lock


def test_installed_saas_os_is_v0_15_0() -> None:
    from importlib.metadata import version

    assert version("saas-os") == "0.15.0"


# --- Architecture --------------------------------------------------------------


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def test_no_module_imports_the_saas_os_control_plane() -> None:
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if any(n.startswith("saas_os.control_plane") for n in _imports(p))
    ]
    assert offenders == []


def _inference_imports(path: Path) -> tuple[bool, bool]:
    """Whether `path` imports `saas_os.inference` other than its `settings`
    subpackage, and whether it imports `settings` (in either import form)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    inference = settings = False
    for node in ast.walk(tree):
        modules: list[tuple[str, list[str]]] = []
        if isinstance(node, ast.Import):
            modules = [(alias.name, []) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [(node.module, [alias.name for alias in node.names])]
        for module, names in modules:
            if module == "saas_os.inference.settings" or module.startswith(
                "saas_os.inference.settings."
            ):
                settings = True
            elif module == "saas_os.inference":
                if "settings" in names:
                    settings = True
                if any(name != "settings" for name in names) or not names:
                    inference = True
            elif module.startswith("saas_os.inference."):
                inference = True
    return inference, settings


# Phase 4 (architecture report section 5.1): only the gateway and the error
# mapping use governed inference; only the consent module changes tenant AI
# settings. `marocassist.permissions` needs neither: it names the AI
# permissions as plain pairs.
INFERENCE_IMPORTERS = frozenset({("assistant", "gateway.py"), ("assistant", "errors.py")})
SETTINGS_IMPORTERS = frozenset({("assistant", "consent.py")})


def test_only_the_gateway_and_errors_import_saas_os_inference() -> None:
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if _inference_imports(p)[0] and p.relative_to(SRC).parts not in INFERENCE_IMPORTERS
    ]
    assert offenders == []


def test_only_assistant_consent_imports_inference_settings() -> None:
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if _inference_imports(p)[1] and p.relative_to(SRC).parts not in SETTINGS_IMPORTERS
    ]
    assert offenders == []


def test_inference_import_check_sees_every_import_form(tmp_path: Path) -> None:
    cases = {
        "import saas_os.inference": (True, False),
        "from saas_os.inference import run_inference": (True, False),
        "from saas_os.inference import settings": (False, True),
        "from saas_os.inference.settings import grant_destination": (False, True),
        "import saas_os.inference.settings": (False, True),
        "from saas_os.inference import settings, UseCase": (True, True),
        "from saas_os.core.rbac import register_permission": (False, False),
    }
    for source, expected in cases.items():
        path = tmp_path / "case.py"
        path.write_text(source + "\n", encoding="utf-8")
        assert _inference_imports(path) == expected, source


# The publishing loader runs at deploy time under the migrations role; it is
# kept out of the running app by an import-linter contract (pyproject.toml).
SQLALCHEMY_EXCEPTIONS = frozenset({("knowledge", "loader.py"), ("knowledge", "fts.py")})


def test_only_migrations_import_sqlalchemy_or_psycopg() -> None:
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if "migrations" not in p.parts
        and p.relative_to(SRC).parts not in SQLALCHEMY_EXCEPTIONS
        and any(n.split(".")[0] in {"sqlalchemy", "psycopg"} for n in _imports(p))
    ]
    assert offenders == []


def test_fts_uses_only_sqlalchemy_func() -> None:
    """The one runtime SQLAlchemy exception (ADR-0007) may only call the
    knowledge SQL functions of migrations 0003 and 0004 through `sqlalchemy.func`: no
    other name, no plain import."""
    tree = ast.parse((SRC / "knowledge" / "fts.py").read_text(encoding="utf-8"))
    imported: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(
                (alias.name, "*") for alias in node.names if alias.name.startswith("sqlalchemy")
            )
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("sqlalchemy"):
            imported.extend((node.module or "", alias.name) for alias in node.names)
    assert imported == [("sqlalchemy", "func")]
    direct = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "func"
    }
    chained = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Attribute)
        and isinstance(node.value.value, ast.Name)
        and node.value.value.id == "func"
    }
    assert direct == {"marocassist"}
    assert chained == {
        "knowledge_search",
        "knowledge_search_fuzzy",
        "knowledge_expand_terms",
        "knowledge_items",
        "knowledge_facts",
        "knowledge_consulates",
        "knowledge_review_snapshot",
        "knowledge_services",
    }


def test_no_raw_sql_helpers_in_product_code() -> None:
    forbidden = re.compile(r"\b(text|literal_column|exec_driver_sql|TextClause)\s*\(")
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if "migrations" not in p.parts and forbidden.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


@pytest.fixture(scope="module")
def app() -> FastAPI:
    from marocassist.app import create_app

    return create_app()


def test_every_route_declares_a_saas_os_route_policy(app: FastAPI) -> None:
    from saas_os.api.route_policy import assert_route_policies

    policies = assert_route_policies(app, production=False)
    assert any("/v1/meta" in label for label in policies)


def test_product_routes_are_versioned(app: FastAPI) -> None:
    # FastAPI nests included routers; the OpenAPI document lists every path.
    platform = {"/healthz", "/readyz"}
    paths = list(app.openapi()["paths"])
    unversioned = [p for p in paths if not (p.startswith(("/v1/", "/auth/")) or p in platform)]
    assert "/v1/me/workspace" in paths
    assert unversioned == []


def test_only_the_copilot_session_route_accepts_api_keys(app: FastAPI) -> None:
    opt_in = re.compile(r"require_permission\([^)]*api_key=True")
    source = (SRC / "copilot" / "routes.py").read_text(encoding="utf-8")
    assert len(opt_in.findall(source)) == 1
    for other in (
        "accounts/routes.py",
        "privacy/routes.py",
        "knowledge/routes.py",
        "assistant/routes.py",
    ):
        assert "api_key=True" not in (SRC / other).read_text(encoding="utf-8")


# --- HTTP behaviour without services ---------------------------------------------


def test_meta_is_public_and_returns_constants_only(app: FastAPI) -> None:
    response = TestClient(app).get("/v1/meta")
    assert response.status_code == 200
    assert response.json() == {"product": "marocassist", "version": "0.1.0", "api_version": "v1"}
    assert response.headers.get("x-request-id")


def test_request_id_is_propagated(app: FastAPI) -> None:
    response = TestClient(app).get("/v1/meta", headers={"X-Request-ID": "test-correlation-1"})
    assert response.headers["x-request-id"] == "test-correlation-1"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/v1/me/workspace"),
        ("POST", "/v1/me/workspace"),
    ],
)
def test_authenticated_routes_refuse_missing_credentials(
    app: FastAPI, method: str, path: str
) -> None:
    response = TestClient(app).request(method, path)
    assert response.status_code == 401


_PUBLIC_PATHS = {"/healthz", "/readyz", "/v1/meta", "/auth/login", "/auth/callback"}


def test_every_product_route_refuses_missing_credentials(app: FastAPI) -> None:
    """401 matrix, generated from the OpenAPI document so a new route is
    covered without editing this test."""
    import uuid

    client = TestClient(app)
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path in _PUBLIC_PATHS or not path.startswith("/v1/"):
            continue
        concrete = path.replace("{tenant_id}", str(uuid.uuid4()))
        concrete = concrete.replace("{device_id}", str(uuid.uuid4()))
        concrete = concrete.replace("{purpose}", "product_emails")
        concrete = concrete.replace("{item_id}", "fixture.passport-renewal")
        concrete = concrete.replace("{fact_key}", "fee.passport_renewal.adult")
        concrete = concrete.replace("{code}", "nl-rotterdam")
        concrete = concrete.replace("{conversation_id}", str(uuid.uuid4()))
        for method in operations:
            response = client.request(method.upper(), concrete, json={})
            assert response.status_code == 401, (method, path, response.status_code)
            checked += 1
    assert checked >= 23


def _handler_app() -> FastAPI:
    from marocassist.errors import install_exception_handlers

    probe = FastAPI()
    install_exception_handlers(probe)

    class Body(BaseModel):
        locale: int

    @probe.post("/probe")
    def _probe(body: Body) -> dict[str, int]:
        return {"locale": body.locale}

    @probe.get("/refused")
    def _refused() -> None:
        from saas_os.core.rbac import AuthorityNotAuthorizedError

        raise AuthorityNotAuthorizedError("probe", None)

    @probe.get("/os-permission")
    def _os_permission() -> None:
        raise PermissionError("disk permission denied")

    @probe.get("/boom")
    def _boom() -> None:
        raise RuntimeError("secret-detail-must-not-leak")

    return probe


def test_validation_errors_do_not_echo_input() -> None:
    response = TestClient(_handler_app()).post("/probe", json={"locale": "PERSONAL-DATA-123"})
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_request"
    assert "PERSONAL-DATA-123" not in response.text


def test_core_authority_refusal_is_a_plain_403() -> None:
    client = TestClient(_handler_app(), raise_server_exceptions=False)
    response = client.get("/refused")
    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_os_permission_error_is_a_500_not_a_403() -> None:
    client = TestClient(_handler_app(), raise_server_exceptions=False)
    response = client.get("/os-permission")
    assert response.status_code == 500
    assert "disk" not in response.text


def test_unhandled_errors_return_a_fixed_body() -> None:
    client = TestClient(_handler_app(), raise_server_exceptions=False)
    response = client.get("/boom")
    assert response.status_code == 500
    assert response.json()["error"] == "internal_error"
    assert "secret-detail" not in response.text


# --- Configuration ---------------------------------------------------------------


def test_copilot_key_ttl_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    from marocassist import config

    config.get_settings.cache_clear()
    monkeypatch.setenv("MAROCASSIST_COPILOT_KEY_TTL_SECONDS", "999999")
    with pytest.raises(config.ConfigurationError, match="MAROCASSIST_COPILOT_KEY_TTL_SECONDS"):
        config.get_settings()
    monkeypatch.setenv("MAROCASSIST_COPILOT_KEY_TTL_SECONDS", "abc")
    with pytest.raises(config.ConfigurationError):
        config.get_settings()
    monkeypatch.setenv("MAROCASSIST_COPILOT_KEY_TTL_SECONDS", "600")
    config.get_settings.cache_clear()
    assert config.get_settings().copilot_key_ttl_seconds == 600
    config.get_settings.cache_clear()


def test_copilot_client_role_holds_only_copilot_use() -> None:
    from marocassist.permissions import COPILOT, COPILOT_CLIENT_ROLE, ROLE_PERMISSIONS, USE

    assert ROLE_PERMISSIONS[COPILOT_CLIENT_ROLE] == ((COPILOT, USE),)


def test_owner_role_holds_every_product_permission_but_not_device_use() -> None:
    from marocassist.permissions import (
        COPILOT,
        OWNER_ROLE,
        PRODUCT_PERMISSIONS,
        ROLE_PERMISSIONS,
        USE,
    )

    owner = set(ROLE_PERMISSIONS[OWNER_ROLE])
    assert set(PRODUCT_PERMISSIONS) - owner == set()
    assert (COPILOT, USE) in owner  # the owner may test the session route


def test_later_permissions_reach_existing_tenants_through_a_grant_migration() -> None:
    from saas_os.core.permission_grants import validate_permission_grant_migrations

    from marocassist.permissions import (
        GRANT_NAMESPACE,
        OWNER_AI_PERMISSIONS,
        OWNER_ROLE,
        PERMISSION_GRANT_MIGRATIONS,
        PHASE_2_PERMISSIONS,
        PHASE_3_PERMISSIONS,
        PHASE_4_PERMISSIONS,
    )

    validate_permission_grant_migrations(PERMISSION_GRANT_MIGRATIONS, namespace=GRANT_NAMESPACE)
    granted = {
        permission
        for migration in PERMISSION_GRANT_MIGRATIONS
        if migration.role_name == OWNER_ROLE
        for permission in migration.permissions
    }
    later = (
        set(PHASE_2_PERMISSIONS)
        | set(PHASE_3_PERMISSIONS)
        | set(PHASE_4_PERMISSIONS)
        | set(OWNER_AI_PERMISSIONS)
    )
    assert later <= granted
    # Applied migrations are never edited (append-only).
    assert [m.id for m in PERMISSION_GRANT_MIGRATIONS] == [
        "0001_owner_profile_consent_account",
        "0002_owner_knowledge",
        "0003_owner_assistant",
    ]


def test_owner_ai_permissions_are_the_p4_d2_subset_of_saas_os_ai_permissions() -> None:
    from saas_os.inference import AI_PERMISSIONS

    from marocassist.permissions import OWNER_AI_PERMISSIONS, OWNER_ROLE, ROLE_PERMISSIONS

    assert set(OWNER_AI_PERMISSIONS) <= set(AI_PERMISSIONS)
    assert set(OWNER_AI_PERMISSIONS) == {
        ("ai.inference", "run"),
        ("ai.policy", "read"),
        ("ai.policy", "manage"),
        ("ai.usage", "read"),
    }
    owner = set(ROLE_PERMISSIONS[OWNER_ROLE])
    assert set(OWNER_AI_PERMISSIONS) <= owner
    # No product feature needs these; a budget or credential change stays
    # with the operator.
    assert ("ai.budget", "manage") not in owner
    assert ("ai.credential", "manage") not in owner


def test_copilot_client_role_holds_no_ai_permission() -> None:
    from marocassist.permissions import COPILOT_CLIENT_ROLE, ROLE_PERMISSIONS

    assert not any(r.startswith("ai.") for r, _ in ROLE_PERMISSIONS[COPILOT_CLIENT_ROLE])


# --- Assistant platform wiring (Phase 4, WP A) ------------------------------------


def test_assistant_use_case_matches_the_design() -> None:
    from marocassist.assistant.gateway import ASSISTANT_USE_CASE, USE_CASE_NAME

    assert USE_CASE_NAME == "marocassist.assistant.answer"
    assert ASSISTANT_USE_CASE.name == USE_CASE_NAME
    assert ASSISTANT_USE_CASE.max_classification == "tenant_data"
    assert ASSISTANT_USE_CASE.part_kinds == frozenset({"text"})
    assert ASSISTANT_USE_CASE.max_parts == 32
    assert ASSISTANT_USE_CASE.max_input_bytes == 48_000
    assert ASSISTANT_USE_CASE.required_capabilities == frozenset()


def test_assistant_use_case_registration_is_idempotent_and_exclusive() -> None:
    from saas_os.inference import UseCase, UseCaseRegistrationError, register_use_case

    from marocassist.assistant.gateway import USE_CASE_NAME, register_assistant_use_case

    register_assistant_use_case()
    register_assistant_use_case()  # identical: a no-op
    with pytest.raises(UseCaseRegistrationError):
        register_use_case(UseCase(name=USE_CASE_NAME, max_classification="sensitive"))


def test_create_app_registers_the_assistant_use_case() -> None:
    from saas_os.inference import UseCase, UseCaseRegistrationError, register_use_case

    from marocassist.app import create_app
    from marocassist.assistant.gateway import USE_CASE_NAME

    create_app()
    with pytest.raises(UseCaseRegistrationError):
        register_use_case(UseCase(name=USE_CASE_NAME, max_classification="none"))


def test_ai_settings_default_to_the_ma_chat_alias_and_no_destination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from marocassist import config

    monkeypatch.delenv("MAROCASSIST_AI_ALIAS", raising=False)
    monkeypatch.delenv("MAROCASSIST_AI_DESTINATIONS", raising=False)
    config.get_ai_settings.cache_clear()
    try:
        settings = config.get_ai_settings()
        assert settings.alias == "ma-chat"
        assert settings.destinations == ()
    finally:
        config.get_ai_settings.cache_clear()


def test_ai_destinations_are_parsed_on_the_first_slash(monkeypatch: pytest.MonkeyPatch) -> None:
    from marocassist import config

    monkeypatch.setenv("MAROCASSIST_AI_ALIAS", "ma-chat.eu")
    monkeypatch.setenv(
        "MAROCASSIST_AI_DESTINATIONS", " acme/acme-chat-1 , eu_host/org/model:2024-11 "
    )
    config.get_ai_settings.cache_clear()
    try:
        settings = config.get_ai_settings()
        assert settings.alias == "ma-chat.eu"
        assert settings.destinations == (
            config.AIDestination("acme", "acme-chat-1"),
            config.AIDestination("eu_host", "org/model:2024-11"),
        )
    finally:
        config.get_ai_settings.cache_clear()


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("MAROCASSIST_AI_ALIAS", "Ma Chat"),
        ("MAROCASSIST_AI_ALIAS", "-chat"),
        ("MAROCASSIST_AI_DESTINATIONS", "acme"),
        ("MAROCASSIST_AI_DESTINATIONS", "Acme/model"),
        ("MAROCASSIST_AI_DESTINATIONS", "acme/"),
        ("MAROCASSIST_AI_DESTINATIONS", "acme/model one"),
        ("MAROCASSIST_AI_DESTINATIONS", "acme/m1,acme/m1"),
        ("MAROCASSIST_AI_DESTINATIONS", "acme/m1,"),
        ("MAROCASSIST_AI_DESTINATIONS", "acme/" + "m" * 201),
        ("MAROCASSIST_AI_DESTINATIONS", ",".join(f"acme/m{i}" for i in range(9))),
    ],
)
def test_invalid_ai_settings_are_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    from marocassist import config

    monkeypatch.delenv("MAROCASSIST_AI_ALIAS", raising=False)
    monkeypatch.delenv("MAROCASSIST_AI_DESTINATIONS", raising=False)
    monkeypatch.setenv(variable, value)
    config.get_ai_settings.cache_clear()
    try:
        with pytest.raises(config.ConfigurationError, match=variable) as raised:
            config.get_ai_settings()
        assert value.strip() not in str(raised.value) or not value.strip()
    finally:
        config.get_ai_settings.cache_clear()


def test_personal_tenant_name_is_stable_and_opaque() -> None:
    import uuid

    from marocassist.accounts.provisioning import personal_tenant_name

    user = uuid.uuid4()
    name = personal_tenant_name(user)
    assert name == personal_tenant_name(user)
    assert name != personal_tenant_name(uuid.uuid4())
    assert str(user) not in name
    assert re.fullmatch(r"personal-[0-9a-f]{32}", name)


def test_phase_2_migration_enables_forced_rls_and_minimal_grants() -> None:
    migration = (SRC / "migrations" / "versions" / "0002_profile_consents.py").read_text(
        encoding="utf-8"
    )
    assert '("profiles", "consents", "deletion_requests")' in migration
    assert "tenant_rls_statements(table" in migration
    assert "GRANT ALL" not in migration.upper()
    assert "INSERT, DELETE ON {_SCHEMA}.deletion_requests" in migration
    assert "UPDATE, DELETE ON {_SCHEMA}.deletion_requests" not in migration


def test_audit_metadata_of_product_actions_holds_no_personal_values() -> None:
    """Profile changes audit field names only, never the new values."""
    source = (SRC / "accounts" / "profile.py").read_text(encoding="utf-8")
    assert 'metadata={"fields": changed}' in source
    assert "display_name" not in source.split("def _audit", 1)[1].split("def ", 1)[0]


def test_migration_enables_forced_rls_on_tenant_tables() -> None:
    migration = (SRC / "migrations" / "versions" / "0001_accounts.py").read_text(encoding="utf-8")
    assert 'tenant_rls_statements("workspace_settings"' in migration
    assert "GRANT ALL" not in migration.upper()
    assert "UPDATE ON {_SCHEMA}.personal_workspaces" not in migration


# --- API contract (packages/contracts/openapi.json) ------------------------------------

CONTRACT = BACKEND.parent / "packages" / "contracts" / "openapi.json"


def _current_contract(app: FastAPI) -> str:
    import json

    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def test_openapi_contract_is_up_to_date(app: FastAPI) -> None:
    """The committed contract must match the running app. Regenerate with
    `uv run python -m tests.export_openapi` after an intended API change."""
    assert CONTRACT.read_text(encoding="utf-8") == _current_contract(app)


def test_provisioning_waits_for_a_free_slot_and_then_gives_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S-8: concurrent provisionings are bounded, so they cannot hold every
    pooled connection; a request that finds no slot fails fast (503)."""
    import uuid

    from marocassist.accounts import provisioning

    monkeypatch.setattr(provisioning, "get_personal_tenant_id", lambda _user: None)
    monkeypatch.setattr(provisioning, "_PROVISIONING_WAIT_SECONDS", 0.05)
    held = [
        provisioning._provisioning_slots.acquire(blocking=False)
        for _ in range(provisioning.MAX_CONCURRENT_PROVISIONINGS)
    ]
    assert all(held)
    try:
        with pytest.raises(provisioning.ProvisioningBusyError):
            provisioning.ensure_personal_workspace(uuid.uuid4())
    finally:
        for _ in held:
            provisioning._provisioning_slots.release()
