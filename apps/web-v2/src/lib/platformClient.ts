/** Typed client for HINA Long-Term Memory (`/v1/memory/*`), Proactive Autopilot (`/api/autopilot/*`), and Browser Tasks (`/v1/browser/*`). */
import { authHeaders, getBackendUrl } from '@/lib/backend';

export type MemoryScope = 'user' | 'project' | 'system' | 'session';
export type MemoryType = 'fact' | 'preference' | 'entity' | 'instruction' | 'procedure' | 'episode';

export interface MemoryItem {
  id: string;
  tenant_id: string;
  user_id?: string | null;
  project_id?: string | null;
  scope: MemoryScope;
  memory_type: MemoryType;
  content: string;
  trust_tier: string;
  confidence: number;
  is_active?: boolean;
  is_contradicted?: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface MemorySearchHit {
  record: MemoryItem;
  score: number;
  matched_terms: string[];
}

export interface AutopilotSchedule {
  schedule_id: string;
  name: string;
  goal: string;
  schedule_type: 'INTERVAL' | 'CRON' | 'ONCE';
  cron_expr?: string | null;
  interval_seconds?: number | null;
  timezone: string;
  status: string;
  permission_tier: string;
  run_count?: number;
  next_run_at?: string | null;
  created_at?: string;
}

export interface AutopilotJob {
  job_id: string;
  goal: string;
  status: string;
  schedule_id?: string | null;
  created_at?: string;
}

export interface BrowserTaskSummary {
  taskId: string;
  state: string;
  objective: string;
  startUrl?: string | null;
  currentUrl?: string | null;
  tabs?: { tab_id?: string; url?: string; title?: string }[];
  pendingApproval?: { approval_id?: string; reason?: string } | null;
}

const api = (p: string) => `${getBackendUrl()}${p}`;

async function jsonOrThrow<T>(res: Response, label: string): Promise<T> {
  if (!res.ok) {
    const txt = await res.text().catch(() => '');
    throw new Error(`${label} failed (HTTP ${res.status}): ${txt.slice(0, 240)}`);
  }
  return (await res.json()) as T;
}

export async function listMemories(opts?: {
  projectId?: string;
  scope?: MemoryScope;
  memoryType?: MemoryType;
  limit?: number;
  signal?: AbortSignal;
}): Promise<MemoryItem[]> {
  const qs = new URLSearchParams();
  if (opts?.projectId) qs.set('project_id', opts.projectId);
  if (opts?.scope) qs.set('scope', opts.scope);
  if (opts?.memoryType) qs.set('memory_type', opts.memoryType);
  qs.set('limit', String(opts?.limit ?? 40));
  const d = await jsonOrThrow<{ items: MemoryItem[] }>(
    await fetch(api(`/v1/memory/items?${qs.toString()}`), { headers: authHeaders(), signal: opts?.signal }),
    'List memories',
  );
  return d.items ?? [];
}

export async function createMemory(input: {
  content: string;
  scope?: MemoryScope;
  memoryType?: MemoryType;
  projectId?: string;
}): Promise<MemoryItem> {
  return jsonOrThrow<MemoryItem>(
    await fetch(api('/v1/memory/items'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        content: input.content,
        scope: input.scope ?? 'user',
        memory_type: input.memoryType ?? 'preference',
        project_id: input.projectId || undefined,
      }),
    }),
    'Save memory',
  );
}

export async function deleteMemory(itemId: string): Promise<void> {
  await jsonOrThrow(
    await fetch(api(`/v1/memory/items/${encodeURIComponent(itemId)}`), {
      method: 'DELETE',
      headers: authHeaders(),
    }),
    'Delete memory',
  );
}

export async function searchMemories(query: string, opts?: { projectId?: string; limit?: number; signal?: AbortSignal }): Promise<MemorySearchHit[]> {
  if (!query.trim()) return [];
  const d = await jsonOrThrow<{ results: MemorySearchHit[] }>(
    await fetch(api('/v1/memory/search'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      signal: opts?.signal,
      body: JSON.stringify({
        query: query.slice(0, 400),
        project_id: opts?.projectId || undefined,
        limit: opts?.limit ?? 6,
        token_budget: 2048,
      }),
    }),
    'Search memories',
  );
  return d.results ?? [];
}

export async function listAutopilotSchedules(): Promise<AutopilotSchedule[]> {
  const d = await jsonOrThrow<{ schedules: AutopilotSchedule[] }>(
    await fetch(api('/api/autopilot/schedules'), { headers: authHeaders() }),
    'List schedules',
  );
  return d.schedules ?? [];
}

export async function createAutopilotSchedule(input: {
  name: string;
  goal: string;
  intervalSeconds?: number;
  cronExpr?: string;
  timezone?: string;
}): Promise<AutopilotSchedule> {
  const isCron = Boolean(input.cronExpr?.trim());
  const d = await jsonOrThrow<{ schedule: AutopilotSchedule }>(
    await fetch(api('/api/autopilot/schedules'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        name: input.name,
        goal: input.goal,
        schedule_type: isCron ? 'CRON' : 'INTERVAL',
        cron_expr: isCron ? input.cronExpr!.trim() : undefined,
        interval_seconds: isCron ? undefined : Math.max(60, input.intervalSeconds ?? 3600),
        timezone: input.timezone || 'Asia/Kathmandu',
        permission_tier: 'TIER_A',
      }),
    }),
    'Create schedule',
  );
  return d.schedule;
}

export async function controlAutopilotSchedule(scheduleId: string, action: 'pause' | 'resume' | 'delete'): Promise<void> {
  const url =
    action === 'delete'
      ? api(`/api/autopilot/schedules/${encodeURIComponent(scheduleId)}`)
      : api(`/api/autopilot/schedules/${encodeURIComponent(scheduleId)}/${action}`);
  await jsonOrThrow(
    await fetch(url, {
      method: action === 'delete' ? 'DELETE' : 'POST',
      headers: authHeaders(),
    }),
    `${action} schedule`,
  );
}

export async function listAutopilotJobs(): Promise<AutopilotJob[]> {
  const d = await jsonOrThrow<{ jobs: AutopilotJob[] }>(
    await fetch(api('/api/autopilot/jobs?limit=25'), { headers: authHeaders() }),
    'List autopilot jobs',
  );
  return d.jobs ?? [];
}

export async function runAutopilotJobNow(goal: string): Promise<AutopilotJob> {
  const d = await jsonOrThrow<{ job: AutopilotJob }>(
    await fetch(api('/api/autopilot/jobs'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ goal, permission_tier: 'TIER_A' }),
    }),
    'Queue background job',
  );
  return d.job;
}

export async function createBrowserTask(objective: string, startUrl?: string): Promise<BrowserTaskSummary> {
  return jsonOrThrow<BrowserTaskSummary>(
    await fetch(api('/v1/browser/tasks'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        objective,
        startUrl: startUrl?.trim() || undefined,
        maxSteps: 10,
      }),
    }),
    'Start browser task',
  );
}

export async function getBrowserTask(taskId: string): Promise<BrowserTaskSummary> {
  return jsonOrThrow<BrowserTaskSummary>(
    await fetch(api(`/v1/browser/tasks/${encodeURIComponent(taskId)}`), { headers: authHeaders() }),
    'Get browser task',
  );
}

export interface DurableDirectorRun {
  runId: string;
  conversationId?: string | null;
  projectId: string;
  goal: string;
  model?: string | null;
  status: 'running' | 'paused' | 'interrupted' | 'completed' | 'failed' | 'cancelled';
  resumable?: boolean;
  currentStep: number;
  maxSteps: number;
  checkpointSeq: number;
  error?: string | null;
  createdAt?: string;
  updatedAt?: string;
}

export async function createDirectorRun(input: {
  goal: string;
  conversationId?: string;
  projectId?: string;
  model?: string;
  maxSteps?: number;
}): Promise<DurableDirectorRun> {
  const d = await jsonOrThrow<{ run: DurableDirectorRun }>(
    await fetch(api('/api/v1/director/runs'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(input),
    }),
    'Create durable director run',
  );
  return d.run;
}

export async function checkpointDirectorRun(
  runId: string,
  patch: {
    status?: DurableDirectorRun['status'];
    currentStep?: number;
    model?: string;
    plan?: unknown[];
    steps?: unknown[];
    log?: string[];
    artifacts?: unknown[];
    final?: string;
    error?: string;
  },
): Promise<DurableDirectorRun> {
  const d = await jsonOrThrow<{ run: DurableDirectorRun }>(
    await fetch(api(`/api/v1/director/runs/${encodeURIComponent(runId)}`), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(patch),
    }),
    'Checkpoint director run',
  );
  return d.run;
}

export async function listDirectorRuns(input?: {
  conversationId?: string;
  status?: string;
  limit?: number;
}): Promise<DurableDirectorRun[]> {
  const qs = new URLSearchParams();
  if (input?.conversationId) qs.set('conversationId', input.conversationId);
  if (input?.status) qs.set('status', input.status);
  if (input?.limit) qs.set('limit', String(input.limit));
  const d = await jsonOrThrow<{ runs?: DurableDirectorRun[] }>(
    await fetch(api(`/api/v1/director/runs${qs.toString() ? `?${qs.toString()}` : ''}`), {
      headers: authHeaders(),
    }),
  );
  return Array.isArray(d.runs) ? d.runs : [];
}

export async function cancelDirectorRun(runId: string): Promise<void> {
  await fetch(api(`/api/v1/director/runs/${encodeURIComponent(runId)}/cancel`), {
    method: 'POST',
    headers: authHeaders(),
  }).catch(() => {});
}
