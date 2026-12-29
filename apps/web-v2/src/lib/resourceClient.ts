/** Typed client for HINA's Universal Resource Library & Skill Registry (`/v1/resources*`). */
import { authHeaders, getBackendUrl } from '@/lib/backend';

export type ResourceCategory = 'skill' | 'document' | 'archive' | 'code' | 'data' | 'media' | 'other';
export type ResourceStatus = 'UPLOADED' | 'PROCESSING' | 'READY' | 'PARTIALLY_SUPPORTED' | 'FAILED';
export type SkillActivationState = 'none' | 'imported' | 'active' | 'disabled';

export interface ResourceRecord {
  resource_id: string;
  original_filename: string;
  display_name: string;
  media_type: string;
  extension: string;
  size_bytes: number;
  sha256: string;
  category: ResourceCategory;
  status: ResourceStatus;
  extraction_note?: string | null;
  extracted_preview: string;
  extracted_length: number;
  truncated: boolean;
  headings: string[];
  archive_files: string[];
  archive_manifests: string[];
  archive_languages: string[];
  has_readme: boolean;
  has_skill_md: boolean;
  skill_meta: Record<string, unknown>;
  skill_state: SkillActivationState;
  skill_scope?: string | null;
  project_id?: string | null;
  conversation_id?: string | null;
  version?: number;
  created_at: string;
  updated_at: string;
}

export interface ResourceContentResponse {
  resource_id: string;
  path?: string | null;
  content: string;
  offset: number;
  limit: number;
  total_length: number;
  has_more: boolean;
  untrusted: boolean;
}

const api = (path: string) => `${getBackendUrl()}${path}`;

async function jsonOrThrow<T>(res: Response, label: string): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`${label} failed (HTTP ${res.status}): ${text.slice(0, 200)}`);
  }
  return (await res.json()) as T;
}

export async function listResources(opts?: { category?: string; q?: string; skillOnly?: boolean; limit?: number }): Promise<ResourceRecord[]> {
  const qs = new URLSearchParams();
  if (opts?.category) qs.set('category', opts.category);
  if (opts?.q) qs.set('q', opts.q);
  if (opts?.skillOnly) qs.set('skill_only', 'true');
  if (opts?.limit) qs.set('limit', String(opts.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  const data = await jsonOrThrow<{ resources: ResourceRecord[] }>(
    await fetch(api(`/v1/resources${suffix}`), { headers: authHeaders() }),
    'List resources',
  );
  return data.resources ?? [];
}

export async function readResourceContent(
  resourceId: string,
  opts?: { path?: string; offset?: number; limit?: number; signal?: AbortSignal },
): Promise<ResourceContentResponse> {
  const qs = new URLSearchParams();
  if (opts?.path) qs.set('path', opts.path);
  if (typeof opts?.offset === 'number') qs.set('offset', String(opts.offset));
  if (typeof opts?.limit === 'number') qs.set('limit', String(opts.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return jsonOrThrow<ResourceContentResponse>(
    await fetch(api(`/v1/resources/${encodeURIComponent(resourceId)}/content${suffix}`), {
      headers: authHeaders(),
      signal: opts?.signal,
    }),
    'Read resource',
  );
}

export interface ActiveSkillRecord {
  resource_id: string;
  filename: string;
  version?: number;
  skill_meta: Record<string, unknown>;
  skill_scope: string;
  scope_specificity?: number;
  project_id?: string | null;
  conversation_id?: string | null;
  relevance_score: number;
  instructions: string;
  supporting_resources?: { resource_id: string; filename: string; preview: string }[];
  untrusted: boolean;
}

export interface LocalRuntimeInfo {
  name: string;
  installed: boolean;
  version: string | null;
  status: string;
}

export async function activateSkill(
  resourceId: string,
  scope: 'conversation' | 'project' | 'library' = 'library',
  ctx?: { projectId?: string; conversationId?: string },
): Promise<ResourceRecord> {
  const data = await jsonOrThrow<{ resource: ResourceRecord }>(
    await fetch(api(`/v1/resources/${encodeURIComponent(resourceId)}/skill/activate`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        scope,
        ...(ctx?.projectId ? { project_id: ctx.projectId } : {}),
        ...(ctx?.conversationId ? { conversation_id: ctx.conversationId } : {}),
      }),
    }),
    'Activate skill',
  );
  return data.resource;
}

export async function listActiveSkills(opts?: {
  conversationId?: string;
  projectId?: string;
  query?: string;
  signal?: AbortSignal;
}): Promise<ActiveSkillRecord[]> {
  const qs = new URLSearchParams();
  if (opts?.conversationId) qs.set('conversation_id', opts.conversationId);
  if (opts?.projectId) qs.set('project_id', opts.projectId);
  if (opts?.query) qs.set('query', opts.query);
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  const data = await jsonOrThrow<{ skills: ActiveSkillRecord[] }>(
    await fetch(api(`/v1/resources/skills/active${suffix}`), {
      headers: authHeaders(),
      signal: opts?.signal,
    }),
    'List active skills',
  );
  return data.skills ?? [];
}

export async function getLocalRuntimes(signal?: AbortSignal): Promise<{ installed_count: number; total: number; runtimes: LocalRuntimeInfo[] }> {
  return jsonOrThrow<{ installed_count: number; total: number; runtimes: LocalRuntimeInfo[] }>(
    await fetch(api('/v1/computer/runtimes'), { headers: authHeaders(), signal }),
    'Probe local runtimes',
  );
}

export async function disableSkill(resourceId: string): Promise<ResourceRecord> {
  const data = await jsonOrThrow<{ resource: ResourceRecord }>(
    await fetch(api(`/v1/resources/${encodeURIComponent(resourceId)}/skill/disable`), {
      method: 'POST',
      headers: authHeaders(),
    }),
    'Disable skill',
  );
  return data.resource;
}

export async function proposeSkill(payload: {
  name: string;
  description?: string;
  resourceIds: string[];
  scope?: 'conversation' | 'project' | 'library';
  projectId?: string;
  conversationId?: string;
}): Promise<ResourceRecord> {
  const data = await jsonOrThrow<{ resource: ResourceRecord }>(
    await fetch(api('/v1/resources/skills/propose'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        name: payload.name,
        description: payload.description || '',
        resource_ids: payload.resourceIds,
        scope: payload.scope || 'library',
        ...(payload.projectId ? { project_id: payload.projectId } : {}),
        ...(payload.conversationId ? { conversation_id: payload.conversationId } : {}),
      }),
    }),
    'Propose skill',
  );
  return data.resource;
}

export async function updateSkill(
  resourceId: string,
  payload: { name?: string; description?: string; content?: string },
): Promise<ResourceRecord> {
  const data = await jsonOrThrow<{ resource: ResourceRecord }>(
    await fetch(api(`/v1/resources/${encodeURIComponent(resourceId)}/skill`), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(payload),
    }),
    'Update skill',
  );
  return data.resource;
}

export async function rollbackSkill(resourceId: string, targetVersion?: number): Promise<ResourceRecord> {
  const data = await jsonOrThrow<{ resource: ResourceRecord }>(
    await fetch(api(`/v1/resources/${encodeURIComponent(resourceId)}/skill/rollback`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(targetVersion != null ? { target_version: targetVersion } : {}),
    }),
    'Rollback skill',
  );
  return data.resource;
}

export async function verifySkillOutcome(payload: {
  resourceId: string;
  outputText: string;
  artifactPaths?: string[];
  conversationId?: string;
  projectId?: string;
}): Promise<{ resource_id: string; stage: string; verified: boolean; checks: { check: string; passed: boolean }[] }> {
  return jsonOrThrow(
    await fetch(api('/v1/resources/skills/verify-outcome'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        resource_id: payload.resourceId,
        output_text: payload.outputText,
        artifact_paths: payload.artifactPaths,
        conversation_id: payload.conversationId,
        project_id: payload.projectId,
      }),
    }),
    'Verify skill outcome',
  );
}

export async function deleteResource(resourceId: string): Promise<void> {
  const res = await fetch(api(`/v1/resources/${encodeURIComponent(resourceId)}`), {
    method: 'DELETE',
    headers: authHeaders(),
  });
  await jsonOrThrow(res, 'Delete resource');
}

export const resourceDownloadUrl = (resourceId: string) => api(`/v1/resources/${encodeURIComponent(resourceId)}/download`);
