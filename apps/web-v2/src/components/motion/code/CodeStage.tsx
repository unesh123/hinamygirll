import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import { playerDoc } from '@/motion/code/player';

export interface StageComp {
  W: number;
  H: number;
  fps: number;
  duration: number;
  title: string;
  subtitle: string;
  palette: { bg: string; ink: string; accent: string };
}

export interface StageGrid {
  bpm: number;
  beats: number[];
  energy: number[];
  duration: number;
}

export type StageEvent =
  | { type: 'ok' }
  | { type: 'error'; message: string; line?: number }
  | { type: 'frozen' }
  | { type: 'clips'; durations: number[] }
  | { type: 'images'; sizes: [number, number][] };

export interface StageImage {
  name: string;
  kind: 'logo' | 'screenshot' | 'image';
  blob: Blob;
  source: 'upload' | 'brand';
}

export interface StageBrand {
  name: string;
  tagline: string;
  headlines: string[];
  url: string;
  fonts: { display: string | null; body: string | null };
}

export interface StageHandle {
  capture: (sink: ((bmp: ImageBitmap) => void) | null) => void;
  drive: (t: number) => void;
  snap: (times: number[]) => Promise<{ t: number; url: string }[]>;
  exportMode: (on: boolean) => void;
  renderAt: (t: number) => Promise<ImageBitmap>;
}

interface Props {
  code: string;
  comp: StageComp;
  grid: StageGrid | null;
  clips: File[];
  images?: StageImage[];
  brand?: StageBrand | null;
  fonts?: string[];
  time: number;
  playing: boolean;
  onEvent: (e: StageEvent) => void;
}

const NO_IMAGES: StageImage[] = [];
const NO_FONTS: string[] = [];

const CodeStage = forwardRef<StageHandle, Props>(function CodeStage(
  { code, comp, grid, clips, images = NO_IMAGES, brand = null, fonts = NO_FONTS, time, playing, onEvent },
  ref,
) {
  const frame = useRef<HTMLIFrameElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const [mount, setMount] = useState(0);
  const [ready, setReady] = useState(false);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const doc = useMemo(() => playerDoc(), []);
  const alive = useRef(0);
  const halted = useRef<string | null>(null);
  const sentClips = useRef<File[] | null>(null);
  const sentImages = useRef<StageImage[] | null>(null);
  const exporting = useRef(false);
  const sink = useRef<((bmp: ImageBitmap) => void) | null>(null);
  const evt = useRef(onEvent);
  evt.current = onEvent;
  const snaps = useRef(new Map<number, { resolve: (f: { t: number; url: string }[]) => void; reject: (e: Error) => void }>());
  const frames = useRef(new Map<number, { resolve: (b: ImageBitmap) => void; reject: (e: Error) => void }>());
  const snapId = useRef(0);

  const post = (m: unknown) => frame.current?.contentWindow?.postMessage(m, '*');

  useImperativeHandle(ref, () => ({
    capture: (s) => {
      sink.current = s;
      post({ type: 'capture', on: !!s });
    },
    drive: (t) => post({ type: 't', t, playing: true }),
    snap: (times) =>
      new Promise((resolve, reject) => {
        const id = ++snapId.current;
        const timer = setTimeout(() => {
          snaps.current.delete(id);
          reject(new Error('The preview did not return frames in time.'));
        }, 15000);
        snaps.current.set(id, {
          resolve: (f) => (clearTimeout(timer), resolve(f)),
          reject: (e) => (clearTimeout(timer), reject(e)),
        });
        post({ type: 'snap', id, times, w: 384 });
      }),
    exportMode: (on) => {
      exporting.current = on;
      post({ type: 'export', on });
      if (!on) post({ type: 't', t: time, playing });
    },
    renderAt: (t) =>
      new Promise((resolve, reject) => {
        const id = ++snapId.current;
        const timer = setTimeout(() => {
          frames.current.delete(id);
          reject(new Error('The preview stopped answering while rendering a frame.'));
        }, 20000);
        frames.current.set(id, {
          resolve: (b) => (clearTimeout(timer), resolve(b)),
          reject: (e) => (clearTimeout(timer), reject(e)),
        });
        post({ type: 'render', id, t });
      }),
  }));

  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.source !== frame.current?.contentWindow) return;
      const m = e.data;
      if (!m || m.__hm !== 1) return;
      alive.current = Date.now();
      if (m.type === 'ready') {
        sentClips.current = null;
        sentImages.current = null;
        setReady(true);
      } else if (m.type === 'bitmap') {
        if (sink.current && m.bmp instanceof ImageBitmap) sink.current(m.bmp);
        else (m.bmp as ImageBitmap | undefined)?.close?.();
      } else if (m.type === 'frame') {
        const p = frames.current.get(m.id);
        frames.current.delete(m.id);
        if (m.bmp instanceof ImageBitmap && !m.error) {
          if (p) p.resolve(m.bmp);
          else m.bmp.close();
        } else {
          (m.bmp as ImageBitmap | undefined)?.close?.();
          p?.reject(new Error(String(m.error ?? 'A frame failed to render.')));
        }
      } else if (m.type === 'images' && Array.isArray(m.sizes)) evt.current({ type: 'images', sizes: m.sizes });
      else if (m.type === 'snaps') {
        const p = snaps.current.get(m.id);
        snaps.current.delete(m.id);
        if (p && m.error) p.reject(new Error(String(m.error)));
        else p?.resolve(Array.isArray(m.frames) ? m.frames.filter((f: { url?: unknown }) => typeof f?.url === 'string' && f.url.startsWith('data:image/jpeg')) : []);
      } else if (m.type === 'ok') evt.current({ type: 'ok' });
      else if (m.type === 'error') evt.current({ type: 'error', message: String(m.message ?? 'Unknown error').slice(0, 400), line: typeof m.line === 'number' ? m.line : undefined });
      else if (m.type === 'clips' && Array.isArray(m.durations)) evt.current({ type: 'clips', durations: m.durations.map(Number) });
    };
    window.addEventListener('message', onMsg);
    return () => window.removeEventListener('message', onMsg);
  }, []);

  // A script stuck in an endless loop stops the frame's heartbeat; replace the frame and refuse that script.
  useEffect(() => {
    if (!ready) return;
    alive.current = Date.now();
    const id = setInterval(() => {
      if (document.hidden) alive.current = Date.now();
      if (exporting.current || Date.now() - alive.current < 12000) return;
      halted.current = code;
      setReady(false);
      setMount((n) => n + 1);
      evt.current({ type: 'frozen' });
    }, 1000);
    return () => clearInterval(id);
  }, [ready, code]);

  useEffect(() => {
    if (!ready || halted.current === code) return;
    const sendClips = sentClips.current !== clips;
    sentClips.current = clips;
    const sendImages = sentImages.current !== images;
    sentImages.current = images;
    post({
      type: 'load',
      code,
      comp: { ...comp, res: 1280 },
      audio: grid,
      clips: sendClips ? clips : undefined,
      images: sendImages ? images : undefined,
      brand,
      fonts,
    });
  }, [ready, code, comp, grid, clips, images, brand, fonts]);

  useEffect(() => {
    if (ready && !sink.current) post({ type: 't', t: time, playing });
  }, [ready, time, playing]);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const fit = () => {
      const r = el.getBoundingClientRect();
      const s = Math.min(r.width / comp.W, r.height / comp.H);
      setBox({ w: Math.floor(comp.W * s), h: Math.floor(comp.H * s) });
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [comp.W, comp.H]);

  return (
    <div ref={wrap} className="relative flex h-full w-full items-center justify-center">
      <div className="relative overflow-hidden bg-black shadow-[0_30px_80px_-30px_rgb(0_0_0/0.7)]" style={{ width: box.w, height: box.h }}>
        <iframe
          key={mount}
          ref={frame}
          srcDoc={doc}
          sandbox="allow-scripts"
          title="Code composition preview"
          className="block h-full w-full border-0"
          style={{ ['--ar' as string]: `${comp.W} / ${comp.H}` }}
        />
        {!ready && <div className="absolute inset-0 animate-shimmer bg-[linear-gradient(110deg,transparent_30%,rgb(var(--line)/0.06)_50%,transparent_70%)] bg-[length:200%_100%]" />}
      </div>
    </div>
  );
});

export default CodeStage;
