import { useState, type ReactNode } from 'react';
import { Blend, Check, Film, Image as ImageIcon, Layers, Library, Loader2, Plus, Save, Type, X } from 'lucide-react';
import type { LibraryTab } from '@/components/cinema/library/ResourceLibrary';
import { DEFAULT_TRANSITION_DUR } from '@/cinema/fx/apply';
import { EFFECT_LEVELS, EFFECTS, getLook } from '@/cinema/fx/looks';
import { getStock } from '@/cinema/fx/stock';
import { ANIMS, FONTS, newTitle, POSITIONS, TITLE_COLORS, TREATMENTS, type TitleCard } from '@/cinema/fx/titles';
import { getTransition } from '@/cinema/fx/transitions';
import { TRANSITIONS, type Shot, type ShotFx } from '@/cinema/model';
import type { PresetKind } from '@/hooks/useCinemaLibrary';

interface Props {
  shot: Shot;
  onChange: (patch: Partial<Shot>, tag?: string) => void;
  onBrowse: (tab: LibraryTab) => void;
  onSavePreset: (kind: PresetKind, name: string, data: unknown) => Promise<boolean>;
}

function Slot({ icon: Icon, label, value, onBrowse, onClear, children }: { icon: typeof Film; label: string; value?: string; onBrowse: () => void; onClear?: () => void; children?: ReactNode }) {
  return (
    <div className="hairline rounded-lg border bg-bg/50 p-2.5">
      <div className="flex items-center gap-2">
        <Icon size={13} className="shrink-0 text-faint" />
        <div className="min-w-0 flex-1">
          <div className="text-[11px] text-faint">{label}</div>
          <div className={`truncate text-[12.5px] ${value ? 'text-ink' : 'text-faint'}`}>{value ?? 'None'}</div>
        </div>
        {value && onClear && (
          <button onClick={onClear} className="btn-ghost !p-1" aria-label={`Remove ${label.toLowerCase()}`} title="Remove">
            <X size={12} />
          </button>
        )}
        <button onClick={onBrowse} className="btn-ghost !px-2 !py-1 text-[11px]" title={`Browse ${label.toLowerCase()}`}>
          <Library size={12} /> Browse
        </button>
      </div>
      {children && <div className="mt-2.5 space-y-2.5">{children}</div>}
    </div>
  );
}

function Range({ label, value, min, max, step, format, onChange }: { label: string; value: number; min: number; max: number; step: number; format: (v: number) => string; onChange: (v: number) => void }) {
  return (
    <label className="block">
      <span className="mb-0.5 flex justify-between text-[11px] text-dim">
        {label}
        <span className="font-mono text-ink">{format(value)}</span>
      </span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full" aria-label={label} />
    </label>
  );
}

function SavePreset({ label, onSave }: { label: string; onSave: (name: string) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async () => {
    setBusy(true);
    const ok = await onSave(name);
    setBusy(false);
    if (ok) {
      setOpen(false);
      setName('');
      setDone(true);
      setTimeout(() => setDone(false), 1600);
    }
  };

  if (!open)
    return (
      <button onClick={() => setOpen(true)} className="btn-ghost !px-2 !py-1 text-[11px]">
        {done ? <Check size={12} className="text-ok" /> : <Save size={12} />}
        {done ? 'Saved to library' : label}
      </button>
    );
  return (
    <form
      className="flex animate-fade gap-1"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} autoFocus placeholder="Preset name" className="field !py-1 !font-sans !text-[11px]" aria-label="Preset name" />
      <button type="submit" disabled={busy || !name.trim()} className="btn-primary !px-2 !py-1 text-[11px]">
        {busy ? <Loader2 size={12} className="animate-spin" /> : 'Save'}
      </button>
      <button type="button" onClick={() => setOpen(false)} className="btn-ghost !p-1" aria-label="Cancel">
        <X size={12} />
      </button>
    </form>
  );
}

export default function ShotFxPanel({ shot, onChange, onBrowse, onSavePreset }: Props) {
  const fx = shot.fx ?? {};
  const set = (patch: Partial<ShotFx>, tag?: string) => onChange({ fx: { ...fx, ...patch } }, tag && `fx-${tag}`);
  const setTitle = (patch: Partial<TitleCard>, tag?: string) => fx.title && set({ title: { ...fx.title, ...patch } }, tag);
  const trans = getTransition(fx.transition);
  const look = getLook(fx.look);
  const title = fx.title;
  const effects = fx.effects ?? [];
  const hasTransition = !!trans || shot.transition === 'Dissolve' || shot.transition === 'Fade';

  return (
    <section className="space-y-2" aria-label="Motion graphics">
      <div className="flex items-center justify-between">
        <p className="label-mono">Motion graphics</p>
        <button onClick={() => onBrowse('transitions')} className="text-[11px] text-accent hover:underline">
          Open library
        </button>
      </div>

      <Slot icon={ImageIcon} label="Backdrop" value={getStock(fx.plate)?.name} onBrowse={() => onBrowse('stock')} onClear={() => set({ plate: undefined })} />

      <Slot icon={Film} label="Transition out" value={trans?.name ?? (shot.transition === 'Cut' ? undefined : shot.transition)} onBrowse={() => onBrowse('transitions')} onClear={() => onChange({ transition: 'Cut', fx: { ...fx, transition: undefined } })}>
        <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Basic transitions">
          {TRANSITIONS.map((t) => {
            const on = !trans && shot.transition === t;
            return (
              <button
                key={t}
                role="radio"
                aria-checked={on}
                onClick={() => onChange({ transition: t, fx: { ...fx, transition: undefined } })}
                className={`rounded-md px-2 py-1 font-mono text-[10.5px] transition-colors duration-[120ms] ${on ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}
              >
                {t}
              </button>
            );
          })}
        </div>
        {hasTransition && <Range label="Length" value={fx.transitionDur ?? DEFAULT_TRANSITION_DUR} min={0.2} max={Math.max(0.3, Math.min(2.5, shot.duration))} step={0.05} format={(v) => `${v.toFixed(2)}s`} onChange={(v) => set({ transitionDur: v }, 'tdur')} />}
      </Slot>

      {title ? (
        <Slot icon={Type} label="Title" value={`${title.font} · ${TREATMENTS.find((t) => t.id === title.treatment)?.name ?? 'Clean'}`} onBrowse={() => onBrowse('titles')} onClear={() => set({ title: undefined })}>
          <input value={title.text} maxLength={80} onChange={(e) => setTitle({ text: e.target.value }, 'ttext')} placeholder="Title text" className="field !font-sans !text-[13px]" aria-label="Title text" />
          <input value={title.sub} maxLength={80} onChange={(e) => setTitle({ sub: e.target.value }, 'tsub')} placeholder="Subtitle (optional)" className="field !font-sans !text-[12px]" aria-label="Subtitle" />
          <div className="grid grid-cols-2 gap-1.5">
            <select value={title.font} onChange={(e) => setTitle({ font: e.target.value })} className="field !py-1 !text-[11px]" aria-label="Font">
              {FONTS.map((f) => (
                <option key={f.family} value={f.family}>
                  {f.family}
                </option>
              ))}
            </select>
            <select value={title.treatment} onChange={(e) => setTitle({ treatment: e.target.value })} className="field !py-1 !text-[11px]" aria-label="Text style">
              {TREATMENTS.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
            <select value={title.anim} onChange={(e) => setTitle({ anim: e.target.value as TitleCard['anim'] })} className="field !py-1 !text-[11px]" aria-label="Animation">
              {ANIMS.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
            <select value={title.position} onChange={(e) => setTitle({ position: e.target.value as TitleCard['position'] })} className="field !py-1 !text-[11px]" aria-label="Position">
              {POSITIONS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-1.5" role="radiogroup" aria-label="Title color">
            {TITLE_COLORS.map((c) => (
              <button key={c} role="radio" aria-checked={title.color === c} aria-label={`Color ${c}`} onClick={() => setTitle({ color: c })} className={`h-5 w-5 rounded-full border transition-transform duration-[120ms] hover:scale-110 ${title.color === c ? 'border-ink ring-2 ring-accent/60' : 'border-line/20'}`} style={{ background: c }} />
            ))}
          </div>
          <Range label="Size" value={title.size} min={2} max={18} step={0.5} format={(v) => `${v}`} onChange={(v) => setTitle({ size: v }, 'tsize')} />
          <SavePreset label="Save title style" onSave={(name) => onSavePreset('title', name, title)} />
        </Slot>
      ) : (
        <button onClick={() => set({ title: newTitle({ text: shot.title }) })} className="hairline flex w-full items-center gap-2 rounded-lg border border-dashed px-2.5 py-2 text-[12px] text-dim transition-colors duration-[120ms] hover:border-accent/50 hover:text-ink">
          <Plus size={13} /> Add a title card
          <span className="ml-auto text-[11px] text-faint">or browse 5,000+ styles</span>
        </button>
      )}

      <Slot icon={Blend} label="Color grade" value={look?.name} onBrowse={() => onBrowse('grades')} onClear={() => set({ look: undefined })}>
        {look && <Range label="Strength" value={fx.lookAmount ?? 1} min={0} max={1} step={0.05} format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => set({ lookAmount: v }, 'lamt')} />}
      </Slot>

      <Slot icon={Layers} label="Effects" value={effects.length ? `${effects.length} active` : undefined} onBrowse={() => onBrowse('effects')} onClear={() => set({ effects: [] })}>
        {(effects.length > 0 || look) && (
          <>
        {effects.length > 0 && (
          <ul className="space-y-1">
            {effects.map((e) => (
              <li key={e.id} className="flex items-center gap-1.5 text-[12px]">
                <span className="min-w-0 flex-1 truncate text-ink">{EFFECTS.find((x) => x.id === e.id)?.name ?? e.id}</span>
                {EFFECT_LEVELS.map((l) => (
                  <button
                    key={l.key}
                    onClick={() => set({ effects: effects.map((x) => (x.id === e.id ? { ...x, amount: l.key } : x)) })}
                    className={`rounded px-1.5 py-0.5 font-mono text-[9.5px] transition-colors duration-[120ms] ${Math.abs(e.amount - l.key) < 0.01 ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}
                  >
                    {l.label}
                  </button>
                ))}
                <button onClick={() => set({ effects: effects.filter((x) => x.id !== e.id) })} className="btn-ghost !p-0.5" aria-label={`Remove ${e.id}`}>
                  <X size={11} />
                </button>
              </li>
            ))}
          </ul>
        )}
        {(effects.length > 0 || look) && <SavePreset label="Save grade and effects as preset" onSave={(name) => onSavePreset('finish', name, { look: fx.look, lookAmount: fx.lookAmount ?? 1, effects })} />}
          </>
        )}
      </Slot>
    </section>
  );
}
