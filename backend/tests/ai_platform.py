"""Integration-test set-up of SaaS-OS platform state for the assistant: a
platform operator and an AI catalogue (provider, models, destination policy,
alias), made the way an operator makes them in a deployment.

- The operator is enrolled once with a fixed OIDC identity and every
  platform permission the tests use (`bootstrap_platform_owner`). An
  identical second bootstrap changes nothing, so running again is safe.
- The catalogue is written with the public operator CLI
  (`saas_os.ops.operator_cli.main`, the `saas-os-operator ai-*` commands),
  which needs the platform-configuration database role (ADR-0056). SaaS-OS
  migrations create that role without login; this module gives it a login
  in the **test database only**, and sets `PLATFORM_CONFIG_DATABASE_URL`
  only while the commands run, because the API and worker refuse to start
  while that credential is in their environment.

No provider is ever called: the base URL is under the reserved `.invalid`
domain and no test sends an inference request that reaches a provider.
"""

from __future__ import annotations

import contextlib
import io
import os
import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy.engine import make_url

ISSUER = "http://zitadel.localhost:8081"
OPERATOR_SUBJECT = "test-platform-operator-phase-4"

PROVIDER_KEY = "ma-test"
MODEL_ID = "ma-test-chat"
SECOND_MODEL_ID = "ma-test-chat-2"
ALIAS = "ma-chat"
CREDENTIAL_NAME = "MA_TEST_AI_PROVIDER_KEY"
_PLATFORM_CONFIG_ROLE = "saas_os_platform_config"
_PLATFORM_CONFIG_PASSWORD = "test-only-platform-config"  # noqa: S105 -- local test database


@lru_cache(maxsize=1)
def platform_operator() -> uuid.UUID:
    """The test platform operator's user id, holding every platform
    permission the Phase 4 tests use."""
    from saas_os.core.authority.caller import SystemAuthority, SystemCaller
    from saas_os.core.platform_authority import (
        OperatorIdentity,
        PlatformPermission,
        bootstrap_platform_owner,
    )

    result = bootstrap_platform_owner(
        OperatorIdentity(issuer=ISSUER, subject=OPERATOR_SUBJECT),
        [
            PlatformPermission.AUTHORITY_MANAGE,
            PlatformPermission.PERMISSION_GRANT_APPLY,
            PlatformPermission.AI_PROVIDER_MANAGE,
            PlatformPermission.AI_POLICY_MANAGE,
            PlatformPermission.AI_TENANT_HOLD_MANAGE,
        ],
        caller=SystemCaller(SystemAuthority.PLATFORM_BOOTSTRAP),
        reason="Integration test platform operator (Phase 4)",
    )
    return result.user_id


@contextlib.contextmanager
def _platform_config_environment() -> Iterator[None]:
    from sqlalchemy import create_engine, text

    owner_url = make_url(os.environ["MIGRATIONS_DATABASE_URL"])
    engine = create_engine(owner_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    f'ALTER ROLE "{_PLATFORM_CONFIG_ROLE}" WITH LOGIN '
                    f"PASSWORD '{_PLATFORM_CONFIG_PASSWORD}'"
                )
            )
    finally:
        engine.dispose()
    config_url = owner_url.set(
        username=_PLATFORM_CONFIG_ROLE, password=_PLATFORM_CONFIG_PASSWORD
    ).render_as_string(hide_password=False)
    added = {
        "PLATFORM_CONFIG_DATABASE_URL": config_url,
        "AI_PROVIDER_CREDENTIALS": CREDENTIAL_NAME,
        CREDENTIAL_NAME: "test-only-not-a-real-key",
    }
    previous = {key: os.environ.get(key) for key in added}
    os.environ.update(added)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _cli(*argv: str) -> tuple[int, str]:
    from saas_os.ops.operator_cli import main

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue() + err.getvalue()


def _model_step(model: str) -> tuple[str, ...]:
    return (
        "ai-model-create",
        "--provider",
        PROVIDER_KEY,
        "--model",
        model,
        "--capability",
        "text_input",
        "--capability",
        "text_output",
        "--capability",
        "system_instructions",
        "--capability",
        "temperature",
        "--max-output-tokens",
        "1024",
    )


@lru_cache(maxsize=1)
def ai_catalogue() -> tuple[str, tuple[str, ...]]:
    """Provider `ma-test` with two models, allowed for `none` and
    `tenant_data`, declared EU, 0-day retention and no training use, and the
    alias `ma-chat`. Returns the provider key and the model ids."""
    common = ("--operator", str(platform_operator()))
    reason = ("--reason", "Phase 4 integration test catalogue")
    # A create step that finds the provider or model already there exits 1
    # (the CLI prints only the error type); every later step is idempotent and
    # fails loudly if the provider or a model is missing after all.
    steps: list[tuple[tuple[str, ...], bool]] = [
        (
            (
                "ai-provider-create",
                "--key",
                PROVIDER_KEY,
                "--protocol",
                "openai_chat_completions",
                "--base-url",
                "https://llm.example.invalid/v1",
                "--credential-ref",
                CREDENTIAL_NAME,
            ),
            True,
        ),
        (
            (
                "ai-provider-data-handling",
                "--key",
                PROVIDER_KEY,
                "--residency",
                "eu",
                "--retention-days",
                "0",
                "--training-use",
                "no",
            ),
            False,
        ),
        (_model_step(MODEL_ID), True),
        (_model_step(SECOND_MODEL_ID), True),
    ]
    for classification in ("none", "tenant_data"):
        steps.append(
            (
                (
                    "ai-destination-policy",
                    "--provider",
                    PROVIDER_KEY,
                    "--classification",
                    classification,
                    "--allowed",
                    "yes",
                ),
                False,
            )
        )
    steps.append(
        (("ai-alias-set", "--alias", ALIAS, "--candidate", f"{PROVIDER_KEY}:{MODEL_ID}"), False)
    )
    with _platform_config_environment():
        for argv, may_exist in steps:
            code, output = _cli(*argv, *common, *reason)
            if code != 0 and not (may_exist and code == 1):
                raise AssertionError(f"{argv[0]} failed ({code}): {output.strip()}")
    return PROVIDER_KEY, (MODEL_ID, SECOND_MODEL_ID)
