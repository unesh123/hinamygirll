import type { StageBrand, StageComp, StageImage } from '@/components/motion/code/CodeStage';
import { playerDoc } from '@/motion/code/player';

export interface TestRender {
  error: { message: string; line?: number } | null;
  frames: { t: number; url: string }[];
}

interface Input {
  code: string;
  comp: StageComp;
  images: StageImage[];
  brand: StageBrand | null;
  fonts: string[];
  times: number[];
  clips?: Blob[];
  audio?: { beats: number[]; energy: number[]; duration: number; bpm: number } | null;
}

/** Runs a script in an invisible player, reports its first error, and grabs frames so HINA can look at her own render. */
export function testRender(o: Input, signal?: AbortSignal): Promise<TestRender> {
  return new Promise((resolve, reject) => {
    const f = document.createElement('iframe');
    f.setAttribute('sandbox', 'allow-scripts');
    f.setAttribute('aria-hidden', 'true');
    f.tabIndex = -1;
    f.title = 'HINA test render';
    f.srcdoc = playerDoc();
    Object.assign(f.style, { position: 'fixed', right: '0', bottom: '0', width: '320px', height: '180px', opacity: '0', pointerEvents: 'none', border: '0', zIndex: '-1' });

    let phase: 'boot' | 'load' | 'snap' = 'boot';
    let timer = 0;
    const post = (m: unknown) => f.contentWindow?.postMessage(m, '*');
    const cleanup = () => {
      clearTimeout(timer);
      window.removeEventListener('message', onMsg);
      signal?.removeEventListener('abort', onAbort);
      f.remove();
    };
    const finish = (r: TestRender) => {
      cleanup();
      resolve(r);
    };
    const onAbort = () => {
      cleanup();
      reject(new DOMException('Stopped', 'AbortError'));
    };
    const snap = () => {
      if (phase === 'snap') return;
      phase = 'snap';
      clearTimeout(timer);
      // Give uploaded images and web fonts a moment to decode before grabbing frames.
      timer = window.setTimeout(() => {
        post({ type: 'snap', id: 1, times: o.times, w: 384 });
        timer = window.setTimeout(() => finish({ error: { message: 'The animation stopped responding while rendering frames.' }, frames: [] }), 20000 + (o.clips?.length ? 4000 * o.times.length : 0));
      }, o.clips?.length ? 2500 : 1500);
    };
    const onMsg = (e: MessageEvent) => {
      if (e.source !== f.contentWindow) return;
      const m = e.data;
      if (!m || m.__hm !== 1) return;
      if (m.type === 'ready' && phase === 'boot') {
        phase = 'load';
        clearTimeout(timer);
        post({ type: 'load', code: o.code, comp: { ...o.comp, res: 1280 }, audio: o.audio ?? null, clips: o.clips ?? [], images: o.images, brand: o.brand, fonts: o.fonts });
        timer = window.setTimeout(snap, 6000);
      } else if (m.type === 'error' && phase !== 'boot') {
        finish({ error: { message: String(m.message ?? 'Unknown error').slice(0, 400), line: typeof m.line === 'number' ? m.line : undefined }, frames: [] });
      } else if (m.type === 'ok' && phase === 'load') snap();
      else if (m.type === 'snaps') {
        const frames = Array.isArray(m.frames) ? m.frames.filter((x: { url?: unknown }) => typeof x?.url === 'string' && x.url.startsWith('data:image/jpeg')) : [];
        finish({ error: m.error ? { message: String(m.error).slice(0, 400) } : null, frames });
      }
    };
    if (signal?.aborted) return reject(new DOMException('Stopped', 'AbortError'));
    signal?.addEventListener('abort', onAbort);
    window.addEventListener('message', onMsg);
    timer = window.setTimeout(() => finish({ error: { message: 'The preview player did not start.' }, frames: [] }), 15000);
    document.body.appendChild(f);
  });
}
