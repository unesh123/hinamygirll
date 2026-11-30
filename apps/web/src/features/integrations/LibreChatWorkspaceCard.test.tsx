import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LibreChatWorkspaceCard } from "./LibreChatWorkspaceCard";
import {
  LIBRECHAT_LOCAL_STORAGE_KEY,
  sanitizeLibreChatUrl,
} from "./librechatLink";
import {
  createInitialAgentTurnState,
  parseAgentEventEnvelope,
  reduceAgentTurnEvent,
} from "../chat/contracts/agentEvents";

afterEach(() => {
  cleanup();
  window.localStorage.removeItem(LIBRECHAT_LOCAL_STORAGE_KEY);
  vi.restoreAllMocks();
});

describe("librechatLink safety & LibreChatWorkspaceCard", () => {
  it("accepts http/https URLs without userinfo and rejects dangerous schemes", () => {
    expect(sanitizeLibreChatUrl("http://127.0.0.1:3080/")).toBe("http://127.0.0.1:3080");
    expect(sanitizeLibreChatUrl("https://chat.example.org")).toBe("https://chat.example.org");
    expect(sanitizeLibreChatUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeLibreChatUrl("data:text/html,<script>alert(1)</script>")).toBeNull();
    expect(sanitizeLibreChatUrl("http://admin:pass@127.0.0.1:3080")).toBeNull();
  });

  it("renders a separate external tab link without an iframe or shared tokens", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({
        librechat: {
          enabled: true,
          url: "http://127.0.0.1:3080",
          isolatedDatabase: true,
          iframeAllowed: false,
        },
      }),
    } as Response);

    const { container } = render(<LibreChatWorkspaceCard />);
    const link = await screen.findByTestId("librechat-external-link");
    expect(link).toHaveAttribute("href", "http://127.0.0.1:3080");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(container.querySelector("iframe")).toBeNull();
  });

  it("rejects malformed/credentialed URL edits with an alert", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: false } as Response);
    render(<LibreChatWorkspaceCard />);
    const input = screen.getByLabelText("LibreChat URL");
    fireEvent.change(input, { target: { value: "http://user:pw@localhost:3080" } });
    fireEvent.submit(input.closest("form")!);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("agentEvents Zod envelope & codex specialist normalization", () => {
  it("rejects malformed event envelopes and handles safe codex events", () => {
    expect(parseAgentEventEnvelope({})).toBeNull();
    expect(parseAgentEventEnvelope({ type: "text.delta", delta: "hi", sequence: 1 })).not.toBeNull();

    let state = createInitialAgentTurnState();
    state = reduceAgentTurnEvent(state, { type: "codex.event", event: "reasoning" });
    expect(state.thought).toBe("");
    state = reduceAgentTurnEvent(state, { type: "codex.message", text: "Verified read-only finding." });
    expect(state.streamedText).toContain("Verified read-only finding.");
    state = reduceAgentTurnEvent(state, { type: "codex.result", success: true });
    expect(state.phase).toBe("done");
  });
});
