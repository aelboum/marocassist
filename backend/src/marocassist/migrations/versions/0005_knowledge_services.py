"""knowledge services: service keys, requirements and steps (KB-2)

Revision ID: 0005_marocassist_services
Revises: 0004_marocassist_search
Create Date: 2026-12-16 00:00:00.000000

Design: docs/knowledge/KB2_SERVICE_MODEL.md; owner decision K-D2 and its
details accepted on 2026-12-16. The Phase 4 assistant migration becomes
0006.

Additive only, on the global knowledge tables (no tenant data, no RLS
change); the loader keeps replacing all content in one transaction.

- `knowledge_services`: the closed list of service keys with a name per
  language. SELECT for the application role, like the other global tables.
- `knowledge_items.service_key`: nullable in the database so the migration
  runs on a database that already holds content; the loader refuses an item
  without a known service key, and the next publication fills it.
- `knowledge_item_texts.requirements` and `.steps`: JSON arrays, empty by
  default.
- `knowledge_items()` also returns the service key, requirements and steps.
- `knowledge_search()` and `knowledge_search_fuzzy()` take one more
  parameter, `p_service` (NULL: every service). They are the 0004 functions
  with that filter added; the 0004 builders are reused, not copied.
- `knowledge_services(p_service_key)`: services with their names and their
  non-withdrawn items (at most MAX_SERVICE_ITEMS per service).

Downgrade restores the 0003 `knowledge_items()` and the 0004 search
functions, and drops what this revision added.
"""

import importlib.util
import os
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_marocassist_services"
down_revision: str | Sequence[str] | None = "0004_marocassist_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "marocassist"
_DEFAULT_APP_ROLE = "saas_os_app"

MAX_SERVICE_ITEMS = 100
MAX_STRUCTURED_ENTRIES = 30
_SERVICE_RE = r"^[a-z0-9_]{2,40}$"

OLD_SEARCH_SIGNATURE = "text[], integer[], integer[], text[], text, text, text[], integer"
OLD_FUZZY_SIGNATURE = "text[], text[], text, text, text[], integer"
SEARCH_SIGNATURE = f"{OLD_SEARCH_SIGNATURE}, text"
FUZZY_SIGNATURE = f"{OLD_FUZZY_SIGNATURE}, text"
ITEMS_SIGNATURE = "text[]"
SERVICES_SIGNATURE = "text"


def _app_role() -> str:
    role = os.environ.get("APP_DB_USER", _DEFAULT_APP_ROLE)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", role):
        raise ValueError("APP_DB_USER must be a plain SQL identifier")
    return role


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


def _search_functions() -> list[str]:
    """The 0004 search and fuzzy functions with the service filter added.
    `_filters` is replaced in a private copy of the 0004 module, so both
    functions get the same filter; the parameter goes last, after p_limit,
    so existing positional calls keep their meaning."""
    old = _revision("0004_knowledge_search.py")
    filters = old._filters

    def with_service(item: str, text: str, lang: str) -> str:
        return (
            f"{filters(item, text, lang)}\n"
            f"              AND (p_service IS NULL OR {item}.service_key = p_service)"
        )

    setattr(old, "_filters", with_service)  # noqa: B010 (module attribute, not typed)
    limit = f"p_limit integer DEFAULT {old.MAX_RESULTS}"
    added = f"{limit},\n        p_service text DEFAULT NULL"
    return [
        _replace_once(old._search_function(), f"{limit}\n    )", f"{added}\n    )"),
        _replace_once(old._fuzzy_function(), f"{limit}\n    )", f"{added}\n    )"),
    ]


def _items_function(*, replace: bool) -> str:
    """`knowledge_items()` of 0003 with the service key, requirements and
    steps. `replace=False` gives back the 0003 body (downgrade)."""
    old = _revision("0003_knowledge.py")
    statement = next(
        f for f in old._catalogue_functions() if "knowledge_items(p_item_ids text[])" in f
    )
    statement = _replace_once(statement, "CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")
    if not replace:
        return statement
    statement = _replace_once(
        statement,
        "'superseded_by', i.superseded_by,",
        "'superseded_by', i.superseded_by, 'service_key', i.service_key,",
    )
    return _replace_once(
        statement,
        "'verified_at', t.verified_at)",
        "'verified_at', t.verified_at,\n"
        "                        'requirements', t.requirements, 'steps', t.steps)",
    )


def _services_function() -> str:
    s = _SCHEMA
    return f"""
    CREATE FUNCTION {s}.knowledge_services(p_service_key text DEFAULT NULL)
    RETURNS jsonb LANGUAGE sql STABLE PARALLEL SAFE SET search_path = pg_catalog
    AS $fn$
        SELECT coalesce(jsonb_agg(jsonb_build_object(
            'service_key', sv.service_key,
            'names', sv.names,
            'items', coalesce((
                SELECT jsonb_agg(x.doc ORDER BY x.item_id) FROM (
                    SELECT i.item_id, jsonb_build_object(
                        'item_id', i.item_id, 'kind', i.kind, 'status', i.status,
                        'review_due_at', i.review_due_at,
                        'country_scope', to_jsonb(i.country_scope),
                        'consulate_scope', to_jsonb(i.consulate_scope),
                        'titles', coalesce((
                            SELECT jsonb_object_agg(t.lang, t.title)
                            FROM {s}.knowledge_item_texts t
                            WHERE t.item_id = i.item_id AND t.lang_status = 'published'
                        ), '{{}}'::jsonb)) AS doc
                    FROM {s}.knowledge_items i
                    WHERE i.service_key = sv.service_key AND i.status <> 'withdrawn'
                    ORDER BY i.item_id
                    LIMIT {MAX_SERVICE_ITEMS}) x
            ), '[]'::jsonb)
        ) ORDER BY sv.service_key), '[]'::jsonb)
        FROM {s}.knowledge_services sv
        WHERE p_service_key IS NULL OR sv.service_key = p_service_key
    $fn$
    """


def _grant(signature: str, app_role: str) -> None:
    function = f"{_SCHEMA}.{signature}"
    op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION {function} TO "{app_role}"')


def _array_check(column: str) -> str:
    return (
        f"jsonb_typeof({column}) = 'array'"
        f" AND jsonb_array_length({column}) <= {MAX_STRUCTURED_ENTRIES}"
    )


def upgrade() -> None:
    app_role = _app_role()
    s = _SCHEMA
    op.create_table(
        "knowledge_services",
        sa.Column("service_key", sa.String(40), primary_key=True),
        sa.Column("names", postgresql.JSONB(), nullable=False),
        sa.Column(
            "publication_id",
            sa.Uuid(),
            sa.ForeignKey(f"{s}.knowledge_publications.publication_id"),
            nullable=False,
        ),
        sa.CheckConstraint(f"service_key ~ '{_SERVICE_RE}'", name="ck_kn_services_key"),
        sa.CheckConstraint(
            "jsonb_typeof(names) = 'object' AND names ? 'nl'", name="ck_kn_services_names"
        ),
        schema=s,
    )
    op.add_column(
        "knowledge_items",
        sa.Column(
            "service_key",
            sa.String(40),
            sa.ForeignKey(f"{s}.knowledge_services.service_key", name="fk_kn_items_service"),
            nullable=True,
        ),
        schema=s,
    )
    op.create_index("ix_kn_items_service", "knowledge_items", ["service_key"], schema=s)
    for column in ("requirements", "steps"):
        op.add_column(
            "knowledge_item_texts",
            sa.Column(
                column, postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
            ),
            schema=s,
        )
        op.create_check_constraint(
            f"ck_kn_item_texts_{column}", "knowledge_item_texts", _array_check(column), schema=s
        )
    # T-1: SELECT only, as for the other global tables.
    op.execute(f'GRANT SELECT ON {s}.knowledge_services TO "{app_role}"')

    op.execute(f"DROP FUNCTION {s}.knowledge_search({OLD_SEARCH_SIGNATURE})")
    op.execute(f"DROP FUNCTION {s}.knowledge_search_fuzzy({OLD_FUZZY_SIGNATURE})")
    for statement in _search_functions():
        op.execute(statement)
    op.execute(_items_function(replace=True))
    op.execute(_services_function())
    for signature in (
        f"knowledge_search({SEARCH_SIGNATURE})",
        f"knowledge_search_fuzzy({FUZZY_SIGNATURE})",
        f"knowledge_items({ITEMS_SIGNATURE})",
        f"knowledge_services({SERVICES_SIGNATURE})",
    ):
        _grant(signature, app_role)


def downgrade() -> None:
    app_role = _app_role()
    s = _SCHEMA
    old = _revision("0004_knowledge_search.py")
    op.execute(f"DROP FUNCTION IF EXISTS {s}.knowledge_services({SERVICES_SIGNATURE})")
    op.execute(f"DROP FUNCTION IF EXISTS {s}.knowledge_search({SEARCH_SIGNATURE})")
    op.execute(f"DROP FUNCTION IF EXISTS {s}.knowledge_search_fuzzy({FUZZY_SIGNATURE})")
    op.execute(old._search_function())
    op.execute(old._fuzzy_function())
    op.execute(_items_function(replace=False))
    for signature in (
        f"knowledge_search({OLD_SEARCH_SIGNATURE})",
        f"knowledge_search_fuzzy({OLD_FUZZY_SIGNATURE})",
        f"knowledge_items({ITEMS_SIGNATURE})",
    ):
        _grant(signature, app_role)
    for column in ("steps", "requirements"):
        op.drop_column("knowledge_item_texts", column, schema=s)
    op.drop_index("ix_kn_items_service", table_name="knowledge_items", schema=s)
    op.drop_column("knowledge_items", "service_key", schema=s)
    op.drop_table("knowledge_services", schema=s)
