"use client";

import { useEffect, useState } from "react";

import { useReadySession } from "@/components/AuthGate";
import { formatDate } from "@/components/Knowledge";
import { api, type Consulate, type ConsulateAttribute, type SourceCard } from "@/lib/api";
import { ATTRIBUTE_KEYS, attributeLines, safeExternalUrl } from "@/lib/knowledge";
import { useLocale, useT } from "@/lib/locale-context";

function SourceLink({ source }: { source: SourceCard }) {
  const url = safeExternalUrl(source.url);
  return url ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      {source.publisher}
    </a>
  ) : null;
}

function AttributeRow({
  attribute,
  serviceNames,
}: {
  attribute: ConsulateAttribute;
  serviceNames: Readonly<Record<string, string>>;
}) {
  const t = useT();
  const locale = useLocale();
  const lines = attributeLines(attribute, serviceNames);
  return (
    <div className="attribute" data-testid={`attribute-${attribute.attribute}`}>
      <dt>{t(ATTRIBUTE_KEYS[attribute.attribute] ?? "kn.attr.contact")}</dt>
      <dd>
        {lines.map((line) => (
          // The row keeps the page direction; the value is isolated inside it.
          <div key={line}>
            <bdi>{line}</bdi>
          </div>
        ))}
        {attribute.status === "pending_review" ? (
          <p className="notice small" role="note" data-testid="attribute-pending">
            {t("kn.attr.pending")}
          </p>
        ) : null}
        {attribute.status === "expired" ? (
          <p className="notice small" role="note">
            {t("kn.attr.expired")}
          </p>
        ) : null}
        {attribute.status === "conflict" ? (
          <p className="notice small" role="note" data-testid="attribute-conflict">
            {t("kn.attr.conflict")}
            {attribute.conflict ? (
              <>
                {" "}
                <bdi>{attribute.conflict}</bdi>
              </>
            ) : null}
          </p>
        ) : null}
        {attribute.attribute === "contact" && attribute.status !== "verified" ? (
          // Owner decision K-D7: the API sends no e-mail until it is verified.
          <p className="muted small" data-testid="email-hidden">
            {t("kn.attr.emailHidden")}
          </p>
        ) : null}
        <span className="muted small">
          {t("kn.lastVerified")}: {formatDate(locale, attribute.verified_at)}
          {" · "}
          <SourceLink source={attribute.source} />
          {attribute.single_source ? (
            <span data-testid="single-source"> ({t("kn.attr.singleSource")})</span>
          ) : (
            <>
              {" · "}
              {t("kn.attr.alsoConfirmed")}{" "}
              {attribute.also_sources.map((source, index) => (
                <span key={source.source_id}>
                  {index > 0 ? ", " : null}
                  <SourceLink source={source} />
                </span>
              ))}
            </>
          )}
        </span>
      </dd>
    </div>
  );
}

/** Consulates with a status per attribute (owner decision P3-D5): an
 * attribute confirmed by one source only says so; missing data is never
 * filled in. */
export default function ConsulatesPage() {
  const t = useT();
  const locale = useLocale();
  const { tenantId } = useReadySession();
  const [consulates, setConsulates] = useState<Consulate[] | null>(null);
  const [serviceNames, setServiceNames] = useState<Record<string, string>>({});
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .listConsulates(tenantId, locale)
      .then((loaded) => {
        if (!cancelled) setConsulates(loaded);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    // Names only; without them the page still shows the service keys.
    api
      .listServices(tenantId, locale)
      .then((services) => {
        if (!cancelled) setServiceNames(Object.fromEntries(services.map((s) => [s.service_key, s.name])));
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [tenantId, locale]);

  if (error) return <p role="alert">{t("errorTitle")}</p>;
  if (!consulates) return <p role="status">{t("loading")}</p>;
  return (
    <div className="stack">
      <h1>{t("kn.consulatesTitle")}</h1>
      <p className="muted small">{t("kn.disclaimer")}</p>
      {consulates.map((consulate) => {
        const shown = consulate.attributes.filter((a) => a.attribute !== "display_name");
        return (
          <section key={consulate.code} className="card stack" data-testid={`consulate-${consulate.code}`}>
            <h2>
              <bdi>{consulate.display_name ?? consulate.code}</bdi>
            </h2>
            <dl className="attributes">
              {shown.map((attribute) => (
                <AttributeRow
                  key={`${attribute.attribute}/${attribute.lang ?? ""}`}
                  attribute={attribute}
                  serviceNames={serviceNames}
                />
              ))}
              {consulate.missing.map((name) => (
                <div key={name} className="attribute" data-testid={`missing-${name}`}>
                  <dt>{t(ATTRIBUTE_KEYS[name] ?? "kn.attr.contact")}</dt>
                  <dd className="muted">{t("kn.attr.missing")}</dd>
                </div>
              ))}
            </dl>
          </section>
        );
      })}
    </div>
  );
}
