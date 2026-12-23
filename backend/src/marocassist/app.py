"""MarocAssist application entrypoint.

    uvicorn marocassist.app:app

`build_platform_app()` (SaaS-OS) contributes the fail-closed startup checks
(every route declares a policy; the database role cannot bypass RLS),
`X-Request-ID` correlation, `/healthz`, `/readyz` and the OIDC `/auth/*`
routes. MarocAssist mounts its own routers on top and adds its exception
handlers. API versioning: every product route lives under `/v1`
(SaaS-OS ADR-0006); a breaking change gets `/v2`, never an edit of `/v1`.
"""

from __future__ import annotations

from fastapi import FastAPI
from saas_os.api.platform import build_platform_app
from saas_os.api.v1.ai_usage import router as ai_usage_router
from saas_os.infra.observability import configure_logging

from marocassist import __version__
from marocassist.accounts.routes import router as accounts_router
from marocassist.api.meta import router as meta_router
from marocassist.assistant.gateway import register_assistant_use_case
from marocassist.assistant.routes import router as assistant_router
from marocassist.config import get_ai_settings
from marocassist.copilot.routes import router as copilot_router
from marocassist.errors import install_exception_handlers
from marocassist.knowledge.routes import router as knowledge_router
from marocassist.privacy.routes import router as privacy_router
from marocassist.purge import register_purge_participants


def create_app() -> FastAPI:
    configure_logging()  # SaaS-OS JSON logs with correlation ids and redaction
    get_ai_settings()  # fail at start-up on an invalid AI setting
    register_assistant_use_case()
    app = build_platform_app(title="MarocAssist", version=__version__)
    install_exception_handlers(app)
    app.include_router(meta_router)
    app.include_router(accounts_router)
    app.include_router(copilot_router)
    app.include_router(privacy_router)
    app.include_router(knowledge_router)
    app.include_router(assistant_router)
    app.include_router(ai_usage_router)  # the tenant's AI usage and limits (ai.usage:read)
    register_purge_participants()
    return app


app = create_app()
