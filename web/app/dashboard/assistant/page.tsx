"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { useReadySession } from "@/components/AuthGate";
import { SourceCards } from "@/components/Knowledge";
import {
  ApiError,
  api,
  type AILimits,
  type AIStatus,
  type ChatMessage,
  type Conversation,
  type ConversationDetail,
  type KnowledgeItem,
  type SourceCard,
} from "@/lib/api";
import { citedSources, errorKey, newRequestKey, titleFrom } from "@/lib/assistant";
import { LOCALES, isLocale, type Locale } from "@/lib/i18n";
import { contentDir } from "@/lib/knowledge";
import { useLocale, useT } from "@/lib/locale-context";

const LANGUAGE_NAMES: Record<Locale, string> = { nl: "Nederlands", fr: "Français", ar: "العربية", en: "English" };

/** The items and official source cards an answer cites (click-through). */
function AnswerSources({ tenantId, message }: { tenantId: string; message: ChatMessage }) {
  const t = useT();
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const { itemIds, sourceIds } = citedSources(message.citations);
  const idsKey = itemIds.join("|");

  useEffect(() => {
    if (!idsKey) return;
    let live = true;
    Promise.all(idsKey.split("|").map((id) => api.readItem(tenantId, id, message.lang).catch(() => null))).then(
      (found) => {
        if (live) setItems(found.filter((item): item is KnowledgeItem => item !== null));
      },
    );
    return () => {
      live = false;
    };
  }, [tenantId, idsKey, message.lang]);

  if (items.length === 0) return null;
  const seen = new Set<string>();
  const cards: SourceCard[] = [];
  for (const item of items) {
    for (const source of item.sources) {
      if (sourceIds.has(source.source_id) && !seen.has(source.source_id)) {
        seen.add(source.source_id);
        cards.push({ ...source, label: cards.length + 1 });
      }
    }
  }
  return (
    <div className="stack" data-testid="answer-sources">
      <ul className="small">
        {items.map((item) => (
          <li key={item.item_id}>
            <Link href={`/dashboard/knowledge/${encodeURIComponent(item.item_id)}?lang=${encodeURIComponent(item.lang ?? message.lang)}`}>
              {t("as.openItem")}: <bdi>{item.title ?? item.item_id}</bdi>
            </Link>
          </li>
        ))}
      </ul>
      <SourceCards sources={cards} />
    </div>
  );
}

function MessageView({ tenantId, message }: { tenantId: string; message: ChatMessage }) {
  const t = useT();
  const mine = message.role === "user";
  const text = message.status === "error" ? t(errorKey(message.text)) : message.text;
  return (
    <li className={`card chat-${message.role}`} data-testid={`message-${message.role}`}>
      <p className="muted small">{mine ? t("as.you") : t("as.bot")}</p>
      <p className="chat-text" lang={message.lang} dir={contentDir(message.lang)}>
        {text}
      </p>
      {message.status === "fallback" ? (
        <p className="notice small" role="note">
          {t("as.fallback")}
        </p>
      ) : null}
      {message.status === "answered" ? <AnswerSources tenantId={tenantId} message={message} /> : null}
    </li>
  );
}

/**
 * The assistant chat. The question stays in component state (never in the
 * URL). Every question carries an idempotency key that is kept for a resend
 * after a network failure and dropped once the server has answered.
 */
export default function AssistantPage() {
  const t = useT();
  const locale = useLocale();
  const { tenantId } = useReadySession();
  const [status, setStatus] = useState<AIStatus | null>(null);
  const [limits, setLimits] = useState<AILimits | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [lang, setLang] = useState<Locale>(locale);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [redacted, setRedacted] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const requestKey = useRef<string | null>(null);

  const fail = (e: unknown) => setError(e instanceof ApiError ? e.code : "network_error");

  const refreshList = useCallback(
    () => api.listConversations(tenantId).then(setConversations).catch(fail),
    [tenantId],
  );

  async function open(id: string) {
    try {
      setDetail(await api.readConversation(tenantId, id));
      setError(null);
      setRedacted(false);
    } catch (e) {
      fail(e);
    }
  }

  useEffect(() => {
    api
      .aiStatus(tenantId)
      .then(setStatus)
      .catch(fail);
    api
      .aiLimits(tenantId)
      .then(setLimits)
      .catch(() => undefined); // the usage view is optional
    void refreshList();
  }, [tenantId, refreshList]);

  function startNew() {
    setDetail(null);
    setError(null);
    setRedacted(false);
    setLang(locale);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || pending) return;
    setPending(true);
    setError(null);
    const key = requestKey.current ?? newRequestKey();
    requestKey.current = key;
    let id = detail?.conversation_id ?? null;
    try {
      if (!id) {
        const created = await api.createConversation(tenantId, titleFrom(text), lang);
        id = created.conversation_id;
        setDetail({ ...created, messages: [] });
      }
      const exchange = await api.ask(tenantId, id, text, key);
      requestKey.current = null;
      setQuestion("");
      setRedacted(exchange.redacted.length > 0);
    } catch (e) {
      if (e instanceof ApiError) requestKey.current = null; // the server decided; a resend is a new question
      fail(e);
    } finally {
      if (id) {
        await api
          .readConversation(tenantId, id)
          .then(setDetail)
          .catch(() => undefined);
      }
      await refreshList();
      setPending(false);
    }
  }

  async function rename(id: string, title: string) {
    try {
      await api.renameConversation(tenantId, id, title);
      setRenaming(null);
      await refreshList();
      if (detail?.conversation_id === id) await open(id);
    } catch (e) {
      fail(e);
    }
  }

  async function remove(id: string) {
    try {
      await api.deleteConversation(tenantId, id);
      if (detail?.conversation_id === id) startNew();
      await refreshList();
    } catch (e) {
      fail(e);
    }
  }

  async function removeAll() {
    try {
      await api.deleteAllConversations(tenantId);
      setConfirmAll(false);
      startNew();
      await refreshList();
    } catch (e) {
      fail(e);
    }
  }

  const on = status?.state === "on";
  const quota = limits?.token_quota;
  const activeLang = detail && isLocale(detail.lang) ? detail.lang : lang;

  return (
    <div className="assistant">
      <aside className="card stack assistant-list" aria-label={t("as.conversations")}>
        <h2>{t("as.conversations")}</h2>
        <button type="button" className="button-secondary" onClick={startNew}>
          {t("as.newConversation")}
        </button>
        {conversations.length === 0 ? <p className="muted">{t("as.noConversations")}</p> : null}
        <ul className="stack">
          {conversations.map((c) => (
            <li key={c.conversation_id} data-testid="conversation">
              {renaming === c.conversation_id ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const title = String(new FormData(e.currentTarget).get("title") ?? "").trim();
                    if (title) void rename(c.conversation_id, title);
                  }}
                >
                  <input name="title" defaultValue={c.title} maxLength={120} aria-label={t("as.rename")} />
                  <button type="submit" className="button-secondary">
                    {t("save")}
                  </button>
                  <button type="button" className="button-secondary" onClick={() => setRenaming(null)}>
                    {t("as.cancel")}
                  </button>
                </form>
              ) : (
                <>
                  <button
                    type="button"
                    className="link-button"
                    aria-current={detail?.conversation_id === c.conversation_id ? "true" : undefined}
                    onClick={() => void open(c.conversation_id)}
                  >
                    <bdi>{c.title}</bdi>
                  </button>{" "}
                  <button type="button" className="link-button small" onClick={() => setRenaming(c.conversation_id)}>
                    {t("as.rename")}
                  </button>{" "}
                  <button type="button" className="link-button small" onClick={() => void remove(c.conversation_id)}>
                    {t("as.delete")}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
        {conversations.length > 0 ? (
          confirmAll ? (
            <div>
              <button type="button" className="button-secondary" onClick={() => void removeAll()}>
                {t("as.confirmDeleteAll")}
              </button>{" "}
              <button type="button" className="button-secondary" onClick={() => setConfirmAll(false)}>
                {t("as.cancel")}
              </button>
            </div>
          ) : (
            <button type="button" className="button-secondary" onClick={() => setConfirmAll(true)}>
              {t("as.deleteAll")}
            </button>
          )
        ) : null}
        {quota && quota.limit !== null && quota.used !== null ? (
          <p className="muted small" data-testid="ai-usage">
            {t("as.usage")}: {quota.used} / {quota.limit} {t("as.usageTokens")}
          </p>
        ) : null}
      </aside>

      <section className="stack assistant-chat">
        <h1>{t("as.title")}</h1>
        <p className="muted small">{t("as.intro")}</p>
        {status && !on ? (
          <p role="status">
            {status.state === "consent_outdated"
              ? t("aiConsentOutdated")
              : status.state === "unavailable"
                ? t("aiUnavailable")
                : t("as.turnOn")}{" "}
            {status.state !== "unavailable" ? <Link href="/dashboard/settings">{t("settings")}</Link> : null}
          </p>
        ) : null}
        {detail && detail.messages.length > 0 ? (
          <ol className="stack chat" aria-live="polite">
            {detail.messages.map((m) => (
              <MessageView key={m.message_id} tenantId={tenantId} message={m} />
            ))}
          </ol>
        ) : null}
        {pending ? <p role="status">{t("as.waiting")}</p> : null}
        {redacted ? (
          <p className="notice small" role="note" data-testid="redacted-notice">
            {t("as.redacted")}
          </p>
        ) : null}
        {error ? <p role="alert">{error === "network_error" ? t("errorTitle") : t(errorKey(error))}</p> : null}
        <form className="card stack" onSubmit={(e) => void send(e)}>
          <label className="field">
            <span>{t("as.question")}</span>
            <textarea
              name="question"
              rows={3}
              maxLength={2000}
              autoComplete="off"
              placeholder={t("as.placeholder")}
              value={question}
              disabled={!on}
              onChange={(e) => {
                setQuestion(e.target.value);
                requestKey.current = null; // a changed question is a new request
              }}
            />
          </label>
          <label className="field">
            <span>{t("as.answerLanguage")}</span>
            <select
              name="lang"
              value={activeLang}
              disabled={Boolean(detail)}
              onChange={(e) => isLocale(e.target.value) && setLang(e.target.value)}
            >
              {LOCALES.map((code) => (
                <option key={code} value={code}>
                  {LANGUAGE_NAMES[code]}
                </option>
              ))}
            </select>
          </label>
          <p className="muted small">{t("aiConsentNote")}</p>
          <div>
            <button type="submit" className="button" disabled={!on || pending || !question.trim()}>
              {t("as.send")}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
