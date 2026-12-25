import { useState } from 'react';
import { Diamond, Trash2 } from 'lucide-react';
import { CurveEditor, FunctionPlot } from '@/components/motion/CurveEditor';
import type { Selection } from '@/components/motion/Timeline';
import { spring, type Bezier } from '@/motion/math';
import { evaluate, presetById, PROP_DEFS, type Aspect, type Comp, type LayerId, type PropDef } from '@/motion/model';

type Tab = 'layer' | 'lab' | 'comp';
const BLENDS: GlobalCompositeOperation[] = ['source-over', 'screen', 'lighter', 'overlay', 'multiply', 'difference', 'exclusion', 'color-dodge'];

interface Props {
  comp: Comp;
  time: number;
  sel: Selection;
  setSel: (s: Selection) => void;
  setProp: (layer: LayerId, key: string, v: number) => void;
  onToggleKey: (layer: LayerId, key: string) => void;
  setEase: (layer: LayerId, key: string, id: string, b: Bezier, tag?: string) => void;
  setKey: (layer: LayerId, key: string, id: string, patch: { t?: number; v?: number }) => void;
  deleteKey: (layer: LayerId, key: string, id: string) => void;
  setBlend: (b: GlobalCompositeOperation) => void;
  update: (fn: (c: Comp) => Comp, tag?: string) => void;
}

function Slider({ def, value, onChange, keyed, onKey }: { def: PropDef & { hint?: string }; value: number; onChange: (v: number) => void; keyed?: 'on' | 'track' | 'none'; onKey?: () => void }) {
  return (
    <div className="group py-1.5">
      <div className="mb-1 flex items-center gap-2">
        {onKey && (
          <button onClick={onKey} aria-label={`Toggle ${def.label} keyframe`} className="text-faint transition-colors duration-[100ms] hover:text-accent">
            <Diamond size={10} className={keyed === 'on' ? 'fill-accent text-accent' : keyed === 'track' ? 'text-dim' : ''} />
          </button>
        )}
        <label className="flex-1 text-xs text-dim">{def.label}</label>
        <input
          type="number"
          step={def.step}
          min={def.min}
          max={def.max}
          value={Number(value.toFixed(def.step < 1 ? (def.step < 0.01 ? 3 : 2) : 0))}
          onChange={(e) => onChange(Number(e.target.value))}
          className="field !w-20 text-right"
          aria-label={`${def.label} value`}
        />
        {def.unit && <span className="w-6 font-mono text-[10px] text-faint">{def.unit}</span>}
      </div>
      <input type="range" min={def.min} max={def.max} step={def.step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full" aria-label={def.label} />
      {def.hint && <p className="mt-0.5 font-mono text-[10px] text-faint">{def.hint}</p>}
    </div>
  );
}

function ValueGraph({ comp, layer, prop, time }: { comp: Comp; layer: LayerId; prop: string; time: number }) {
  const track = comp.layers.find((l) => l.id === layer)!.props[prop];
  const W = 260, H = 80, N = 120;
  const vals = Array.from({ length: N + 1 }, (_, i) => evaluate(track, (i / N) * comp.duration));
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const y = (v: number) => H - 6 - ((v - lo) / (hi - lo || 1)) * (H - 12);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="hairline w-full rounded-md border bg-bg" aria-label="Value graph">
      <polyline fill="none" stroke="rgb(var(--ink))" strokeWidth={1.5} points={vals.map((v, i) => `${(i / N) * W},${y(v)}`).join(' ')} />
      {track.keys.map((k) => (
        <rect key={k.id} x={(k.t / comp.duration) * W - 3} y={y(k.v) - 3} width={6} height={6} transform={`rotate(45 ${(k.t / comp.duration) * W} ${y(k.v)})`} fill="rgb(var(--accent))" />
      ))}
      <line x1={(time / comp.duration) * W} x2={(time / comp.duration) * W} y1={0} y2={H} stroke="rgb(var(--accent) / 0.6)" />
    </svg>
  );
}

function presetPlot(comp: Comp) {
  const p = comp.params;
  switch (comp.preset) {
    case 'spring': {
      const w0 = Math.sqrt(p.stiffness / p.mass);
      const zeta = p.damping / (2 * Math.sqrt(p.stiffness * p.mass));
      return <FunctionPlot fn={(t) => spring(t, p.stiffness, p.damping, p.mass)} xMax={2} label={`x(t) step response · ω₀ ${w0.toFixed(2)} rad/s · ζ ${zeta.toFixed(3)} ${zeta < 1 ? 'underdamped' : 'overdamped'}`} />;
    }
    case 'kinetic': {
      const beat = 60 / p.bpm;
      return <FunctionPlot fn={(t) => Math.exp(-6 * ((t % beat) / beat))} xMax={beat * 4} label={`Weight pulse e^(−6φ) · beat ${beat.toFixed(3)}s · 4 beats`} />;
    }
    case 'speedlines':
      return <FunctionPlot fn={(t) => (p.shake ? Math.exp(-8 * t) * Math.sin(2 * Math.PI * 18 * t) : 0)} xMax={0.8} label={`Impact shake / A · fires at ${p.impact.toFixed(2)}s`} />;
    case 'aura':
      return <FunctionPlot fn={(t) => 1 - Math.pow(1 - Math.min(1, t / 1.1), 3)} xMax={1.5} label={`Per-letter focus 1−(1−p)³ · stagger ${p.stagger.toFixed(3)}s`} />;
    case 'katana':
      return <FunctionPlot fn={(f) => p.flash * 4 * f * (1 - f)} xMax={1} label="Blade alpha vs effect amount · flash·4·fx(1−fx)" />;
    case 'disintegrate':
      return <FunctionPlot fn={(t) => 0.5 * p.wind * t * t} xMax={1.8} label={`Wind drift ½·a·t² (px) · sweep ${p.sweep.toFixed(2)}s`} />;
  }
}

export default function PropertiesPanel(p: Props) {
  const [tab, setTab] = useState<Tab>('layer');
  const { comp } = p;
  const layer = comp.layers.find((l) => l.id === p.sel.layer)!;
  const preset = presetById(comp.preset);
  const selTrack = p.sel.prop ? layer.props[p.sel.prop] : undefined;
  const selKeyIdx = selTrack?.keys.findIndex((k) => k.id === p.sel.keyId) ?? -1;
  const selKey = selKeyIdx >= 0 ? selTrack!.keys[selKeyIdx] : undefined;

  return (
    <aside className="flex h-full min-h-0 flex-col bg-surface" aria-label="Properties">
      <div className="hairline flex border-b px-2 py-1.5" role="tablist">
        {([
          ['layer', 'Properties'],
          ['lab', 'Motion Lab'],
          ['comp', 'Composition'],
        ] as const).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={`btn-ghost text-xs ${tab === id ? '!text-ink bg-line/[0.06]' : ''}`}>
            {label}
          </button>
        ))}
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {tab === 'layer' && (
          <div className="animate-fade">
            <div className="mb-3 flex items-baseline justify-between">
              <h3 className="font-display text-lg font-medium tracking-tight">{layer.name}</h3>
              <span className="label-mono">{p.time.toFixed(2)}s</span>
            </div>
            {selKey && (
              <section className="hairline mb-4 rounded-lg border p-3">
                <div className="mb-2 flex items-center justify-between">
                  <span className="label-mono">Keyframe · {PROP_DEFS[p.sel.layer].find((d) => d.key === p.sel.prop)?.label}</span>
                  <button className="btn-ghost !p-1 text-err" onClick={() => p.deleteKey(p.sel.layer, p.sel.prop!, selKey.id)} aria-label="Delete keyframe">
                    <Trash2 size={12} />
                  </button>
                </div>
                <div className="mb-3 grid grid-cols-2 gap-2">
                  <label className="text-[11px] text-dim">
                    Time
                    <input type="number" step={1 / comp.fps} value={Number(selKey.t.toFixed(3))} onChange={(e) => p.setKey(p.sel.layer, p.sel.prop!, selKey.id, { t: Number(e.target.value) })} className="field mt-1" />
                  </label>
                  <label className="text-[11px] text-dim">
                    Value
                    <input type="number" step={0.01} value={Number(selKey.v.toFixed(3))} onChange={(e) => p.setKey(p.sel.layer, p.sel.prop!, selKey.id, { v: Number(e.target.value) })} className="field mt-1" />
                  </label>
                </div>
                {selKeyIdx < selTrack!.keys.length - 1 ? (
                  <>
                    <p className="mb-2 font-mono text-[10px] text-faint">Easing to next keyframe · drag handles</p>
                    <CurveEditor value={selKey.ease} onChange={(b, tag) => p.setEase(p.sel.layer, p.sel.prop!, selKey.id, b, tag)} />
                  </>
                ) : (
                  <p className="font-mono text-[10px] text-faint">Last keyframe — value holds to the end.</p>
                )}
              </section>
            )}
            {p.sel.prop && (
              <section className="mb-4">
                <p className="label-mono mb-1.5">Graph editor · value over time</p>
                <ValueGraph comp={comp} layer={p.sel.layer} prop={p.sel.prop} time={p.time} />
              </section>
            )}
            {PROP_DEFS[layer.id].map((d) => {
              const tr = layer.props[d.key];
              const here = tr.keys.some((k) => Math.abs(k.t - p.time) < 0.5 / comp.fps);
              return (
                <div key={d.key} onFocusCapture={() => p.setSel({ layer: layer.id, prop: d.key, keyId: p.sel.prop === d.key ? p.sel.keyId : undefined })}>
                  <Slider
                    def={d}
                    value={evaluate(tr, p.time)}
                    onChange={(v) => p.setProp(layer.id, d.key, v)}
                    keyed={here ? 'on' : tr.keys.length ? 'track' : 'none'}
                    onKey={() => p.onToggleKey(layer.id, d.key)}
                  />
                </div>
              );
            })}
            {layer.id === 'title' && (
              <label className="mt-3 block text-xs text-dim">
                Blend mode
                <select value={layer.blend} onChange={(e) => p.setBlend(e.target.value as GlobalCompositeOperation)} className="field mt-1">
                  {BLENDS.map((b) => (
                    <option key={b} value={b} className="bg-surface">
                      {b === 'source-over' ? 'normal' : b}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <p className="mt-4 font-mono text-[10px] leading-relaxed text-faint">
              When a property has keyframes, editing it at the playhead writes a keyframe. Otherwise it sets a static value.
            </p>
          </div>
        )}

        {tab === 'lab' && (
          <div className="animate-fade">
            <h3 className="font-display text-lg font-medium tracking-tight">{preset.name}</h3>
            <p className="mb-3 text-xs text-dim">{preset.tagline}</p>
            <div className="mb-3">{presetPlot(comp)}</div>
            {preset.params.map((d) => (
              <Slider key={d.key} def={d} value={comp.params[d.key]} onChange={(v) => p.update((c) => ({ ...c, params: { ...c.params, [d.key]: v } }), `param-${d.key}`)} />
            ))}
            <h4 className="label-mono mb-1 mt-5">Effects</h4>
            {([
              { key: 'chromatic', label: 'Chromatic separation', min: 0, max: 24, step: 0.5, unit: 'px', hint: 'RGB channel offset (dark backgrounds)' },
              { key: 'grain', label: 'Film grain', min: 0, max: 1, step: 0.01 },
              { key: 'vignette', label: 'Vignette', min: 0, max: 1, step: 0.01 },
              { key: 'letterbox', label: 'Letterbox', min: 0, max: 1, step: 0.01 },
            ] as (PropDef & { key: keyof Comp['effects']; hint?: string })[]).map((d) => (
              <Slider key={d.key} def={d} value={comp.effects[d.key]} onChange={(v) => p.update((c) => ({ ...c, effects: { ...c.effects, [d.key]: v } }), `fx-${d.key}`)} />
            ))}
          </div>
        )}

        {tab === 'comp' && (
          <div className="animate-fade space-y-4">
            <label className="block text-xs text-dim">
              Title text
              <input value={comp.title} maxLength={60} onChange={(e) => p.update((c) => ({ ...c, title: e.target.value }), 'title')} className="field mt-1 !font-sans !text-sm" />
            </label>
            <label className="block text-xs text-dim">
              Subtitle
              <input value={comp.subtitle} maxLength={80} onChange={(e) => p.update((c) => ({ ...c, subtitle: e.target.value }), 'subtitle')} className="field mt-1 !font-sans !text-sm" />
            </label>
            <div>
              <span className="text-xs text-dim">Aspect ratio</span>
              <div className="mt-1 flex gap-1">
                {(['16:9', '9:16', '1:1'] as Aspect[]).map((a) => (
                  <button key={a} onClick={() => p.update((c) => ({ ...c, aspect: a }))} className={`flex-1 rounded-md py-1.5 font-mono text-xs transition-colors duration-[120ms] ${comp.aspect === a ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}>
                    {a}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <span className="text-xs text-dim">Frame rate</span>
              <div className="mt-1 flex gap-1">
                {[24, 30, 60].map((f) => (
                  <button key={f} onClick={() => p.update((c) => ({ ...c, fps: f }))} className={`flex-1 rounded-md py-1.5 font-mono text-xs transition-colors duration-[120ms] ${comp.fps === f ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}>
                    {f}
                  </button>
                ))}
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2">
              {(['bg', 'ink', 'accent'] as const).map((k) => (
                <label key={k} className="text-xs capitalize text-dim">
                  {k === 'bg' ? 'Background' : k}
                  <input type="color" value={comp.palette[k]} onChange={(e) => p.update((c) => ({ ...c, palette: { ...c.palette, [k]: e.target.value } }), `pal-${k}`)} className="hairline mt-1 h-8 w-full cursor-pointer rounded-md border bg-transparent" />
                </label>
              ))}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
