"""consulate completeness: services attribute, extra sources, conflicts (KB-4)

Revision ID: 0006_marocassist_consulates
Revises: 0005_marocassist_services
Create Date: 2026-12-17 00:00:00.000000

Design: docs/knowledge/KB4_CONSULATE_COMPLETENESS.md; owner choices of
2026-12-17. The Phase 4 assistant migration becomes 0007.

Additive only, on the global knowledge tables (no tenant data, no RLS
change); the loader keeps replacing all content in one transaction.

- `consulate_attributes.attribute` also accepts `services`: the service keys
  a consulate offers, with its own source and status like every attribute.
- `consulate_attributes.also_source_ids`: further registered sources that
  confirm the same value. Empty means the value rests on one source. Not a
  foreign key (arrays cannot be); the loader checks each id.
- `consulate_attributes.conflict`: a short editor note on a known conflict
  (for example two addresses). An attribute with a conflict can never be
  `verified`.
- `knowledge_consulates()` also returns the conflict note and the source
  cards of the extra sources. It is the 0003 function with those fields
  added; the 0003 builder is reused, not copied.

Downgrade restores the 0003 `knowledge_consulates()`, deletes `services`
attributes (published content, reloaded by the loader) and drops the new
columns and constraints.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_marocassist_consulates"
down_revision: str | Sequence[str] | None = "0005_marocassist_services"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "marocassist"
_TABLE = "consulate_attributes"
MAX_ALSO_SOURCES = 5
MAX_CONFLICT_CHARS = 200
OLD_ATTRIBUTES = ("display_name", "physical_city", "address", "contact", "opening_hours")
ATTRIBUTES = (*OLD_ATTRIBUTES, "services")


def _revision(file_name: str) -> ModuleType:
    """A fresh copy of an earlier revision's module, to reuse its builders."""
    path = Path(__file__).with_name(file_name)
    spec = importlib.util.spec_from_file_location(f"marocassist_migration_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise RuntimeError(f"expected exactly one {old!r} in an earlier function")
    return text.replace(old, new)


def _consulates_function(*, replace: bool) -> str:
    """`knowledge_consulates()` of 0003 with the conflict note and the extra
    source cards. `replace=False` gives back the 0003 body (downgrade).
    The signature is unchanged, so CREATE OR REPLACE keeps the grants."""
    old = _revision("0003_knowledge.py")
    statement = next(
        f for f in old._catalogue_functions() if "knowledge_consulates(p_code text" in f
    )
    statement = _replace_once(statement, "CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")
    if not replace:
        return statement
    s = _SCHEMA
    also = (
        "'conflict', a.conflict, 'also_sources', coalesce(("
        f"SELECT jsonb_agg({old._source_json('xs')} ORDER BY xs.source_id) "
        f"FROM {s}.knowledge_sources xs WHERE xs.source_id = ANY(a.also_source_ids)"
        "), '[]'::jsonb),\n                        'status', a.status, 'source', "
    )
    return _replace_once(statement, "'status', a.status, 'source', ", also)


def _attribute_check(names: Sequence[str]) -> str:
    return "attribute IN (" + ", ".join(f"'{n}'" for n in names) + ")"


def upgrade() -> None:
    s = _SCHEMA
    op.drop_constraint("ck_consulate_attributes_attribute", _TABLE, schema=s)
    op.create_check_constraint(
        "ck_consulate_attributes_attribute", _TABLE, _attribute_check(ATTRIBUTES), schema=s
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "also_source_ids",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        schema=s,
    )
    op.create_check_constraint(
        "ck_consulate_attributes_also_sources",
        _TABLE,
        f"cardinality(also_source_ids) <= {MAX_ALSO_SOURCES}"
        " AND NOT (source_id = ANY(also_source_ids))",
        schema=s,
    )
    op.add_column(_TABLE, sa.Column("conflict", sa.Text(), nullable=True), schema=s)
    op.create_check_constraint(
        "ck_consulate_attributes_conflict",
        _TABLE,
        f"conflict IS NULL OR (status <> 'verified' AND length(conflict) <= {MAX_CONFLICT_CHARS})",
        schema=s,
    )
    op.execute(_consulates_function(replace=True))


def downgrade() -> None:
    s = _SCHEMA
    op.execute(_consulates_function(replace=False))
    op.drop_constraint("ck_consulate_attributes_conflict", _TABLE, schema=s)
    op.drop_column(_TABLE, "conflict", schema=s)
    op.drop_constraint("ck_consulate_attributes_also_sources", _TABLE, schema=s)
    op.drop_column(_TABLE, "also_source_ids", schema=s)
    # Published content only; the next publication of the older code has none.
    op.execute(f"DELETE FROM {s}.{_TABLE} WHERE attribute = 'services'")
    op.drop_constraint("ck_consulate_attributes_attribute", _TABLE, schema=s)
    op.create_check_constraint(
        "ck_consulate_attributes_attribute", _TABLE, _attribute_check(OLD_ATTRIBUTES), schema=s
    )
