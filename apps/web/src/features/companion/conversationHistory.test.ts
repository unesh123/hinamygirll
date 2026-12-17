/**
 * The history sent with a turn is the model's whole memory of the conversation.
 * It must be the live transcript (not a snapshot from an earlier render), and a
 * regenerate/edit must send exactly the truncated transcript it resends from.
 */
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { buildMockPlan } from "../providers/mockConversationProvider";
import type { ProviderRuntimeSelection } from "../providers/utils/resolveProviderSelection";
import { useCompanionController } from "./useCompanionController";

const routing = { activeMode: "claude", useBackend: true } as unknown as ProviderRuntimeSelection;

type StreamBody = { providerMode?: string; text: string; language?: string; history?: Array<{ role: string; content: string }> };

function replyStream(reply: string): Response {
  const plan = buildMockPlan(reply, "hinaa");
  plan.displayText = reply;
  plan.spokenText = reply;
  const lines = [{ type: "text.delta", delta: reply }, { type: "plan", plan }];
  return new Response(lines.map((line) => `${JSON.stringify(line)}\n`).join(""), {
    headers: { "Content-Type": "application/x-ndjson" },
  });
}

describe("conversation history sent with each turn", () => {
  let turnBodies: StreamBody[];

  beforeEach(() => {
    localStorage.clear();
    turnBodies = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
        if (String(url).includes("/conversations/turns:stream")) {
          const body = JSON.parse(String(init?.body)) as StreamBody;
          turnBodies.push(body);
          return replyStream(`Reply to ${body.text}.`);
        }
        return Response.json({}, { status: 404 });
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function renderController(languagePolicy: "en-US" | "auto" = "en-US") {
    return renderHook(() => useCompanionController({ routing, languagePolicy }));
  }

  it("uses server memory and approvals for connected mock mode without switching models", async () => {
    const mockRouting = { ...routing, activeMode: "mock" } as ProviderRuntimeSelection;
    const { result } = renderHook(() => useCompanionController({
      routing: mockRouting, languagePolicy: "en-US", backendConnected: true,
    }));
    await act(async () => { await result.current.sendText("My name is Amethyst."); });
    expect(turnBodies).toHaveLength(1);
    expect(turnBodies[0].providerMode).toBe("mock");
  });

  it("keeps the chosen mock model when backend execution is explicitly requested", async () => {
    const mockRouting = { ...routing, activeMode: "mock" } as ProviderRuntimeSelection;
    const { result } = renderHook(() => useCompanionController({
      routing: mockRouting, languagePolicy: "en-US",
    }));
    await act(async () => { await result.current.sendText("Save this assertion.", { forceBackend: true }); });
    expect(turnBodies).toHaveLength(1);
    expect(turnBodies[0].providerMode).toBe("mock");
  });

  it("preserves explicit mock mode through the backend when browser mocks are forbidden", async () => {
    vi.stubEnv("PROD", true);
    vi.stubEnv("VITE_ALLOW_MOCK", "false");
    try {
      const mockRouting = { ...routing, activeMode: "mock" } as ProviderRuntimeSelection;
      const { result } = renderHook(() => useCompanionController({
        routing: mockRouting, languagePolicy: "en-US",
      }));
      await act(async () => { await result.current.sendText("My name is Amethyst."); });
      expect(turnBodies).toHaveLength(1);
      expect(turnBodies[0].providerMode).toBe("mock");
    } finally { vi.unstubAllEnvs(); }
  });

  it("includes the previous exchange in the next turn", async () => {
    const { result } = renderController();
    await act(async () => {
      await result.current.sendText("first question");
    });
    await act(async () => {
      await result.current.sendText("second question");
    });

    expect(turnBodies).toHaveLength(2);
    expect(turnBodies[1].history).toEqual(
      expect.arrayContaining([
        { role: "user", content: "first question" },
        { role: "assistant", content: "Reply to first question." },
      ]),
    );
  });

  it("resends from a truncated transcript and replaces what follows it", async () => {
    const { result } = renderController();
    await act(async () => {
      await result.current.sendText("original");
    });
    const greetingOnly = result.current.messages.slice(0, 1);

    await act(async () => {
      await result.current.sendText("edited", { historyBase: greetingOnly });
    });

    expect(turnBodies[1].history).toEqual([{ role: "assistant", content: greetingOnly[0].text }]);
    await waitFor(() => {
      expect(result.current.messages.map((message) => message.text)).toEqual([
        greetingOnly[0].text,
        "edited",
        "Reply to edited.",
      ]);
    });
  });

  it("sends an explicitly empty history when resending the very first message", async () => {
    const { result } = renderController();
    await act(async () => {
      await result.current.sendText("again", { historyBase: [] });
    });
    expect(turnBodies[0].history).toEqual([]);
  });

  it.each([
    ["मलाई यो project बुझाउनुहोस्", "ne-NP"],
    ["मुझे यह project समझाओ", "hi-IN"],
    ["k cha babe, malai help gara", "mixed"],
    ["Explain the deploy plan", "mixed"],
  ])("labels %s as %s under the auto policy so Nepali is never sent as Hindi", async (text, expected) => {
    const { result } = renderController("auto");
    await act(async () => {
      await result.current.sendText(text);
    });
    expect(turnBodies[0].language).toBe(expected);
  });

  it("keeps a fixed English policy", async () => {
    const { result } = renderController("en-US");
    await act(async () => {
      await result.current.sendText("मलाई help गर");
    });
    expect(turnBodies[0].language).toBe("en-US");
  });
});
