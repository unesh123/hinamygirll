import { useEffect, useState } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, FileAudio, FileText, Film, Loader2, RotateCw, X } from 'lucide-react';
import { uploadAttachment, type UploadedAssetResult } from '@/lib/agent';
import { getAsset, storeAsset } from '@/lib/assetStore';
import { load } from '@/lib/storage';
import { uid, type AssetRole, type Attachment, type AttachmentKind } from '@/lib/types';

const TEXT_TYPES = /^(text\/|application\/(json|xml|javascript|x-yaml|toml))/;
const TEXT_EXT = /\.(md|mdx|txt|rst|csv|tsv|json|ts|tsx|js|jsx|mjs|cjs|py|html|htm|css|scss|sql|yaml|yml|toml|xml|sh|go|rs|java|c|h|cpp|hpp|ini|cfg|log)$/i;
const AUDIO_EXT = /\.(mp3|wav|m4a|aac|ogg|flac|opus)$/i;
const VIDEO_EXT = /\.(mp4|mov|webm|m4v|mkv)$/i;
const MAX_INLINE = 10 * 1024 * 1024;
const MAX_MEDIA = 1024 * 1024 * 1024;

export const ROLE_LABEL: Record<AssetRole, string> = {
  reference: 'Reference',
  footage: 'Source footage',
  soundtrack: 'Soundtrack',
  logo: 'Logo',
  image: 'Image',
};
const ROLES_FOR = { video: ['reference', 'footage', 'soundtrack'], audio: ['soundtrack'], image: ['image', 'logo'] } as const;

// Hold raw File binaries and active background uploads outside React state / localStorage.
const PENDING_FILES = new Map<string, File>();
const INFLIGHT_UPLOADS = new Map<string, Promise<UploadedAssetResult>>();
const UPLOAD_RESULTS = new Map<string, UploadedAssetResult>();
const UPLOAD_LISTENERS = new Map<string, Set<(patch: Partial<Attachment>) => void>>();

function notifyUpload(id: string, patch: Partial<Attachment>) {
  const listeners = UPLOAD_LISTENERS.get(id);
  if (!listeners) return;
  for (const fn of listeners) fn(patch);
}

export function subscribeAttachmentUpload(id: string, fn: (patch: Partial<Attachment>) => void): () => void {
  let set = UPLOAD_LISTENERS.get(id);
  if (!set) {
    set = new Set();
    UPLOAD_LISTENERS.set(id, set);
  }
  set.add(fn);
  return () => {
    set?.delete(fn);
    if (set && set.size === 0) UPLOAD_LISTENERS.delete(id);
  };
}

export function getInflightUpload(id: string): Promise<UploadedAssetResult> | undefined {
  return INFLIGHT_UPLOADS.get(id);
}

export function getUploadedResult(id: string): UploadedAssetResult | undefined {
  return UPLOAD_RESULTS.get(id);
}

export function getPendingFile(id: string): File | undefined {
  return PENDING_FILES.get(id);
}

export function clearPendingFile(id: string): void {
  PENDING_FILES.delete(id);
  INFLIGHT_UPLOADS.delete(id);
  UPLOAD_RESULTS.delete(id);
  UPLOAD_LISTENERS.delete(id);
}

/** Starts (or joins) a ChatGPT-style background upload to the backend as soon as a file is attached. */
export function startEagerUpload(
  id: string,
  file: File,
  kindHint?: AttachmentKind,
  ctx?: { conversationId?: string; projectId?: string },
): Promise<UploadedAssetResult> {
  const cached = UPLOAD_RESULTS.get(id);
  if (cached) return Promise.resolve(cached);
  const existing = INFLIGHT_UPLOADS.get(id);
  if (existing) return existing;

  PENDING_FILES.set(id, file);
  notifyUpload(id, { uploadStatus: 'uploading', uploadProgress: 0, uploadError: undefined });
  const projectId = ctx?.projectId || load<string>('hina.activeProjectId', 'default');

  const promise = uploadAttachment(
    file,
    kindHint,
    (pct) => notifyUpload(id, { uploadStatus: 'uploading', uploadProgress: pct }),
    { conversationId: ctx?.conversationId, projectId },
  )
    .then((uploaded) => {
      UPLOAD_RESULTS.set(id, uploaded);
      INFLIGHT_UPLOADS.delete(id);
      PENDING_FILES.delete(id);
      notifyUpload(id, {
        backendAssetId: uploaded.assetId,
        url: uploaded.url,
        ...(uploaded.mime && uploaded.mime.includes('/') && !uploaded.mime.includes('octet-stream') && !(file.type && file.type.includes('/'))
          ? { type: uploaded.mime }
          : {}),
        uploadStatus: 'uploaded',
        uploadProgress: 100,
        uploadError: undefined,
      });
      return uploaded;
    })
    .catch((err: unknown) => {
      INFLIGHT_UPLOADS.delete(id);
      const msg = err instanceof Error ? err.message : 'Upload failed';
      notifyUpload(id, { uploadStatus: 'error', uploadError: msg });
      throw err;
    });

  INFLIGHT_UPLOADS.set(id, promise);
  return promise;
}

export function inferAttachmentKind(file: Pick<File, 'name' | 'type'>): AttachmentKind {
  const mime = (file.type || '').toLowerCase();
  const name = (file.name || '').toLowerCase();
  if (mime.startsWith('audio/') || AUDIO_EXT.test(name)) return 'audio';
  if (mime.startsWith('image/') || /\.(png|jpe?g|webp|gif|svg|avif)$/i.test(name)) return 'image';
  if (mime.startsWith('video/') || VIDEO_EXT.test(name)) return 'video';
  if (mime === 'application/pdf' || name.endsWith('.pdf')) return 'pdf';
  return 'file';
}

export const mediaKind = (a: Pick<Attachment, 'type' | 'name'>) =>
  a.type.startsWith('video/') || (!a.type && VIDEO_EXT.test(a.name))
    ? 'video'
    : a.type.startsWith('audio/') || AUDIO_EXT.test(a.name)
      ? 'audio'
      : a.type.startsWith('image/')
        ? 'image'
        : null;

export function guessRole(a: Pick<Attachment, 'type' | 'name'>): AssetRole | undefined {
  const kind = mediaKind(a);
  const n = a.name.toLowerCase();
  if (kind === 'audio') return 'soundtrack';
  if (kind === 'image') return /logo|icon|mark|brand/.test(n) ? 'logo' : 'image';
  if (kind !== 'video') return undefined;
  if (/\b(ref|reference|style|template|timing|pacing)\b|death.?note|amv|inspo/.test(n)) return 'reference';
  if (/\b(song|music|audio|track|soundtrack|beat|sound)\b/.test(n)) return 'soundtrack';
  return 'reference';
}

const readAs = (file: File, mode: 'text' | 'url') =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(r.error);
    if (mode === 'text') r.readAsText(file);
    else r.readAsDataURL(file);
  });

/** Opens the file the way the editor will, so a codec the browser can't play is reported now instead of mid-render. */
function probe(file: File, kind: 'video' | 'audio'): Promise<NonNullable<Attachment['media']>> {
  return new Promise((resolve, reject) => {
    const el = document.createElement(kind);
    const url = URL.createObjectURL(file);
    const done = (fn: () => void) => {
      clearTimeout(timer);
      el.removeAttribute('src');
      URL.revokeObjectURL(url);
      fn();
    };
    const timer = setTimeout(() => done(() => reject(new Error('The browser took too long to open it.'))), 20000);
    el.muted = true;
    el.preload = 'auto';
    el.onerror = () => {
      const code = el.error?.code;
      done(() =>
        reject(
          new Error(
            code === 4
              ? `This browser can't decode this ${kind} format. Convert it to MP4 (H.264${kind === 'video' ? ' + AAC' : ''}) or ${kind === 'video' ? 'WebM' : 'MP3/WAV'}.`
              : 'The file looks damaged or incomplete.',
          ),
        ),
      );
    };
    el.onloadeddata = () => {
      const v = el as HTMLVideoElement;
      const duration = Number.isFinite(el.duration) ? el.duration : 0;
      if (!duration) return done(() => reject(new Error('It has no readable length.')));
      if (kind === 'video' && !v.videoWidth) return done(() => reject(new Error('It has no picture this browser can decode.')));
      const audio = v as unknown as { mozHasAudio?: boolean; audioTracks?: { length: number } };
      const hasAudio = kind === 'audio' || audio.mozHasAudio === true || (audio.audioTracks?.length ?? 0) > 0 || undefined;
      done(() => resolve({ duration: Math.round(duration * 100) / 100, width: v.videoWidth || undefined, height: v.videoHeight || undefined, audio: hasAudio }));
    };
    el.src = url;
  });
}

export function pendingAttachment(file: File): Attachment {
  const kind = inferAttachmentKind(file);
  const id = `local-${uid()}`;
  PENDING_FILES.set(id, file);
  const base: Attachment = { id, name: file.name, type: file.type, size: file.size, kind, uploadStatus: 'local', progress: 0 };
  const role = guessRole(base);
  return role ? { ...base, role, roleGuessed: true } : base;
}

/** Saves media into IndexedDB under a stable assetId, checks it decodes, AND eagerly uploads to the backend in the background. */
export async function processAttachment(file: File, a: Attachment, patch: (p: Partial<Attachment>) => void): Promise<void> {
  const unsub = subscribeAttachmentUpload(a.id, patch);
  try {
    if (TEXT_TYPES.test(file.type) || TEXT_EXT.test(file.name)) {
      patch({ text: (await readAs(file, 'text')).slice(0, 200_000), progress: undefined });
      void startEagerUpload(a.id, file, a.kind).catch(() => undefined);
      return;
    }
    const kind = mediaKind(a);
    if (!kind) {
      if (file.size <= MAX_INLINE) {
        patch({ dataUrl: await readAs(file, 'url'), progress: undefined });
        void startEagerUpload(a.id, file, a.kind).catch(() => undefined);
        return;
      }
      patch({ progress: undefined, error: 'Files of this type over 10 MB are not supported.' });
      return;
    }
    if (file.size > MAX_MEDIA) {
      patch({ progress: undefined, error: `It is ${fmtSize(file.size)}; the limit is 1 GB.` });
      return;
    }
    // Kick off ChatGPT-style background upload immediately in parallel with local probe + IndexedDB save.
    void startEagerUpload(a.id, file, a.kind).catch(() => undefined);
    const media = kind === 'image' ? undefined : await probe(file, kind).catch((e: Error) => {
      throw new Error(`Can't be decoded: ${e.message}`);
    });
    const asset = await storeAsset(file, (p) => patch({ progress: p }));
    const dataUrl = kind === 'image' && file.size <= MAX_INLINE ? await readAs(file, 'url') : undefined;
    patch({ assetId: asset.id, media, dataUrl, progress: undefined });
  } catch (e) {
    patch({ progress: undefined, error: (e as Error).message || 'It could not be read.' });
  } finally {
    // Keep upload listener alive if background upload is still running.
    if (!INFLIGHT_UPLOADS.has(a.id)) unsub();
  }
}

export async function toAttachment(file: File): Promise<Attachment> {
  const a = pendingAttachment(file);
  let latest: Attachment = { ...a };
  await processAttachment(file, a, (p) => {
    latest = { ...latest, ...p };
  });
  return latest;
}

const fmtSize = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);
const fmtDur = (s?: number) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '');

/** Object URL for a stored asset, or null once it is known to be missing. */
function useAssetUrl(a: Attachment) {
  const [url, setUrl] = useState<string | null | undefined>(a.dataUrl || a.url);
  useEffect(() => {
    if (a.dataUrl) {
      setUrl(a.dataUrl);
      return;
    }
    if (!a.assetId) {
      setUrl(a.url || null);
      return;
    }
    let live = true;
    let made = '';
    getAsset(a.assetId).then(
      (s) => {
        if (!live) return;
        if (s) setUrl((made = URL.createObjectURL(s.blob)));
        else setUrl(a.url || null);
      },
      () => live && setUrl(a.url || null),
    );
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [a.assetId, a.dataUrl, a.url]);
  return url;
}

export function AttachmentChip({
  a,
  onRemove,
  onRole,
  onRetryUpload,
}: {
  a: Attachment;
  onRemove?: () => void;
  onRole?: (r: AssetRole) => void;
  onRetryUpload?: () => void;
}) {
  const kind = mediaKind(a);
  const url = useAssetUrl(a);
  const Icon = kind === 'audio' ? FileAudio : kind === 'video' ? Film : FileText;
  const localBusy = a.progress != null;
  const cloudUploading = a.uploadStatus === 'uploading';
  const busy = localBusy || cloudUploading;
  const pct = cloudUploading ? (a.uploadProgress ?? 0) : Math.round((a.progress ?? 0) * 100);
  const roles = kind ? ROLES_FOR[kind] : [];
  return (
    <div className={`hairline group relative flex w-64 shrink-0 animate-pop flex-col gap-1.5 overflow-hidden rounded-lg border bg-raised/60 p-1.5 ${a.error || a.uploadStatus === 'error' ? '!border-err/50' : ''}`}>
      <div className="flex items-center gap-2 pr-4">
        <div className="relative flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-md bg-bg">
          {kind === 'image' && url ? (
            <img src={url} alt="" className={`h-full w-full object-cover ${busy ? 'opacity-60' : ''}`} />
          ) : kind === 'video' && url ? (
            <video src={url} muted className={`h-full w-full object-cover ${busy ? 'opacity-60' : ''}`} />
          ) : busy ? (
            <Loader2 size={14} className="animate-spin text-accent" />
          ) : a.error ? (
            <AlertTriangle size={14} className="text-err" />
          ) : (
            <Icon size={16} className={kind === 'audio' ? 'text-accent' : 'text-dim'} />
          )}
          {busy && (kind === 'image' || kind === 'video') && url && (
            <div className="absolute inset-0 flex items-center justify-center bg-black/45">
              <Loader2 size={14} className="animate-spin text-white" />
            </div>
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-xs text-ink" title={a.name}>
            {a.name}
          </div>
          <div className="flex items-center gap-1 font-mono text-[10px] text-faint">
            <span className="truncate">
              {fmtSize(a.size)}
              {a.media?.duration ? ` · ${fmtDur(a.media.duration)}` : ''}
              {cloudUploading ? ` · ${pct}%` : localBusy ? ` · ${pct}%` : a.uploadStatus === 'uploaded' ? ' · Ready' : ''}
            </span>
            {a.uploadStatus === 'uploaded' && <CheckCircle2 size={10} className="shrink-0 text-ok" />}
            {a.uploadStatus === 'error' && (
              <span title={a.uploadError}>
                <AlertCircle size={10} className="shrink-0 text-err" />
              </span>
            )}
          </div>
        </div>
      </div>
      {busy && (
        <div className="h-1 overflow-hidden rounded-full bg-line/10" role="progressbar" aria-valuenow={pct} aria-label={`${cloudUploading ? 'Uploading' : 'Reading'} ${a.name}`}>
          <div className="h-full bg-accent transition-[width] duration-150" style={{ width: `${Math.max(4, pct)}%` }} />
        </div>
      )}
      {a.uploadStatus === 'error' && !a.error && (
        <div className="flex items-center justify-between gap-2 text-[10.5px] leading-[1.3] text-err">
          <span className="truncate" title={a.uploadError}>{a.uploadError || 'Upload failed'}</span>
          {onRetryUpload && (
            <button onClick={onRetryUpload} className="inline-flex shrink-0 items-center gap-0.5 rounded bg-err/10 px-1.5 py-0.5 font-mono text-[9.5px] hover:bg-err/20">
              <RotateCw size={9} /> Retry
            </button>
          )}
        </div>
      )}
      {a.error && <p className="text-[10.5px] leading-[1.4] text-err">{a.error}</p>}
      {!a.error && a.role && (
        onRole && roles.length > 1 ? (
          <details className="group/role text-[10.5px] text-faint">
            <summary className="flex w-fit cursor-pointer list-none items-center gap-1 rounded bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] text-accent hover:bg-accent/15">
              <span>{ROLE_LABEL[a.role]}</span>
              <span className="opacity-60">· auto</span>
            </summary>
            <select
              aria-label={`Change handling for ${a.name}`}
              value={a.role}
              onChange={(e) => onRole(e.target.value as AssetRole)}
              className="mt-1 w-full rounded border border-line/15 bg-bg px-1 py-0.5 text-[11px] text-ink outline-none focus:border-accent"
            >
              {roles.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </select>
          </details>
        ) : (
          <span className="w-fit rounded bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] text-accent">{ROLE_LABEL[a.role]}</span>
        )
      )}
      {onRemove && (
        <button
          onClick={() => {
            clearPendingFile(a.id);
            onRemove();
          }}
          aria-label={`Remove ${a.name}`}
          className="absolute right-1 top-1 rounded bg-bg/80 p-0.5 text-dim opacity-0 transition-opacity duration-[120ms] hover:text-ink group-hover:opacity-100 focus:opacity-100"
        >
          <X size={12} />
        </button>
      )}
    </div>
  );
}

export function AttachmentPreview({ a }: { a: Attachment }) {
  const kind = mediaKind(a);
  const url = useAssetUrl(a);
  const uploading = a.uploadStatus === 'uploading';
  const pct = a.uploadProgress ?? 0;
  const badge = (
    <span className="mt-1 flex items-center gap-1.5 font-mono text-[10px] text-faint">
      {a.role && <span>{ROLE_LABEL[a.role]} ·</span>}
      <span className="truncate">{a.name}</span>
      {uploading && <span className="text-accent">· Uploading {pct}%</span>}
      {a.uploadStatus === 'uploaded' && <CheckCircle2 size={10} className="shrink-0 text-ok" />}
      {a.uploadStatus === 'error' && (
        <span title={a.uploadError}>
          <AlertCircle size={10} className="shrink-0 text-err" />
        </span>
      )}
    </span>
  );
  if (a.error || (kind && !a.dataUrl && !a.url && a.assetId && url === null)) {
    return (
      <div className="hairline flex max-w-xs gap-2 rounded-lg border border-err/40 p-2 text-[11.5px] leading-[1.45] text-err">
        <AlertTriangle size={13} className="mt-0.5 shrink-0" />
        <span>
          <b className="font-medium">{a.name}</b>: {a.error ?? 'no longer stored in this browser. Attach it again.'}
        </span>
      </div>
    );
  }
  const uploadOverlay = uploading ? (
    <div className="absolute inset-x-2 bottom-2 rounded-md bg-black/75 px-2.5 py-1.5 text-[10.5px] text-white backdrop-blur-sm">
      <div className="mb-1 flex items-center justify-between gap-2 font-mono">
        <span className="inline-flex items-center gap-1">
          <Loader2 size={10} className="animate-spin text-accent" />
          Uploading…
        </span>
        <span>{pct}%</span>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-white/20">
        <div className="h-full bg-accent transition-[width] duration-150" style={{ width: `${Math.max(4, pct)}%` }} />
      </div>
    </div>
  ) : null;
  if (kind === 'image' && url) {
    return (
      <div>
        <div className="relative inline-block overflow-hidden rounded-lg">
          <img src={url} alt={a.name} className="hairline max-h-72 rounded-lg border object-contain" />
          {uploadOverlay}
        </div>
        {badge}
      </div>
    );
  }
  if (kind === 'video' && url) {
    return (
      <div>
        <div className="relative inline-block overflow-hidden rounded-lg">
          <video src={url} controls preload="metadata" className="hairline max-h-72 rounded-lg border" />
          {uploadOverlay}
        </div>
        {badge}
      </div>
    );
  }
  if (kind === 'audio' && url) {
    return (
      <div className="hairline flex flex-col gap-1 rounded-lg border bg-raised/60 p-2">
        <div className="flex items-center gap-1.5 text-xs text-dim">
          <FileAudio size={13} className="text-accent" />
          <span className="truncate font-medium text-ink">{a.name}</span>
        </div>
        <audio src={url} controls className="w-64 max-w-full" />
        {uploading && (
          <div className="h-1 overflow-hidden rounded-full bg-line/10">
            <div className="h-full bg-accent transition-[width] duration-150" style={{ width: `${Math.max(4, pct)}%` }} />
          </div>
        )}
        {badge}
      </div>
    );
  }
  return <AttachmentChip a={a} />;
}
