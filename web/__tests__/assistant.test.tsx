import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import AssistantPage from "@/app/dashboard/assistant/page";
import {
  ApiError,
  api,
  createApiClient,
  type ChatMessage,
  type ConversationDetail,
  type KnowledgeItem,
} from "@/lib/api";
import { citedSources, errorKey, titleFrom } from "@/lib/assistant";
import { t } from "@/lib/i18n";
import { LocaleProvider } from "@/lib/locale-context";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard/assistant",
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn() }),
}));
vi.mock("@/components/AuthGate", () => ({
  useReadySession: () => ({ status: "ready", userId: "u-1", tenantId: "t-1" }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const CONVERSATION = {
  conversation_id: "c-1",
  title: "Wat kost een paspoort?",
  lang: "nl",
  created_at: "2026-12-21T10:00:00Z",
  last_activity_at: "2026-12-21T10:00:00Z",
};

function message(over: Partial<ChatMessage>): ChatMessage {
  return {
    message_id: "m-1",
    role: "assistant",
    text: "",
    lang: "nl",
    status: "answered",
    created_at: "2026-12-21T10:00:00Z",
    citations: [],
    ...over,
  };
}

const QUESTION = message({ message_id: "q-1", role: "user", text: "Wat kost een paspoort?", status: null });
const ANSWER = message({
  message_id: "a-1",
  text: "De kosten zijn 300 MAD [F1].",
  citations: [{ label: "S1", item_id: "fixture.passport-renewal", fact_id: null, source_id: "src-a" }],
});

const ITEM: KnowledgeItem = {
  item_id: "fixture.passport-renewal",
  kind: "procedure",
  status: "current",
  version: 1,
  review_due_at: "2027-06-01",
  superseded_by: null,
  country_scope: ["NL"],
  consulate_scope: [],
  lang: "nl",
  available_langs: ["nl"],
  title: "Paspoort verlengen",
  body: "",
  verified_at: "2026-11-01",
  sources: [
    {
      label: 1,
      source_id: "src-a",
      title: "Passeport",
      publisher: "MAECAMRE",
      badge: "official",
      scope: "country:NL",
      verified_at: "2026-11-01",
      status: "current",
      url: "https://www.consulat.ma/fr/passeport",
      locator: null,
    },
  ],
};

function setup(state: "on" | "off", answer: ChatMessage = ANSWER) {
  vi.spyOn(api, "aiStatus").mockResolvedValue({ state, consent_granted: state === "on", consent_version: "v1" });
  vi.spyOn(api, "aiLimits").mockRejectedValue(new ApiError(403, "forbidden"));
  const list = vi.spyOn(api, "listConversations").mockResolvedValue([]);
  const create = vi.spyOn(api, "createConversation").mockResolvedValue(CONVERSATION);
  const ask = vi
    .spyOn(api, "ask")
    .mockResolvedValue({ question: QUESTION, answer, redacted: ["email"] });
  const detail: ConversationDetail = { ...CONVERSATION, messages: [QUESTION, answer] };
  vi.spyOn(api, "readConversation").mockResolvedValue(detail);
  vi.spyOn(api, "readItem").mockResolvedValue(ITEM);
  render(
    <LocaleProvider locale="nl">
      <AssistantPage />
    </LocaleProvider>,
  );
  return { list, create, ask };
}

async function askQuestion(text = "Wat kost een paspoort?") {
  const box = await screen.findByLabelText(t("nl", "as.question"));
  await waitFor(() => expect((box as HTMLTextAreaElement).disabled).toBe(false));
  fireEvent.change(box, { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: t("nl", "as.send") }));
}

describe("assistant helpers", () => {
  it("maps every backend code to a message and unknown codes to the generic one", () => {
    expect(errorKey("ai_busy")).toBe("as.error.ai_busy");
    expect(errorKey("ai_rate_limited")).toBe("as.error.ai_rate_limited");
    expect(errorKey("something_new")).toBe("as.error.ai_error");
  });

  it("builds a short title and lists cited items and sources once", () => {
    expect(titleFrom("  a\n b ")).toBe("a b");
    expect(titleFrom("x".repeat(80))).toHaveLength(60);
    const cited = citedSources([
      { label: "S1", item_id: "i", fact_id: null, source_id: "s" },
      { label: "S2", item_id: "i", fact_id: null, source_id: "s" },
      { label: "F1", item_id: null, fact_id: "f", source_id: null },
    ]);
    expect(cited.itemIds).toEqual(["i"]);
    expect([...cited.sourceIds]).toEqual(["s"]);
  });

  it("sends the question with its Idempotency-Key", async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }));
    await createApiClient(fetchImpl).ask("t-1", "c-1", "vraag", "key-1");
    const [path, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/v1/tenants/t-1/assistant/conversations/c-1/messages");
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>)["Idempotency-Key"]).toBe("key-1");
    expect(JSON.parse(String(init.body))).toEqual({ text: "vraag" });
  });
});

describe("assistant page", () => {
  it("asks in a new conversation and shows the cited answer with its sources", async () => {
    const { create, ask } = setup("on");
    await askQuestion();
    expect(await screen.findByText("De kosten zijn 300 MAD [F1].")).toBeTruthy();
    expect(create).toHaveBeenCalledWith("t-1", "Wat kost een paspoort?", "nl");
    expect(ask).toHaveBeenCalledWith("t-1", "c-1", "Wat kost een paspoort?", expect.any(String));
    expect(screen.getByTestId("redacted-notice")).toBeTruthy();
    const link = await screen.findByTestId("source-link");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(screen.getByRole("link", { name: /Paspoort verlengen/ }).getAttribute("href")).toBe(
      "/dashboard/knowledge/fixture.passport-renewal?lang=nl",
    );
  });

  it("shows the fallback note and no sources for a blocked answer", async () => {
    setup("on", message({ message_id: "a-2", status: "fallback", text: "Geen antwoord.\n- MAECAMRE: https://x" }));
    await askQuestion();
    expect(await screen.findByText(t("nl", "as.fallback"))).toBeTruthy();
    expect(screen.queryByTestId("answer-sources")).toBeNull();
  });

  it("keeps the form closed while AI is off", async () => {
    const { ask } = setup("off");
    expect(await screen.findByText(t("nl", "as.turnOn"), { exact: false })).toBeTruthy();
    expect((screen.getByLabelText(t("nl", "as.question")) as HTMLTextAreaElement).disabled).toBe(true);
    expect(ask).not.toHaveBeenCalled();
  });

  it("shows the message for an error code and reuses the key only after a network failure", async () => {
    const { ask } = setup("on");
    ask.mockRejectedValueOnce(new TypeError("offline")).mockRejectedValueOnce(new ApiError(503, "ai_busy"));
    await askQuestion();
    expect((await screen.findByRole("alert")).textContent).toBe(t("nl", "errorTitle"));
    const send = screen.getByRole("button", { name: t("nl", "as.send") }) as HTMLButtonElement;
    await waitFor(() => expect(send.disabled).toBe(false));
    fireEvent.click(send);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe(t("nl", "as.error.ai_busy")));
    const keys = ask.mock.calls.map((call) => call[3]);
    expect(keys[0]).toBe(keys[1]);
  });

  it("shows a stored error answer as its message, not its code", async () => {
    setup("on", message({ message_id: "a-3", status: "error", text: "ai_quota" }));
    await askQuestion();
    expect(await screen.findByText(t("nl", "as.error.ai_quota"))).toBeTruthy();
  });
});
