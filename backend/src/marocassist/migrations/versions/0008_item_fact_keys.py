"""knowledge: the facts an item's answer may state (Phase 4 WP E follow-up)

Revision ID: 0008_marocassist_item_facts
Revises: 0007_marocassist_assistant
Create Date: 2026-12-18 00:00:00.000000

Owner decision 2026-12-18: an item lists the fact keys (fees, ...) an
answer from it may state, so the assistant's evidence pack carries those
facts with the item. Without it the pack has no facts and the output
checks block every amount.

Additive only, on the global knowledge tables (no tenant data, no RLS
change):

- `knowledge_items.fact_keys`: text array, empty by default, at most 10.
- `knowledge_items()` also returns `fact_keys`. It is the 0005 function
  with that key added; the 0005 builder is reused, not copied.

Downgrade restores the 0005 `knowledge_items()` and drops the column.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_marocassist_item_facts"
down_revision: str | Sequence[str] | None = "0007_marocassist_assistant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "marocassist"
MAX_ITEM_FACT_KEYS = 10


def _revision(file_name: str) -> ModuleType:
    """A fresh copy of an earlier revision's module, to reuse its builders."""
    path = Path(__file__).with_name(file_name)
    spec = importlib.util.spec_from_file_location(f"marocassist_migration_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _items_function(*, with_fact_keys: bool) -> str:
    services = _revision("0005_knowledge_services.py")
    statement: str = services._items_function(replace=True)
    if not with_fact_keys:
        return statement
    old = "'service_key', i.service_key,"
    if statement.count(old) != 1:
        raise RuntimeError(f"expected exactly one {old!r} in the 0005 function")
    return statement.replace(old, f"{old} 'fact_keys', to_jsonb(i.fact_keys),")


def upgrade() -> None:
    s = _SCHEMA
    op.add_column(
        "knowledge_items",
        sa.Column(
            "fact_keys",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        schema=s,
    )
    op.create_check_constraint(
        "ck_kn_items_fact_keys",
        "knowledge_items",
        f"cardinality(fact_keys) <= {MAX_ITEM_FACT_KEYS}",
        schema=s,
    )
    # CREATE OR REPLACE keeps the existing EXECUTE grant.
    op.execute(_items_function(with_fact_keys=True))


def downgrade() -> None:
    op.execute(_items_function(with_fact_keys=False))
    op.drop_column("knowledge_items", "fact_keys", schema=_SCHEMA)
