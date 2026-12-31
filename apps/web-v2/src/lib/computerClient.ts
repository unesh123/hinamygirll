/** Typed client for HINA Persistent Personal Computer (`/v1/computer/*`) & Parallel Workers (`/v1/workers/*`). */
import { authHeaders, getBackendUrl } from '@/lib/backend';

export interface ComputerProject {
  project_id: string;
  title: string;
  quota_bytes: number;
  storage_usage_bytes: number;
  file_count: number;
  conversations: string[];
  created_at: string;
  updated_at: string;
}

export interface ComputerFileEntry {
  path: string;
  type: 'file' | 'dir';
  size_bytes: number;
  modified_at?: string;
  is_manifest?: boolean;
}

export interface ComputerSnapshot {
  snapshot_id: string;
  project_id: string;
  label: string;
  file_count: number;
  workspace_bytes: number;
  archive_bytes: number;
  sha256: string;
  created_at: string;
}

export interface ExecReceipt {
  exec_id: string;
  project_id: string;
  command: string[];
  cwd: string;
  backend_type: string;
  status: string;
  exit_code: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
  timed_out: boolean;
  started_at: string;
  completed_at: string;
}

export interface ActiveProcess {
  exec_id: string;
  project_id: string;
  command: string[];
  cwd: string;
  backend_type: string;
  status: string;
  started_at: string;
  active_containers: string[];
}

export interface WorkerEntry {
  worker_id: string;
  name: string;
  responsibility: string;
  kind: string;
  execution_mode: string;
  depends_on: string[];
  status: string;
  attempt: number;
  max_retries: number;
  started_at: string | null;
  completed_at: string | null;
  elapsed_ms: number;
  tool_activity: string[];
  generated_files: string[];
  errors: string[];
  output?: { summary?: string } | null;
}

export interface WorkerRunDoc {
  run_id: string;
  title: string;
  project_id: string;
  status: string;
  execution_classification: string;
  max_concurrency: number;
  file_conflicts: { path: string; workers: string[]; resolution: string }[];
  shared_artifacts: { worker_id: string; kind: string; path: string; sha256?: string }[];
  workers: WorkerEntry[];
  review_summary?: {
    verdict: string;
    verified_file_count: number;
    max_concurrent_workers: number;
    overlapping_worker_pairs: string[][];
    overlapping_concurrency_verified: boolean;
  } | null;
  created_at: string;
  updated_at: string;
}

const api = (p: string) => `${getBackendUrl()}${p}`;

async function jsonOrThrow<T>(res: Response, label: string): Promise<T> {
  if (!res.ok) {
    const txt = await res.text().catch(() => '');
    throw new Error(`${label} failed (HTTP ${res.status}): ${txt.slice(0, 240)}`);
  }
  return (await res.json()) as T;
}

export async function listComputerProjects(): Promise<ComputerProject[]> {
  const d = await jsonOrThrow<{ projects: ComputerProject[] }>(
    await fetch(api('/v1/computer/projects'), { headers: authHeaders() }),
    'List projects',
  );
  return d.projects ?? [];
}

export async function createComputerProject(projectId: string, title?: string, conversationId?: string | null): Promise<ComputerProject> {
  const d = await jsonOrThrow<{ project: ComputerProject }>(
    await fetch(api('/v1/computer/projects'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ project_id: projectId, title, conversation_id: conversationId || undefined }),
    }),
    'Create project',
  );
  return d.project;
}

export async function listProjectFiles(projectId: string): Promise<{
  project: ComputerProject;
  files: ComputerFileEntry[];
  manifests: { path: string; preview: string }[];
}> {
  return jsonOrThrow(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/files`), { headers: authHeaders() }),
    'List project files',
  );
}

export async function readProjectFile(projectId: string, path: string): Promise<{ path: string; content: string; size_bytes: number }> {
  return jsonOrThrow(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/file?path=${encodeURIComponent(path)}`), {
      headers: authHeaders(),
    }),
    'Read file',
  );
}

export async function writeProjectFile(projectId: string, path: string, content: string, conversationId?: string | null): Promise<void> {
  await jsonOrThrow(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/file`), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ path, content, conversation_id: conversationId || undefined }),
    }),
    'Save file',
  );
}

export async function editProjectFile(
  projectId: string,
  path: string,
  target: string,
  replacement: string,
  replaceAll = false,
  conversationId?: string | null,
): Promise<{ path: string; size_bytes: number; replacements: number }> {
  const d = await jsonOrThrow<{ file: { path: string; size_bytes: number; replacements: number } }>(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/file`), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ path, target, replacement, replace_all: replaceAll, conversation_id: conversationId || undefined }),
    }),
    'Edit file',
  );
  return d.file;
}

export async function grepProjectFiles(
  projectId: string,
  query: string,
  regex = false,
  limit = 60,
): Promise<{ files_scanned: number; total: number; matches: { path: string; line: number; text: string }[] }> {
  const qs = new URLSearchParams({ q: query, regex: regex ? 'true' : 'false', limit: String(limit) });
  return jsonOrThrow(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/grep?${qs.toString()}`), {
      headers: authHeaders(),
    }),
    'Grep project files',
  );
}

export async function deleteProjectFile(projectId: string, path: string): Promise<void> {
  await jsonOrThrow(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/file?path=${encodeURIComponent(path)}`), {
      method: 'DELETE',
      headers: authHeaders(),
    }),
    'Delete file',
  );
}

export async function execInProject(projectId: string, command: string, requireHighSecurity = true): Promise<ExecReceipt> {
  const d = await jsonOrThrow<{ receipt: ExecReceipt }>(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/exec`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ command, require_high_security: requireHighSecurity }),
    }),
    'Execute command',
  );
  return d.receipt;
}

export async function listExecHistory(projectId: string): Promise<ExecReceipt[]> {
  const d = await jsonOrThrow<{ history: ExecReceipt[] }>(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/history`), { headers: authHeaders() }),
    'Load history',
  );
  return d.history ?? [];
}

export async function listRunningProcesses(projectId?: string): Promise<ActiveProcess[]> {
  const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
  const d = await jsonOrThrow<{ processes: ActiveProcess[] }>(
    await fetch(api(`/v1/computer/processes${qs}`), { headers: authHeaders() }),
    'List processes',
  );
  return d.processes ?? [];
}

export async function stopRunningProcess(execId: string): Promise<void> {
  await jsonOrThrow(
    await fetch(api(`/v1/computer/processes/${encodeURIComponent(execId)}/stop`), {
      method: 'POST',
      headers: authHeaders(),
    }),
    'Stop process',
  );
}

export async function listProjectSnapshots(projectId: string): Promise<ComputerSnapshot[]> {
  const d = await jsonOrThrow<{ snapshots: ComputerSnapshot[] }>(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/snapshots`), { headers: authHeaders() }),
    'List snapshots',
  );
  return d.snapshots ?? [];
}

export async function createProjectSnapshot(projectId: string, label: string): Promise<ComputerSnapshot> {
  const d = await jsonOrThrow<{ snapshot: ComputerSnapshot }>(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/snapshots`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ label }),
    }),
    'Create snapshot',
  );
  return d.snapshot;
}

export async function restoreProjectSnapshot(projectId: string, snapshotId: string): Promise<void> {
  await jsonOrThrow(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/snapshots/${encodeURIComponent(snapshotId)}/restore`), {
      method: 'POST',
      headers: authHeaders(),
    }),
    'Restore snapshot',
  );
}

export async function publishFileToLibrary(projectId: string, path: string, conversationId?: string | null): Promise<{ resource_id: string }> {
  const d = await jsonOrThrow<{ resource: { resource_id: string } }>(
    await fetch(api(`/v1/computer/projects/${encodeURIComponent(projectId)}/publish-library`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ path, conversation_id: conversationId || undefined }),
    }),
    'Publish to Library',
  );
  return d.resource;
}

export const projectZipExportUrl = (projectId: string) => api(`/v1/computer/projects/${encodeURIComponent(projectId)}/export.zip`);

/** Download a Persistent Computer workspace ZIP using authenticated headers (never a bare unauthenticated link). */
export async function downloadProjectZip(projectId: string): Promise<{ filename: string; bytes: number }> {
  const res = await fetch(projectZipExportUrl(projectId), { headers: authHeaders() });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const j = (await res.json()) as { detail?: string; message?: string };
      detail = j.detail || j.message || detail;
    } catch {
      /* non-json */
    }
    throw new Error(`ZIP export failed: ${detail}`);
  }
  const blob = await res.blob();
  if (!blob.size) throw new Error('ZIP export returned an empty file.');
  const filename = `${projectId.replace(/[^a-z0-9-_]+/gi, '-').replace(/^-|-$/g, '') || 'project'}.zip`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2500);
  return { filename, bytes: blob.size };
}

export async function listWorkerRuns(): Promise<WorkerRunDoc[]> {
  const d = await jsonOrThrow<{ runs: WorkerRunDoc[] }>(
    await fetch(api('/v1/workers/runs'), { headers: authHeaders() }),
    'List worker runs',
  );
  return d.runs ?? [];
}

export async function startWorkerRun(payload: Record<string, unknown>, wait = false): Promise<WorkerRunDoc> {
  const d = await jsonOrThrow<{ run: WorkerRunDoc }>(
    await fetch(api(`/v1/workers/runs${wait ? '?wait=true' : ''}`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(payload),
    }),
    'Start worker run',
  );
  return d.run;
}

export async function controlWorkerRun(runId: string, action: 'pause' | 'resume' | 'cancel'): Promise<WorkerRunDoc> {
  const d = await jsonOrThrow<{ run: WorkerRunDoc }>(
    await fetch(api(`/v1/workers/runs/${encodeURIComponent(runId)}/${action}`), {
      method: 'POST',
      headers: authHeaders(),
    }),
    `${action} worker run`,
  );
  return d.run;
}
