import { useEffect, useState } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, FileAudio, FileText, Film, Loader2, X } from 'lucide-react';
import { getAsset, storeAsset } from '@/lib/assetStore';
import { uid, type AssetRole, type Attachment, type AttachmentKind } from '@/lib/types';

const TEXT_TYPES = /^(text\/|application\/(json|xml|javascript|x-yaml|toml))/;
const TEXT_EXT = /\.(md|mdx|txt|rst|csv|tsv|json|ts|tsx|js|jsx|mjs|cjs|py|html|htm|css|scss|sql|yaml|yml|toml|xml|sh|go|rs|java|c|h|cpp|hpp|ini|cfg|log)$/i;
const AUDIO_EXT = /\.(mp3|wav|m4a|aac|ogg|flac|opus)$/i;
const VIDEO_EXT = /\.(mp4|mov|webm|m4v|mkv)$/i;
const MAX_INLINE = 10 * 1024 * 1024;
const MAX_MEDIA = 1024 * 1024 * 1024;

export const ROLE_LABEL: Record<AssetRole, string> = {
  reference: 'Timing reference',
  footage: 'Source footage',
  soundtrack: 'Soundtrack',
  logo: 'Logo',
  image: 'Image',
};
const ROLES_FOR = { video: ['reference', 'footage', 'soundtrack'], audio: ['soundtrack'], image: ['image', 'logo'] } as const;

// Hold raw File binaries outside React state / localStorage while keeping IDs serializable for backend uploads.
const PENDING_FILES = new Map<string, File>();

export function getPendingFile(id: string): File | undefined {
  return PENDING_FILES.get(id);
}

export function clearPendingFile(id: string): void {
  PENDING_FILES.delete(id);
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
  return 'footage';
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

/** Saves media into the project's IndexedDB storage under a stable assetId and checks it decodes; text files are inlined. */
export async function processAttachment(file: File, a: Attachment, patch: (p: Partial<Attachment>) => void): Promise<void> {
  try {
    if (TEXT_TYPES.test(file.type) || TEXT_EXT.test(file.name)) {
      patch({ text: (await readAs(file, 'text')).slice(0, 200_000), progress: undefined });
      return;
    }
    const kind = mediaKind(a);
    if (!kind) {
      if (file.size <= MAX_INLINE) {
        patch({ dataUrl: await readAs(file, 'url'), progress: undefined });
        return;
      }
      patch({ progress: undefined, error: 'Files of this type over 10 MB are not supported.' });
      return;
    }
    if (file.size > MAX_MEDIA) {
      patch({ progress: undefined, error: `It is ${fmtSize(file.size)}; the limit is 1 GB.` });
      return;
    }
    const media = kind === 'image' ? undefined : await probe(file, kind).catch((e: Error) => {
      throw new Error(`Can't be decoded: ${e.message}`);
    });
    const asset = await storeAsset(file, (p) => patch({ progress: p }));
    const dataUrl = kind === 'image' && file.size <= MAX_INLINE ? await readAs(file, 'url') : undefined;
    patch({ assetId: asset.id, media, dataUrl, progress: undefined });
  } catch (e) {
    patch({ progress: undefined, error: (e as Error).message || 'It could not be read.' });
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
    if (a.dataUrl || a.url || !a.assetId) {
      setUrl(a.dataUrl || a.url || null);
      return;
    }
    let live = true;
    let made = '';
    getAsset(a.assetId).then(
      (s) => {
        if (!live) return;
        if (s) setUrl((made = URL.createObjectURL(s.blob)));
        else setUrl(null);
      },
      () => live && setUrl(null),
    );
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [a.assetId, a.dataUrl, a.url]);
  return url;
}

export function AttachmentChip({ a, onRemove, onRole }: { a: Attachment; onRemove?: () => void; onRole?: (r: AssetRole) => void }) {
  const kind = mediaKind(a);
  const url = useAssetUrl(a);
  const Icon = kind === 'audio' ? FileAudio : kind === 'video' ? Film : FileText;
  const busy = a.progress != null;
  const roles = kind ? ROLES_FOR[kind] : [];
  return (
    <div className={`hairline group relative flex w-56 shrink-0 animate-pop flex-col gap-1.5 overflow-hidden rounded-lg border bg-raised/60 p-1.5 ${a.error ? '!border-err/50' : ''}`}>
      <div className="flex items-center gap-2 pr-4">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-md bg-bg">
          {busy ? (
            <Loader2 size={14} className="animate-spin text-accent" />
          ) : a.error ? (
            <AlertTriangle size={14} className="text-err" />
          ) : kind === 'image' && url ? (
            <img src={url} alt="" className="h-full w-full object-cover" />
          ) : kind === 'video' && url ? (
            <video src={url} muted className="h-full w-full object-cover" />
          ) : (
            <Icon size={16} className={kind === 'audio' ? 'text-accent' : 'text-dim'} />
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
              {a.media?.width ? ` · ${a.media.width}×${a.media.height}` : ''}
            </span>
            {a.uploadStatus === 'uploading' && <Loader2 size={10} className="animate-spin text-accent" />}
            {a.uploadStatus === 'uploaded' && <CheckCircle2 size={10} className="text-ok" />}
            {a.uploadStatus === 'error' && (
              <span title={a.uploadError}>
                <AlertCircle size={10} className="text-err" />
              </span>
            )}
          </div>
        </div>
      </div>
      {busy && (
        <div className="h-1 overflow-hidden rounded-full bg-line/10" role="progressbar" aria-valuenow={Math.round((a.progress ?? 0) * 100)} aria-label={`Saving ${a.name}`}>
          <div className="h-full bg-accent transition-[width] duration-150" style={{ width: `${(a.progress ?? 0) * 100}%` }} />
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
  const badge = a.role && <span className="mt-1 block font-mono text-[10px] text-faint">{ROLE_LABEL[a.role]} · {a.name}</span>;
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
  if (kind === 'image' && url) return <div><img src={url} alt={a.name} className="hairline max-h-72 rounded-lg border object-contain" />{badge}</div>;
  if (kind === 'video' && url) return <div><video src={url} controls preload="metadata" className="hairline max-h-72 rounded-lg border" />{badge}</div>;
  if (kind === 'audio' && url) {
    return (
      <div className="hairline flex flex-col gap-1 rounded-lg border bg-raised/60 p-2">
        <div className="flex items-center gap-1.5 text-xs text-dim">
          <FileAudio size={13} className="text-accent" />
          <span className="truncate font-medium text-ink">{a.name}</span>
        </div>
        <audio src={url} controls className="w-64 max-w-full" />
        {badge}
      </div>
    );
  }
  return <AttachmentChip a={a} />;
}
