import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent as RPointerEvent } from 'react';
import {
  Check,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Fullscreen,
  Laptop,
  Maximize2,
  Minimize2,
  Monitor,
  RectangleVertical,
  RotateCcwSquare,
  RotateCw,
  Scan,
  Smartphone,
  Square,
  Tablet,
  Terminal,
  Trash2,
  Tv,
} from 'lucide-react';
import { load, save } from '@/lib/storage';
import { startDrag } from '@/lib/drag';

export interface LogLine {
  id: number;
  level: 'log' | 'info' | 'warn' | 'error' | 'debug';
  text: string;
  at: number;
}

type Size = { w: number; h: number };

const PRESETS = [
  { id: 'fill', label: 'Responsive', icon: Scan, size: null },
  { id: 'phone', label: 'Phone', icon: Smartphone, size: { w: 390, h: 844 } },
  { id: 'phone-l', label: 'Phone Max', icon: Smartphone, size: { w: 430, h: 932 } },
  { id: 'tablet', label: 'Tablet', icon: Tablet, size: { w: 820, h: 1180 } },
  { id: 'laptop', label: 'Laptop', icon: Laptop, size: { w: 1280, h: 800 } },
  { id: 'desktop', label: 'Desktop', icon: Monitor, size: { w: 1440, h: 900 } },
  { id: 'hd', label: 'Full HD 16:9', icon: Tv, size: { w: 1920, h: 1080 } },
  { id: 'story', label: 'Story 9:16', icon: RectangleVertical, size: { w: 1080, h: 1920 } },
  { id: 'square', label: 'Square 1:1', icon: Square, size: { w: 1080, h: 1080 } },
] as const;

const ZOOMS = ['fit', 0.5, 0.75, 1] as const;
type Zoom = (typeof ZOOMS)[number];

const LEVEL_CLS: Record<LogLine['level'], string> = {
  log: 'text-ink/85',
  info: 'text-accent',
  debug: 'text-faint',
  warn: 'text-warn bg-warn/[0.06]',
  error: 'text-err bg-err/[0.06]',
};

const PAD = 24;
const MIN = 240;
const MAX = 3840;
const clampSize = (n: number) => Math.round(Math.min(MAX, Math.max(MIN, n)));

let seq = 0;

const MAX_PREVIEW_STORAGE_BYTES = 200_000;

function docHash(s: string): string {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

/**
 * Inject an isolated per-preview localStorage/sessionStorage shim when sandboxed srcDoc
 * blocks native Web Storage (SecurityError). Keeps strict opaque-origin isolation so preview
 * scripts can never read HINA's real storage or auth tokens.
 */
export function withIsolatedStorage(html: string, initialLocal: Record<string, string> = {}, initialSession: Record<string, string> = {}): string {
  const seed = JSON.stringify({ local: initialLocal, session: initialSession }).replace(/</g, '\\u003c');
  const shim = `<script>(function(){
function needsShim(name){try{var s=window[name];s.setItem('__hina_t','1');s.removeItem('__hina_t');return false;}catch(e){return true;}}
var seed=${seed};
function makeStore(scope,data){
  var map=Object.assign(Object.create(null),data||{});
  function sync(op,k,v){try{window.parent.postMessage({__hinaStorage:1,scope:scope,op:op,key:k,value:v},'*');}catch(e){}}
  return {
    get length(){return Object.keys(map).length;},
    key:function(i){var ks=Object.keys(map);return i>=0&&i<ks.length?ks[i]:null;},
    getItem:function(k){k=String(k);return Object.prototype.hasOwnProperty.call(map,k)?map[k]:null;},
    setItem:function(k,v){k=String(k);v=String(v);map[k]=v;sync('set',k,v);},
    removeItem:function(k){k=String(k);delete map[k];sync('remove',k,null);},
    clear:function(){map=Object.create(null);sync('clear',null,null);}
  };
}
if(needsShim('localStorage')){try{Object.defineProperty(window,'localStorage',{value:makeStore('local',seed.local),configurable:true});}catch(e){}}
if(needsShim('sessionStorage')){try{Object.defineProperty(window,'sessionStorage',{value:makeStore('session',seed.session),configurable:true});}catch(e){}}
})();</script>`;
  if (/<head\b[^>]*>/i.test(html)) return html.replace(/<head\b[^>]*>/i, (m) => `${m}${shim}`);
  if (/<html\b[^>]*>/i.test(html)) return html.replace(/<html\b[^>]*>/i, (m) => `${m}<head>${shim}</head>`);
  return `${shim}${html}`;
}

interface Props {
  doc: string;
  runKey: number;
  storageKey?: string;
  onReload: () => void;
  onLog?: (l: LogLine) => void;
  expanded?: boolean;
  onExpand?: () => void;
}

export default function Preview({ doc, runKey, storageKey, onReload, onLog, expanded, onExpand }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const logRef = useRef(onLog);
  logRef.current = onLog;
  const bucketKey = `hina.preview.storage.${storageKey || docHash(doc.slice(0, 4096))}`;
  const sessionBucketRef = useRef<Record<string, string>>({});
  const [size, setSize] = useState<Size | null>(() => load<Size | null>('hina.preview.size', null));
  const [zoom, setZoom] = useState<Zoom>(() => load<Zoom>('hina.preview.zoom', 'fit'));
  const [stageBox, setStageBox] = useState<Size>({ w: 0, h: 0 });
  const [dragScale, setDragScale] = useState<number | null>(null);
  const [menu, setMenu] = useState(false);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [open, setOpen] = useState(true);
  const [consoleH, setConsoleH] = useState(() => load('hina.preview.console', 176));
  const [filter, setFilter] = useState<'all' | 'error'>('all');
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => save('hina.preview.size', size), [size]);
  useEffect(() => save('hina.preview.zoom', zoom), [zoom]);

  useLayoutEffect(() => {
    const el = stage.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setStageBox({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    setLogs([]);
  }, [runKey]);

  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.source !== frame.current?.contentWindow) return;
      const d = e.data as {
        __hina?: number;
        __hinaStorage?: number;
        scope?: string;
        op?: string;
        key?: unknown;
        value?: unknown;
        level?: string;
        text?: unknown;
      };
      if (d?.__hinaStorage === 1 && (d.scope === 'local' || d.scope === 'session')) {
        const cur: Record<string, string> =
          d.scope === 'local' ? { ...load<Record<string, string>>(bucketKey, {}) } : { ...sessionBucketRef.current };
        if (d.op === 'clear') {
          for (const k of Object.keys(cur)) delete cur[k];
        } else if (typeof d.key === 'string' && d.key.length <= 256) {
          if (d.op === 'remove') delete cur[d.key];
          else if (d.op === 'set' && typeof d.value === 'string') cur[d.key] = d.value;
        }
        const serialized = JSON.stringify(cur);
        if (serialized.length <= MAX_PREVIEW_STORAGE_BYTES) {
          if (d.scope === 'local') save(bucketKey, cur);
          else sessionBucketRef.current = cur;
        }
        return;
      }
      if (d?.__hina !== 1 || typeof d.text !== 'string') return;
      const level = (['log', 'info', 'warn', 'error', 'debug'].includes(d.level ?? '') ? d.level : 'log') as LogLine['level'];
      const line = { id: ++seq, level, text: d.text.slice(0, 2000), at: Date.now() };
      logRef.current?.(line);
      setLogs((l) => [...l, line].slice(-300));
    };
    window.addEventListener('message', onMsg);
    return () => window.removeEventListener('message', onMsg);
  }, [bucketKey]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' });
  }, [logs.length]);

  const availW = Math.max(1, stageBox.w - PAD * 2);
  const availH = Math.max(1, stageBox.h - PAD * 2);
  const fitScale = size ? Math.min(1, availW / size.w, availH / size.h) : 1;
  const scale = dragScale ?? (zoom === 'fit' ? fitScale : zoom);
  const preset = PRESETS.find((p) => p.size && size && ((p.size.w === size.w && p.size.h === size.h) || (p.size.w === size.h && p.size.h === size.w))) ?? (size ? null : PRESETS[0]);
  const PresetIcon = preset?.icon ?? Scan;

  const resize = (e: RPointerEvent, axis: 'x' | 'y' | 'xy') => {
    const base = size ?? { w: clampSize(availW), h: clampSize(availH) };
    const s = size ? scale : 1;
    setDragScale(s);
    setSize(base);
    startDrag(
      e,
      axis === 'x' ? 'ew-resize' : axis === 'y' ? 'ns-resize' : 'nwse-resize',
      (dx, dy) =>
        setSize({
          w: axis === 'y' ? base.w : clampSize(base.w + (dx * 2) / s),
          h: axis === 'x' ? base.h : clampSize(base.h + dy / s),
        }),
      () => setDragScale(null),
    );
  };

  const resizeConsole = (e: RPointerEvent) => {
    const h0 = consoleH;
    const max = Math.max(120, (root.current?.clientHeight ?? 600) - 160);
    let last = h0;
    startDrag(
      e,
      'ns-resize',
      (_dx, dy) => {
        last = Math.round(Math.min(max, Math.max(72, h0 - dy)));
        setConsoleH(last);
      },
      () => save('hina.preview.console', last),
    );
  };

  const openTab = () => {
    const url = URL.createObjectURL(new Blob([doc], { type: 'text/html' }));
    window.open(url, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  const fullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else root.current?.requestFullscreen?.();
  };

  const errors = logs.filter((l) => l.level === 'error').length;
  const warns = logs.filter((l) => l.level === 'warn').length;
  const shown = filter === 'error' ? logs.filter((l) => l.level === 'error' || l.level === 'warn') : logs;

  const sandboxDoc = withIsolatedStorage(doc, load<Record<string, string>>(bucketKey, {}), sessionBucketRef.current);

  const iframe = (
    <iframe
      key={runKey}
      ref={frame}
      title="Live preview"
      sandbox="allow-scripts allow-forms allow-modals"
      srcDoc={sandboxDoc}
      className="block h-full w-full bg-white"
    />
  );

  const handle = 'absolute z-10 flex items-center justify-center opacity-60 transition-opacity duration-150 hover:opacity-100';

  return (
    <div ref={root} className="flex h-full min-h-0 flex-col bg-surface">
      <div className="hairline scroll-thin flex h-10 shrink-0 items-center gap-1 overflow-x-auto border-b px-2">
        <span className="label-mono hidden px-1.5 xl:inline">Preview</span>

        <div className="relative">
          <button onClick={() => setMenu((v) => !v)} className="btn-ghost whitespace-nowrap text-xs" aria-expanded={menu} aria-haspopup="menu">
            <PresetIcon size={13} />
            {preset?.label ?? 'Custom'}
            <ChevronDown size={11} className="text-faint" />
          </button>
          {menu && (
            <div className="hairline fixed z-30 mt-1 w-52 animate-pop rounded-lg border bg-raised p-1 shadow-xl" role="menu" onMouseLeave={() => setMenu(false)}>
              {PRESETS.map((p) => {
                const I = p.icon;
                const on = preset?.id === p.id;
                return (
                  <button
                    key={p.id}
                    role="menuitem"
                    onClick={() => {
                      setSize(p.size ? { ...p.size } : null);
                      setMenu(false);
                    }}
                    className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs hover:bg-line/[0.06] ${on ? 'text-ink' : 'text-dim'}`}
                  >
                    <I size={13} className={on ? 'text-accent' : ''} />
                    <span className="flex-1">{p.label}</span>
                    {p.size ? <span className="font-mono text-[10px] text-faint">{p.size.w}×{p.size.h}</span> : <span className="font-mono text-[10px] text-faint">fill</span>}
                    {on && <Check size={12} className="text-accent" />}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="flex items-center gap-0.5 rounded-md bg-line/[0.05] px-1 font-mono text-[11px] text-dim">
          <DimInput value={size?.w ?? Math.round(availW)} onCommit={(w) => setSize({ w, h: size?.h ?? clampSize(availH) })} label="Width" />
          <span className="text-faint">×</span>
          <DimInput value={size?.h ?? Math.round(availH)} onCommit={(h) => setSize({ w: size?.w ?? clampSize(availW), h })} label="Height" />
        </div>

        <button
          onClick={() => setZoom(ZOOMS[(ZOOMS.indexOf(zoom) + 1) % ZOOMS.length])}
          className="btn-ghost min-w-[52px] justify-center font-mono text-[11px]"
          title="Zoom: Fit, 50%, 75%, 100%"
          aria-label="Change zoom"
        >
          {zoom === 'fit' ? `Fit ${Math.round(scale * 100)}%` : `${Math.round(zoom * 100)}%`}
        </button>

        <div className="ml-auto flex items-center">
          <button onClick={() => size && setSize({ w: size.h, h: size.w })} disabled={!size} className="btn-ghost !p-1.5" aria-label="Rotate" title="Rotate">
            <RotateCcwSquare size={14} />
          </button>
          <button onClick={onReload} className="btn-ghost !p-1.5" aria-label="Reload preview" title="Reload (⌘S)">
            <RotateCw size={14} />
          </button>
          <button onClick={openTab} className="btn-ghost !p-1.5" aria-label="Open in new tab" title="Open in new tab">
            <ExternalLink size={14} />
          </button>
          <button onClick={fullscreen} className="btn-ghost !p-1.5" aria-label="Fullscreen" title="Fullscreen">
            <Fullscreen size={14} />
          </button>
          {onExpand && (
            <button onClick={onExpand} className={`btn-ghost hidden !p-1.5 lg:inline-flex ${expanded ? '!text-accent' : ''}`} aria-pressed={expanded} aria-label={expanded ? 'Show code' : 'Expand preview'} title={expanded ? 'Show code' : 'Expand preview'}>
              {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
            </button>
          )}
        </div>
      </div>

      <div
        ref={stage}
        className="relative min-h-0 flex-1 overflow-auto"
        style={{ backgroundImage: 'radial-gradient(rgb(var(--line) / 0.09) 1px, transparent 1px)', backgroundSize: '16px 16px' }}
      >
        {size ? (
          <div className="flex min-h-full min-w-full items-start justify-center" style={{ padding: PAD }}>
            <div className="relative shrink-0" style={{ width: size.w * scale, height: size.h * scale }}>
              <div
                className="hairline absolute left-0 top-0 origin-top-left overflow-hidden rounded-md border shadow-[0_12px_40px_-12px_rgb(0_0_0/0.45)]"
                style={{ width: size.w, height: size.h, transform: `scale(${scale})`, transition: dragScale ? 'none' : 'transform 220ms ease-out' }}
              >
                {iframe}
              </div>
              <div onPointerDown={(e) => resize(e, 'x')} className={`${handle} -right-4 top-0 h-full w-4 cursor-ew-resize`} title="Drag to resize width">
                <span className="h-10 w-1 rounded-full bg-dim/60" />
              </div>
              <div onPointerDown={(e) => resize(e, 'y')} className={`${handle} -bottom-4 left-0 h-4 w-full cursor-ns-resize`} title="Drag to resize height">
                <span className="h-1 w-10 rounded-full bg-dim/60" />
              </div>
              <div onPointerDown={(e) => resize(e, 'xy')} className={`${handle} -bottom-4 -right-4 h-4 w-4 cursor-nwse-resize`} title="Drag to resize">
                <span className="h-2 w-2 rounded-sm border-b-2 border-r-2 border-dim" />
              </div>
              {dragScale !== null && (
                <span className="absolute -top-6 left-1/2 -translate-x-1/2 rounded bg-ink px-1.5 py-0.5 font-mono text-[10px] text-bg">
                  {size.w} × {size.h}
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="absolute inset-0" style={{ padding: PAD / 2 }}>
            <div className="hairline relative h-full w-full overflow-hidden rounded-md border shadow-sm">{iframe}</div>
            <div onPointerDown={(e) => resize(e, 'x')} className={`${handle} right-0 top-0 h-full w-3 cursor-ew-resize`} title="Drag to set a custom width">
              <span className="h-10 w-1 rounded-full bg-dim/50" />
            </div>
          </div>
        )}
      </div>

      <div className="hairline relative flex shrink-0 flex-col border-t" style={{ height: open ? consoleH : 36, transition: 'height 200ms ease-out' }}>
        {open && <div onPointerDown={resizeConsole} className="absolute inset-x-0 -top-1 z-10 h-2 cursor-ns-resize" title="Drag to resize console" />}
        <div className="flex h-9 shrink-0 items-center gap-2 px-2">
          <button onClick={() => setOpen((v) => !v)} className="btn-ghost text-xs" aria-expanded={open}>
            <Terminal size={13} /> Console
            {open ? <ChevronDown size={12} /> : <ChevronUp size={12} />}
          </button>
          {errors > 0 && <span className="rounded bg-err/10 px-1.5 py-0.5 font-mono text-[10px] text-err">{errors} error{errors > 1 ? 's' : ''}</span>}
          {warns > 0 && <span className="rounded bg-warn/10 px-1.5 py-0.5 font-mono text-[10px] text-warn">{warns} warning{warns > 1 ? 's' : ''}</span>}
          {open && (
            <div className="ml-auto flex items-center gap-1">
              <div className="flex rounded-md bg-line/[0.05] p-0.5">
                {(['all', 'error'] as const).map((f) => (
                  <button key={f} onClick={() => setFilter(f)} className={`rounded px-2 py-0.5 text-[11px] ${filter === f ? 'bg-surface text-ink' : 'text-faint'}`}>
                    {f === 'all' ? 'All' : 'Problems'}
                  </button>
                ))}
              </div>
              <button onClick={() => setLogs([])} className="btn-ghost !p-1" aria-label="Clear console" title="Clear console">
                <Trash2 size={12} />
              </button>
            </div>
          )}
        </div>
        {open && (
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto pb-2 font-mono text-[11.5px] leading-[1.5]" role="log" aria-live="polite">
            {shown.length === 0 ? (
              <p className="px-3 py-1 text-faint">{logs.length ? 'No problems.' : 'Output from console.log and runtime errors appears here.'}</p>
            ) : (
              shown.map((l) => (
                <div key={l.id} className={`flex gap-3 whitespace-pre-wrap break-words px-3 py-0.5 ${LEVEL_CLS[l.level]}`}>
                  <span className="shrink-0 text-faint">{new Date(l.at).toLocaleTimeString([], { hour12: false })}</span>
                  <span className="min-w-0">{l.text}</span>
                </div>
              ))
            )}
            <div ref={end} />
          </div>
        )}
      </div>
    </div>
  );
}

function DimInput({ value, onCommit, label }: { value: number; onCommit: (n: number) => void; label: string }) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const commit = () => {
    const n = Number(text);
    if (Number.isFinite(n) && n > 0) onCommit(clampSize(n));
    else setText(String(value));
  };
  return (
    <input
      value={text}
      inputMode="numeric"
      aria-label={label}
      onChange={(e) => setText(e.target.value.replace(/[^0-9]/g, ''))}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
        if (e.key === 'Escape') setText(String(value));
      }}
      className="w-11 bg-transparent py-1 text-center text-ink outline-none focus:text-accent"
    />
  );
}
