"""assistant: conversations, messages and citations (Phase 4 WP C)

Revision ID: 0007_marocassist_assistant
Revises: 0006_marocassist_consulates
Create Date: 2026-12-17 00:00:00.000000

Phase 4 architecture report section 5.4. Same tenant pattern as 0001 and
0002: product schema, non-null `tenant_id` FK to `core.tenants.id`, forced
Row-Level Security through SaaS-OS's `tenant_rls_statements`, explicit
minimal grants to the application role.

- Every key includes `tenant_id`, and children refer to their parent by
  `(tenant_id, id)`, so a message can never point at another tenant's
  conversation. Deleting a conversation deletes its messages and their
  citations (`ON DELETE CASCADE`).
- Only the redacted question and the shown answer are stored; never the
  unredacted question, the evidence pack or the prompt.
- Messages and citations have no UPDATE grant: they are written once.
  Conversations may be renamed and their `last_activity_at` moves.
- Retention (12 months after `last_activity_at`) is a worker job
  (`marocassist.assistant.store.delete_expired`), served by the
  `(tenant_id, last_activity_at)` index.
"""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from saas_os.infra.db.rls import tenant_rls_statements
from sqlalchemy.dialects import postgresql

revision: str = "0007_marocassist_assistant"
down_revision: str | Sequence[str] | None = "0006_marocassist_consulates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "marocassist"
_DEFAULT_APP_ROLE = "saas_os_app"
_TABLES = ("assistant_conversations", "assistant_messages", "assistant_message_citations")


def _app_role() -> str:
    role = os.environ.get("APP_DB_USER", _DEFAULT_APP_ROLE)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", role):
        raise ValueError("APP_DB_USER must be a plain SQL identifier")
    return role


def _tenant() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("core.tenants.id"), primary_key=True)


def _timestamp(name: str) -> sa.Column:  # type: ignore[type-arg]
    # clock_timestamp: a question and its answer written in one transaction
    # still sort in order.
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.text("clock_timestamp()"),
        nullable=False,
    )


def upgrade() -> None:
    app_role = _app_role()
    s = _SCHEMA

    op.create_table(
        "assistant_conversations",
        _tenant(),
        sa.Column("conversation_id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("lang", sa.String(length=8), nullable=False),
        _timestamp("created_at"),
        _timestamp("last_activity_at"),
        sa.CheckConstraint("lang IN ('nl', 'fr', 'ar', 'en')", name="ck_assistant_conv_lang"),
        sa.CheckConstraint("length(btrim(title)) > 0", name="ck_assistant_conv_title"),
        schema=s,
    )
    op.create_index(
        "ix_assistant_conv_activity",
        "assistant_conversations",
        ["tenant_id", "last_activity_at"],
        schema=s,
    )

    op.create_table(
        "assistant_messages",
        _tenant(),
        sa.Column("message_id", sa.Uuid(), primary_key=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("lang", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=True),
        sa.Column("template_version", sa.String(length=40), nullable=True),
        sa.Column("content_version", sa.String(length=80), nullable=True),
        sa.Column("use_case", sa.String(length=80), nullable=True),
        sa.Column("alias", sa.String(length=80), nullable=True),
        sa.Column("provider_key", sa.String(length=80), nullable=True),
        sa.Column("model_id", sa.String(length=120), nullable=True),
        sa.Column("inference_request_id", sa.String(length=120), nullable=True),
        sa.Column("client_request_id", sa.String(length=120), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("finish_reason", sa.String(length=32), nullable=True),
        sa.Column(
            "check_codes",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        _timestamp("created_at"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            [
                f"{s}.assistant_conversations.tenant_id",
                f"{s}.assistant_conversations.conversation_id",
            ],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("lang IN ('nl', 'fr', 'ar', 'en')", name="ck_assistant_msg_lang"),
        sa.CheckConstraint("length(text) <= 8000", name="ck_assistant_msg_text"),
        sa.CheckConstraint(
            "(role = 'user' AND status IS NULL) OR (role = 'assistant' AND status IS NOT NULL "
            "AND status IN "
            "('answered', 'fallback', 'fixed_reply', 'error'))",
            name="ck_assistant_msg_role_status",
        ),
        sa.CheckConstraint(
            "(input_tokens IS NULL OR input_tokens >= 0) "
            "AND (output_tokens IS NULL OR output_tokens >= 0)",
            name="ck_assistant_msg_tokens",
        ),
        sa.CheckConstraint("jsonb_typeof(check_codes) = 'array'", name="ck_assistant_msg_checks"),
        schema=s,
    )
    op.create_index(
        "ix_assistant_msg_conversation",
        "assistant_messages",
        ["tenant_id", "conversation_id", "created_at"],
        schema=s,
    )
    # A question's idempotency key is unique in its conversation, so a
    # repeated POST finds the first request instead of asking the model again.
    op.create_index(
        "ux_assistant_msg_request",
        "assistant_messages",
        ["tenant_id", "conversation_id", "client_request_id"],
        unique=True,
        schema=s,
        postgresql_where=sa.text("role = 'user' AND client_request_id IS NOT NULL"),
    )

    op.create_table(
        "assistant_message_citations",
        _tenant(),
        sa.Column("message_id", sa.Uuid(), primary_key=True),
        sa.Column("label", sa.String(length=8), primary_key=True),
        sa.Column("item_id", sa.String(length=80), nullable=True),
        sa.Column("fact_id", sa.String(length=120), nullable=True),
        sa.Column("source_id", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            [f"{s}.assistant_messages.tenant_id", f"{s}.assistant_messages.message_id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "item_id IS NOT NULL OR fact_id IS NOT NULL", name="ck_assistant_cit_target"
        ),
        schema=s,
    )

    for table in _TABLES:
        for statement in tenant_rls_statements(table, schema=s):
            op.execute(statement)

    op.execute(
        f'GRANT SELECT, INSERT, UPDATE, DELETE ON {s}.assistant_conversations TO "{app_role}"'
    )
    op.execute(f'GRANT SELECT, INSERT, DELETE ON {s}.assistant_messages TO "{app_role}"')
    op.execute(f'GRANT SELECT, INSERT, DELETE ON {s}.assistant_message_citations TO "{app_role}"')


def downgrade() -> None:
    app_role = _app_role()
    for table in reversed(_TABLES):
        op.execute(f'REVOKE ALL ON {_SCHEMA}.{table} FROM "{app_role}"')
        op.drop_table(table, schema=_SCHEMA)
