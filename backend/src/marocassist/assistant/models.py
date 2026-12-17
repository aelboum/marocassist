"""Tables of the assistant, in the product's own schema. Created by
`marocassist/migrations/versions/0007_*` (Phase 4 architecture report 5.4).

Tenant-owned with forced RLS; every key starts with `tenant_id`, and a
child refers to its parent by `(tenant_id, id)`. The database deletes a
conversation's messages and citations with it (`ON DELETE CASCADE`).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from saas_os.infra.db import (
    JSON,
    Base,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Mapped,
    String,
    Text,
    clock_timestamp,
    mapped_column,
)

SCHEMA = "marocassist"


class AssistantConversation(Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = {"schema": SCHEMA}

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.tenants.id"), primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    lang: Mapped[str] = mapped_column(String(8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=clock_timestamp()
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=clock_timestamp()
    )


class AssistantMessage(Base):
    """One question (`role='user'`, the redacted text) or one shown answer
    (`role='assistant'`, with its status and the reproducibility fields).
    Written once (no UPDATE grant)."""

    __tablename__ = "assistant_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            [
                f"{SCHEMA}.assistant_conversations.tenant_id",
                f"{SCHEMA}.assistant_conversations.conversation_id",
            ],
            ondelete="CASCADE",
        ),
        {"schema": SCHEMA},
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.tenants.id"), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    lang: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    template_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    content_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    use_case: Mapped[str | None] = mapped_column(String(80), nullable=True)
    alias: Mapped[str | None] = mapped_column(String(80), nullable=True)
    provider_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    inference_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    check_codes: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=clock_timestamp()
    )


class AssistantMessageCitation(Base):
    """A citation label of an answer and what it points at: a knowledge
    item, a fact, or both, plus the source."""

    __tablename__ = "assistant_message_citations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            [f"{SCHEMA}.assistant_messages.tenant_id", f"{SCHEMA}.assistant_messages.message_id"],
            ondelete="CASCADE",
        ),
        {"schema": SCHEMA},
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.tenants.id"), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(8), primary_key=True)
    item_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    fact_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
