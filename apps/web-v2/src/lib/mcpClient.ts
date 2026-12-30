/** Real multi-MCP connections client talking to `/mcp/servers*` (commit 700c69a7). */
import { authHeaders, getBackendUrl } from '@/lib/backend';

export type McpState = 'connected' | 'error' | 'disabled' | 'pending';

export interface McpServerInfo {
  name: string;
  transport: 'http' | 'stdio';
  url: string;
  command: string;
  args: string[];
  enabled: boolean;
  trusted: boolean;
  requiresConfirmation: boolean;
  state: McpState;
  tools: string[];
  toolCount: number;
  last_refreshed?: string | null;
  last_error?: string | null;
}

export interface McpStatusResponse {
  total: number;
  counts: Record<McpState, number>;
  servers: McpServerInfo[];
}

export interface McpRefreshAllResponse {
  total: number;
  succeeded: number;
  failed: number;
  skipped: number;
  syncedToolCount: number;
  servers: { name: string; status: string; toolCount: number; error?: string | null; reason?: string }[];
}

const api = (path: string) => `${getBackendUrl()}/v1${path}`;

async function jsonOrThrow<T>(res: Response, label: string): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`${label} failed (HTTP ${res.status}): ${text.slice(0, 200)}`);
  }
  return (await res.json()) as T;
}

export async function listMcpStatus(): Promise<McpStatusResponse> {
  const res = await fetch(api('/mcp/servers/status'), { headers: authHeaders() });
  return jsonOrThrow<McpStatusResponse>(res, 'MCP status');
}

export async function refreshAllMcp(includeDisabled = false): Promise<McpRefreshAllResponse> {
  const res = await fetch(api(`/mcp/servers/refresh-all?include_disabled=${includeDisabled ? 'true' : 'false'}`), {
    method: 'POST',
    headers: authHeaders(),
  });
  return jsonOrThrow<McpRefreshAllResponse>(res, 'Refresh all MCP servers');
}

export async function refreshMcpServer(name: string): Promise<void> {
  const res = await fetch(api(`/mcp/servers/${encodeURIComponent(name)}/refresh`), {
    method: 'POST',
    headers: authHeaders(),
  });
  await jsonOrThrow(res, `Refresh ${name}`);
}

export async function updateMcpServerState(name: string, patch: { enabled?: boolean; trusted?: boolean }): Promise<void> {
  const res = await fetch(api(`/mcp/servers/${encodeURIComponent(name)}/state`), {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(patch),
  });
  await jsonOrThrow(res, `Update ${name}`);
}

export async function upsertMcpServer(payload: {
  name: string;
  transport: 'http' | 'stdio';
  url?: string;
  command?: string;
  args?: string[];
  bearerEnv?: string;
  enabled?: boolean;
  trusted?: boolean;
}): Promise<void> {
  const res = await fetch(api('/mcp/servers'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  await jsonOrThrow(res, `Save ${payload.name}`);
}

export async function deleteMcpServer(name: string): Promise<void> {
  const res = await fetch(api(`/mcp/servers/${encodeURIComponent(name)}`), {
    method: 'DELETE',
    headers: authHeaders(),
  });
  await jsonOrThrow(res, `Delete ${name}`);
}

export interface McpCallResult {
  server: string;
  tool: string;
  isError: boolean;
  result: { content?: { type?: string; text?: string }[]; [key: string]: unknown };
}

export async function callMcpTool(input: {
  server: string;
  tool: string;
  arguments?: Record<string, unknown>;
  confirmed?: boolean;
  approvalSource?: 'model' | 'user';
}): Promise<McpCallResult> {
  const res = await fetch(api('/mcp/tools/call'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({
      server: input.server,
      tool: input.tool,
      arguments: input.arguments ?? {},
      confirmed: Boolean(input.confirmed),
      approvalSource: input.approvalSource ?? 'model',
    }),
  });
  return jsonOrThrow<McpCallResult>(res, `MCP call ${input.server}.${input.tool}`);
}
