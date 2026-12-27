import { useState } from 'react';
import { Copy, Play, Trash2, X } from 'lucide-react';
import ShotFxPanel from '@/components/cinema/ShotFxPanel';
import ShotLayer from '@/components/cinema/ShotLayer';
import { useLoop } from '@/components/cinema/library/cards';
import type { LibraryTab } from '@/components/cinema/library/ResourceLibrary';
import { ANGLES, FRAMING_LABEL, FRAMINGS, fov, LENSES, MOVES, shotPrompt, type CinemaProject, type Shot } from '@/cinema/model';
import type { PresetKind } from '@/hooks/useCinemaLibrary';

interface Props {
  project: CinemaProject;
  shot: Shot;
  index: number;
  onChange: (patch: Partial<Shot>, tag?: string) => void;
  onDuplicate: () => void;
  onDelete: () => void;
  onClose: () => void;
  onBrowse: (tab: LibraryTab) => void;
  onSavePreset: (kind: PresetKind, name: string, data: unknown) => Promise<boolean>;
}

function Chips<T extends string | number>({ options, value, onPick, label, format }: { options: readonly T[]; value: T; onPick: (v: T) => void; label: string; format?: (v: T) => string }) {
  return (
    <div>
      <p className="mb-1.5 text-xs text-dim">{label}</p>
      <div className="flex flex-wrap gap-1" role="radiogroup" aria-label={label}>
        {options.map((o) => (
          <button
            key={String(o)}
            role="radio"
            aria-checked={o === value}
            onClick={() => onPick(o)}
            className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors duration-[120ms] ${o === value ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}
          >
            {format ? format(o) : String(o)}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function ShotEditor({ project, shot, index, onChange, onDuplicate, onDelete, onClose, onBrowse, onSavePreset }: Props) {
  const [confirm, setConfirm] = useState(false);
  const [copied, setCopied] = useState(false);
  const [hover, setHover] = useState(false);
  const progress = useLoop(hover, shot.duration, 0.5);

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(shotPrompt(shot, project));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <aside className="flex h-full min-h-0 flex-col bg-surface" aria-label="Shot editor">
      <div className="hairline flex items-center gap-2 border-b px-4 py-2.5">
        <span className="label-mono">Shot {String(index + 1).padStart(2, '0')}</span>
        <div className="ml-auto flex items-center gap-0.5">
          <button className="btn-ghost !p-1.5" onClick={onDuplicate} aria-label="Duplicate shot" title="Duplicate shot">
            <Copy size={14} />
          </button>
          {confirm ? (
            <>
              <button onClick={onDelete} className="rounded px-2 py-1 text-xs text-err hover:bg-err/10">
                Delete shot
              </button>
              <button onClick={() => setConfirm(false)} className="btn-ghost !p-1.5" aria-label="Cancel">
                <X size={13} />
              </button>
            </>
          ) : (
            <button className="btn-ghost !p-1.5 hover:!text-err" onClick={() => setConfirm(true)} aria-label="Delete shot" title="Delete shot">
              <Trash2 size={14} />
            </button>
          )}
          <button className="btn-ghost !p-1.5" onClick={onClose} aria-label="Close shot editor">
            <X size={15} />
          </button>
        </div>
      </div>

      <div className="scroll-thin min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4">
        <div className="relative overflow-hidden rounded-lg" onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
          <ShotLayer shot={shot} aspect={project.aspect} progress={progress} guides={!hover} titleK={hover ? undefined : 1} projectLook={project.look} />
          {!hover && (
            <span className="pointer-events-none absolute bottom-1.5 right-1.5 flex items-center gap-1 rounded bg-black/60 px-1.5 py-0.5 font-mono text-[9px] text-white/80">
              <Play size={8} /> Hover to preview
            </span>
          )}
        </div>

        <label className="block text-xs text-dim">
          Title
          <input value={shot.title} maxLength={60} onChange={(e) => onChange({ title: e.target.value }, 'title')} className="field mt-1 !font-sans !text-sm" />
        </label>
        <label className="block text-xs text-dim">
          Action
          <textarea value={shot.action} maxLength={600} rows={3} onChange={(e) => onChange({ action: e.target.value }, 'action')} placeholder="What happens on screen" className="field mt-1 resize-none !font-sans !text-[13px] leading-relaxed" />
        </label>

        <Chips label="Framing" options={FRAMINGS} value={shot.framing} onPick={(framing) => onChange({ framing })} />
        <p className="-mt-3 font-mono text-[10px] text-faint">{FRAMING_LABEL[shot.framing]}</p>
        <Chips label="Angle" options={ANGLES} value={shot.angle} onPick={(angle) => onChange({ angle })} />
        <Chips label="Lens" options={LENSES} value={shot.lens} onPick={(lens) => onChange({ lens })} format={(l) => `${l}`} />
        <p className="-mt-3 font-mono text-[10px] text-faint">
          {shot.lens}mm full frame · horizontal field of view {fov(shot.lens).toFixed(1)}°
        </p>
        <Chips label="Camera move" options={MOVES} value={shot.move} onPick={(move) => onChange({ move })} />

        <div>
          <div className="mb-1 flex items-center justify-between text-xs text-dim">
            <span>Duration</span>
            <span className="font-mono text-ink">{shot.duration.toFixed(1)}s</span>
          </div>
          <input type="range" min={0.5} max={20} step={0.1} value={shot.duration} onChange={(e) => onChange({ duration: Number(e.target.value) }, 'duration')} className="w-full" aria-label="Duration" />
        </div>

        <label className="block text-xs text-dim">
          Lighting
          <input value={shot.lighting} maxLength={200} onChange={(e) => onChange({ lighting: e.target.value }, 'lighting')} placeholder="e.g. golden hour backlight, soft fill" className="field mt-1 !font-sans !text-[13px]" />
        </label>
        <label className="block text-xs text-dim">
          Sound
          <input value={shot.audio} maxLength={200} onChange={(e) => onChange({ audio: e.target.value }, 'audio')} placeholder="e.g. distant traffic, low synth drone" className="field mt-1 !font-sans !text-[13px]" />
        </label>
        <ShotFxPanel shot={shot} onChange={onChange} onBrowse={onBrowse} onSavePreset={onSavePreset} />

        <section className="hairline rounded-lg border p-3">
          <p className="label-mono mb-1.5">Video generation</p>
          <p className="text-xs leading-relaxed text-dim">Kling, Veo, Seedance and Higgsfield aren't connected yet. You can copy this shot as a generation prompt and use it with any of them.</p>
          <p className="mt-2 rounded-md bg-bg p-2 font-mono text-[10.5px] leading-relaxed text-faint">{shotPrompt(shot, project)}</p>
          <button onClick={copyPrompt} className="btn-ghost mt-2 !px-2 text-xs">
            <Copy size={12} />
            {copied ? 'Copied' : 'Copy prompt'}
          </button>
        </section>
      </div>
    </aside>
  );
}
