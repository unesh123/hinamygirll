import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RunTrace } from "./RunTrace";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
describe("canonical task receipts", () => {
  it("shows real results once and binds approval to the recorded token", async () => {
    let state: any = { status: "waiting_approval", pending: { approvalId: "token-1", tool: "send_email", arguments: { subject: "Draft" } } };
    let controller: ReadableStreamDefaultController<Uint8Array>;
    let closed = false;
    const emit = (event: any) => controller.enqueue(new TextEncoder().encode("data: " + JSON.stringify(event) + "\n\n"));
    const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/chat")) return new Response(JSON.stringify(state), { status: 200 });
      if (url.includes("/events?")) return new Response(new ReadableStream<Uint8Array>({ start(value) {
        controller = value;
        init?.signal?.addEventListener("abort", () => { if (!closed) { closed = true; controller.close(); } });
      } }), { headers: { "Content-Type": "text/event-stream" } });
      if (url.endsWith("/approve")) {
        state = { status: "succeeded", finalPlan: { displayText: "Sent with the recorded approval." } };
        emit({ id: "done", runId: "run_chat_1", seq: 3, type: "run.finished", payload: { status: "succeeded" } });
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetcher);
    render(<RunTrace runId="run_chat_1" />);
    expect(await screen.findByRole("button", { name: "Approve action" })).toBeVisible();
    await waitFor(() => expect(controller!).toBeDefined());
    const result = { id: "receipt", runId: "run_chat_1", seq: 1, type: "tool.result", payload: { tool: "file_read", result: "actual canary" } };
    emit(result); emit(result);
    expect(await screen.findByText(/file_read/)).toBeVisible();
    expect(screen.getAllByText(/file_read/)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Approve action" }));
    await waitFor(() => expect(fetcher).toHaveBeenCalledWith(expect.stringContaining("/approve"), expect.objectContaining({ body: JSON.stringify({ approvalId: "token-1" }) })));
    expect(await screen.findByText("Sent with the recorded approval.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Stop task" })).toBeNull();
  });

  it("shows failure diagnostics without inventing a successful result", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => url.endsWith("/chat")
      ? new Response(JSON.stringify({ status: "failed" }))
      : new Response('data: {"id":"error","runId":"run_chat_bad","seq":1,"type":"error","payload":{"code":"PROVIDER_KEY_INVALID","message":"Upstream 401"}}\n\nevent: end\ndata: [DONE]\n\n')));
    render(<RunTrace runId="run_chat_bad" />);
    expect(await screen.findByText(/Task · failed/)).toBeVisible();
    expect(await screen.findByText("Diagnostic")).toBeVisible();
    expect(screen.queryByText(/Task · succeeded/)).toBeNull();
  });
});
