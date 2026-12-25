import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { applyPreset, compSize, defaultComp, PRESET_GROUPS, PRESETS, type Comp, type PresetGroup, type PresetId } from '@/motion/model';
import { renderFrame, type RenderCache } from '@/motion/render';

type Look = Pick<Comp, 'title' | 'subtitle' | 'palette' | 'effects'>;

const Thumb = memo(function Thumb({ look, preset }: { look: Look; preset: PresetId }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const cache = useRef<RenderCache>({});
  const [hover, setHover] = useState(false);
  const pc = useMemo(() => ({ ...applyPreset({ ...defaultComp(), ...look }, preset), aspect: '16:9' as const, effects: { ...look.effects, grain: 0 } }), [look, preset]);

  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const { W, H } = compSize('16:9');
    c.width = 320;
    c.height = Math.round((320 * H) / W);
    const ctx = c.getContext('2d')!;
    if (!hover) {
      renderFrame(ctx, pc, 2.4, cache.current);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const loop = (now: number) => {
      renderFrame(ctx, pc, ((now - start) / 1000) % 6, cache.current);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [pc, hover]);

  return <canvas ref={ref} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)} className="block aspect-video w-full" aria-hidden />;
});

export default function PresetLibrary({ comp, onApply }: { comp: Comp; onApply: (id: PresetId) => void }) {
  const { title, subtitle, palette, effects } = comp;
  const look = useMemo(() => ({ title, subtitle, palette, effects }), [title, subtitle, palette, effects]);
  const [q, setQ] = useState('');
  const [group, setGroup] = useState<PresetGroup | 'All'>('All');
  const list = PRESETS.filter((p) => (group === 'All' || p.group === group) && `${p.name} ${p.tagline} ${p.group}`.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <div>
      <label className="hairline mb-2 flex items-center gap-1.5 rounded-md border bg-bg px-2 py-1.5 transition-colors duration-[120ms] focus-within:border-accent/60">
        <Search size={12} className="text-faint" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${PRESETS.length} styles`} className="w-full bg-transparent text-xs text-ink outline-none placeholder:text-faint" aria-label="Search motion styles" />
      </label>
      <div className="mb-2 flex flex-wrap gap-1">
        {(['All', ...PRESET_GROUPS] as const).map((g) => (
          <button
            key={g}
            onClick={() => setGroup(g)}
            aria-pressed={group === g}
            className={`rounded-full border px-2 py-0.5 text-[10.5px] transition-colors duration-[120ms] ${group === g ? 'border-accent/60 bg-accent/10 text-ink' : 'hairline text-dim hover:text-ink'}`}
          >
            {g}
          </button>
        ))}
      </div>
      {!list.length && <p className="py-6 text-center text-[11px] text-faint">No styles match that search.</p>}
    <div className="grid grid-cols-2 gap-2 lg:grid-cols-1">
      {list.map((p, i) => (
        <button
          key={p.id}
          onClick={() => onApply(p.id)}
          className={`group animate-rise overflow-hidden rounded-lg border text-left transition-[border-color,transform] duration-[140ms] active:scale-[0.99] ${
            comp.preset === p.id ? 'border-accent/70' : 'hairline hover:border-line/30'
          }`}
          style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}
          aria-pressed={comp.preset === p.id}
        >
          <Thumb look={look} preset={p.id} />
          <div className="px-2.5 py-2">
            <div className="flex items-center justify-between gap-2">
              <span className="truncate font-display text-[13px] font-medium tracking-tight text-ink">{p.name}</span>
              {comp.preset === p.id ? <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" /> : <span className="label-mono shrink-0 !text-[9px]">{p.group}</span>}
            </div>
            <p className="mt-0.5 line-clamp-1 text-[11px] text-faint">{p.tagline}</p>
          </div>
        </button>
      ))}
    </div>
    </div>
  );
}
