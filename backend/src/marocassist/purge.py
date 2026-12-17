"""What happens to MarocAssist data when SaaS-OS purges a tenant.

Contract (`saas_os.core.tenancy.TenantPurgeParticipant`): idempotent, and
reports failure by raising. Core purges its own rows (service accounts,
API keys, memberships, roles) itself; this participant removes the
product's rows. The registry is per process: `create_app()` registers it,
and the operator command does with
`--setup marocassist.purge:register_purge_participants`.
"""

from __future__ import annotations

import uuid

from saas_os.core.tenancy import register_purge_participant
from saas_os.infra.db import delete, session_scope

from marocassist.accounts import profile, workspace_settings
from marocassist.accounts.models import PersonalWorkspace
from marocassist.assistant import store as assistant_store
from marocassist.knowledge import reports as knowledge_reports
from marocassist.knowledge import review as knowledge_review


class AccountsPurgeParticipant:
    @property
    def name(self) -> str:
        return "marocassist.accounts"

    def purge_tenant_data(self, tenant_id: uuid.UUID) -> None:
        profile.delete_for_tenant(tenant_id)
        workspace_settings.delete_for_tenant(tenant_id)
        # Global lookup row (no RLS, see accounts.models): keyed by tenant.
        with session_scope() as session:
            session.execute(
                delete(PersonalWorkspace).where(PersonalWorkspace.tenant_id == tenant_id)
            )


ACCOUNTS_PURGE_PARTICIPANT = AccountsPurgeParticipant()


class KnowledgePurgeParticipant:
    """Removes the tenant's "report outdated" rows and, for the editorial
    tenant, its daily review reports. Global knowledge and the anonymous
    report counters hold no tenant data, so there is nothing else to erase."""

    @property
    def name(self) -> str:
        return "marocassist.knowledge"

    def purge_tenant_data(self, tenant_id: uuid.UUID) -> None:
        knowledge_reports.delete_for_tenant(tenant_id)
        knowledge_review.delete_for_tenant(tenant_id)


KNOWLEDGE_PURGE_PARTICIPANT = KnowledgePurgeParticipant()


class AssistantPurgeParticipant:
    """Removes the tenant's assistant conversations; the database deletes
    their messages and citations with them."""

    @property
    def name(self) -> str:
        return "marocassist.assistant"

    def purge_tenant_data(self, tenant_id: uuid.UUID) -> None:
        assistant_store.delete_all_conversations(tenant_id)


ASSISTANT_PURGE_PARTICIPANT = AssistantPurgeParticipant()


def register_purge_participants() -> None:
    register_purge_participant(ACCOUNTS_PURGE_PARTICIPANT)
    register_purge_participant(KNOWLEDGE_PURGE_PARTICIPANT)
    register_purge_participant(ASSISTANT_PURGE_PARTICIPANT)
