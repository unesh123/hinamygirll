/**
 * POST a tool call to /api/v1/tools/execute and complete the server approval
 * handshake when the server asks for it.
 *
 * High-risk tools answer 409 `approval_required` with a single-use token. The
 * token only becomes valid after a separate /approvals/confirm call, which we
 * make ONLY when the user clicked Approve for this exact call
 * (approvalSource === "user"). Standing consent never confirms a high-risk tool.
 */
export type ToolApprovalSource = "user" | "standing-consent";

export interface ExecuteToolResult {
  response: Response;
  payload: any;
}

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

const JSON_HEADERS = { "Content-Type": "application/json" };

async function readJson(response: Response): Promise<any> {
  return response.json().catch(() => ({}));
}

export async function executeToolWithApproval(
  request: Record<string, unknown>,
  approvalSource: ToolApprovalSource,
  fetchImpl: FetchLike = fetch,
): Promise<ExecuteToolResult> {
  const post = (extra: Record<string, unknown> = {}) =>
    fetchImpl("/api/v1/tools/execute", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ ...request, confirmed: true, approvalSource, ...extra }),
    });

  let response = await post();
  let payload = await readJson(response);

  const challenged =
    response.status === 409 &&
    payload?.status === "approval_required" &&
    typeof payload?.approvalToken === "string" &&
    payload.approvalToken.length > 0;

  if (challenged && approvalSource === "user") {
    const token: string = payload.approvalToken;
    const confirm = await fetchImpl("/api/v1/tools/approvals/confirm", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ approvalToken: token }),
    });
    if (!confirm.ok) {
      const detail = await readJson(confirm);
      return {
        response: confirm,
        payload: { ...detail, error: detail?.message || detail?.detail || "The server refused this approval." },
      };
    }
    response = await post({ approvalToken: token });
    payload = await readJson(response);
  }
  return { response, payload };
}

/** Best human-readable error text from a HINAA error payload. */
export function toolErrorMessage(payload: any, status: number): string {
  const detail = payload?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (detail && typeof detail === "object" && typeof detail.message === "string") return detail.message;
  if (typeof payload?.message === "string" && payload.message) return payload.message;
  if (typeof payload?.error === "string" && payload.error) return payload.error;
  return `Action failed (${status})`;
}
