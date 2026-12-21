/** Assistant helpers (Phase 4): error codes to messages, keys, titles. */

import type { Citation } from "@/lib/api";
import type { MessageKey } from "@/lib/i18n";

const ERROR_CODES = [
  "ai_off",
  "ai_unavailable",
  "ai_quota",
  "ai_not_in_plan",
  "ai_busy",
  "ai_unconfirmed",
  "ai_error",
  "ai_rate_limited",
  "invalid_question",
  "request_in_progress",
  "conversation_not_found",
] as const;

/** The message for a backend error code; unknown codes get the generic one. */
export function errorKey(code: string): MessageKey {
  return (ERROR_CODES as readonly string[]).includes(code)
    ? (`as.error.${code}` as MessageKey)
    : "as.error.ai_error";
}

/** A new idempotency key for one question. */
export function newRequestKey(): string {
  return crypto.randomUUID();
}

/** A conversation title from its first question (the server redacts it). */
export function titleFrom(question: string): string {
  const flat = question.replace(/\s+/g, " ").trim();
  return flat.length <= 60 ? flat : `${flat.slice(0, 59).trimEnd()}…`;
}

/** The knowledge items and source ids an answer cites, each once. */
export function citedSources(citations: Citation[]): { itemIds: string[]; sourceIds: Set<string> } {
  const itemIds = [...new Set(citations.flatMap((c) => (c.item_id ? [c.item_id] : [])))];
  const sourceIds = new Set(citations.flatMap((c) => (c.source_id ? [c.source_id] : [])));
  return { itemIds, sourceIds };
}
