import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Blend, Film, Image as ImageIcon, Layers, Search, Star, Trash2, Type, X } from 'lucide-react';
import { EffectsCard, LookCard, StockCard, TitleStyleCard, TransitionCard } from '@/components/cinema/library/cards';
import { EASE_IDS, EASES, TRANSITION_CATEGORIES, TRANSITION_FAMILIES, TRANSITIONS_CATALOG, type EaseId } from '@/cinema/fx/transitions';
import { ANIMS, FONTS, TITLE_CATALOG, TREATMENTS, type AnimId, type TitleCard } from '@/cinema/fx/titles';
import { EFFECTS, LOOKS, STACKS, type EffectInstance } from '@/cinema/fx/looks';
import type { LibraryPick, PickScope } from '@/cinema/fx/apply';
import { STOCK, STOCK_PACKS } from '@/cinema/fx/stock';
import type { Shot } from '@/cinema/model';
import type { CinemaLibraryApi } from '@/hooks/useCinemaLibrary';

export type LibraryTab = 'transitions' | 'titles' | 'grades' | 'effects' | 'stock';

const PAGE = 48;
const fmt = (n: number) => n.toLocaleString('en-US');

const TABS: { id: LibraryTab; label: string; icon: typeof Film; count: number }[] = [
  { id: 'transitions', label: 'Transitions', icon: Film, count: TRANSITIONS_CATALOG.length },
  { id: 'titles', label: 'Titles', icon: Type, count: TITLE_CATALOG.length },
  { id: 'grades', label: 'Grades', icon: Blend, count: LOOKS.length },
  { id: 'effects', label: 'Effects', icon: Layers, count: STACKS.length + EFFECTS.length },
  { id: 'stock', label: 'Stock', icon: ImageIcon, count: STOCK.length },
];

interface Props {
  initialTab: LibraryTab;
  shot: Shot | null;
  shotIndex: number;
  shotCount: number;
  lib: CinemaLibraryApi;
  onPick: (pick: LibraryPick, scope: PickScope) => void;
  onClose: () => void;
}

function Side({ items, value, onPick }: { items: { id: string; label: string; count?: number; heading?: boolean }[]; value: string; onPick: (id: string) => void }) {
  return (
    <nav className="flex gap-1 overflow-x-auto pb-1 lg:flex-col lg:gap-0.5 lg:overflow-visible lg:pb-0" aria-label="Categories">
      {items.map((it) =>
        it.heading ? (
          <p key={it.id} className="label-mono mt-3 hidden px-2 first:mt-0 lg:block">
            {it.label}
          </p>
        ) : (
          <button
            key={it.id}
            onClick={() => onPick(it.id)}
            className={`flex shrink-0 items-center justify-between gap-3 whitespace-nowrap rounded-md px-2 py-1.5 text-left text-[12px] transition-colors duration-[120ms] ${value === it.id ? 'bg-line/[0.08] text-ink' : 'text-dim hover:bg-line/[0.04] hover:text-ink'}`}
          >
            {it.label}
            {it.count != null && <span className="font-mono text-[10px] text-faint">{fmt(it.count)}</span>}
          </button>
        ),
      )}
    </nav>
  );
}

export default function ResourceLibrary({ initialTab, shot, shotIndex, shotCount, lib, onPick, onClose }: Props) {
  const [tab, setTab] = useState<LibraryTab>(initialTab);
  const [query, setQuery] = useState('');
  const [favOnly, setFavOnly] = useState(false);
  const [cat, setCat] = useState('all');
  const [ease, setEase] = useState<EaseId | 'all'>('all');
  const [anim, setAnim] = useState<AnimId | 'all'>('all');
  const [sample, setSample] = useState(shot?.fx?.title?.text || shot?.title || 'Intelligence');
  const [scope, setScope] = useState<PickScope>(shot ? 'shot' : 'all');
  const [limit, setLimit] = useState(PAGE);
  const [toast, setToast] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);
  const sentinel = useRef<HTMLDivElement>(null);
  const q = query.trim().toLowerCase();
  const fav = lib.favorites;

  useEffect(() => {
    setLimit(PAGE);
    scrollRef.current?.scrollTo({ top: 0 });
  }, [tab, q, favOnly, cat, ease, anim]);

  useEffect(() => {
    setCat('all');
  }, [tab]);

  useEffect(() => {
    const el = sentinel.current;
    if (!el) return;
    const io = new IntersectionObserver((es) => {
      if (es[0]?.isIntersecting) setLimit((l) => l + PAGE);
    }, { root: scrollRef.current, rootMargin: '400px' });
    io.observe(el);
    return () => io.disconnect();
  }, [tab]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(''), 1800);
    return () => clearTimeout(t);
  }, [toast]);

  const pick = (p: LibraryPick) => {
    if (!shotCount) {
      setToast('Add a shot first, then apply resources to it');
      return;
    }
    const s = shot ? scope : 'all';
    onPick(p, s);
    setToast(`${p.name} applied to ${s === 'shot' ? `shot ${String(shotIndex + 1).padStart(2, '0')}` : `all ${shotCount} shots`}`);
  };

  const sideItems = useMemo(() => {
    if (tab === 'transitions')
      return [
        { id: 'all', label: 'All transitions', count: TRANSITIONS_CATALOG.length },
        ...TRANSITION_CATEGORIES.flatMap((c) => [{ id: `h-${c}`, label: c, heading: true }, ...TRANSITION_FAMILIES.filter((f) => f.category === c).map((f) => ({ id: f.id, label: f.name, count: f.count }))]),
      ];
    if (tab === 'titles')
      return [
        { id: 'all', label: 'All styles', count: TITLE_CATALOG.length },
        ...(lib.presets.some((p) => p.kind === 'title') ? [{ id: 'mine', label: 'My presets', count: lib.presets.filter((p) => p.kind === 'title').length }] : []),
        { id: 'h-t', label: 'Treatment', heading: true },
        ...TREATMENTS.map((t) => ({ id: `t:${t.id}`, label: t.name, count: TITLE_CATALOG.length / TREATMENTS.length })),
        { id: 'h-f', label: 'Font family', heading: true },
        ...(['Sans', 'Serif', 'Display', 'Mono', 'Script'] as const).map((c) => ({ id: `f:${c}`, label: c, count: TITLE_CATALOG.filter((x) => x.category === c).length })),
      ];
    if (tab === 'grades') return [{ id: 'all', label: 'All grades', count: LOOKS.length }, ...[...new Set(LOOKS.map((l) => l.category))].map((c) => ({ id: c, label: c, count: LOOKS.filter((l) => l.category === c).length }))];
    if (tab === 'effects')
      return [
        { id: 'all', label: 'Everything', count: STACKS.length + EFFECTS.length },
        { id: 'stacks', label: 'Finishing stacks', count: STACKS.length + lib.presets.filter((p) => p.kind === 'finish').length },
        { id: 'single', label: 'Single effects', count: EFFECTS.length },
      ];
    return [{ id: 'all', label: 'All packs', count: STOCK.length }, ...STOCK_PACKS.map((p) => ({ id: p.name, label: p.name, count: p.count }))];
  }, [tab, lib.presets]);

  const transitions = useMemo(
    () => (tab !== 'transitions' ? [] : TRANSITIONS_CATALOG.filter((t) => (cat === 'all' || t.family === cat) && (ease === 'all' || t.ease === ease) && (!q || t.search.includes(q)) && (!favOnly || fav.has(t.id)))),
    [tab, cat, ease, q, favOnly, fav],
  );
  const titles = useMemo(
    () =>
      tab !== 'titles' || cat === 'mine'
        ? []
        : TITLE_CATALOG.filter((t) => (cat === 'all' || (cat.startsWith('t:') ? t.treatment === cat.slice(2) : t.category === cat.slice(2))) && (anim === 'all' || t.anim === anim) && (!q || t.search.includes(q)) && (!favOnly || fav.has(t.id))),
    [tab, cat, anim, q, favOnly, fav],
  );
  const looks = useMemo(() => (tab !== 'grades' ? [] : LOOKS.filter((l) => (cat === 'all' || l.category === cat) && (!q || `${l.name} ${l.category}`.toLowerCase().includes(q)) && (!favOnly || fav.has(`look:${l.id}`)))), [tab, cat, q, favOnly, fav]);
  const stacks = useMemo(() => (tab !== 'effects' || cat === 'single' ? [] : STACKS.filter((s) => (!q || `${s.name} ${s.desc}`.toLowerCase().includes(q)) && (!favOnly || fav.has(`stack:${s.id}`)))), [tab, cat, q, favOnly, fav]);
  const singles = useMemo(() => (tab !== 'effects' || cat === 'stacks' ? [] : EFFECTS.filter((e) => (!q || `${e.name} ${e.desc} ${e.group}`.toLowerCase().includes(q)) && (!favOnly || fav.has(`effect:${e.id}`)))), [tab, cat, q, favOnly, fav]);
  const stock = useMemo(() => (tab !== 'stock' ? [] : STOCK.filter((s) => (cat === 'all' || s.pack === cat) && (!q || s.search.includes(q)) && (!favOnly || fav.has(s.id)))), [tab, cat, q, favOnly, fav]);
  const myTitles = tab === 'titles' && (cat === 'all' || cat === 'mine') && !favOnly ? lib.presets.filter((p) => p.kind === 'title' && (!q || p.name.toLowerCase().includes(q))) : [];
  const myStacks = tab === 'effects' && cat !== 'single' && !favOnly ? lib.presets.filter((p) => p.kind === 'finish' && (!q || p.name.toLowerCase().includes(q))) : [];

  const total = transitions.length + titles.length + looks.length + stacks.length + singles.length + stock.length + myTitles.length + myStacks.length;
  const fx = shot?.fx;
  const fav$ = (id: string, kind: Parameters<CinemaLibraryApi['toggleFavorite']>[1]) => ({ fav: fav.has(id), onFav: () => lib.toggleFavorite(id, kind) });

  return (
    <div className="fixed inset-0 z-40 flex animate-fade items-end justify-center bg-black/55 backdrop-blur-sm sm:items-center sm:p-6" onClick={(e) => e.target === e.currentTarget && onClose()} role="dialog" aria-label="Motion graphics library">
      <div className="hairline flex h-[92vh] w-full max-w-6xl animate-pop flex-col overflow-hidden rounded-t-2xl border bg-bg shadow-2xl sm:h-[86vh] sm:rounded-2xl">
        <header className="hairline border-b px-4 pt-3 sm:px-5">
          <div className="flex items-center gap-3">
            <div className="min-w-0">
              <p className="font-display text-lg font-medium tracking-tight text-ink">Library</p>
              <p className="font-mono text-[10px] text-faint">{fmt(TABS.reduce((s, t) => s + t.count, 0))} resources, all rendered live in your browser</p>
            </div>
            <div className="relative ml-auto w-full max-w-xs">
              <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Search ${TABS.find((t) => t.id === tab)?.label.toLowerCase()}`} className="field w-full !pl-8 !font-sans !text-xs" aria-label="Search library" autoFocus />
            </div>
            <button onClick={() => setFavOnly((v) => !v)} className={`btn-ghost !p-1.5 ${favOnly ? '!text-[#f2b544]' : ''}`} aria-pressed={favOnly} title="Show favorites only">
              <Star size={15} fill={favOnly ? 'currentColor' : 'none'} />
            </button>
            <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close library">
              <X size={16} />
            </button>
          </div>
          <div className="-mb-px mt-3 flex gap-1 overflow-x-auto" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                className={`flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-[13px] transition-colors duration-[120ms] ${tab === t.id ? 'border-accent text-ink' : 'border-transparent text-dim hover:text-ink'}`}
              >
                <t.icon size={14} />
                {t.label}
                <span className="font-mono text-[10px] text-faint">{fmt(t.count)}</span>
              </button>
            ))}
          </div>
        </header>

        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <aside className="hairline shrink-0 border-b p-3 lg:w-56 lg:overflow-y-auto lg:border-b-0 lg:border-r">
            <Side items={sideItems} value={cat} onPick={setCat} />
          </aside>

          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex flex-wrap items-center gap-2 px-4 pt-3 sm:px-5">
              <span className="font-mono text-[11px] text-faint">{fmt(total)} results</span>
              {tab === 'transitions' && (
                <select value={ease} onChange={(e) => setEase(e.target.value as EaseId | 'all')} className="field ml-auto !w-auto !py-1 !text-[11px]" aria-label="Easing">
                  <option value="all">Any easing</option>
                  {EASE_IDS.map((e) => (
                    <option key={e} value={e}>
                      {EASES[e].label}
                    </option>
                  ))}
                </select>
              )}
              {tab === 'titles' && (
                <>
                  <input value={sample} onChange={(e) => setSample(e.target.value.slice(0, 40))} className="field ml-auto !w-44 !py-1 !font-sans !text-[11px]" aria-label="Preview text" placeholder="Preview text" />
                  <select value={anim} onChange={(e) => setAnim(e.target.value as AnimId | 'all')} className="field !w-auto !py-1 !text-[11px]" aria-label="Animation">
                    <option value="all">Any animation</option>
                    {ANIMS.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                </>
              )}
              {tab === 'stock' && <span className="ml-auto text-[11px] text-faint">Generated backdrops, free to use anywhere. Stock photo search is not connected.</span>}
            </div>

            <div ref={scrollRef} className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 pb-6 pt-3 sm:px-5">
              {lib.error && (
                <p className="mb-3 flex items-start gap-2 rounded-md border border-warn/30 bg-warn/10 px-3 py-2 text-[12px] text-warn">
                  <span className="flex-1">{lib.error}</span>
                  <button onClick={lib.clearError} className="shrink-0 opacity-70 hover:opacity-100" aria-label="Dismiss">
                    <X size={12} />
                  </button>
                </p>
              )}
              {total === 0 ? (
                <div className="py-20 text-center">
                  <p className="font-display text-base text-ink">{favOnly ? 'No favorites here yet' : 'Nothing matches'}</p>
                  <p className="mt-1 text-sm text-dim">{favOnly ? 'Star any resource to keep it close.' : 'Try a different search or category.'}</p>
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
                  {myTitles.map((p) => (
                    <MyPreset key={p.id} name={p.name} onDelete={() => lib.deletePreset(p.id)}>
                      <TitleStyleCard {...presetTitleProps(p.data, sample)} name={p.name} meta="My preset" fav={false} onFav={() => undefined} onApply={() => pick({ kind: 'title-preset', data: p.data as TitleCard, name: p.name })} />
                    </MyPreset>
                  ))}
                  {myStacks.map((p) => {
                    const d = p.data as { look?: string; lookAmount?: number; effects?: EffectInstance[] };
                    return (
                      <MyPreset key={p.id} name={p.name} onDelete={() => lib.deletePreset(p.id)}>
                        <EffectsCard effects={d.effects ?? []} look={d.look} name={p.name} meta="My preset" fav={false} onFav={() => undefined} onApply={() => pick({ kind: 'stack', look: d.look ?? '', lookAmount: d.lookAmount ?? 1, effects: d.effects ?? [], name: p.name })} />
                      </MyPreset>
                    );
                  })}
                  {transitions.slice(0, limit).map((t) => (
                    <TransitionCard key={t.id} id={t.id} name={t.name} meta={t.category} applied={fx?.transition === t.id} {...fav$(t.id, 'transition')} onApply={() => pick({ kind: 'transition', id: t.id, name: t.name })} />
                  ))}
                  {titles.slice(0, limit).map((t) => (
                    <TitleStyleCard
                      key={t.id}
                      font={t.font}
                      treatment={t.treatment}
                      anim={t.anim}
                      sample={sample || 'Title'}
                      name={t.name}
                      meta={t.category}
                      applied={fx?.title?.font === t.font && fx.title.treatment === t.treatment && fx.title.anim === t.anim}
                      {...fav$(t.id, 'title')}
                      onApply={() => pick({ kind: 'title', font: t.font, treatment: t.treatment, anim: t.anim, name: t.name })}
                    />
                  ))}
                  {looks.map((l) => (
                    <LookCard key={l.id} look={l.id} name={l.name} meta={l.category} applied={fx?.look === l.id} {...fav$(`look:${l.id}`, 'look')} onApply={() => pick({ kind: 'look', id: l.id, name: l.name })} />
                  ))}
                  {stacks.map((s) => (
                    <EffectsCard key={s.id} effects={s.effects} look={s.look} name={s.name} meta={s.desc} {...fav$(`stack:${s.id}`, 'stack')} onApply={() => pick({ kind: 'stack', look: s.look, lookAmount: s.lookAmount, effects: s.effects, name: s.name })} />
                  ))}
                  {singles.map((e) => (
                    <EffectsCard key={e.id} effects={[{ id: e.id, amount: 0.65 }]} name={e.name} meta={`${e.group} · ${e.desc}`} applied={!!fx?.effects?.some((x) => x.id === e.id)} {...fav$(`effect:${e.id}`, 'stack')} onApply={() => pick({ kind: 'effect', id: e.id, name: e.name })} />
                  ))}
                  {stock.slice(0, limit).map((s) => (
                    <StockCard key={s.id} background={s.background} size={s.size} name={s.name} meta={s.pack} applied={fx?.plate === s.id} {...fav$(s.id, 'stock')} onApply={() => pick({ kind: 'stock', id: s.id, name: s.name })} />
                  ))}
                </div>
              )}
              <div ref={sentinel} className="h-1" />
            </div>

            <footer className="hairline flex flex-wrap items-center gap-3 border-t px-4 py-2.5 sm:px-5">
              {shot ? (
                <div className="flex items-center gap-1" role="radiogroup" aria-label="Apply to">
                  <span className="mr-1 text-[12px] text-dim">Apply to</span>
                  {(['shot', 'all'] as const).map((s) => (
                    <button key={s} role="radio" aria-checked={scope === s} onClick={() => setScope(s)} className={`rounded-md px-2 py-1 text-[11px] transition-colors duration-[120ms] ${scope === s ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}>
                      {s === 'shot' ? `Shot ${String(shotIndex + 1).padStart(2, '0')} · ${shot.title}` : `All ${shotCount} shots`}
                    </button>
                  ))}
                </div>
              ) : shotCount ? (
                <span className="text-[12px] text-dim">No shot selected, so picks apply to all {shotCount} shots.</span>
              ) : (
                <span className="text-[12px] text-dim">Add a shot to start applying resources.</span>
              )}
              <span className="ml-auto hidden text-[11px] text-faint sm:inline">{tab === 'transitions' ? 'Transitions play out of the shot into the next one.' : 'Hover a card to preview it.'} Undo with ⌘Z.</span>
              {toast && <span className="animate-fade rounded-md bg-ok/15 px-2 py-1 text-[11px] text-ok" role="status">{toast}</span>}
            </footer>
          </div>
        </div>
      </div>
    </div>
  );
}

function presetTitleProps(data: unknown, sample: string) {
  const d = (data ?? {}) as Partial<TitleCard>;
  const font = FONTS.some((f) => f.family === d.font) ? (d.font as string) : FONTS[0].family;
  const treatment = TREATMENTS.some((t) => t.id === d.treatment) ? (d.treatment as string) : 'clean';
  const anim = ANIMS.some((a) => a.id === d.anim) ? (d.anim as AnimId) : 'fade-up';
  return { font, treatment, anim, sample: d.text || sample || 'Title' };
}

function MyPreset({ name, onDelete, children }: { name: string; onDelete: () => void; children: ReactNode }) {
  return (
    <div className="group/p relative">
      {children}
      <button onClick={onDelete} className="absolute bottom-2 right-2 rounded p-1 text-faint opacity-0 transition-opacity duration-[120ms] hover:text-err focus:opacity-100 group-hover/p:opacity-100" aria-label={`Delete preset ${name}`}>
        <Trash2 size={12} />
      </button>
    </div>
  );
}
