import { describe, expect, it, vi } from "vitest";
import { executeToolWithApproval, toolErrorMessage } from "./executeTool";

function res(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("executeToolWithApproval", () => {
  it("runs a low-risk tool with one request", async () => {
    const fetchImpl = vi.fn().mockResolvedValueOnce(res(200, { status: "success" }));
    const { response, payload } = await executeToolWithApproval({ toolName: "web_search", parameters: {} }, "user", fetchImpl);
    expect(response.status).toBe(200);
    expect(payload.status).toBe("success");
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("confirms then re-posts with the token when the user approved", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(res(409, { status: "approval_required", approvalToken: "tok-1" }))
      .mockResolvedValueOnce(res(200, { status: "approved" }))
      .mockResolvedValueOnce(res(200, { status: "success" }));
    const { response } = await executeToolWithApproval({ toolName: "terminal_execute", parameters: { cmd: "ls" } }, "user", fetchImpl);
    expect(response.status).toBe(200);
    expect(fetchImpl.mock.calls[1][0]).toBe("/api/v1/tools/approvals/confirm");
    expect(JSON.parse(fetchImpl.mock.calls[1][1].body)).toEqual({ approvalToken: "tok-1" });
    const retry = JSON.parse(fetchImpl.mock.calls[2][1].body);
    expect(retry.approvalToken).toBe("tok-1");
    expect(retry.parameters).toEqual({ cmd: "ls" });
  });

  it("never confirms a high-risk tool under standing consent", async () => {
    const fetchImpl = vi.fn().mockResolvedValueOnce(res(409, { status: "approval_required", approvalToken: "tok-2" }));
    const { response, payload } = await executeToolWithApproval({ toolName: "terminal_execute", parameters: {} }, "standing-consent", fetchImpl);
    expect(response.status).toBe(409);
    expect(payload.status).toBe("approval_required");
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("surfaces a refused confirmation instead of running the tool", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(res(409, { status: "approval_required", approvalToken: "tok-3" }))
      .mockResolvedValueOnce(res(403, { message: "That approval is invalid" }));
    const { response, payload } = await executeToolWithApproval({ toolName: "x", parameters: {} }, "user", fetchImpl);
    expect(response.status).toBe(403);
    expect(payload.error).toBe("That approval is invalid");
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });
});

describe("toolErrorMessage", () => {
  it("prefers the server's message", () => {
    expect(toolErrorMessage({ detail: { message: "nope" } }, 403)).toBe("nope");
    expect(toolErrorMessage({ message: "Approve first" }, 409)).toBe("Approve first");
    expect(toolErrorMessage({}, 500)).toBe("Action failed (500)");
  });
});
