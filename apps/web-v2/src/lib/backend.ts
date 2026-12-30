import { load, save } from '@/lib/storage';

const KEY = 'hina.backendUrl';
const TOKEN_KEY = 'hina.accessToken';

const normalize = (u: string) => u.trim().replace(/\/+$/, '');

export function getBackendUrl(): string {
  if (import.meta.env.VITE_OFFLINE_FILM === '1') return '';
  return normalize(load<string>(KEY, '') || (import.meta.env.VITE_HINA_API_URL as string | undefined) || '');
}

export function getAccessToken(): string {
  return (load<string>(TOKEN_KEY, '') || '').trim();
}

export function setAccessToken(token: string) {
  save(TOKEN_KEY, token.trim());
}

export function authHeaders(): Record<string, string> {
  const token = getAccessToken();
  if (token) return { Authorization: `Bearer ${token}` };
  if (typeof window !== 'undefined' && /^(localhost|127\.0\.0\.1)$/.test(window.location.hostname)) {
    return { 'X-HINAA-Dev-User': 'local-dev-user' };
  }
  return {};
}

export function resolveAssetUrl(url: string): string {
  const clean = (url || '').trim();
  if (!clean) return '';
  if (/^(https?:|blob:|data:)/i.test(clean)) return clean;
  const base = getBackendUrl();
  if (!base) return clean;
  return `${base}${clean.startsWith('/') ? '' : '/'}${clean}`;
}

export function setBackendUrl(url: string) {
  save(KEY, normalize(url));
}

export function isValidBackendUrl(url: string): boolean {
  try {
    const u = new URL(normalize(url));
    return u.protocol === 'https:' || (u.protocol === 'http:' && /^(localhost|127\.0\.0\.1)$/.test(u.hostname));
  } catch {
    return false;
  }
}

export type BackendState = 'off' | 'checking' | 'online' | 'offline';

export async function checkBackend(url: string): Promise<{ ok: boolean; detail: string }> {
  const base = normalize(url);
  try {
    const res = await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(8000) });
    if (!res.ok) return { ok: false, detail: `The backend answered with error ${res.status}.` };
    const ct = res.headers.get('content-type') ?? '';
    if (!ct.toLowerCase().includes('application/json')) {
      return { ok: false, detail: 'Expected JSON from apps/api /health, got non-JSON response.' };
    }
    const j = (await res.json()) as Record<string, unknown>;
    if (!j || j.status !== 'ok') {
      return { ok: false, detail: 'Backend /health check did not report status=ok.' };
    }
    const detail = typeof j.version === 'string' ? `Connected · v${j.version}` : 'Connected';
    return { ok: true, detail };
  } catch {
    return { ok: false, detail: 'Could not reach apps/api. Check it is running and allows requests from this site.' };
  }
}

/** Reads `id:` / `event:` / `data:` SSE frames, calling onEvent for every parsed JSON frame. */
export async function readSse(body: ReadableStream<Uint8Array>, onEvent: (e: Record<string, unknown>) => void) {
  const reader = body.getReader();
  const dec = new TextDecoder();
  let buf = '';

  const dispatchFrame = (raw: string) => {
    let eventName = '';
    let eventId = '';
    const dataLines: string[] = [];
    for (const line of raw.split(/\r?\n/)) {
      if (!line || line.startsWith(':')) continue;
      if (line.startsWith('id:')) eventId = line.slice(3).trim();
      else if (line.startsWith('event:')) eventName = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return;
    try {
      const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
      if (eventId && parsed.seq == null) {
        const num = Number(eventId);
        if (Number.isFinite(num)) parsed.seq = num;
      }
      if (eventName && !parsed.type) parsed.type = eventName;
      onEvent(parsed);
    } catch {
      /* partial or malformed frame */
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    const frames = buf.split('\n\n');
    buf = frames.pop() ?? '';
    for (const f of frames) dispatchFrame(f);
  }
  if (buf.trim()) dispatchFrame(buf);
}

export interface RenderProgressInfo {
  progress: number;
  stage?: string;
  frame?: number;
  totalFrames?: number;
  fps?: number;
  etaSec?: number | null;
  jobId?: string;
}

export interface RenderReceipt {
  jobId?: string;
  url: string | null;
  probe: Record<string, string | number>;
}

const extractProbe = (e: Record<string, unknown>): Record<string, string | number> => {
  const probe: Record<string, string | number> = {};
  const absorb = (obj: unknown) => {
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return;
    for (const [k, v] of Object.entries(obj as Record<string, unknown>)) {
      if ((typeof v === 'string' || typeof v === 'number') && probe[k] === undefined) {
        probe[k] = v;
      }
    }
  };
  absorb(e.ffprobe);
  absorb(e.output);
  if (e.receipt && typeof e.receipt === 'object') {
    const rec = e.receipt as Record<string, unknown>;
    absorb(rec.probe);
    absorb(rec);
  }
  if (e.ffprobe && typeof e.ffprobe === 'object') {
    const ff = e.ffprobe as Record<string, unknown>;
    absorb(ff.format);
    if (Array.isArray(ff.streams)) absorb(ff.streams[0]);
  }
  return probe;
};

const toReceipt = (base: string, e: Record<string, unknown>): RenderReceipt => {
  const rawUrl =
    typeof e.url === 'string'
      ? e.url
      : typeof e.video_url === 'string'
        ? e.video_url
        : typeof e.download_url === 'string'
          ? e.download_url
          : null;
  const resolved = rawUrl
    ? /^(https?:|blob:|data:)/i.test(rawUrl)
      ? rawUrl
      : base
        ? `${base}${rawUrl.startsWith('/') ? '' : '/'}${rawUrl}`
        : resolveAssetUrl(rawUrl)
    : null;
  return {
    jobId: typeof e.jobId === 'string' ? e.jobId : typeof e.job_id === 'string' ? e.job_id : undefined,
    url: resolved || null,
    probe: extractProbe(e),
  };
};

const emitJobProgress = (e: Record<string, unknown>, onProgress: (info: RenderProgressInfo) => void) => {
  const p = Number(e.progress);
  if (!Number.isFinite(p)) return;
  const frame = Number(e.frame);
  const totalFrames = Number(e.totalFrames);
  const fps = Number(e.fps);
  const eta = e.etaSec != null ? Number(e.etaSec) : null;
  onProgress({
    progress: p > 1 ? p / 100 : p,
    stage: typeof e.stage === 'string' ? e.stage : undefined,
    frame: Number.isFinite(frame) ? frame : undefined,
    totalFrames: Number.isFinite(totalFrames) ? totalFrames : undefined,
    fps: Number.isFinite(fps) ? fps : undefined,
    etaSec: eta !== null && Number.isFinite(eta) ? eta : null,
    jobId: typeof e.jobId === 'string' ? e.jobId : typeof e.job_id === 'string' ? e.job_id : undefined,
  });
};

export async function getRenderJobStatus(baseUrl: string, jobId: string): Promise<Record<string, unknown> | null> {
  const base = normalize(baseUrl);
  const res = await fetch(`${base}/api/v1/jobs/${encodeURIComponent(jobId)}`, {
    headers: authHeaders(),
    signal: AbortSignal.timeout(8000),
  });
  if (!res.ok) return null;
  return (await res.json()) as Record<string, unknown>;
}

export async function renderMp4(
  url: string,
  composition: unknown,
  onProgress: (info: RenderProgressInfo) => void,
  signal: AbortSignal,
  opts?: { resumeJobId?: string; onJobId?: (jobId: string) => void; musicAssetId?: string },
): Promise<RenderReceipt> {
  const base = normalize(url);
  let jobId = opts?.resumeJobId?.trim() || '';

  if (jobId) {
    const existing = await getRenderJobStatus(base, jobId).catch(() => null);
    if (!existing) {
      jobId = '';
    } else if (existing.status === 'completed' || existing.status === 'succeeded') {
      emitJobProgress(existing, onProgress);
      return toReceipt(base, existing);
    } else if (existing.status === 'failed' || existing.status === 'cancelled') {
      jobId = '';
    }
  }

  if (!jobId) {
    const submitRes = await fetch(`${base}/api/v1/render`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({
        composition,
        format: 'mp4',
        ...(opts?.musicAssetId ? { music_asset_id: opts.musicAssetId } : {}),
      }),
      signal,
    });
    if (!submitRes.ok) {
      let message = `The render server returned error ${submitRes.status}.`;
      try {
        const j = (await submitRes.json()) as { message?: unknown; detail?: unknown };
        if (typeof j?.message === 'string') message = j.message;
        else if (typeof j?.detail === 'string') message = j.detail;
        else if (j?.detail && typeof j.detail === 'object' && typeof (j.detail as { message?: unknown }).message === 'string') {
          message = String((j.detail as { message?: unknown }).message);
        }
      } catch {
        /* non-JSON error */
      }
      throw new Error(message);
    }

    const ct = submitRes.headers.get('content-type') ?? '';
    if (ct.toLowerCase().includes('text/event-stream') && submitRes.body) {
      let directResult: RenderReceipt | null = null;
      let directFailure: string | null = null;
      await readSse(submitRes.body, (e) => {
        const type = String(e.type ?? e.event ?? '');
        emitJobProgress(e, onProgress);
        if (e.status === 'completed' || type === 'render.completed' || type === 'render.done' || type === 'done') {
          directResult = toReceipt(base, e);
        } else if (e.status === 'failed' || e.status === 'cancelled' || type === 'render.failed' || type === 'error') {
          directFailure = String(e.error ?? e.message ?? e.detail ?? 'The render failed.');
        }
      });
      if (directFailure) throw new Error(directFailure);
      if (!directResult) throw new Error('The render server closed the connection before finishing.');
      return directResult;
    }

    const queued = (await submitRes.json()) as Record<string, unknown>;
    if (queued.status === 'completed' && (queued.url || queued.video_url || queued.ffprobe)) {
      emitJobProgress(queued, onProgress);
      return toReceipt(base, queued);
    }
    jobId = String(queued.jobId ?? queued.job_id ?? '');
    if (!jobId) {
      throw new Error('Render backend did not return a background jobId.');
    }
    emitJobProgress(queued, onProgress);
  }

  opts?.onJobId?.(jobId);

  const cancelOnAbort = () => {
    void fetch(`${base}/api/v1/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
      headers: authHeaders(),
    }).catch(() => {});
  };
  signal.addEventListener('abort', cancelOnAbort, { once: true });

  let result: RenderReceipt | null = null;
  let failure: string | null = null;

  try {
    while (!result && !failure && !signal.aborted) {
      const sseRes = await fetch(`${base}/api/v1/jobs/${encodeURIComponent(jobId)}/events`, {
        headers: { Accept: 'text/event-stream', ...authHeaders() },
        signal,
      });
      if (!sseRes.ok || !sseRes.body) {
        throw new Error(`Render event stream failed (${sseRes.status}).`);
      }

      await readSse(sseRes.body, (e) => {
        const status = String(e.status ?? '');
        const type = String(e.type ?? e.event ?? '');
        emitJobProgress(e, onProgress);
        if (status === 'completed' || status === 'succeeded' || type === 'render.completed' || type === 'render.done') {
          result = toReceipt(base, e);
        } else if (status === 'failed' || status === 'cancelled' || type === 'render.failed' || type === 'error') {
          failure = String(e.error ?? e.message ?? e.detail ?? (status === 'cancelled' ? 'Render cancelled.' : 'The render failed.'));
        }
      });

      if (!result && !failure && !signal.aborted) {
        const polled = await getRenderJobStatus(base, jobId).catch(() => null);
        if (polled) {
          emitJobProgress(polled, onProgress);
          if (polled.status === 'completed' || polled.status === 'succeeded') {
            result = toReceipt(base, polled);
            break;
          }
          if (polled.status === 'failed' || polled.status === 'cancelled') {
            failure = String(polled.error ?? polled.message ?? 'The render failed.');
            break;
          }
        }
        await new Promise((r) => setTimeout(r, 1200));
      }
    }
  } finally {
    signal.removeEventListener('abort', cancelOnAbort);
  }

  if (signal.aborted) {
    throw new DOMException('Render aborted', 'AbortError');
  }
  if (failure) throw new Error(failure);
  if (!result) throw new Error('The render server closed the connection before finishing.');
  return result;
}
