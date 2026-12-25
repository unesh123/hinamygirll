import type { StageBrand, StageImage } from '@/components/motion/code/CodeStage';
import { webAsset, type BrandKit } from '@/lib/agent';
import { CODE_FONTS } from '@/motion/code/player';

export interface ImageData {
  name: string;
  kind: StageImage['kind'];
  dataUrl: string;
}

// SVG logos often carry only a viewBox; give them a real size so they draw with the right proportions.
export async function sized(blob: Blob): Promise<Blob> {
  if (!blob.type.includes('svg')) return blob;
  const svg = new DOMParser().parseFromString(await blob.text(), 'image/svg+xml').documentElement;
  if (svg.nodeName.toLowerCase() !== 'svg') return blob;
  const px = (v: string | null) => (v && /^\d+(\.\d+)?(px)?$/.test(v.trim()) ? parseFloat(v) : 0);
  const vb = (svg.getAttribute('viewBox') ?? '').trim().split(/[\s,]+/).map(Number);
  let w = px(svg.getAttribute('width')),
    h = px(svg.getAttribute('height'));
  if (!(w > 0 && h > 0) && vb.length === 4 && vb[2] > 0 && vb[3] > 0) [w, h] = [vb[2], vb[3]];
  if (!(w > 0 && h > 0)) return blob;
  const s = 1024 / Math.max(w, h);
  svg.setAttribute('width', String(Math.round(w * s)));
  svg.setAttribute('height', String(Math.round(h * s)));
  return new Blob([new XMLSerializer().serializeToString(svg)], { type: 'image/svg+xml' });
}

export const guessKind = (f: { name: string; type: string }, hasLogo: boolean): StageImage['kind'] =>
  !hasLogo && (/logo|brand|mark/i.test(f.name) || f.type.includes('svg')) ? 'logo' : /screen|shot|ui|app|dashboard/i.test(f.name) ? 'screenshot' : 'image';

async function firstAsset(urls: string[]) {
  for (const u of urls.slice(0, 4)) {
    try {
      return await sized(await webAsset(u));
    } catch {
      /* try the next candidate */
    }
  }
  return null;
}

/** Downloads a captured brand's logo, homepage screenshot and share image. */
export async function brandImages(k: BrandKit): Promise<StageImage[]> {
  const [logo, shot, og] = await Promise.all([
    firstAsset(k.logos),
    k.screenshot ? firstAsset([k.screenshot]) : Promise.resolve(null),
    firstAsset(k.images.slice(0, 1)),
  ]);
  const host = new URL(k.url).hostname.replace(/^www\./, '');
  return [
    ...(logo ? [{ name: `${host} logo`, kind: 'logo' as const, blob: logo, source: 'brand' as const }] : []),
    ...(shot ? [{ name: `${host} homepage`, kind: 'screenshot' as const, blob: shot, source: 'brand' as const }] : []),
    ...(og ? [{ name: `${host} share image`, kind: 'image' as const, blob: og, source: 'brand' as const }] : []),
  ];
}

export const stageBrand = (k: BrandKit | null): StageBrand | null =>
  k ? { name: k.name, tagline: k.tagline, headlines: k.headlines, url: k.url, fonts: { display: k.fonts.display, body: k.fonts.body } } : null;

export const brandFonts = (k: BrandKit | null): string[] =>
  k ? [...new Set([...k.fonts.google, k.fonts.display, k.fonts.body])].filter((f): f is string => !!f && !CODE_FONTS.includes(f)).slice(0, 4) : [];

const toDataUrl = (blob: Blob) =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(r.error);
    r.readAsDataURL(blob);
  });

export const imagesToData = (list: StageImage[]): Promise<ImageData[]> =>
  Promise.all(list.map(async (im) => ({ name: im.name, kind: im.kind, dataUrl: await toDataUrl(im.blob) })));

export async function imagesFromData(list: ImageData[]): Promise<StageImage[]> {
  const out = await Promise.all(
    list
      .filter((im) => im.dataUrl?.startsWith('data:image/'))
      .map(async (im) => ({ name: im.name, kind: im.kind, blob: await (await fetch(im.dataUrl)).blob(), source: 'upload' as const })),
  );
  return out;
}

export async function imageSize(blob: Blob): Promise<[number, number]> {
  const url = URL.createObjectURL(blob);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    return [img.naturalWidth, img.naturalHeight];
  } catch {
    return [0, 0];
  } finally {
    URL.revokeObjectURL(url);
  }
}
