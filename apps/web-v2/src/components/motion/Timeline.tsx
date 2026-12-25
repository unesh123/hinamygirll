import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Diamond, Eye, EyeOff, Magnet, Music, Pause, Play, Repeat, SkipBack, StepBack, StepForward, Upload, X } from 'lucide-react';
import { beatTimes, evaluate, PROP_DEFS, type Comp, type LayerId } from '@/motion/model';
import type { AudioAnalysis } from '@/motion/audio';

export interface Selection {
  layer: LayerId;
  prop?: string;
  keyId?: string;
}

interface Props {
  comp: Comp;
  time: number;
  setTime: (t: number) => void;
  playing: boolean;
  togglePlay: () => void;
  loop: boolean;
  setLoop: (b: boolean) => void;
  sel: Selection;
  setSel: (s: Selection) => void;
  onToggleKey: (layer: LayerId, prop: string) => void;
  onAddKey: (layer: LayerId, prop: string, t: number) => void;
  onMoveKey: (layer: LayerId, prop: string, id: string, t: number) => void;
  onToggleVisible: (layer: LayerId) => void;
  onDuration: (d: number) => void;
  audio: AudioAnalysis | null;
  audioError: string;
  onAudio: (f: File) => void;
  onAudioClear: () => void;
}

const ROW = 26;
const fmt = (t: number, fps: number) => {
  const safeT = Math.max(0, Number.isFinite(t) ? t : 0);
  const safeFps = Math.max(1, Math.round(fps || 30));
  const totalFrames = Math.max(0, Math.round(safeT * safeFps));
  const s = Math.floor(totalFrames / safeFps);
  const f = totalFrames % safeFps;
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}:${String(f).padStart(2, '0')}`;
};

function Waveform({ audio, duration }: { audio: AudioAnalysis; duration: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const w = (c.width = c.clientWidth * 2);
    const h = (c.height = ROW * 2);
    const ctx = c.getContext('2d')!;
    ctx.clearRect(0, 0, w, h);
    const frac = Math.min(1, audio.buffer.duration / duration);
    const n = audio.peaks.length;
    const rgb = getComputedStyle(document.documentElement).getPropertyValue('--cyan').trim().split(/\s+/).join(',');
    ctx.fillStyle = `rgba(${rgb || '56,214,236'},0.7)`;
    const visible = Math.floor(n * Math.min(1, duration / audio.buffer.duration));
    for (let i = 0; i < visible; i++) {
      const x = (i / visible) * w * frac;
      const a = audio.peaks[i] * h * 0.9;
      ctx.fillRect(x, (h - a) / 2, Math.max(1, (w * frac) / visible), Math.max(1, a));
    }
  }, [audio, duration]);
  return <canvas ref={ref} className="absolute inset-0 h-full w-full" />;
}

export default function Timeline(p: Props) {
  const lanes = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState<Record<LayerId, boolean>>({ title: true, subtitle: false, camera: false });
  const [snapToBeat, setSnapToBeat] = useState(true);
  const { comp } = p;
  const pct = (t: number) => `${(Math.max(0, Math.min(comp.duration, t)) / Math.max(0.1, comp.duration)) * 100}%`;
  const beats = useMemo(() => {
    const backendBeats = p.audio?.beats ?? [];
    const fallbackBeats = beatTimes(comp);
    const merged = backendBeats.length ? backendBeats : fallbackBeats;
    return merged.filter((b) => b >= 0 && b <= comp.duration + 1e-6);
  }, [p.audio?.beats, comp]);
  const downbeats = useMemo(() => (p.audio?.downbeats ?? []).filter((d) => d >= 0 && d <= comp.duration + 1e-6), [p.audio?.downbeats, comp.duration]);
  const drops = useMemo(() => (p.audio?.drops ?? []).filter((d) => d >= 0 && d <= comp.duration + 1e-6), [p.audio?.drops, comp.duration]);
  const snapGrid = useMemo(() => [...drops, ...downbeats, ...beats], [drops, downbeats, beats]);
  const snap = (t: number) => {
    const clamped = Math.min(comp.duration, Math.max(0, t));
    if (snapToBeat && snapGrid.length) {
      let best = clamped;
      let bestDist = 0.16;
      for (const b of snapGrid) {
        const d = Math.abs(b - clamped);
        if (d < bestDist) {
          bestDist = d;
          best = b;
        }
      }
      if (best !== clamped) return Math.round(best * comp.fps) / comp.fps;
    }
    return Math.round(clamped * comp.fps) / comp.fps;
  };
  const tFromX = (clientX: number) => {
    const r = lanes.current!.getBoundingClientRect();
    return snap(((clientX - r.left) / Math.max(1, r.width)) * comp.duration);
  };

  const scrub = (e: React.PointerEvent) => {
    p.setTime(tFromX(e.clientX));
    const move = (ev: PointerEvent) => p.setTime(tFromX(ev.clientX));
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const dragKey = (layer: LayerId, prop: string, id: string) => (e: React.PointerEvent) => {
    e.stopPropagation();
    p.setSel({ layer, prop, keyId: id });
    const move = (ev: PointerEvent) => p.onMoveKey(layer, prop, id, tFromX(ev.clientX));
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const rows: { kind: 'layer' | 'prop'; layer: LayerId; prop?: string }[] = [];
  for (const l of comp.layers) {
    rows.push({ kind: 'layer', layer: l.id });
    if (open[l.id]) for (const d of PROP_DEFS[l.id]) rows.push({ kind: 'prop', layer: l.id, prop: d.key });
  }

  const ticks: number[] = [];
  for (let t = 0; t <= comp.duration + 1e-6; t += 0.5) ticks.push(Math.round(t * 10) / 10);

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <div className="hairline flex items-center gap-1 border-b px-2 py-1.5">
        <button className="btn-ghost !p-1.5" onClick={() => p.setTime(0)} aria-label="Go to start" title="Go to start (Home)">
          <SkipBack size={14} />
        </button>
        <button className="btn-ghost !p-1.5" onClick={() => p.setTime(snap(p.time - 1 / comp.fps))} aria-label="Previous frame" title="Previous frame (←)">
          <StepBack size={14} />
        </button>
        <button onClick={p.togglePlay} className="mx-0.5 flex h-7 w-7 items-center justify-center rounded-full bg-ink text-bg transition-transform duration-150 active:scale-90" aria-label={p.playing ? 'Pause' : 'Play'} title="Play / pause (Space)">
          {p.playing ? <Pause size={12} fill="currentColor" /> : <Play size={12} fill="currentColor" className="translate-x-px" />}
        </button>
        <button className="btn-ghost !p-1.5" onClick={() => p.setTime(snap(p.time + 1 / comp.fps))} aria-label="Next frame" title="Next frame (→)">
          <StepForward size={14} />
        </button>
        <button className={`btn-ghost !p-1.5 ${p.loop ? '!text-accent' : ''}`} onClick={() => p.setLoop(!p.loop)} aria-pressed={p.loop} aria-label="Loop playback">
          <Repeat size={14} />
        </button>
        <button className={`btn-ghost !p-1.5 ${snapToBeat ? '!text-accent' : ''}`} onClick={() => setSnapToBeat((v) => !v)} aria-pressed={snapToBeat} aria-label="Snap to beats" title="Snap keyframes and scrubbing to detected beats">
          <Magnet size={14} />
        </button>
        <div className="ml-2 font-mono text-sm tabular-nums text-ink">{fmt(p.time, comp.fps)}</div>
        <div className="ml-1 font-mono text-[10px] text-faint">f{Math.max(0, Math.round(Math.max(0, p.time) * comp.fps))}</div>
        {p.audio?.bpm ? <span className="ml-2 rounded bg-cyan/10 px-1.5 py-0.5 font-mono text-[10px] text-cyan">{Math.round(p.audio.bpm)} BPM</span> : null}
        <div className="ml-auto flex items-center gap-2">
          <label className="flex items-center gap-1.5">
            <span className="label-mono">Dur</span>
            <input type="number" min={1} max={30} step={0.5} value={comp.duration} onChange={(e) => p.onDuration(Math.min(30, Math.max(1, Number(e.target.value) || 1)))} className="field !w-16" />
          </label>
          <span className="font-mono text-[10px] text-faint">{comp.fps} fps</span>
        </div>
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className="flex min-w-[640px]">
          <div className="hairline w-52 shrink-0 border-r">
            <div style={{ height: ROW }} className="hairline flex items-center border-b px-2 label-mono">Layers</div>
            <div style={{ height: ROW }} className="hairline flex items-center gap-1.5 border-b px-2 text-xs text-dim">
              <Music size={12} className="text-cyan" />
              <span className="min-w-0 flex-1 truncate">{p.audio ? p.audio.name : p.audioError || 'Audio'}</span>
              <input ref={fileRef} type="file" accept="audio/*" hidden onChange={(e) => e.target.files?.[0] && p.onAudio(e.target.files[0])} />
              {p.audio ? (
                <button className="btn-ghost !p-0.5" onClick={p.onAudioClear} aria-label="Remove audio">
                  <X size={12} />
                </button>
              ) : (
                <button className="btn-ghost !p-0.5" onClick={() => fileRef.current?.click()} aria-label="Load audio" title="Load a song to see its waveform and transients">
                  <Upload size={12} />
                </button>
              )}
            </div>
            {rows.map((r) => {
              const layer = comp.layers.find((l) => l.id === r.layer)!;
              if (r.kind === 'layer')
                return (
                  <div
                    key={r.layer}
                    style={{ height: ROW }}
                    onClick={() => p.setSel({ layer: r.layer })}
                    className={`hairline flex cursor-pointer items-center gap-1 border-b px-1 text-xs font-medium transition-colors duration-[100ms] ${p.sel.layer === r.layer && !p.sel.prop ? 'bg-accent/10 text-ink' : 'text-ink hover:bg-line/[0.03]'}`}
                  >
                    <button
                      className="btn-ghost !p-0.5"
                      onClick={(e) => {
                        e.stopPropagation();
                        setOpen((o) => ({ ...o, [r.layer]: !o[r.layer] }));
                      }}
                      aria-label={open[r.layer] ? 'Collapse layer' : 'Expand layer'}
                    >
                      {open[r.layer] ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                    </button>
                    <span className="flex-1 truncate">{layer.name}</span>
                    <button
                      className="btn-ghost !p-0.5"
                      onClick={(e) => {
                        e.stopPropagation();
                        p.onToggleVisible(r.layer);
                      }}
                      aria-label={layer.visible ? 'Hide layer' : 'Show layer'}
                    >
                      {layer.visible ? <Eye size={12} /> : <EyeOff size={12} className="text-faint" />}
                    </button>
                  </div>
                );
              const def = PROP_DEFS[r.layer].find((d) => d.key === r.prop)!;
              const track = layer.props[r.prop!];
              const hasKeyHere = track.keys.some((k) => Math.abs(k.t - p.time) < 0.5 / comp.fps);
              const selected = p.sel.layer === r.layer && p.sel.prop === r.prop;
              return (
                <div
                  key={r.layer + r.prop}
                  style={{ height: ROW }}
                  onClick={() => p.setSel({ layer: r.layer, prop: r.prop })}
                  className={`hairline flex cursor-pointer items-center gap-1.5 border-b pl-6 pr-2 text-[11px] transition-colors duration-[100ms] ${selected ? 'bg-accent/10 text-ink' : 'text-dim hover:bg-line/[0.03]'}`}
                >
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      p.onToggleKey(r.layer, r.prop!);
                    }}
                    aria-label={hasKeyHere ? `Remove ${def.label} keyframe` : `Add ${def.label} keyframe`}
                    title="Toggle keyframe at playhead (K)"
                    className="text-faint transition-colors duration-[100ms] hover:text-accent"
                  >
                    <Diamond size={10} className={hasKeyHere ? 'fill-accent text-accent' : track.keys.length ? 'text-dim' : ''} />
                  </button>
                  <span className="flex-1 truncate">{def.label}</span>
                  <span className="font-mono text-[10px] tabular-nums text-faint">{evaluate(track, p.time).toFixed(def.step < 1 ? 2 : 0)}</span>
                </div>
              );
            })}
          </div>

          <div ref={lanes} className="relative min-w-0 flex-1">
            <div style={{ height: ROW }} className="hairline relative cursor-ew-resize touch-none border-b" onPointerDown={scrub} role="slider" aria-label="Timeline scrubber" aria-valuemin={0} aria-valuemax={comp.duration} aria-valuenow={p.time}>
              {ticks.map((t) => (
                <div key={t} className="absolute bottom-0" style={{ left: pct(t) }}>
                  <div className={`w-px bg-line/20 ${Number.isInteger(t) ? 'h-2.5' : 'h-1.5'}`} />
                  {Number.isInteger(t) && <span className="absolute bottom-3 -translate-x-1/2 font-mono text-[9px] text-faint">{t}s</span>}
                </div>
              ))}
              {beats.map((b, i) => (
                <div key={`b-${i}`} className="absolute top-0 h-1.5 w-1 -translate-x-1/2 rounded-b bg-violet/70" style={{ left: pct(b) }} title={`Beat ${b.toFixed(2)}s`} />
              ))}
              {downbeats.map((d, i) => (
                <div key={`db-${i}`} className="absolute top-0 h-2.5 w-1 -translate-x-1/2 rounded-b bg-accent" style={{ left: pct(d) }} title={`Downbeat ${d.toFixed(2)}s`} />
              ))}
              {drops.map((d, i) => (
                <div key={`dr-${i}`} className="absolute top-0 h-2 w-2 -translate-x-1/2 rotate-45 bg-warn" style={{ left: pct(d) }} title={`Drop ${d.toFixed(2)}s`} />
              ))}
            </div>

            <div style={{ height: ROW }} className="hairline relative border-b bg-cyan/[0.03]">
              {p.audio && <Waveform audio={p.audio} duration={comp.duration} />}
              {p.audio?.onsets
                .filter((o) => o <= comp.duration)
                .map((o, i) => <div key={i} className="absolute inset-y-0 w-px bg-warn/70" style={{ left: pct(o) }} title={`Transient ${o.toFixed(2)}s`} />)}
            </div>

            {rows.map((r) => {
              const layer = comp.layers.find((l) => l.id === r.layer)!;
              if (r.kind === 'layer') {
                const all = Object.values(layer.props).flatMap((tr) => tr.keys.map((k) => k.t));
                return (
                  <div key={r.layer} style={{ height: ROW }} className="hairline relative border-b bg-line/[0.02]">
                    {all.length > 0 && (
                      <div className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-accent/25" style={{ left: pct(Math.min(...all)), width: pct(Math.max(...all) - Math.min(...all)) }} />
                    )}
                  </div>
                );
              }
              const track = layer.props[r.prop!];
              return (
                <div key={r.layer + r.prop} style={{ height: ROW }} className="hairline relative border-b" onDoubleClick={(e) => p.onAddKey(r.layer, r.prop!, tFromX(e.clientX))} title="Double-click to add a keyframe">
                  {track.keys.length > 1 && (
                    <div className="absolute top-1/2 h-px -translate-y-1/2 bg-line/15" style={{ left: pct(track.keys[0].t), width: pct(track.keys[track.keys.length - 1].t - track.keys[0].t) }} />
                  )}
                  {track.keys.map((k) => {
                    const on = p.sel.keyId === k.id;
                    return (
                      <button
                        key={k.id}
                        onPointerDown={dragKey(r.layer, r.prop!, k.id)}
                        onDoubleClick={(e) => e.stopPropagation()}
                        className={`absolute top-1/2 h-[11px] w-[11px] -translate-x-1/2 -translate-y-1/2 rotate-45 touch-none border transition-[transform,background-color] duration-[120ms] hover:scale-125 ${
                          on ? 'border-ink bg-accent' : 'border-accent/80 bg-surface'
                        }`}
                        style={{ left: pct(k.t) }}
                        aria-label={`Keyframe at ${k.t.toFixed(2)}s, value ${k.v.toFixed(2)}`}
                      />
                    );
                  })}
                </div>
              );
            })}

            <div className="pointer-events-none absolute inset-y-0 z-10 w-px bg-accent" style={{ left: pct(p.time) }}>
              <div className="absolute -left-[5px] top-0 h-2.5 w-[11px] rounded-b-sm bg-accent" />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
