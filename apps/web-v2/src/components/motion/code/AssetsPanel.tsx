import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ImagePlus, Link2, Loader2, Rocket, X } from 'lucide-react';
import type { StageImage } from '@/components/motion/code/CodeStage';
import { webBrand, type BrandKit } from '@/lib/agent';
import { brandImages, guessKind, sized } from '@/motion/code/assets';

const MAX_IMAGES = 12;
const MAX_BYTES = 15_000_000;
const KINDS: StageImage['kind'][] = ['logo', 'screenshot', 'image'];

const withKind = (list: StageImage[], i: number, kind: StageImage['kind']) =>
  list.map((im, j) => (j === i ? { ...im, kind } : kind === 'logo' && im.kind === 'logo' ? { ...im, kind: 'image' as const } : im));

interface Props {
  images: StageImage[];
  setImages: (fn: (list: StageImage[]) => StageImage[]) => void;
  kit: BrandKit | null;
  onBrand: (kit: BrandKit | null) => void;
  onLaunch: (() => void) | null;
}

export default function AssetsPanel({ images, setImages, kit, onBrand, onLaunch }: Props) {
  const [link, setLink] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const thumbs = useMemo(() => images.map((im) => URL.createObjectURL(im.blob)), [images]);
  useEffect(() => () => thumbs.forEach((u) => URL.revokeObjectURL(u)), [thumbs]);

  const capture = async () => {
    let url = link.trim();
    if (!url) return;
    if (!/^https?:\/\//i.test(url)) url = 'https://' + url;
    setError('');
    try {
      setBusy('Reading the site: colours, fonts, logo, headlines');
      const k = await webBrand(url);
      setBusy('Downloading the logo and a full-page screenshot');
      const fresh = await brandImages(k);
      const logo = fresh.some((im) => im.kind === 'logo');
      const shot = fresh.some((im) => im.kind === 'screenshot');
      setImages((list) => {
        const own = list.filter((im) => im.source !== 'brand').map((im) => (logo && im.kind === 'logo' ? { ...im, kind: 'image' as const } : im));
        return [...fresh, ...own].slice(0, MAX_IMAGES);
      });
      onBrand(k);
      setLink('');
      if (!logo && !shot) setError('Got the colours and copy, but the logo and screenshot could not be downloaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const upload = (files: FileList | null) => {
    const list = [...(files ?? [])].filter((f) => f.type.startsWith('image/') && f.size <= MAX_BYTES);
    if (!list.length) return;
    void Promise.all(list.map(async (f) => ({ f, blob: await sized(f) }))).then((items) =>
      setImages((cur) => {
        let next = [...cur];
        for (const { f, blob } of items) {
          const kind = guessKind(f, next.some((im) => im.kind === 'logo'));
          next = [...next, { name: f.name.replace(/\.[^.]+$/, ''), kind, blob, source: 'upload' as const }];
        }
        return next.slice(0, MAX_IMAGES);
      }),
    );
  };

  return (
    <>
      <div>
        <p className="label-mono mb-1.5">Brand from a link</p>
        <form
          className="flex gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            void capture();
          }}
        >
          <div className="hairline flex min-w-0 flex-1 items-center gap-1.5 rounded-md border bg-bg px-2 transition-colors duration-[120ms] focus-within:border-accent/60">
            <Link2 size={12} className="shrink-0 text-faint" />
            <input
              value={link}
              onChange={(e) => setLink(e.target.value)}
              placeholder="yourproduct.com"
              disabled={!!busy}
              className="min-w-0 flex-1 bg-transparent py-1.5 text-xs text-ink outline-none placeholder:text-faint"
              aria-label="Website address to capture the brand from"
            />
          </div>
          <button type="submit" disabled={!link.trim() || !!busy} className="btn-primary shrink-0 !px-2.5 text-xs">
            {busy ? <Loader2 size={12} className="animate-spin" /> : 'Capture'}
          </button>
        </form>
        {busy && <p className="mt-1.5 animate-fade text-[11px] text-dim">{busy}…</p>}
        {error && (
          <p className="mt-1.5 flex animate-fade gap-1.5 text-[11px] leading-relaxed text-err">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
            {error}
          </p>
        )}
        {kit ? (
          <div className="hairline mt-2 animate-rise space-y-2 rounded-md border p-2">
            <div className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate text-xs font-medium text-ink">{kit.name || kit.url}</span>
              <button onClick={() => onBrand(null)} className="text-faint transition-colors hover:text-err" aria-label="Remove the captured brand">
                <X size={12} />
              </button>
            </div>
            {kit.tagline && <p className="line-clamp-2 text-[11px] leading-relaxed text-dim">{kit.tagline}</p>}
            <div className="flex items-center gap-1">
              {(['bg', 'ink', 'accent'] as const).map((k) => (
                <span key={k} className="flex items-center gap-1 rounded border border-line/10 py-0.5 pl-0.5 pr-1.5 font-mono text-[10px] text-faint" title={k}>
                  <span className="h-3 w-3 rounded-sm border border-line/20" style={{ background: kit.palette[k] }} />
                  {kit.palette[k]}
                </span>
              ))}
            </div>
            {kit.colors.length > 3 && (
              <div className="flex h-2 overflow-hidden rounded-full" aria-label="Other brand colours">
                {kit.colors.map((c) => (
                  <span key={c.hex} className="flex-1" style={{ background: c.hex }} title={c.hex} />
                ))}
              </div>
            )}
            <p className="font-mono text-[10px] text-faint">Type: {[kit.fonts.display, kit.fonts.body].filter((f, i, a) => f && a.indexOf(f) === i).join(' / ') || 'not detected, HINA picks a match'}</p>
            {onLaunch && (
              <button onClick={onLaunch} className="btn-primary w-full justify-center text-xs">
                <Rocket size={12} /> Make the launch video
              </button>
            )}
          </div>
        ) : (
          !busy && <p className="mt-1.5 text-[11px] leading-relaxed text-faint">Paste any website. HINA pulls its colours, fonts, logo, headlines and a screenshot into the scene.</p>
        )}
      </div>

      <div>
        <div className="mb-1.5 flex items-center justify-between">
          <p className="label-mono">Images</p>
          <label className={`btn-ghost cursor-pointer !py-0.5 text-[11px] ${images.length >= MAX_IMAGES ? 'pointer-events-none opacity-50' : ''}`}>
            <ImagePlus size={12} /> Add
            <input type="file" accept="image/*" multiple className="sr-only" onChange={(e) => (upload(e.target.files), (e.target.value = ''))} />
          </label>
        </div>
        {images.length ? (
          <ul className="grid grid-cols-2 gap-1.5">
            {images.map((im, i) => (
              <li key={thumbs[i]} className="hairline group relative overflow-hidden rounded-md border bg-[repeating-conic-gradient(rgb(var(--line)/0.06)_0_25%,transparent_0_50%)] bg-[length:12px_12px]">
                <img src={thumbs[i]} alt={im.name} className="h-16 w-full object-contain p-1" />
                <div className="flex items-center gap-1 border-t border-line/10 bg-bg/90 px-1 py-0.5">
                  <select
                    value={im.kind}
                    onChange={(e) => setImages((list) => withKind(list, i, e.target.value as StageImage['kind']))}
                    className="min-w-0 flex-1 bg-transparent font-mono text-[10px] text-dim outline-none"
                    aria-label={`Role of ${im.name}`}
                  >
                    {KINDS.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                  <button onClick={() => setImages((list) => list.filter((_, j) => j !== i))} className="text-faint transition-colors hover:text-err" aria-label={`Remove ${im.name}`}>
                    <X size={11} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[11px] leading-relaxed text-faint">Add your logo and product screenshots. HINA places them in the animation: logo lockups, device frames, zoom-ins.</p>
        )}
      </div>
    </>
  );
}
