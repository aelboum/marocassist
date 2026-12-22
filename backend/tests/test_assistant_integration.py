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

from ai_platform import platform_operator
from assistant_fake import FakeGateway
from test_integration import _new_user, _workspace

pytestmark = pytest.mark.integration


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

    operator = UserCaller(platform_operator())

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


# --- Work package B: AI consent and enablement ----------------------------------------
#
# Against the real SaaS-OS settings and the real `run_inference`: AI must be
# off until the user consents, and off again after withdrawal or after any
# failure part way through turning it on.

AI_VERSION = "2026-12-draft"


@pytest.fixture
def ai_allowed(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, tuple[str, ...]]]:
    """The test catalogue exists and its first model is allow-listed."""
    from ai_platform import ai_catalogue
    from marocassist import config

    provider, models = ai_catalogue()
    monkeypatch.setenv("MAROCASSIST_AI_DESTINATIONS", f"{provider}/{models[0]}")
    config.get_ai_settings.cache_clear()
    yield provider, models
    config.get_ai_settings.cache_clear()


def _onboarded(client: TestClient) -> tuple[uuid.UUID, uuid.UUID, dict[str, str]]:
    from test_accounts_integration import _onboarded_user

    user_id, tenant, headers = _onboarded_user(client)
    return user_id, uuid.UUID(tenant), headers


def _policy(user_id: uuid.UUID, tenant_id: uuid.UUID) -> object:
    from saas_os.core.authority.caller import UserCaller
    from saas_os.inference.settings import read_tenant_ai_policy

    return read_tenant_ai_policy(tenant_id, caller=UserCaller(user_id))


def _ai_consent(client: TestClient, tenant: uuid.UUID, headers: dict[str, str], granted: bool):  # type: ignore[no-untyped-def]
    return client.put(
        f"/v1/tenants/{tenant}/consents/ai_assistant",
        json={"granted": granted, "version": AI_VERSION},
        headers=headers,
    )


def _status(client: TestClient, tenant: uuid.UUID, headers: dict[str, str]) -> dict[str, object]:
    response = client.get(f"/v1/tenants/{tenant}/assistant/ai/status", headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def _real_inference(user_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """One real `run_inference` call with a harmless synthetic question. It
    must be refused before any provider is reached."""
    import asyncio

    from saas_os.core.authority.caller import UserCaller
    from saas_os.inference import ContentPart, InferenceRequest, Message, run_inference

    from marocassist.assistant.gateway import USE_CASE_NAME

    request = InferenceRequest(
        alias="ma-chat",
        use_case=USE_CASE_NAME,
        messages=(Message("user", (ContentPart("text", "tenant_data", text="Synthetic test"),)),),
        max_output_tokens=16,
    )
    asyncio.run(run_inference(UserCaller(user_id), tenant_id=tenant_id, request=request))


def _actions(tenant_id: uuid.UUID) -> list[str]:
    from saas_os.core import audit_log

    return [entry.action for entry in audit_log.list(tenant_id)]


def test_ai_is_off_until_consent_and_real_inference_refuses(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    from saas_os.inference import InferencePolicyDeniedError

    user_id, tenant, headers = _onboarded(client)
    assert _status(client, tenant, headers) == {
        "state": "off",
        "consent_granted": False,
        "consent_version": AI_VERSION,
    }
    with pytest.raises(InferencePolicyDeniedError):
        _real_inference(user_id, tenant)


def test_consent_turns_ai_on_in_order_and_withdrawal_turns_it_off(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    from saas_os.inference import InferencePolicyDeniedError

    provider, models = ai_allowed
    user_id, tenant, headers = _onboarded(client)

    response = _ai_consent(client, tenant, headers, True)
    assert response.status_code == 200, response.text
    assert _status(client, tenant, headers)["state"] == "on"
    policy = _policy(user_id, tenant)
    assert policy.enabled  # type: ignore[attr-defined]
    assert policy.preferences.allowed_residency == ("eu",)  # type: ignore[attr-defined]
    assert policy.preferences.max_retention_days == 30  # type: ignore[attr-defined]
    assert policy.preferences.exclude_training_use  # type: ignore[attr-defined]
    granted = {
        (d.provider_key, d.model_id, d.classifications)
        for d in policy.destinations  # type: ignore[attr-defined]
        if d.enabled
    }
    assert granted == {(provider, models[0], ("none", "tenant_data"))}
    actions = _actions(tenant)
    ai_rows = [a for a in actions if a.startswith("ai.policy.")]
    assert ai_rows, actions
    # The consent row is written after every AI settings change.
    grant = max(i for i, a in enumerate(actions) if a == "marocassist.consent.grant")
    assert grant > max(i for i, a in enumerate(actions) if a.startswith("ai.policy."))

    response = _ai_consent(client, tenant, headers, False)
    assert response.status_code == 200, response.text
    assert _status(client, tenant, headers)["state"] == "off"
    assert not _policy(user_id, tenant).enabled  # type: ignore[attr-defined]
    assert "marocassist.consent.withdraw" in _actions(tenant)
    with pytest.raises(InferencePolicyDeniedError):
        _real_inference(user_id, tenant)


@pytest.mark.parametrize(
    "step",
    [
        "set_tenant_ai_preferences",
        "grant_use_case",
        "grant_destination",
        "set_tenant_ai_policy",
        "set_consent",
    ],
)
def test_a_failure_at_any_step_leaves_ai_off_and_no_consent(
    client: TestClient,
    ai_allowed: tuple[str, tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    from marocassist.accounts.profile import read_consents
    from marocassist.assistant import consent

    user_id, tenant, _headers = _onboarded(client)
    real = getattr(consent, step)

    def failing(*args: object, **kwargs: object) -> object:
        # Turning the policy off on the failure path must still work.
        if step == "set_tenant_ai_policy" and kwargs.get("enabled") is False:
            return real(*args, **kwargs)
        raise RuntimeError(f"forced failure in {step}")

    monkeypatch.setattr(consent, step, failing)
    with pytest.raises(RuntimeError, match="forced failure"):
        consent.enable_ai(user_id, tenant, version=AI_VERSION)
    monkeypatch.setattr(consent, step, real)

    assert not _policy(user_id, tenant).enabled  # type: ignore[attr-defined]
    assert not any(c.purpose == "ai_assistant" and c.granted for c in read_consents(tenant))


def test_no_allow_listed_destination_refuses_and_changes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from marocassist import config

    monkeypatch.setenv("MAROCASSIST_AI_DESTINATIONS", "")
    config.get_ai_settings.cache_clear()
    try:
        user_id, tenant, headers = _onboarded(client)
        before = [a for a in _actions(tenant) if a.startswith("ai.policy.")]
        response = _ai_consent(client, tenant, headers, True)
        assert response.status_code == 409
        assert response.json()["detail"] == "ai_unavailable"
        assert [a for a in _actions(tenant) if a.startswith("ai.policy.")] == before
        assert _status(client, tenant, headers)["state"] == "unavailable"
    finally:
        config.get_ai_settings.cache_clear()


def test_an_allow_listed_model_missing_from_the_catalogue_is_refused(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from marocassist import config

    monkeypatch.setenv("MAROCASSIST_AI_DESTINATIONS", "ma-test/not-in-the-catalogue")
    config.get_ai_settings.cache_clear()
    user_id, tenant, headers = _onboarded(client)
    response = _ai_consent(client, tenant, headers, True)
    assert response.status_code == 409
    assert response.json()["detail"] == "ai_unavailable"
    assert not _policy(user_id, tenant).enabled  # type: ignore[attr-defined]


def test_a_stale_consent_version_is_refused_before_any_ai_change(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    _user, tenant, headers = _onboarded(client)
    response = client.put(
        f"/v1/tenants/{tenant}/consents/ai_assistant",
        json={"granted": True, "version": "2026-11-draft"},
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "consent_refused"
    assert not [a for a in _actions(tenant) if a.startswith("ai.policy.")]


def test_a_policy_on_without_consent_is_turned_off_by_the_next_request(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    from saas_os.core.authority.caller import UserCaller
    from saas_os.inference.settings import set_tenant_ai_policy

    user_id, tenant, headers = _onboarded(client)
    set_tenant_ai_policy(tenant, enabled=True, caller=UserCaller(user_id))
    assert _policy(user_id, tenant).enabled  # type: ignore[attr-defined]

    assert _status(client, tenant, headers)["state"] == "off"
    assert not _policy(user_id, tenant).enabled  # type: ignore[attr-defined]


def test_reconcile_follows_the_allow_list(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from saas_os.core.authority.caller import UserCaller

    from marocassist import config
    from marocassist.assistant.consent import reconcile_destinations

    provider, models = ai_allowed
    user_id, tenant, headers = _onboarded(client)
    assert _ai_consent(client, tenant, headers, True).status_code == 200

    monkeypatch.setenv("MAROCASSIST_AI_DESTINATIONS", f"{provider}/{models[1]}")
    config.get_ai_settings.cache_clear()
    assert reconcile_destinations(tenant, UserCaller(user_id)) == 1
    enabled = {
        d.model_id
        for d in _policy(user_id, tenant).destinations  # type: ignore[attr-defined]
        if d.enabled
    }
    assert enabled == {models[1]}
    # Nothing to do the second time.
    before = len(_actions(tenant))
    assert reconcile_destinations(tenant, UserCaller(user_id)) == 1
    assert len(_actions(tenant)) == before


def test_a_tenant_without_grant_migration_0003_cannot_turn_ai_on(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    _user, tenant, headers = _onboarded(client)
    _make_pre_phase_4(tenant)
    response = _ai_consent(client, tenant, headers, True)
    assert response.status_code == 403
    assert response.json()["detail"] == "ai_not_permitted"
    status_response = client.get(f"/v1/tenants/{tenant}/assistant/ai/status", headers=headers)
    assert status_response.status_code == 403


def test_status_route_needs_a_session_and_hides_other_tenants(client: TestClient) -> None:
    _user, tenant, _headers = _onboarded(client)
    _other, other_headers = _new_user()
    _workspace(client, other_headers)
    assert client.get(f"/v1/tenants/{tenant}/assistant/ai/status").status_code == 401
    response = client.get(f"/v1/tenants/{tenant}/assistant/ai/status", headers=other_headers)
    assert response.status_code == 404


# --- Pipeline (work package E) ---------------------------------------------------------

CANARIES = (
    "j.jansen@example.nl",
    "06-12345678",
    "NL91ABNA0417164300",
    "123456782",  # passes the BSN 11-test
)


def _ask(
    gateway: object,
    *,
    user_id: uuid.UUID,
    tenant: uuid.UUID,
    conversation: uuid.UUID,
    text: str,
    key: str,
):  # type: ignore[no-untyped-def]
    import asyncio

    from marocassist.assistant import service

    return asyncio.run(
        service.ask(
            gateway,  # type: ignore[arg-type]
            user_id=user_id,
            tenant_id=tenant,
            conversation_id=conversation,
            text=text,
            request_key=key,
        )
    )


def _stored_texts(tenant: uuid.UUID) -> list[str]:
    import sqlalchemy as sa

    engine = sa.create_engine(os.environ["MIGRATIONS_DATABASE_URL"])
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT text FROM marocassist.assistant_messages WHERE tenant_id = :t "
                    "UNION ALL SELECT title FROM marocassist.assistant_conversations "
                    "WHERE tenant_id = :t"
                ),
                {"t": tenant},
            )
            return [str(row[0]) for row in rows]
    finally:
        engine.dispose()


def test_no_canary_reaches_the_gateway_or_the_database(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from assistant_fake import FakeGateway
    from marocassist.assistant import service, store
    from test_assistant_pipeline import ANSWER, PACK

    user_id, tenant, headers = _onboarded(client)
    assert _ai_consent(client, tenant, headers, True).status_code == 200
    searched: list[str] = []
    monkeypatch.setattr(
        service, "build_evidence", lambda query, **kwargs: searched.append(query) or PACK
    )
    conversation = store.create_conversation(tenant, title="Paspoort", lang="nl").conversation_id
    fake = FakeGateway.answering(ANSWER)
    question = "Mijn e-mail is {}, tel {}, IBAN {}, BSN {}.".format(*CANARIES)

    exchange = _ask(
        fake, user_id=user_id, tenant=tenant, conversation=conversation, text=question, key="key-1"
    )
    assert exchange.answer.status == "answered"
    again = _ask(
        fake, user_id=user_id, tenant=tenant, conversation=conversation, text=question, key="key-1"
    )
    assert again.answer.message_id == exchange.answer.message_id
    assert len(fake.calls) == 1

    stored = _stored_texts(tenant)
    assert len(stored) == 3
    for canary in CANARIES:
        assert all(canary not in text for text in fake.sent())
        assert all(canary not in text for text in stored)
        assert all(canary not in query for query in searched)
    detail = store.get_conversation(tenant, conversation)
    assert {c.label for c in detail.messages[1].citations} == {"S1", "F1"}
    with pytest.raises(store.DuplicateRequestError):
        store.add_message(
            tenant,
            conversation,
            store.NewMessage("user", "nogmaals", "nl", client_request_id="key-1"),
        )


def test_without_consent_the_pipeline_refuses_and_stores_nothing(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    from assistant_fake import FakeGateway
    from marocassist.assistant import store
    from marocassist.assistant.errors import AssistantError

    user_id, tenant, _headers = _onboarded(client)
    conversation = store.create_conversation(tenant, title="Paspoort", lang="nl").conversation_id
    fake = FakeGateway()
    with pytest.raises(AssistantError) as caught:
        _ask(
            fake,
            user_id=user_id,
            tenant=tenant,
            conversation=conversation,
            text="Wat kost een paspoort?",
            key="key-1",
        )
    assert caught.value.code == "ai_off"
    assert fake.calls == []
    assert store.get_conversation(tenant, conversation).messages == ()


def test_the_real_gateway_maps_a_saas_os_refusal_to_ai_off(
    client: TestClient, ai_allowed: tuple[str, tuple[str, ...]]
) -> None:
    """`run_inference` itself refuses (policy absent) before any provider."""
    import asyncio

    from marocassist.assistant.errors import AssistantError
    from marocassist.assistant.gateway import SaasOsGateway
    from marocassist.assistant.prompt import render
    from test_assistant_pipeline import PACK

    user_id, tenant, _headers = _onboarded(client)
    with pytest.raises(AssistantError) as caught:
        asyncio.run(
            SaasOsGateway().complete(
                render(PACK, question="Synthetic test"),
                user_id=user_id,
                tenant_id=tenant,
                client_request_id="ma:test",
            )
        )
    assert (caught.value.code, caught.value.status) == ("ai_off", 409)


# --- API (work package F) --------------------------------------------------------------


@pytest.fixture
def api(
    app: FastAPI,
    client: TestClient,
    ai_allowed: tuple[str, tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, FakeGateway]]:
    """The client with the product fake as the gateway and the fixture pack
    as the evidence."""
    from marocassist.assistant import routes, service
    from test_assistant_pipeline import PACK

    fake = FakeGateway()
    monkeypatch.setattr(service, "build_evidence", lambda query, **kwargs: PACK)
    app.dependency_overrides[routes.get_gateway] = lambda: fake
    try:
        yield client, fake
    finally:
        app.dependency_overrides.pop(routes.get_gateway, None)


def _base(tenant: uuid.UUID) -> str:
    return f"/v1/tenants/{tenant}/assistant/conversations"


def _new_conversation(client: TestClient, tenant: uuid.UUID, headers: dict[str, str]) -> str:
    response = client.post(_base(tenant), json={"title": "Paspoort", "lang": "nl"}, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["conversation_id"])


def _post_question(  # type: ignore[no-untyped-def]
    client: TestClient,
    tenant: uuid.UUID,
    conversation: str,
    headers: dict[str, str],
    *,
    key: str | None,
    text: str = "Wat kost een paspoort?",
):
    extra = {} if key is None else {"Idempotency-Key": key}
    return client.post(
        f"{_base(tenant)}/{conversation}/messages",
        json={"text": text},
        headers={**headers, **extra},
    )


def test_conversation_routes_create_list_rename_read_and_delete(
    api: tuple[TestClient, FakeGateway],
) -> None:
    from marocassist.accounts.workspace_settings import read_locale

    client, _fake = api
    _user, tenant, headers = _onboarded(client)
    created = client.post(_base(tenant), json={"title": "Mijn vraag"}, headers=headers)
    assert created.status_code == 201, created.text
    conversation = created.json()["conversation_id"]
    assert created.json()["lang"] == read_locale(tenant)

    renamed = client.patch(
        f"{_base(tenant)}/{conversation}",
        json={"title": "Vraag van j.jansen@example.nl"},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert "j.jansen@example.nl" not in renamed.json()["title"]
    # Redacted before it is shortened: a cut cannot leave half a number.
    straddling = client.patch(
        f"{_base(tenant)}/{conversation}",
        json={"title": f"{'vraag ' * 9}bel 0612345678 morgen"},
        headers=headers,
    ).json()["title"]
    assert len(straddling) <= 60 and "0612" not in straddling
    listed = client.get(_base(tenant), headers=headers)
    assert [c["conversation_id"] for c in listed.json()] == [conversation]
    detail = client.get(f"{_base(tenant)}/{conversation}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["messages"] == []

    assert client.delete(f"{_base(tenant)}/{conversation}", headers=headers).status_code == 204
    gone = client.get(f"{_base(tenant)}/{conversation}", headers=headers)
    assert (gone.status_code, gone.json()["detail"]) == (404, "conversation_not_found")
    _new_conversation(client, tenant, headers)
    _new_conversation(client, tenant, headers)
    assert client.delete(_base(tenant), headers=headers).status_code == 204
    assert client.get(_base(tenant), headers=headers).json() == []


def test_conversation_routes_need_a_session_and_hide_other_tenants(
    api: tuple[TestClient, FakeGateway],
) -> None:
    client, _fake = api
    _user, tenant, headers = _onboarded(client)
    conversation = _new_conversation(client, tenant, headers)
    _other_user, other_tenant, other_headers = _onboarded(client)

    assert client.get(_base(tenant)).status_code == 401
    # A member of another tenant: the tenant does not exist for them.
    for method, path in (
        ("GET", _base(tenant)),
        ("GET", f"{_base(tenant)}/{conversation}"),
        ("DELETE", f"{_base(tenant)}/{conversation}"),
        ("POST", f"{_base(tenant)}/{conversation}/messages"),
    ):
        response = client.request(
            method, path, json={"text": "x"}, headers={**other_headers, "Idempotency-Key": "k"}
        )
        assert response.status_code == 404, (method, path)
    # In their own tenant, the other tenant's conversation id is unknown.
    for method in ("GET", "PATCH", "DELETE"):
        response = client.request(
            method,
            f"{_base(other_tenant)}/{conversation}",
            json={"title": "x"},
            headers=other_headers,
        )
        assert (response.status_code, response.json()["detail"]) == (404, "conversation_not_found")
    assert client.get(f"{_base(tenant)}/{conversation}", headers=headers).status_code == 200


def test_a_question_gets_a_cited_answer_once_per_idempotency_key(
    api: tuple[TestClient, FakeGateway],
) -> None:
    from test_assistant_pipeline import ANSWER

    client, fake = api
    _user, tenant, headers = _onboarded(client)
    conversation = _new_conversation(client, tenant, headers)

    refused = _post_question(client, tenant, conversation, headers, key="k1")
    assert (refused.status_code, refused.json()["detail"]) == (409, "ai_off")
    assert _ai_consent(client, tenant, headers, True).status_code == 200
    assert _post_question(client, tenant, conversation, headers, key=None).status_code == 422

    fake.replies.append(ANSWER)
    first = _post_question(client, tenant, conversation, headers, key="k2")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["answer"]["status"] == "answered"
    assert {c["label"] for c in body["answer"]["citations"]} == {"S1", "F1"}
    again = _post_question(client, tenant, conversation, headers, key="k2")
    assert again.json()["answer"]["message_id"] == body["answer"]["message_id"]
    assert len(fake.calls) == 1

    detail = client.get(f"{_base(tenant)}/{conversation}", headers=headers).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]

    too_long = _post_question(client, tenant, conversation, headers, key="k3", text="x" * 2001)
    long_key = _post_question(client, tenant, conversation, headers, key="k" * 121)
    assert long_key.status_code == 422
    assert (too_long.status_code, too_long.json()["detail"]) == (422, "invalid_question")


@pytest.mark.parametrize(
    ("code", "http"), [("ai_busy", 503), ("ai_quota", 429), ("ai_unconfirmed", 502)]
)
def test_gateway_errors_are_answered_once_without_a_retry(
    api: tuple[TestClient, FakeGateway], code: str, http: int
) -> None:
    from marocassist.assistant.errors import AssistantError

    client, fake = api
    _user, tenant, headers = _onboarded(client)
    assert _ai_consent(client, tenant, headers, True).status_code == 200
    conversation = _new_conversation(client, tenant, headers)
    request_id = uuid.uuid4()
    fake.replies.append(AssistantError(code, http, retry_after=7.0, request_id=request_id))
    first = _post_question(client, tenant, conversation, headers, key="k1")
    assert (first.status_code, first.json()["detail"]) == (http, code)
    assert first.headers["Retry-After"] == "7"
    assert first.headers["X-AI-Request-ID"] == str(request_id)
    repeat = _post_question(client, tenant, conversation, headers, key="k1")
    assert (repeat.status_code, repeat.json()["detail"]) == (http, code)
    assert len(fake.calls) == 1


def test_questions_are_rate_limited_per_tenant(
    api: tuple[TestClient, FakeGateway], monkeypatch: pytest.MonkeyPatch
) -> None:
    import dataclasses

    from marocassist.assistant import routes
    from test_assistant_pipeline import ANSWER

    client, fake = api
    tight = dataclasses.replace(routes.get_settings(), assistant_per_minute=2)
    monkeypatch.setattr(routes, "get_settings", lambda: tight)
    _user, tenant, headers = _onboarded(client)
    assert _ai_consent(client, tenant, headers, True).status_code == 200
    conversation = _new_conversation(client, tenant, headers)
    fake.replies.extend([ANSWER, ANSWER])
    for key in ("k1", "k2"):
        assert _post_question(client, tenant, conversation, headers, key=key).status_code == 200
    limited = _post_question(client, tenant, conversation, headers, key="k3")
    assert (limited.status_code, limited.json()["detail"]) == (429, "ai_rate_limited")
    assert int(limited.headers["Retry-After"]) >= 1
    assert len(fake.calls) == 2
    # Another tenant has its own limit.
    _other, other_tenant, other_headers = _onboarded(client)
    other_conversation = _new_conversation(client, other_tenant, other_headers)
    response = _post_question(client, other_tenant, other_conversation, other_headers, key="k1")
    assert response.status_code == 409  # its own limit; AI is off there


def test_the_ai_usage_router_is_mounted_for_the_owner(client: TestClient) -> None:
    _user, tenant, headers = _onboarded(client)
    response = client.get(f"/v1/tenants/{tenant}/ai/limits", headers=headers)
    assert response.status_code == 200, response.text
