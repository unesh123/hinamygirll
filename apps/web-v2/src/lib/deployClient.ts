import { authHeaders, getBackendUrl } from '@/lib/backend';

export type DeployTarget = 'vercel' | 'github-pr' | 'cloudflare-pages';
export type SftpProtocol = 'ftps' | 'sftp' | 'ftp';

export interface DeployProviderStatus {
  id: DeployTarget;
  name: string;
  configured: boolean;
  requiredEnv: string[];
  missingEnv: string[];
  dryRunReady: boolean;
  liveSupported?: boolean;
  docsUrl: string;
}

export interface VaultCredentialStatus {
  key: string;
  configured: boolean;
  source: 'user_vault' | 'server_env' | null;
  hint: string;
  updatedAt: string | null;
}

export interface DeployManifest {
  mode: 'dry_run';
  liveDeployExecuted: boolean;
  target: DeployTarget;
  targetName: string;
  projectId: string;
  bundleSha256: string;
  fileCount: number;
  files: { path: string; sizeBytes: number }[];
  configured: boolean;
  missingEnv: string[];
  requiredEnv: string[];
  docsUrl: string;
  steps: string[];
}

export interface DeployReceipt {
  deployId: string;
  projectId: string;
  target: string;
  mode: string;
  status: string;
  url: string | null;
  detail: Record<string, unknown>;
  createdAt: string;
}

export interface SftpPlan {
  mode: 'dry_run';
  protocol: SftpProtocol;
  remoteDir: string;
  counts: { upload: number; overwrite: number; unchanged: number; skipped: number };
  fileCount: number;
  actions: { path: string; remotePath?: string; action: string; sizeBytes?: number; reason?: string }[];
  sftpDriverAvailable: boolean;
}

export interface StreamEvent {
  type: 'meta' | 'stdout' | 'stderr' | 'error' | 'done';
  line?: string;
  message?: string;
  exit_code?: number;
  status?: string;
  duration_ms?: number;
  files_written?: number;
  persistent?: boolean;
}

function baseUrl(): string {
  const base = getBackendUrl().replace(/\/$/, '');
  if (!base) throw new Error('Connect the HINA backend first.');
  return base;
}

async function reqJson<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${baseUrl()}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authHeaders(), ...(init?.headers || {}) },
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const detail = (data as { detail?: unknown }).detail;
    const msg =
      typeof detail === 'string'
        ? detail
        : detail && typeof detail === 'object' && 'message' in detail
          ? String((detail as { message: unknown }).message)
          : `Request failed (HTTP ${r.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export async function fetchDeployProviders(): Promise<DeployProviderStatus[]> {
  const d = await reqJson<{ providers: DeployProviderStatus[] }>('/api/v1/deploy/providers');
  return d.providers || [];
}

export async function fetchVaultCredentials(): Promise<VaultCredentialStatus[]> {
  const d = await reqJson<{ credentials: VaultCredentialStatus[] }>('/api/v1/deploy/credentials');
  return d.credentials || [];
}

export async function saveVaultCredential(key: string, value: string): Promise<VaultCredentialStatus> {
  const d = await reqJson<{ credential: VaultCredentialStatus }>('/api/v1/deploy/credentials', {
    method: 'PUT',
    body: JSON.stringify({ key, value }),
  });
  return d.credential;
}

export async function deleteVaultCredential(key: string): Promise<void> {
  await reqJson(`/api/v1/deploy/credentials/${encodeURIComponent(key)}`, { method: 'DELETE' });
}

export async function fetchDeployHistory(limit = 20): Promise<DeployReceipt[]> {
  const d = await reqJson<{ items: DeployReceipt[] }>(`/api/v1/deploy/history?limit=${limit}`);
  return d.items || [];
}

export async function requestDeployPreview(input: {
  target: DeployTarget;
  projectId: string;
}): Promise<DeployManifest> {
  const d = await reqJson<{ manifest: DeployManifest }>('/api/v1/deploy/preview', {
    method: 'POST',
    body: JSON.stringify({ target: input.target, projectId: input.projectId, live: false }),
  });
  return d.manifest;
}

export async function executeLiveDeploy(input: {
  target: DeployTarget;
  projectId: string;
  approved: boolean;
  environment?: 'preview' | 'production';
  githubOwner?: string;
  githubRepo?: string;
  baseBranch?: string;
  prTitle?: string;
}): Promise<{ deploy: Record<string, unknown>; receipt: DeployReceipt }> {
  return reqJson('/api/v1/deploy/execute', {
    method: 'POST',
    body: JSON.stringify({ ...input, live: true }),
  });
}

export async function pollVercelStatus(deploymentId: string): Promise<{
  deploymentId: string;
  readyState: string;
  url: string;
  errorMessage?: string | null;
  logs: string[];
}> {
  const d = await reqJson<{
    deployment: {
      deploymentId: string;
      readyState: string;
      url: string;
      errorMessage?: string | null;
      logs: string[];
    };
  }>(`/api/v1/deploy/vercel/${encodeURIComponent(deploymentId)}`);
  return d.deployment;
}

export async function requestSftpPlan(input: {
  projectId: string;
  remoteDir: string;
  protocol: SftpProtocol;
  allowInsecureFtp?: boolean;
}): Promise<SftpPlan> {
  const d = await reqJson<{ plan: SftpPlan }>('/api/v1/deploy/sftp/plan', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return d.plan;
}

export async function executeSftpSync(input: {
  projectId: string;
  remoteDir: string;
  protocol: SftpProtocol;
  approved: boolean;
  allowInsecureFtp?: boolean;
  host?: string;
  port?: number;
  username?: string;
  password?: string;
}): Promise<{ sync: Record<string, unknown>; receipt: DeployReceipt }> {
  return reqJson('/api/v1/deploy/sftp/sync', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export async function verifyFullstack(projectId: string): Promise<{
  passed: boolean;
  stack: { stack: string; sqlMigrations: string[]; requiredEnvKeys: string[]; fileCount: number };
  migrations: { status: string; passed: boolean; checked: number; errors: string[] };
  build: { passed?: boolean; backend?: string };
  liveUrl?: string | null;
  zipUrl?: string | null;
}> {
  return reqJson('/api/v1/fullstack/verify', {
    method: 'POST',
    body: JSON.stringify({ projectId, highSecurity: false, runPlaywright: false }),
  });
}

export async function streamSandboxExec(
  projectId: string,
  command: string,
  onEvent: (ev: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch(`${baseUrl()}/api/computer/projects/${encodeURIComponent(projectId)}/exec/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ command, cwd: '.', require_high_security: true, timeout_seconds: 120 }),
    signal,
  });
  if (!r.ok || !r.body) {
    const errText = await r.text().catch(() => '');
    throw new Error(errText.slice(0, 200) || `Stream failed (HTTP ${r.status})`);
  }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const parts = buf.split('\n\n');
    buf = parts.pop() || '';
    for (const part of parts) {
      const line = part.trim();
      if (!line.startsWith('data:')) continue;
      const jsonStr = line.slice(5).trim();
      if (!jsonStr) continue;
      try {
        onEvent(JSON.parse(jsonStr) as StreamEvent);
      } catch {
        // ignore malformed partial frame
      }
    }
  }
}
