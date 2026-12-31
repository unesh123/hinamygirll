import type {
  ArtifactRecord,
  Attachment,
  AttachmentKind,
  Conversation,
  Depth,
  Message,
  PlanStepItem,
  RunEvent,
} from '@/lib/types';
import { authHeaders, getBackendUrl, readSse, resolveAssetUrl } from '@/lib/backend';

const apiBase = () => getBackendUrl();
const jsonHeaders = () => ({ 'Content-Type': 'application/json', ...authHeaders() });

export interface ModelInfo {
  id: string;
  name: string;
  vendor: string;
  tier: string;
  context: number | null;
  maxOutput: number | null;
  price: { input: number | null; output: number | null };
  vision: boolean;
  tools: boolean;
  reasoning: boolean;
  usable: boolean;
  lite?: boolean;
  reason?: string | null;
}

export interface ProviderStatus {
  state: 'checking' | 'connected' | 'unverified' | 'key_rejected' | 'not_configured' | 'unreachable';
  provider?: string;
  viaProxy?: boolean;
  proxyLabel?: string;
  models: ModelInfo[];
  approvedModels?: string[];
  defaultModel?: string | null;
  plan?: string | null;
  balance?: number | null;
  freeTokens?: { used: number; limit: number; remaining: number } | null;
  error?: string | null;
}

export const HARD_DENYLIST_RE = /(abliterated|uncensored|refuseless|jailbreak|:free\b|-free\b)/i;
export const DENYLISTED_MODEL_RE = /(abliterated|uncensored|refuseless|jailbreak|:free\b|-free\b|\b(?:flash|lite|mini|nano|luna)\b)/i;
export const APPROVED_PRIMARY_MODEL = 'gpt-6.2-sol';

export function isHardDenylistedModelId(id: string | null | undefined): boolean {
  const raw = String(id ?? '').trim();
  return Boolean(raw && HARD_DENYLIST_RE.test(raw));
}

export function isDenylistedModelId(id: string | null | undefined): boolean {
  const raw = String(id ?? '').trim();
  if (!raw) return false;
  if (isHardDenylistedModelId(raw)) return true;
  return DENYLISTED_MODEL_RE.test(raw.replace(/[-_.]/g, ' '));
}

const bareModelId = (id: string) => (id.includes('/') ? id.split('/').pop()! : id).trim().toLowerCase();

export function isApprovedModelId(id: string | null | undefined, approvedList?: string[]): boolean {
  const raw = String(id ?? '').trim();
  if (!raw || isHardDenylistedModelId(raw)) return false;
  const allow = approvedList && approvedList.length > 0 ? approvedList : [APPROVED_PRIMARY_MODEL];
  if (allow.includes(raw)) return true;
  const norm = bareModelId(raw);
  if (allow.some((a) => bareModelId(a) === norm)) return true;
  return false;
}

interface ApiProviderEntry {
  id?: string;
  state?: string;
  capabilities?: string[];
  userMessage?: string;
}

function modelsFromProviders(entries: ApiProviderEntry[]): {
  models: ModelInfo[];
  primaryId?: string;
  primaryState?: string;
  primaryMessage?: string;
  viaProxy?: boolean;
  proxyLabel?: string;
  defaultModel?: string | null;
  hasReady: boolean;
  hasUnverified: boolean;
} {
  const models: ModelInfo[] = [];
  let primaryId: string | undefined;
  let primaryState: string | undefined;
  let primaryMessage: string | undefined;
  let viaProxy = false;
  let proxyLabel: string | undefined;
  let defaultModel: string | null = null;
  let hasReady = false;
  let hasUnverified = false;

  for (const p of entries) {
    if (!p?.id || p.state === 'disabled' || p.id === 'refuseless' || p.id === 'mock' || p.id === 'local') continue;
    const caps = Array.isArray(p.capabilities) ? p.capabilities : [];
    const isPrimary = caps.includes('primary') || p.id === 'openai-responses';
    if (!caps.includes('llm') && !isPrimary) continue;
    if (isPrimary) {
      primaryId = p.id;
      primaryState = p.state;
      primaryMessage = p.userMessage;
      if (p.id === 'xkiro' || caps.includes('via-xkiro-proxy') || (p.userMessage ?? '').toLowerCase().includes('via xkiro proxy')) {
        viaProxy = true;
        proxyLabel = 'HINA Cloud';
      }
    }
    const usable = p.state === 'healthy' || p.state === 'ready';
    if (p.state === 'untested' || p.state === 'degraded') hasUnverified = true;

    const allowOwnerFlash = p.id === 'adaptionlabs' || p.id === 'databricks';
    const defCap = caps.find((c) => c.startsWith('default-model:'));
    const rawDef = defCap ? defCap.slice('default-model:'.length) : null;
    const validDefModel =
      rawDef && !(allowOwnerFlash ? isHardDenylistedModelId(rawDef) : isDenylistedModelId(rawDef))
        ? rawDef
        : null;
    if (isPrimary && validDefModel) {
      defaultModel = validDefModel;
    } else if (!primaryId && usable && validDefModel && !defaultModel) {
      primaryId = p.id;
      primaryState = p.state;
      primaryMessage = p.userMessage;
      defaultModel = validDefModel;
    }
    for (const c of caps) {
      if (!c.startsWith('model:') || c === 'model:*') continue;
      const id = c.slice('model:'.length);
      if (allowOwnerFlash ? isHardDenylistedModelId(id) : isDenylistedModelId(id)) continue;
      if (!usable) continue;
      if (models.some((m) => m.id === id)) continue;
      hasReady = true;
      models.push({
        id,
        name: id,
        vendor: p.id,
        tier: p.id === 'offline-film' ? 'local' : 'paid',
        context: null,
        maxOutput: null,
        price: { input: null, output: null },
        vision: caps.includes('vision') || /gpt-6|gpt-5|gpt-4|opus|sonnet|claude/i.test(id),
        tools: caps.includes('structured-turn-plan'),
        reasoning: caps.includes('llm'),
        usable: true,
        lite: false,
        reason: null,
      });
    }
  }
  return { models, primaryId, primaryState, primaryMessage, viaProxy, proxyLabel, defaultModel, hasReady, hasUnverified };
}

export async function fetchProviderStatus(): Promise<ProviderStatus> {
  const attempt = async () => fetch(`${apiBase()}/api/v1/providers`, { signal: AbortSignal.timeout(25000) });
  try {
    let res: Response;
    try {
      res = await attempt();
    } catch {
      res = await attempt();
    }
    const ct = res.headers.get('content-type') ?? '';
    if (!res.ok || !ct.toLowerCase().includes('application/json')) return { state: 'unreachable', models: [] };
    const entries = (await res.json()) as unknown;
    if (!Array.isArray(entries)) return { state: 'unreachable', models: [] };
    const parsed = modelsFromProviders(entries as ApiProviderEntry[]);
    const approvedIds = parsed.models.map((m) => m.id);
    if (!parsed.hasReady) {
      if (parsed.primaryState === 'unavailable') {
        return {
          state: 'key_rejected',
          provider: parsed.primaryId ?? 'backend',
          viaProxy: parsed.viaProxy,
          proxyLabel: parsed.proxyLabel,
          models: [],
          approvedModels: approvedIds,
          defaultModel: parsed.defaultModel ?? null,
          error: parsed.primaryMessage ?? 'Locked primary provider is unavailable (no fallback).',
        };
      }
      if (parsed.hasUnverified) {
        return {
          state: 'unverified',
          provider: parsed.primaryId ?? 'backend',
          viaProxy: parsed.viaProxy,
          proxyLabel: parsed.proxyLabel,
          models: [],
          approvedModels: approvedIds,
          defaultModel: parsed.defaultModel ?? null,
          error: parsed.primaryMessage ?? 'Primary provider configured, awaiting live verification.',
        };
      }
      return {
        state: 'not_configured',
        provider: parsed.primaryId ?? 'backend',
        viaProxy: parsed.viaProxy,
        proxyLabel: parsed.proxyLabel,
        models: [],
        approvedModels: approvedIds,
        defaultModel: parsed.defaultModel ?? null,
        error: parsed.primaryMessage ?? 'No ready approved AI provider reported by apps/api.',
      };
    }
    return {
      state: 'connected',
      provider: parsed.primaryId ?? parsed.models[0]?.vendor ?? 'backend',
      viaProxy: parsed.viaProxy,
      proxyLabel: parsed.proxyLabel,
      models: parsed.models,
      approvedModels: approvedIds,
      defaultModel: parsed.defaultModel ?? parsed.models[0]?.id ?? null,
    };
  } catch {
    return { state: 'unreachable', models: [] };
  }
}

/** The saved choice if the live catalog still offers it, otherwise the provider's recommended model. */
export function chooseModel(p: ProviderStatus, saved: string): string {
  if (p.models.some((m) => m.id === saved && m.usable)) return saved;
  return p.defaultModel ?? p.models[0]?.id ?? '';
}

/** The model HINA uses when she has to look at images: the chosen one if it can see, otherwise the strongest seeing model. */
export function pickVisionModel(p: ProviderStatus, model: string): string | null {
  if (p.state !== 'connected') return null;
  const seeing = p.models.filter((m) => m.usable && (m.vision || /gpt-6|gpt-5|gpt-4|opus|sonnet/i.test(m.id)));
  return (
    seeing.find((m) => m.id === (model || p.defaultModel) && !m.lite) ??
    seeing.find((m) => m.id === 'openai/gpt-6.2-sol') ??
    seeing.find((m) => !m.lite) ??
    seeing[0]
  )?.id ?? null;
}

interface Handlers {
  onDelta: (text: string) => void;
  onThink?: (text: string, kind?: 'summary' | 'narration') => void;
  onThinkDone?: (durationMs?: number) => void;
  onEvent: (e: RunEvent) => void;
  onModel?: (id: string, unapproved: boolean, lite?: boolean) => void;
  onMeta?: (meta: { backendRunId?: string; seq?: number; paused?: boolean }) => void;
  onPlanUpdate?: (id: string, status: PlanStepItem['status'], note?: string) => void;
  onArtifact?: (art: ArtifactRecord) => void;
  onApprovalResolved?: (approvalId: string, decision: 'approved' | 'denied') => void;
}

const stripAttachment = (a: Attachment) => ({
  id: a.backendAssetId || a.assetId || a.id,
  assetId: a.backendAssetId || a.assetId,
  name: a.name,
  kind: a.kind,
  mime: a.type,
  url: a.url || (a.dataUrl && a.dataUrl.length < 200_000 ? a.dataUrl : undefined),
  size: a.size,
  role: a.role,
  error: a.error,
  stored: Boolean(a.assetId),
  duration: a.media?.duration,
});

export interface UploadedAssetResult {
  assetId: string;
  url: string;
  kind: AttachmentKind;
  mime: string;
  extractedPreview?: string;
  status?: string;
  extractionNote?: string;
}

export function uploadAttachment(
  file: File,
  kindHint?: AttachmentKind,
  onProgress?: (pct: number, loaded?: number, total?: number) => void,
  ctx?: { conversationId?: string; projectId?: string },
): Promise<UploadedAssetResult> {
  return new Promise((resolve, reject) => {
    const kind = kindHint ?? (file.type.startsWith('audio/') ? 'audio' : file.type.startsWith('image/') ? 'image' : file.type.startsWith('video/') ? 'video' : file.type === 'application/pdf' ? 'pdf' : 'file');
    const isMedia = kind === 'audio' || kind === 'image' || kind === 'video';
    const operation = kind === 'audio' ? 'AUDIO_TRACK' : 'CHAT_ATTACHMENT';
    const form = new FormData();
    form.append('file', file);
    if (isMedia) {
      form.append('operation', operation);
    } else {
      if (ctx?.conversationId) form.append('conversation_id', ctx.conversationId);
      if (ctx?.projectId) form.append('project_id', ctx.projectId);
    }

    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${apiBase()}${isMedia ? '/api/creative/assets/upload' : '/api/resources/upload'}`);
    xhr.timeout = 180_000;
    const headers = authHeaders();
    for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v);

    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && ev.total > 0) {
        onProgress?.(Math.min(99, Math.round((ev.loaded / ev.total) * 100)), ev.loaded, ev.total);
      }
    };
    xhr.ontimeout = () => reject(new Error(`Upload timed out for ${file.name}. Check your connection and retry.`));
    xhr.onerror = () => reject(new Error(`Failed to upload ${file.name}`));
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        let msg = `Upload failed (${xhr.status})`;
        try {
          const parsed = JSON.parse(xhr.responseText) as { detail?: string; message?: string };
          msg = parsed.detail || parsed.message || msg;
        } catch {
          /* ignore */
        }
        reject(new Error(msg));
        return;
      }
      try {
        const meta = JSON.parse(xhr.responseText) as {
          asset_id?: string;
          resource_id?: string;
          id?: string;
          download_url?: string;
          url?: string;
          mime_type?: string;
          media_type?: string;
          extracted_preview?: string;
          status?: string;
          extraction_note?: string;
        };
        const assetId = meta.resource_id || meta.asset_id || meta.id || '';
        const rawUrl =
          meta.download_url ||
          meta.url ||
          (meta.resource_id
            ? `/v1/resources/${meta.resource_id}/download`
            : assetId
              ? `/v1/creative/assets/${assetId}/download`
              : '');
        resolve({
          assetId,
          url: resolveAssetUrl(rawUrl),
          kind,
          mime: meta.media_type || meta.mime_type || file.type || 'application/octet-stream',
          extractedPreview: meta.extracted_preview,
          status: meta.status,
          extractionNote: meta.extraction_note,
        });
      } catch {
        reject(new Error(`Invalid upload response for ${file.name}`));
      }
    };
    xhr.send(form);
  });
}

export async function streamAgent(
  messages: Message[],
  opts: { conversationId?: string; model: string; depth: Depth; approvedModels?: string[]; signal: AbortSignal },
  h: Handlers,
): Promise<void> {
  const lastUser = [...messages].reverse().find((m) => m.role === 'user');
  const priorHistory = lastUser
    ? messages
        .slice(0, messages.lastIndexOf(lastUser))
        .filter((m) => m.content.trim().length > 0)
        .map((m) => ({ role: m.role, content: m.content }))
    : [];

  const res = await fetch(`${apiBase()}/api/v1/chat`, {
    method: 'POST',
    headers: { ...jsonHeaders(), Accept: 'text/event-stream' },
    signal: opts.signal,
    body: JSON.stringify({
      message: lastUser?.content ?? '',
      conversationId: opts.conversationId,
      model: opts.model,
      depth: opts.depth,
      attachments: lastUser?.attachments?.map(stripAttachment) ?? [],
      attachmentIds: (lastUser?.attachments ?? []).map((a) => a.backendAssetId || a.assetId).filter((v): v is string => Boolean(v)),
      history: priorHistory,
    }),
  });

  if (!res.ok || !res.body) {
    let message = `HINA backend error ${res.status}`;
    try {
      const j = await res.json();
      if (typeof j?.detail?.message === 'string') message = j.detail.message;
      else if (typeof j?.message === 'string') message = j.message;
      else if (typeof j?.detail === 'string') message = j.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(message);
  }

  let activeBackendRunId = res.headers.get('X-Run-Id') || undefined;
  let lastSeq = 0;
  let sawTerminal = false;
  if (activeBackendRunId) h.onMeta?.({ backendRunId: activeBackendRunId });

  const handleFrame = (raw: Record<string, unknown>) => {
    const type = String(raw.type ?? '');
    const payload =
      raw.payload && typeof raw.payload === 'object' ? (raw.payload as Record<string, unknown>) : raw;
    const seqNum = typeof raw.seq === 'number' ? raw.seq : undefined;
    if (typeof raw.runId === 'string' && raw.runId) activeBackendRunId = raw.runId;
    if (seqNum != null && seqNum > lastSeq) lastSeq = seqNum;
    if (activeBackendRunId || seqNum != null) h.onMeta?.({ backendRunId: activeBackendRunId, seq: seqNum });

    const at = typeof raw.ts === 'number' ? raw.ts : typeof raw.at === 'number' ? raw.at : Date.now();
    const stepId = typeof raw.stepId === 'string' ? raw.stepId : undefined;

    switch (type) {
      case 'run.started':
      case 'model': {
        const id = String(payload.model ?? payload.id ?? '');
        if (id) {
          const unapproved =
            !isApprovedModelId(id, opts.approvedModels) ||
            payload.lite === true ||
            payload.unapproved === true ||
            /^(free|lite)$/i.test(String(payload.tier ?? ''));
          h.onModel?.(id, unapproved, payload.lite === true);
        }
        break;
      }
      case 'run.status':
      case 'stage':
        h.onEvent({
          kind: 'stage',
          stage: (payload.phase ?? payload.stage) as RunEvent['stage'],
          detail: typeof payload.detail === 'string' ? payload.detail : undefined,
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'delta': {
        const txt = payload.text ?? payload.delta;
        if (typeof txt === 'string' && txt) h.onDelta(txt);
        break;
      }
      case 'think':
      case 'thinking.delta': {
        const txt = payload.text;
        const tkind = payload.kind === 'summary' ? 'summary' : 'narration';
        if (typeof txt === 'string' && txt) h.onThink?.(txt, tkind);
        break;
      }
      case 'thinking.done':
        h.onThinkDone?.(typeof payload.durationMs === 'number' ? payload.durationMs : undefined);
        break;
      case 'plan.set':
      case 'plan': {
        const items = Array.isArray(payload.items) ? (payload.items as PlanStepItem[]) : [];
        const steps = items.length ? items.map((i) => i.title) : Array.isArray(payload.steps) ? (payload.steps as string[]) : [];
        h.onEvent({ kind: 'plan', steps, planItems: items.length ? items : undefined, seq: seqNum, stepId, at });
        break;
      }
      case 'plan.update':
        if (typeof payload.id === 'string' && typeof payload.status === 'string') {
          h.onPlanUpdate?.(
            payload.id,
            payload.status as PlanStepItem['status'],
            typeof payload.note === 'string' ? payload.note : undefined,
          );
        }
        break;
      case 'tool.started':
        h.onEvent({
          kind: 'tool',
          seq: seqNum,
          stepId,
          at,
          tool: {
            name: String(payload.label ?? payload.toolName ?? payload.name ?? 'Tool'),
            status: 'started',
            argsPreview: typeof payload.argsPreview === 'string' ? payload.argsPreview : undefined,
          },
        });
        break;
      case 'tool.output.delta':
        h.onEvent({
          kind: 'tool',
          seq: seqNum,
          stepId,
          at,
          tool: {
            name: String(payload.toolName ?? 'Tool'),
            status: 'output',
            output: typeof payload.text === 'string' ? payload.text : undefined,
          },
        });
        break;
      case 'tool.finished':
        h.onEvent({
          kind: 'tool',
          seq: seqNum,
          stepId,
          at,
          tool: {
            name: String(payload.label ?? payload.toolName ?? 'Tool'),
            status: payload.ok === false ? 'failed' : 'completed',
            durationMs: typeof payload.durationMs === 'number' ? payload.durationMs : undefined,
            summary: typeof payload.summary === 'string' ? payload.summary : typeof payload.error === 'string' ? payload.error : undefined,
            evidence: typeof payload.evidence === 'string' ? resolveAssetUrl(payload.evidence) : undefined,
          },
        });
        break;
      case 'file.changed':
        h.onEvent({
          kind: 'file',
          seq: seqNum,
          stepId,
          at,
          fileChange: {
            path: String(payload.path ?? ''),
            diff: String(payload.diff ?? ''),
            additions: Number(payload.additions ?? 0),
            deletions: Number(payload.deletions ?? 0),
          },
        });
        break;
      case 'artifact.created':
      case 'artifact.updated': {
        const meta = (payload.meta && typeof payload.meta === 'object' ? payload.meta : {}) as Record<string, unknown>;
        const art: ArtifactRecord = {
          artifactId: String(payload.artifactId ?? ''),
          kind: String(payload.kind ?? 'file'),
          version: Number(payload.version ?? 1),
          url: resolveAssetUrl(String(payload.url ?? '')),
          previewUrl: typeof meta.previewUrl === 'string' ? resolveAssetUrl(meta.previewUrl) : undefined,
          meta,
        };
        h.onArtifact?.(art);
        h.onEvent({
          kind: 'artifact',
          detail: art.kind === 'motion' ? 'motion:artifact' : `${art.kind}:v${art.version}`,
          artifact: art,
          seq: seqNum,
          stepId,
          at,
        });
        break;
      }
      case 'render.progress':
        h.onEvent({
          kind: 'render',
          seq: seqNum,
          stepId,
          at,
          render: {
            jobId: String(payload.jobId ?? ''),
            frame: Number(payload.frame ?? 0),
            totalFrames: Number(payload.totalFrames ?? 100),
            fps: Number(payload.fps ?? 0),
            etaSec: typeof payload.etaSec === 'number' ? payload.etaSec : null,
            stage: String(payload.stage ?? 'render'),
            pct: typeof payload.pct === 'number' ? payload.pct : null,
            thumb: typeof payload.thumb === 'string' ? resolveAssetUrl(payload.thumb) : undefined,
          },
        });
        break;
      case 'inspect.result':
        h.onEvent({
          kind: 'inspect',
          checks: Array.isArray(payload.checks) ? (payload.checks as RunEvent['checks']) : [],
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'critique.result':
        h.onEvent({
          kind: 'critique',
          critique: {
            round: Number(payload.round ?? 1),
            score: typeof payload.score === 'number' ? payload.score : undefined,
            issues: Array.isArray(payload.issues) ? (payload.issues as RunEvent['critique'] extends infer C ? C extends { issues?: infer I } ? I : never : never) : undefined,
          },
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'repair.round':
        h.onEvent({
          kind: 'repair',
          repair: {
            round: Number(payload.round ?? 1),
            maxRounds: Number(payload.maxRounds ?? 3),
            action: String(payload.action ?? 'repair'),
          },
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'ledger.claim':
        h.onEvent({
          kind: 'ledger',
          claim: {
            text: String(payload.text ?? ''),
            label: (payload.label === 'VERIFIED' || payload.label === 'IMAGINED' ? payload.label : 'DERIVED'),
            evidenceRef: typeof payload.evidenceRef === 'string' ? payload.evidenceRef : undefined,
          },
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'approval.required':
        h.onEvent({
          kind: 'approval',
          approval: {
            approvalId: String(payload.approvalId ?? ''),
            action: String(payload.action ?? 'action'),
            risk: String(payload.risk ?? 'high'),
            details: String(payload.details ?? ''),
            costEstimate: typeof payload.costEstimate === 'string' ? payload.costEstimate : undefined,
            argumentsHash: typeof payload.argumentsHash === 'string' ? payload.argumentsHash : undefined,
          },
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'approval.resolved':
        if (typeof payload.approvalId === 'string') {
          h.onApprovalResolved?.(
            payload.approvalId,
            payload.decision === 'denied' ? 'denied' : 'approved',
          );
        }
        break;
      case 'fallback.used':
        h.onEvent({
          kind: 'fallback',
          fallback: {
            from: String(payload.from ?? ''),
            to: String(payload.to ?? ''),
            reason: String(payload.reason ?? 'provider fallback'),
          },
          detail: `${payload.from ?? ''} -> ${payload.to ?? ''}`,
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'run.steered':
        h.onEvent({ kind: 'steer', detail: String(payload.message ?? ''), seq: seqNum, stepId, at });
        break;
      case 'run.paused':
        h.onMeta?.({ paused: true });
        h.onEvent({ kind: 'paused', detail: 'Run paused', seq: seqNum, stepId, at });
        break;
      case 'run.resumed':
        h.onMeta?.({ paused: false });
        h.onEvent({ kind: 'resumed', detail: 'Run resumed', seq: seqNum, stepId, at });
        break;
      case 'usage':
        h.onEvent({
          kind: 'usage',
          input: Number(payload.inputTokens ?? payload.input ?? 0),
          output: Number(payload.outputTokens ?? payload.output ?? 0),
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'run.partial':
      case 'partial':
        sawTerminal = true;
        h.onEvent({
          kind: 'partial',
          detail: String(
            Array.isArray(payload.remaining) && payload.remaining.length
              ? payload.remaining[0]
              : (payload.reason ?? 'Partial completion'),
          ),
          seq: seqNum,
          stepId,
          at,
        });
        break;
      case 'error':
        h.onEvent({ kind: 'error', detail: String(payload.message ?? 'Unknown error'), seq: seqNum, stepId, at });
        break;
      case 'run.failed':
        sawTerminal = true;
        h.onEvent({ kind: 'error', detail: String(payload.reason ?? 'Run failed'), seq: seqNum, stepId, at });
        break;
      case 'run.cancelled':
        sawTerminal = true;
        h.onEvent({ kind: 'cancelled', detail: String(payload.summary ?? 'Cancelled'), seq: seqNum, stepId, at });
        break;
      case 'run.completed':
        sawTerminal = true;
        h.onEvent({ kind: 'stage', stage: 'completed', detail: typeof payload.summary === 'string' ? payload.summary : undefined, seq: seqNum, stepId, at });
        break;
    }
  };

  await readSse(res.body, handleFrame);

  // One automatic Last-Event-ID replay if connection dropped mid-run before terminal frame.
  if (!sawTerminal && !opts.signal.aborted && activeBackendRunId && lastSeq > 0) {
    try {
      const replayRes = await fetch(`${apiBase()}/api/v1/chat/runs/${encodeURIComponent(activeBackendRunId)}/events?after=${lastSeq}`, {
        method: 'GET',
        headers: { ...authHeaders(), Accept: 'text/event-stream', 'Last-Event-ID': String(lastSeq) },
        signal: opts.signal,
      });
      if (replayRes.ok && replayRes.body) await readSse(replayRes.body, handleFrame);
    } catch {
      /* caller handles incomplete run cleanly */
    }
  }
}

export async function cancelChatRun(runId: string): Promise<void> {
  try {
    await fetch(`${apiBase()}/api/v1/chat/runs/${encodeURIComponent(runId)}/cancel`, {
      method: 'POST',
      headers: jsonHeaders(),
    });
  } catch {
    /* best effort */
  }
}

export async function pauseChatRun(runId: string): Promise<boolean> {
  const res = await fetch(`${apiBase()}/api/v1/chat/runs/${encodeURIComponent(runId)}/pause`, {
    method: 'POST',
    headers: jsonHeaders(),
  });
  return res.ok;
}

export async function resumeChatRun(runId: string): Promise<boolean> {
  const res = await fetch(`${apiBase()}/api/v1/chat/runs/${encodeURIComponent(runId)}/resume`, {
    method: 'POST',
    headers: jsonHeaders(),
  });
  return res.ok;
}

export async function steerChatRun(runId: string, message: string): Promise<boolean> {
  const res = await fetch(`${apiBase()}/api/v1/chat/runs/${encodeURIComponent(runId)}/steer`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ message }),
  });
  return res.ok;
}

export async function approveChatRun(
  runId: string,
  decision: { approvalId?: string; argumentsHash?: string; approved: boolean },
): Promise<boolean> {
  const res = await fetch(`${apiBase()}/api/v1/agent/agentic-runs/${encodeURIComponent(runId)}/approve`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify(decision),
  });
  return res.ok;
}

export async function listBackendConversations(): Promise<Conversation[] | null> {
  try {
    const res = await fetch(`${apiBase()}/api/v1/conversations?limit=50`, {
      headers: authHeaders(),
      signal: AbortSignal.timeout(5000),
    });
    if (!res.ok) return null;
    const rows = (await res.json()) as {
      id: string;
      title?: string;
      projectId?: string;
      pinned?: boolean;
      updated_at?: string;
      updatedAt?: string;
    }[];
    if (!Array.isArray(rows)) return null;
    return rows.map((r) => ({
      id: r.id,
      title: r.title?.trim() || 'Untitled session',
      projectId: r.projectId || 'default',
      pinned: Boolean(r.pinned),
      messages: [],
      updatedAt: Date.parse(r.updated_at || r.updatedAt || '') || Date.now(),
      backendSynced: true,
      messagesLoaded: false,
    }));
  } catch {
    return null;
  }
}

let _syncAuthBlocked = false;

export async function syncBackendConversation(conv: Conversation): Promise<void> {
  if (_syncAuthBlocked) return;
  try {
    const res = await fetch(`${apiBase()}/api/v1/conversations/${encodeURIComponent(conv.id)}/sync`, {
      method: 'POST',
      headers: jsonHeaders(),
      body: JSON.stringify({
        title: conv.title,
        projectId: conv.projectId || 'default',
        pinned: Boolean(conv.pinned),
        messages: conv.messages.map((m) => ({
          id: m.id,
          role: m.role,
          content: m.content,
          createdAt: m.createdAt,
          attachments: m.attachments?.map((a) => ({
            id: a.id,
            name: a.name,
            type: a.type,
            size: a.size,
            kind: a.kind,
            assetId: a.assetId,
            backendAssetId: a.backendAssetId,
            url: a.url,
            text: a.text?.slice(0, 4000),
            uploadStatus: a.uploadStatus,
          })),
          agent: m.agent
            ? {
                plan: m.agent.plan,
                steps: m.agent.steps,
                skillsUsed: m.agent.skillsUsed,
                thinking: false,
                startedAt: m.agent.startedAt,
                endedAt: m.agent.endedAt,
                artifacts: m.agent.artifacts.map((art) => ({
                  ...art,
                  data: typeof art.data === 'string' ? art.data.slice(0, 60_000) : art.data,
                })),
              }
            : undefined,
        })),
      }),
    });
    if (res.status === 401 || res.status === 403) _syncAuthBlocked = true;
  } catch {
    /* keep local state if offline */
  }
}

export async function fetchConversationMessages(conversationId: string): Promise<Message[] | null> {
  try {
    const res = await fetch(
      `${apiBase()}/api/v1/conversations/${encodeURIComponent(conversationId)}/messages?limit=150`,
      { headers: authHeaders(), signal: AbortSignal.timeout(5000) },
    );
    if (!res.ok) return null;
    const rows = (await res.json()) as {
      id?: string;
      role?: string;
      content?: string;
      created_at?: string;
      createdAt?: string | number;
      attachments?: Attachment[];
      agent?: Message['agent'];
    }[];
    if (!Array.isArray(rows)) return null;
    return rows.map((r, i) => ({
      id: r.id || `${conversationId}-${i}`,
      role: r.role === 'user' ? 'user' : 'assistant',
      content: r.content || '',
      attachments: Array.isArray(r.attachments) ? r.attachments : undefined,
      agent: r.agent,
      createdAt:
        typeof r.createdAt === 'number'
          ? r.createdAt
          : Date.parse(String(r.created_at || r.createdAt || '')) || Date.now() + i,
    }));
  } catch {
    return null;
  }
}

export async function renameBackendConversation(conversationId: string, title: string): Promise<void> {
  try {
    await fetch(`${apiBase()}/api/v1/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'PATCH',
      headers: jsonHeaders(),
      body: JSON.stringify({ title }),
    });
  } catch {
    /* keep local state */
  }
}

export async function deleteBackendConversation(conversationId: string): Promise<void> {
  try {
    await fetch(`${apiBase()}/api/v1/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
  } catch {
    /* keep local state */
  }
}

export interface DirectMotionContext {
  title?: string;
  aspect?: '9:16' | '16:9' | '1:1';
  width?: number;
  height?: number;
  durationSeconds?: number;
  fps?: number;
  musicAssetId?: string;
}

export async function directMotion(
  prompt: string,
  titleOrCtx: string | DirectMotionContext,
  model: string,
  presets: unknown[],
): Promise<Record<string, unknown>> {
  const ctx: DirectMotionContext = typeof titleOrCtx === 'string' ? { title: titleOrCtx } : titleOrCtx;
  const brief = `${ctx.title ? `Title: ${ctx.title}\n` : ''}${prompt}`;
  const res = await fetch(`${apiBase()}/api/v1/remotion/plan`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({
      brief,
      model,
      presets,
      aspect: ctx.aspect,
      width: ctx.width,
      height: ctx.height,
      duration_seconds: ctx.durationSeconds,
      fps: ctx.fps ? Math.max(24, Math.min(60, Math.round(ctx.fps))) : 60,
      music_asset_id: ctx.musicAssetId || undefined,
      use_llm_director: true,
    }),
  });
  let j: {
    spec?: unknown;
    events?: unknown;
    meta?: unknown;
    detail?: string | { message?: string };
    message?: string;
  } = {};
  try {
    j = await res.json();
  } catch {
    /* non-JSON body */
  }
  const detailMsg = typeof j.detail === 'string' ? j.detail : j.detail?.message;
  if (!res.ok || !j.spec) throw new Error(j.message ?? detailMsg ?? `Request failed (${res.status})`);
  return j as unknown as Record<string, unknown>;
}

export async function draftStoryboard(brief: string, model: string): Promise<unknown> {
  const res = await fetch(`${apiBase()}/api/v1/cinema/storyboard-draft`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ brief, model }),
  });
  let j: { storyboard?: unknown; detail?: string; message?: string } = {};
  try {
    j = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok || !j.storyboard) throw new Error(j.message ?? j.detail ?? `Storyboard endpoint not available (${res.status})`);
  return j.storyboard;
}

export async function directMotionSpec(prompt: string, title: string, model: string, presets: unknown[]): Promise<unknown> {
  const res = await fetch(`${apiBase()}/api/v1/motion/spec`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ prompt, title, model, presets }),
  });
  let j: { spec?: unknown; detail?: string | { message?: string }; message?: string } = {};
  try {
    j = await res.json();
  } catch {
    /* non-JSON body */
  }
  const detailMsg = typeof j.detail === 'string' ? j.detail : j.detail?.message;
  if (!res.ok || !j.spec) throw new Error(j.message ?? detailMsg ?? `Motion spec failed (${res.status})`);
  return j.spec;
}

export async function editBuild(instruction: string, files: { path: string; content: string }[], model: string): Promise<unknown> {
  const res = await fetch(`${apiBase()}/api/v1/build/edit`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ instruction, files, model }),
  });
  let j: { result?: unknown; detail?: string; message?: string } = {};
  try {
    j = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok || !j.result) throw new Error(j.message ?? j.detail ?? `Build endpoint not available (${res.status})`);
  return j.result;
}

export interface AgentStepInput {
  goal: string;
  files: { path: string; content: string }[];
  plan: { title: string; done: boolean }[];
  log: string[];
  console: string[];
  step: number;
  maxSteps: number;
  depth?: Depth;
  model: string;
}

export type TaskProgress = { phase: 'thinking' | 'writing'; chars: number; think?: string; narrate?: string };

/** Which model actually answered: the one asked for, or the provider's substitute, and whether it could see images. */
export interface ModelUse {
  requested: string;
  used: string;
  fallback: boolean;
  vision: boolean | null;
}

async function runBackendTask(
  endpoint: string,
  payload: Record<string, unknown>,
  fallbackModel: string,
  onProgress?: (p: TaskProgress) => void,
  signal?: AbortSignal,
  _retried = false,
): Promise<{ result: unknown; model: string; use: ModelUse }> {
  const res = await fetch(`${apiBase()}${endpoint}`, {
    method: 'POST',
    headers: { ...jsonHeaders(), Accept: 'text/event-stream, application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    let msg = '';
    try {
      const errJson = (await res.json()) as { message?: string; detail?: string | { message?: string } };
      msg = errJson.message ?? (typeof errJson.detail === 'string' ? errJson.detail : errJson.detail?.message ?? '');
    } catch {
      /* non-JSON */
    }
    throw new Error(msg || `Request failed (${res.status})`);
  }

  const use: ModelUse = { requested: fallbackModel, used: fallbackModel, fallback: false, vision: null };
  const ct = (res.headers.get('content-type') ?? '').toLowerCase();
  if (ct.includes('application/json') || !res.body) {
    const j = (await res.json()) as { result?: unknown; model?: string; error?: string; message?: string };
    if (j.error || j.result == null) throw new Error(j.message ?? j.error ?? 'Backend returned no result.');
    if (j.model) use.used = j.model;
    return { result: j.result, model: use.used, use };
  }

  let result: unknown;
  let model = fallbackModel;
  let failure = '';
  await readSse(res.body, (e) => {
    if (e.type === 'progress') onProgress?.({ phase: e.phase === 'writing' ? 'writing' : 'thinking', chars: Number(e.chars) || 0 });
    else if (e.type === 'think' && typeof e.text === 'string') onProgress?.({ phase: 'thinking', chars: 0, think: e.text });
    else if (e.type === 'narrate' && typeof e.text === 'string') onProgress?.({ phase: 'writing', chars: 0, narrate: e.text });
    else if (e.type === 'model' && typeof e.id === 'string') {
      model = use.used = e.id;
      if (typeof e.requested === 'string') use.requested = e.requested;
      use.fallback = e.fallback === true;
      use.vision = typeof e.vision === 'boolean' ? e.vision : null;
    } else if (e.type === 'result') {
      result = e.result;
      const norm = (s: string) => (s.toLowerCase().split('/').pop() ?? '').replace(/:.*$/, '');
      const a = typeof e.served === 'string' ? norm(e.served) : '';
      const b = norm(use.used);
      if (a && !a.startsWith(b) && !b.startsWith(a)) {
        use.fallback = true;
        use.used = String(e.served);
      }
    } else if (e.type === 'error') failure = String(e.message ?? 'The request failed.');
  });
  if (failure) throw new Error(failure);
  if (result == null) {
    // If an SSE stream dropped early before delivering a result (common on overloaded/proxy-reset routes),
    // automatically retry once with fast reliable openai/gpt-6.2-sol instead of aborting the user's run.
    if (!_retried && !signal?.aborted) {
      const nextModel = String(payload.model ?? fallbackModel ?? '').toLowerCase().includes('gpt-6.2-sol')
        ? fallbackModel
        : 'openai/gpt-6.2-sol';
      onProgress?.({ phase: 'thinking', chars: 0 });
      const retry = await runBackendTask(endpoint, { ...payload, model: nextModel }, nextModel, onProgress, signal, true);
      return {
        ...retry,
        use: { ...retry.use, requested: fallbackModel, fallback: nextModel !== fallbackModel || retry.use.fallback },
      };
    }
    throw new Error('The AI connection closed before the result arrived.');
  }
  return { result, model, use };
}

export const agentStep = (input: AgentStepInput, onProgress?: (p: TaskProgress) => void, signal?: AbortSignal) =>
  runBackendTask('/api/v1/build/agent-step', { ...input }, input.model, onProgress, signal);

export async function workflowAi(prompt: string, input: string, model: string, signal?: AbortSignal): Promise<string> {
  const { result } = await runBackendTask('/api/v1/workflow/step', { prompt, input, model }, model, undefined, signal);
  if (typeof result !== 'string') throw new Error('The AI step returned an unexpected result.');
  return result;
}

export interface DirectorInput {
  conversation: { role: string; content: string }[];
  plan: { title: string; done: boolean }[];
  log: string[];
  artifacts: unknown[];
  activeSkills?: unknown[];
  activeMemories?: unknown[];
  conversationId?: string;
  projectId?: string;
  step: number;
  maxSteps: number;
  depth?: Depth;
  model: string;
}

export const directorStep = (input: DirectorInput, signal?: AbortSignal, onProgress?: (p: TaskProgress) => void) =>
  runBackendTask('/api/v1/director/step', { ...input }, input.model, onProgress, signal);

/** Structured native OpenAI `tools=[...]` function-calling step (eliminates JSON-in-prose failures). */
export async function directorNativeStep(
  input: DirectorInput,
  signal?: AbortSignal,
): Promise<{ result: unknown; model: string }> {
  const res = await fetch(`${apiBase()}/api/v1/director/native-step`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ ...input }),
    signal,
  });
  if (!res.ok) {
    const txt = await res.text().catch(() => '');
    throw new Error(`native-step HTTP ${res.status}: ${txt.slice(0, 200)}`);
  }
  const j = (await res.json()) as { ok?: boolean; result?: unknown; model?: string };
  if (!j?.ok || !j.result) throw new Error('native-step returned empty result');
  return { result: j.result, model: String(j.model || input.model) };
}

export async function reviewArtifact(goal: string, kind: string, content: string, model: string, signal?: AbortSignal, onProgress?: (p: TaskProgress) => void) {
  return (await runBackendTask('/api/v1/director/review', { goal, kind, content, model }, model, onProgress, signal)).result;
}

export interface MotionCodeInput {
  prompt: string;
  code: string;
  error?: string;
  line?: number;
  comp: { W: number; H: number; duration: number; fps: number; title: string; subtitle: string; palette: { bg: string; ink: string; accent: string } };
  audio: { name: string; bpm: number; beats: number | number[]; percHits?: number[]; energy?: number[]; duration: number; downbeats?: number[]; drops?: number[] } | null;
  clips: number | { name: string; duration: number; width: number; height: number }[];
  clipDurations?: number[];
  images?: { name: string; kind: string; width: number; height: number }[];
  brand?: { name: string; tagline: string; headlines: string[]; url: string; fonts: { display: string | null; body: string | null } } | null;
  reference?: { brief: string; frames: { t: number; url: string }[] };
  review?: { round: number; frames: { t: number; url: string }[] };
  depth?: Depth;
  variantSeed?: number;
  model: string;
}

export interface MotionCode {
  title: string;
  summary: string;
  code: string;
  duration?: number;
  palette?: { bg: string; ink: string; accent: string };
  score?: number;
  issues: string[];
  done: boolean;
  use: ModelUse;
}

const HEX_COLOR = /^#[0-9a-f]{3,8}$/i;

export async function writeMotionCode(input: MotionCodeInput, onProgress?: (p: TaskProgress) => void, signal?: AbortSignal): Promise<MotionCode> {
  const { result, use } = await runBackendTask('/api/v1/motion/code-step', { ...input }, input.model, onProgress, signal);
  const r = (result ?? {}) as Record<string, unknown>;
  if (typeof r.code !== 'string' || !/(?:function\s+render\s*\(|(?:const|let|var)\s+render\s*=)/.test(r.code)) {
    throw new Error('HINA returned a script without a render function. Try again.');
  }
  const p = r.palette as Record<string, unknown> | undefined;
  const palette = p && [p.bg, p.ink, p.accent].every((c) => typeof c === 'string' && HEX_COLOR.test(c)) ? (p as MotionCode['palette']) : undefined;
  const d = Number(r.duration);
  const score = Number(r.score);
  return {
    title: String(r.title ?? '').slice(0, 60),
    summary: String(r.summary ?? '').slice(0, 400),
    code: r.code,
    duration: Number.isFinite(d) && d >= 3 && d <= 60 ? Math.round(d * 10) / 10 : undefined,
    palette,
    score: Number.isFinite(score) && score >= 1 && score <= 10 ? Math.round(score * 10) / 10 : undefined,
    issues: Array.isArray(r.issues) ? r.issues.filter((x): x is string => typeof x === 'string').slice(0, 6).map((x) => x.slice(0, 200)) : [],
    done: r.done === true,
    use,
  };
}

export interface EditPlanInput {
  prompt: string;
  model: string;
  comp: { W: number; H: number; fps: number; duration: number };
  bpm: number;
  beats: number[];
  accents: number[];
  audio: { name: string; offset: number } | null;
  sources: { id: string; name: string; duration: number; width: number; height: number }[];
  reference?: { brief: string; frames: { t: number; url: string }[] };
  thumbs?: { source: string; t: number; url: string }[];
  current?: unknown;
}

export const planEdit = (input: EditPlanInput, onProgress?: (p: TaskProgress) => void, signal?: AbortSignal) =>
  runBackendTask('/api/v1/motion/edit-plan', { ...input }, input.model, onProgress, signal);

export const reviewEdit = (
  input: { prompt: string; model: string; timeline: string; frames: { label: string; url: string }[] },
  signal?: AbortSignal,
) => runBackendTask('/api/v1/motion/edit-review', { ...input }, input.model, undefined, signal);

async function webRequest<T>(path: string, body: Record<string, unknown>, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${apiBase()}${path}`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify(body),
    signal: signal ?? AbortSignal.timeout(45000),
  });
  const j = await res.json().catch(() => null);
  if (!res.ok || !j) {
    const msg = j?.detail?.message ?? j?.message ?? (typeof j?.detail === 'string' ? j.detail : null);
    throw new Error(typeof msg === 'string' ? msg : 'The web tool could not be reached.');
  }
  return j as T;
}

export interface SearchHit {
  title: string;
  url: string;
  snippet: string;
}

export interface WebPage {
  url: string;
  title: string;
  description: string;
  text: string;
  links: { text: string; url: string }[];
  images: string[];
  savedId: string | null;
}

export interface RecallHit {
  id: string;
  url: string;
  title: string;
  passage: string;
}

export interface StoredReference {
  id: string;
  url: string;
  title: string;
  excerpt: string;
  created_at: string;
}

export async function webSearch(query: string, signal?: AbortSignal) {
  const j = await webRequest<{ engine?: unknown; results?: unknown }>('/api/v1/web/search', { query }, signal);
  const results = (Array.isArray(j.results) ? j.results : []).filter(
    (r): r is SearchHit => typeof r?.url === 'string' && typeof r?.title === 'string',
  );
  return { engine: typeof j.engine === 'string' ? j.engine : 'web', results };
}

export async function webRead(url: string, opts: { save?: boolean; query?: string; signal?: AbortSignal } = {}): Promise<WebPage> {
  const j = await webRequest<Partial<WebPage>>('/api/v1/web/read', { url, save: opts.save !== false, query: opts.query ?? '' }, opts.signal);
  if (typeof j.url !== 'string' || typeof j.text !== 'string') throw new Error('The page came back empty.');
  return {
    url: j.url,
    title: j.title || j.url,
    description: j.description ?? '',
    text: j.text,
    links: Array.isArray(j.links) ? j.links : [],
    images: Array.isArray(j.images) ? j.images : [],
    savedId: j.savedId ?? null,
  };
}

export async function webRecall(query: string, signal?: AbortSignal): Promise<RecallHit[]> {
  const j = await webRequest<{ results?: unknown }>('/api/v1/web/recall', { query }, signal);
  return (Array.isArray(j.results) ? j.results : []).filter(
    (r): r is RecallHit => typeof r?.url === 'string' && typeof r?.passage === 'string',
  );
}

export async function fetchWebReferences(q = ''): Promise<StoredReference[]> {
  const params = q ? `?q=${encodeURIComponent(q)}` : '';
  const res = await fetch(`${apiBase()}/api/v1/web/references${params}`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Could not load saved references.');
  const j = (await res.json()) as { items?: StoredReference[] };
  return Array.isArray(j.items) ? j.items : [];
}

export async function deleteWebReference(id: string): Promise<void> {
  const res = await fetch(`${apiBase()}/api/v1/web/references/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Could not remove that reference.');
}

export interface BrandKit {
  url: string;
  name: string;
  tagline: string;
  headlines: string[];
  colors: { hex: string; weight: number }[];
  palette: { bg: string; ink: string; accent: string };
  fonts: { display: string | null; body: string | null; all: string[]; google: string[] };
  logos: string[];
  images: string[];
  screenshot: string | null;
}

const strs = (v: unknown, n: number) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string').slice(0, n) : []);

export async function webBrand(url: string, signal?: AbortSignal): Promise<BrandKit> {
  const j = await webRequest<Record<string, unknown>>('/api/v1/web/brand', { url }, signal ?? AbortSignal.timeout(90000));
  const p = (j.palette ?? {}) as Record<string, unknown>;
  if (typeof j.url !== 'string' || ![p.bg, p.ink, p.accent].every((c) => typeof c === 'string' && HEX_COLOR.test(c))) {
    throw new Error('That site did not return a usable brand.');
  }
  const f = (j.fonts ?? {}) as Record<string, unknown>;
  return {
    url: j.url,
    name: String(j.name ?? '').slice(0, 80),
    tagline: String(j.tagline ?? '').slice(0, 300),
    headlines: strs(j.headlines, 8),
    colors: (Array.isArray(j.colors) ? j.colors : []).filter(
      (c): c is { hex: string; weight: number } => typeof c?.hex === 'string' && HEX_COLOR.test(c.hex),
    ).slice(0, 8),
    palette: { bg: p.bg as string, ink: p.ink as string, accent: p.accent as string },
    fonts: {
      display: typeof f.display === 'string' ? f.display : null,
      body: typeof f.body === 'string' ? f.body : null,
      all: strs(f.all, 8),
      google: strs(f.google, 4),
    },
    logos: strs(j.logos, 6),
    images: strs(j.images, 6),
    screenshot: typeof j.screenshot === 'string' ? j.screenshot : null,
  };
}

/** Fetches a public image through HINA's backend proxy so it can be drawn inside the sandboxed preview. */
export async function webAsset(url: string, signal?: AbortSignal): Promise<Blob> {
  if (url.startsWith('data:image/')) return (await fetch(url)).blob();
  const res = await fetch(`${apiBase()}/api/v1/web/asset`, {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ url }),
    signal: signal ?? AbortSignal.timeout(45000),
  });
  if (!res.ok) {
    const j = await res.json().catch(() => null);
    const msg = j?.detail?.message ?? j?.message ?? (typeof j?.detail === 'string' ? j.detail : null);
    throw new Error(typeof msg === 'string' ? msg : 'That image could not be downloaded.');
  }
  const blob = await res.blob();
  if (!blob.type.startsWith('image/')) throw new Error('That address is not an image.');
  return blob;
}

export async function exportMotionMp4(opts: {
  video: Blob;
  audioFile?: File | null;
  fps: number;
  duration: number;
  title: string;
  signal?: AbortSignal;
}): Promise<{ blob: Blob; verified: boolean; codec?: string }> {
  const form = new FormData();
  form.append('video', opts.video, 'capture.webm');
  if (opts.audioFile) form.append('audio', opts.audioFile, opts.audioFile.name);
  form.append('fps', String(opts.fps));
  form.append('duration', String(opts.duration));
  form.append('title', opts.title || 'hina-motion');

  const res = await fetch(`${apiBase()}/api/v1/motion/export-mp4`, {
    method: 'POST',
    headers: authHeaders(),
    body: form,
    signal: opts.signal,
  });
  if (!res.ok) {
    let msg = '';
    try {
      const j = (await res.json()) as { detail?: string; message?: string };
      msg = j.message ?? j.detail ?? '';
    } catch {
      /* non-json */
    }
    throw new Error(msg || `MP4 export failed (${res.status})`);
  }
  const blob = await res.blob();
  const verified = res.headers.get('X-Hina-Ffprobe-Verified') === 'true';
  const codec = res.headers.get('X-Hina-Video-Codec') || undefined;
  return { blob, verified, codec };
}
