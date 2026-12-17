"""Integration tests for the assistant store (Phase 4 WP C), against a real
PostgreSQL 16 (see test_integration.py for the setup): tenant isolation,
written-once messages, cascades, purge, export and retention."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, ProgrammingError

from marocassist.assistant import store
from marocassist.assistant.store import Citation, NewMessage

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def _migrated() -> None:
    from marocassist.migrate import migrate

    migrate()


@pytest.fixture(scope="module")
def admin() -> Iterator[Engine]:
    engine = sa.create_engine(os.environ["MIGRATIONS_DATABASE_URL"])
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def app_engine() -> Iterator[Engine]:
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    yield engine
    engine.dispose()


def _tenant() -> uuid.UUID:
    from saas_os.core.identity import get_or_create_user_for_external_identity

    from marocassist.accounts.provisioning import ensure_personal_workspace

    user = get_or_create_user_for_external_identity(
        "http://zitadel.localhost:8081", f"test-{uuid.uuid4().hex}"
    )
    tenant_id, _created = ensure_personal_workspace(user.id)
    return tenant_id


def _question(text: str = "Hoe vraag ik een paspoort aan?") -> NewMessage:
    return NewMessage(role="user", text=text, lang="nl")


ANSWER = NewMessage(
    role="assistant",
    text="Maak een afspraak bij het consulaat [S1].",
    lang="nl",
    status="answered",
    template_version="answer-v1",
    content_version="2026-12-17",
    use_case="marocassist.assistant.answer",
    alias="fake",
    provider_key="fake",
    model_id="fake-1",
    inference_request_id="req-1",
    client_request_id="ma:1",
    input_tokens=120,
    output_tokens=30,
    finish_reason="stop",
    check_codes=("notice_added",),
    citations=(
        Citation(label="S1", item_id="passport.apply", source_id="src-fixture-consulat"),
        Citation(label="F1", fact_id="passport.fee.adult"),
    ),
)


def test_conversation_round_trip_keeps_order_citations_and_activity() -> None:
    tenant = _tenant()
    conv = store.create_conversation(tenant, title="Paspoort", lang="nl")
    question = store.add_message(tenant, conv.conversation_id, _question())
    answer = store.add_message(tenant, conv.conversation_id, ANSWER)

    detail = store.get_conversation(tenant, conv.conversation_id)
    assert [m.message_id for m in detail.messages] == [question.message_id, answer.message_id]
    stored = detail.messages[1]
    assert stored.status == "answered"
    assert stored.check_codes == ("notice_added",)
    assert stored.model_id == "fake-1"
    assert stored.output_tokens == 30
    assert [c.label for c in stored.citations] == ["F1", "S1"]
    assert detail.messages[0].status is None
    assert detail.messages[0].citations == ()
    assert detail.conversation.last_activity_at > conv.last_activity_at

    older = store.create_conversation(tenant, title="Oud", lang="fr")
    store.add_message(tenant, conv.conversation_id, _question("Nog een vraag"))
    assert [c.conversation_id for c in store.list_conversations(tenant)] == [
        conv.conversation_id,
        older.conversation_id,
    ]
    assert store.rename_conversation(tenant, older.conversation_id, "Nieuw").title == "Nieuw"


def test_another_tenant_cannot_see_or_change_a_conversation() -> None:
    from saas_os.infra.db import select, tenant_session_scope

    from marocassist.assistant.models import AssistantConversation, AssistantMessage

    owner, other = _tenant(), _tenant()
    cid = store.create_conversation(owner, title="Privé", lang="nl").conversation_id
    store.add_message(owner, cid, _question())

    calls = (
        lambda: store.get_conversation(other, cid),
        lambda: store.rename_conversation(other, cid, "x"),
        lambda: store.delete_conversation(other, cid),
        lambda: store.add_message(other, cid, _question()),
    )
    for call in calls:
        with pytest.raises(store.ConversationNotFoundError):
            call()
    assert store.list_conversations(other) == []
    assert store.export_conversations(other) == []
    # Deliberately no tenant predicate: Row-Level Security alone decides.
    with tenant_session_scope(other) as session:
        assert session.execute(select(AssistantConversation)).scalars().all() == []
        assert session.execute(select(AssistantMessage)).scalars().all() == []
    assert len(store.get_conversation(owner, cid).messages) == 1


def test_messages_are_written_once_and_checked_by_the_database(app_engine: Engine) -> None:
    tenant = _tenant()
    cid = store.create_conversation(tenant, title="Checks", lang="nl").conversation_id
    for table in ("assistant_messages", "assistant_message_citations"):
        with app_engine.connect() as conn, pytest.raises(ProgrammingError):
            conn.execute(sa.text(f"UPDATE marocassist.{table} SET tenant_id = tenant_id"))  # noqa: S608
    bad = (
        NewMessage(role="user", text="q", lang="nl", status="answered"),
        NewMessage(role="assistant", text="a", lang="nl"),
        NewMessage(role="user", text="q", lang="de"),
        NewMessage(role="user", text="q" * 8001, lang="nl"),
    )
    for message in bad:
        with pytest.raises(IntegrityError):
            store.add_message(tenant, cid, message)
    assert store.get_conversation(tenant, cid).messages == ()


def test_delete_removes_messages_and_citations(admin: Engine) -> None:
    tenant = _tenant()
    first = store.create_conversation(tenant, title="Een", lang="nl").conversation_id
    second = store.create_conversation(tenant, title="Twee", lang="nl").conversation_id
    for cid in (first, second):
        store.add_message(tenant, cid, ANSWER)

    store.delete_conversation(tenant, first)
    with pytest.raises(store.ConversationNotFoundError):
        store.delete_conversation(tenant, first)
    assert store.delete_all_conversations(tenant) == 1
    assert store.delete_all_conversations(tenant) == 0
    with admin.connect() as conn:
        for table in ("assistant_messages", "assistant_message_citations"):
            count = conn.execute(
                sa.text(f"SELECT count(*) FROM marocassist.{table} WHERE tenant_id = :t"),  # noqa: S608
                {"t": tenant},
            ).scalar_one()
            assert count == 0, table


def test_purge_removes_only_the_purged_tenants_conversations() -> None:
    from marocassist.purge import ASSISTANT_PURGE_PARTICIPANT

    purged, kept = _tenant(), _tenant()
    for tenant in (purged, kept):
        cid = store.create_conversation(tenant, title="Purge", lang="nl").conversation_id
        store.add_message(tenant, cid, ANSWER)

    ASSISTANT_PURGE_PARTICIPANT.purge_tenant_data(purged)
    ASSISTANT_PURGE_PARTICIPANT.purge_tenant_data(purged)  # idempotent
    assert store.list_conversations(purged) == []
    assert len(store.list_conversations(kept)) == 1


def test_export_contains_conversations_messages_and_citations() -> None:
    tenant = _tenant()
    cid = store.create_conversation(tenant, title="Export", lang="nl").conversation_id
    store.add_message(tenant, cid, _question())
    store.add_message(tenant, cid, ANSWER)

    exported = store.export_conversations(tenant)
    json.dumps(exported)  # JSON-ready
    assert [c["title"] for c in exported] == ["Export"]
    messages = exported[0]["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["citations"][1] == {
        "label": "S1",
        "item_id": "passport.apply",
        "fact_id": None,
        "source_id": "src-fixture-consulat",
    }


def test_retention_deletes_conversations_idle_for_twelve_months(admin: Engine) -> None:
    tenant = _tenant()
    stale = store.create_conversation(tenant, title="Oud", lang="nl").conversation_id
    recent = store.create_conversation(tenant, title="Recent", lang="nl").conversation_id
    store.add_message(tenant, stale, ANSWER)
    now = datetime.now(UTC)
    with admin.begin() as conn:
        for cid, days in ((stale, store.RETENTION_DAYS + 1), (recent, store.RETENTION_DAYS - 1)):
            conn.execute(
                sa.text(
                    "UPDATE marocassist.assistant_conversations SET last_activity_at = :at "
                    "WHERE tenant_id = :t AND conversation_id = :c"
                ),
                {"at": now - timedelta(days=days), "t": tenant, "c": cid},
            )

    assert store.delete_expired(now) >= 1
    assert [c.conversation_id for c in store.list_conversations(tenant)] == [recent]
    store.delete_expired(now)  # idempotent
    assert [c.conversation_id for c in store.list_conversations(tenant)] == [recent]


def test_retention_job_runs_once_per_day(monkeypatch: pytest.MonkeyPatch) -> None:
    from saas_os.infra.jobs import SystemJobContext

    from marocassist import jobs

    calls: list[int] = []
    monkeypatch.setattr(jobs, "delete_expired", lambda: calls.append(1) or 0)
    monkeypatch.setattr(jobs, "_retention_ran_on", None)
    asyncio.run(jobs.marocassist_assistant_retention(SystemJobContext()))
    asyncio.run(jobs.marocassist_assistant_retention(SystemJobContext()))
    assert calls == [1]
