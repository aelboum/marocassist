"use client";

import { useEffect, useState } from "react";

import { AI_CONSENT_PURPOSE, ApiError, api, type AIStatus } from "@/lib/api";
import { useT } from "@/lib/locale-context";

/**
 * The AI assistant switch in the settings (Phase 4). It changes the
 * `ai_assistant` consent; the server turns the tenant's AI policy on or off
 * with it, in a fail-closed order, and the status is read back afterwards.
 */
export function AIAssistantSwitch({ tenantId }: { tenantId: string }) {
  const t = useT();
  const [status, setStatus] = useState<AIStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .aiStatus(tenantId)
      .then(setStatus)
      .catch((e: unknown) => setError(e instanceof ApiError ? e.code : "network_error"));
  }, [tenantId]);

  async function change(granted: boolean) {
    if (!status) return;
    setBusy(true);
    try {
      await api.setConsent(tenantId, AI_CONSENT_PURPOSE, granted, status.consent_version);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.code : "network_error");
    } finally {
      try {
        setStatus(await api.aiStatus(tenantId));
      } catch {
        // keep the last known state; the error above is shown
      }
      setBusy(false);
    }
  }

  const message =
    error === "ai_not_permitted"
      ? t("aiNotPermitted")
      : error === "ai_unavailable" || status?.state === "unavailable"
        ? t("aiUnavailable")
        : error
          ? t("errorTitle")
          : null;

  return (
    <div className="stack" data-testid="ai-assistant">
      <h2>{t("aiAssistant")}</h2>
      {status?.state === "consent_outdated" ? <p role="status">{t("aiConsentOutdated")}</p> : null}
      {status && status.state !== "unavailable" ? (
        <label className="check">
          <input
            type="checkbox"
            data-testid="consent-ai-assistant"
            checked={status.state === "on"}
            disabled={busy}
            onChange={(e) => void change(e.target.checked)}
          />
          <span>{t("aiConsent")}</span>
        </label>
      ) : null}
      {status && status.state !== "unavailable" ? <p>{t("aiConsentNote")}</p> : null}
      {message ? <p role="alert">{message}</p> : null}
    </div>
  );
}
