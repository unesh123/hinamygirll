/**
 * Unified Chat -> Real Docker Coding Task API client (`/v1/coding/tasks`).
 * Fail-closed: never silently runs generated code on host when Docker is required.
 */
import { authHeaders, getBackendUrl } from '@/lib/backend';
import type { Artifact, ToolCall, ToolLog } from '@/lib/types';

export interface CodingSandboxStatus {
  primary_backend: string;
  available_backends: string[];
  security_level: string;
  can_execute_untrusted_code: boolean;
  details?: Record<string, unknown>;
  recommendations?: string[];
}

export interface CodingStepResult {
  step_id: string;
  action_type: string;
  status: string;
  exit_code?: number | null;
  stdout?: string;
  stderr?: string;
  duration_ms?: number;
}

export interface CodingTaskStatus {
  task_id: string;
  state: string;
  workspace_path: string;
  objective: string;
  backend_type: string;
  current_iteration: number;
  max_repair_iterations: number;
  files_changed: string[];
  diff_summary?: string | null;
  verification_evidence: string[];
  step_results: CodingStepResult[];
  error?: string | null;
}

export interface CodingProjectReceipt {
  taskId: string;
  backendType: string;
  state: string;
  workspacePath: string;
  filesChanged: string[];
  verificationEvidence: string[];
  diffSummary: string;
  stepResults: CodingStepResult[];
  error?: string;
  repairIterations: number;
}

export function isCodingReceipt(d: unknown): d is CodingProjectReceipt {
  return !!d && typeof d === 'object' && typeof (d as CodingProjectReceipt).taskId === 'string' && Array.isArray((d as CodingProjectReceipt).filesChanged);
}

const apiUrl = (path: string) => `${getBackendUrl()}${path}`;

export async function getCodingSandboxStatus(signal?: AbortSignal): Promise<CodingSandboxStatus> {
  const res = await fetch(apiUrl('/v1/coding/sandbox/status'), {
    headers: authHeaders(),
    signal,
  });
  if (!res.ok) throw new Error(`Sandbox status check failed (HTTP ${res.status}).`);
  return (await res.json()) as CodingSandboxStatus;
}

export async function cancelCodingTask(taskId: string): Promise<void> {
  try {
    await fetch(apiUrl(`/v1/coding/tasks/${encodeURIComponent(taskId)}/cancel`), {
      method: 'POST',
      headers: authHeaders(),
      keepalive: true,
    });
  } catch {
    // Best-effort cancellation on abort
  }
}

export interface RunCodingProjectOpts {
  id: string;
  version: number;
  goal: string;
  model: string;
  workspacePath?: string;
  testCommand?: string[];
  maxSteps?: number;
  maxRepairIterations?: number;
  requireHighSecurity?: boolean;
  signal: AbortSignal;
  patch: (p: Partial<ToolCall>) => void;
}

function logStatusForEvent(type: string): ToolLog['status'] {
  if (type.includes('failed') || type === 'run.failed') return 'error';
  if (type === 'repair.started') return 'warn';
  if (type.includes('started') || type === 'model.selecting') return 'running';
  return 'done';
}

export async function runCodingProject(opts: RunCodingProjectOpts): Promise<{ summary: string; artifact: Artifact; notes: string }> {
  const log: ToolLog[] = [];
  const pushLog = (entry: ToolLog) => {
    // Replace matching running line if same label prefix finishes, otherwise append (capped at 40 entries).
    log.push(entry);
    if (log.length > 40) log.shift();
    opts.patch({ log: [...log] });
  };

  pushLog({ label: 'Checking Docker sandbox availability', status: 'running' });
  const sbx = await getCodingSandboxStatus(opts.signal);
  const dockerAvailable = sbx.available_backends?.includes('DOCKER_CONTAINER');
  const requireHigh = opts.requireHighSecurity !== false;

  if (requireHigh && !dockerAvailable) {
    const msg = `Fail-closed: DOCKER_CONTAINER is unavailable (host reports ${sbx.primary_backend}). Refusing to execute generated code on the host.`;
    pushLog({ label: 'Sandbox unavailable — stopped', status: 'error', detail: msg });
    throw new Error(msg);
  }
  pushLog({
    label: `Sandbox ready: ${dockerAvailable ? 'DOCKER_CONTAINER' : sbx.primary_backend}`,
    status: 'done',
    detail: `security=${sbx.security_level}`,
  });

  const taskId = `chat-code-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const body: Record<string, unknown> = {
    task_id: taskId,
    objective: opts.goal,
    workspace_path: opts.workspacePath || 'auto',
    require_high_security: requireHigh,
    max_repair_iterations: Math.min(10, Math.max(1, opts.maxRepairIterations ?? 2)),
    max_steps: Math.min(12, Math.max(2, opts.maxSteps ?? 8)),
    run_goal: true,
    brainModel: opts.model,
  };
  if (opts.testCommand?.length) body.test_command = opts.testCommand;

  pushLog({ label: 'Starting coding task', status: 'running', detail: taskId });
  const startRes = await fetch(apiUrl('/v1/coding/tasks'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(body),
    signal: opts.signal,
  });
  if (!startRes.ok) {
    const detail = await startRes.text().catch(() => '');
    const msg = `Coding task rejected (HTTP ${startRes.status}): ${detail.slice(0, 300)}`;
    pushLog({ label: 'Task rejected', status: 'error', detail: msg });
    throw new Error(msg);
  }

  const onAbort = () => {
    void cancelCodingTask(taskId);
  };
  opts.signal.addEventListener('abort', onAbort, { once: true });

  const seenEventIds = new Set<string>();
  try {
    // Stream real SSE progress events from /v1/coding/tasks/{id}/events (deduped by event_id)
    const sseRes = await fetch(apiUrl(`/v1/coding/tasks/${encodeURIComponent(taskId)}/events`), {
      headers: { Accept: 'text/event-stream', ...authHeaders() },
      signal: opts.signal,
    });
    if (sseRes.ok && sseRes.body) {
      const reader = sseRes.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true }).replace(/\r\n/g, '\n');
        const chunks = buf.split('\n\n');
        buf = chunks.pop() ?? '';
        for (const chunk of chunks) {
          const dataLine = chunk.split('\n').find((l) => l.startsWith('data:'));
          if (!dataLine) continue;
          try {
            const evt = JSON.parse(dataLine.slice(5).trim()) as {
              event_id?: string;
              type?: string;
              label?: string;
              extra?: Record<string, unknown>;
            };
            if (evt.event_id) {
              if (seenEventIds.has(evt.event_id)) continue;
              seenEventIds.add(evt.event_id);
            }
            const extra = evt.extra ?? {};
            const detailBits: string[] = [];
            if (typeof extra.backend_type === 'string') detailBits.push(extra.backend_type);
            if (typeof extra.exit_code === 'number') detailBits.push(`exit ${extra.exit_code}`);
            if (typeof extra.attempt === 'number') detailBits.push(`attempt ${extra.attempt}`);
            pushLog({
              label: evt.label || evt.type || 'step',
              status: logStatusForEvent(evt.type || ''),
              detail: detailBits.join(' · ') || undefined,
            });
          } catch {
            // Skip malformed SSE line
          }
        }
      }
    }

    // Always read final persisted status receipt from backend (never trust SSE alone).
    const statusRes = await fetch(apiUrl(`/v1/coding/tasks/${encodeURIComponent(taskId)}`), {
      headers: authHeaders(),
      signal: opts.signal,
    });
    if (!statusRes.ok) throw new Error(`Could not fetch final coding task receipt (HTTP ${statusRes.status}).`);
    const finalStatus = (await statusRes.json()) as CodingTaskStatus;

    const receipt: CodingProjectReceipt = {
      taskId: finalStatus.task_id,
      backendType: finalStatus.backend_type,
      state: finalStatus.state,
      workspacePath: finalStatus.workspace_path,
      filesChanged: finalStatus.files_changed ?? [],
      verificationEvidence: finalStatus.verification_evidence ?? [],
      diffSummary: finalStatus.diff_summary ?? '',
      stepResults: finalStatus.step_results ?? [],
      error: finalStatus.error ?? undefined,
      repairIterations: finalStatus.current_iteration ?? 0,
    };

    const ok = finalStatus.state === 'COMPLETED';
    const summary = ok
      ? `${receipt.backendType} · ${receipt.filesChanged.length} file${receipt.filesChanged.length === 1 ? '' : 's'} changed · ${receipt.repairIterations} repair${receipt.repairIterations === 1 ? '' : 's'}${receipt.verificationEvidence[0] ? ` · ${receipt.verificationEvidence[0]}` : ''}`
      : `${receipt.state} (${receipt.backendType}): ${receipt.error || 'Task did not complete.'}`;

    const artifact: Artifact = {
      id: opts.id,
      kind: 'project',
      version: opts.version,
      title: opts.goal.slice(0, 60),
      data: receipt,
    };

    const notes =
      `code_project [${artifact.id}] state=${receipt.state} backend=${receipt.backendType} ` +
      `files=${receipt.filesChanged.join(', ') || 'none'} ` +
      `evidence=${receipt.verificationEvidence.join(' | ') || 'none'}` +
      (receipt.error ? ` error=${receipt.error}` : '');

    // Return the receipt artifact even on FAILED/CANCELLED so Chat shows real exit codes & stderr honestly.
    pushLog({
      label: ok ? 'Verified delivery receipt' : `Task ended: ${receipt.state}`,
      status: ok ? 'done' : 'error',
      detail: summary,
    });
    return { summary, artifact, notes };
  } finally {
    opts.signal.removeEventListener('abort', onAbort);
  }
}
