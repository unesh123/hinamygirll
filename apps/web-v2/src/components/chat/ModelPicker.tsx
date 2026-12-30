import { useEffect, useMemo, useRef, useState } from 'react';
import { Brain, Check, ChevronDown, Eye, Lock, Search, Wrench } from 'lucide-react';
import type { ModelInfo, ProviderStatus } from '@/lib/agent';

const ctx = (n: number | null) => (n == null ? '' : n >= 1_000_000 ? `${Math.round(n / 100_000) / 10}M` : `${Math.round(n / 1000)}K`);
const price = (m: ModelInfo) => (m.tier === 'free' ? 'Free' : m.price.output != null ? `$${m.price.input ?? 0}/$${m.price.output} per 1M` : m.tier);

function Row({ m, active, recommended, onPick }: { m: ModelInfo; active: boolean; recommended: boolean; onPick: () => void }) {
  return (
    <button
      role="option"
      aria-selected={active}
      disabled={!m.usable}
      onClick={onPick}
      title={m.usable ? m.id : (m.reason ?? 'Not available on your active HINA backend provider')}
      className={`group flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors duration-[100ms] enabled:hover:bg-line/[0.07] disabled:cursor-not-allowed disabled:opacity-45 ${active ? 'bg-accent/[0.08]' : ''}`}
    >
      <span className="mt-0.5 w-3.5 shrink-0">{active ? <Check size={13} className="text-accent" /> : !m.usable ? <Lock size={12} className="text-faint" /> : null}</span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5">
          <span className={`truncate text-[13px] ${active ? 'text-accent' : 'text-ink'}`}>{m.name}</span>
          {m.lite && <span className="shrink-0 rounded bg-warn/10 px-1 text-[10px] font-medium text-warn">Lite</span>}
          {recommended && <span className="shrink-0 rounded bg-accent/10 px-1 text-[10px] font-medium text-accent">Default</span>}
        </span>
        <span className="block truncate font-mono text-[10px] text-faint">{m.id}</span>
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <span className={`rounded px-1.5 py-px font-mono text-[9px] uppercase ${m.tier === 'free' ? 'bg-ok/10 text-ok' : m.tier === 'premium' ? 'bg-warn/10 text-warn' : 'bg-line/[0.07] text-dim'}`}>{m.tier}</span>
        <span className="flex items-center gap-1 text-faint">
          {m.reasoning && <Brain size={11} aria-label="Reasoning" />}
          {m.vision && <Eye size={11} aria-label="Vision" />}
          {m.tools && <Wrench size={11} aria-label="Tools" />}
          {m.context != null && <span className="font-mono text-[9px]">{ctx(m.context)}</span>}
        </span>
      </span>
    </button>
  );
}

const isFrontierModel = (m: ModelInfo): boolean => {
  const s = `${m.id} ${m.name}`.toLowerCase();
  // Exclude small/budget tiers from default Frontier view
  if (/(?:^|[-_/.\s])(?:mini|nano|lite|8b|7b|3b|12b|14b|20b|27b)(?:$|[-_/.\s])/.test(s)) return false;
  return /(gpt-6|gpt-5|o3|o4|claude|opus|sonnet|gemini-4|gemini-2\.5-pro|deepseek-v4|deepseek-r1|deepseek-v3|sea-lion|397b|405b|llama-4|glm-5|grok|kimi|qwen3)/i.test(s);
};

export default function ModelPicker({ provider, model, setModel }: { provider: ProviderStatus; model: string; setModel: (m: string) => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [freeOnly, setFreeOnly] = useState(false);
  const [frontierOnly, setFrontierOnly] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  const readyModels = useMemo(() => provider.models.filter((m) => m.usable), [provider.models]);
  const frontierModels = useMemo(() => readyModels.filter(isFrontierModel), [readyModels]);
  const visiblePool = useMemo(() => (frontierOnly && frontierModels.length > 0 ? frontierModels : readyModels), [frontierOnly, frontierModels, readyModels]);
  const current = readyModels.find((m) => m.id === model);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    window.addEventListener('mousedown', close);
    window.addEventListener('keydown', esc);
    return () => {
      window.removeEventListener('mousedown', close);
      window.removeEventListener('keydown', esc);
    };
  }, [open]);

  const groups = useMemo(() => {
    const term = q.trim().toLowerCase();
    const list = (term ? readyModels : visiblePool).filter((m) => (!freeOnly || m.tier === 'free') && (!term || `${m.name} ${m.id} ${m.vendor}`.toLowerCase().includes(term)));
    const map = new Map<string, ModelInfo[]>();
    for (const m of list) map.set('HINA Cloud', [...(map.get('HINA Cloud') ?? []), m]);
    return [...map.entries()];
  }, [readyModels, visiblePool, q, freeOnly]);

  if (!readyModels.length) {
    return (
      <span className="max-w-[38vw] truncate px-2 font-mono text-xs text-faint sm:max-w-[220px]">
        {provider.state === 'checking'
          ? 'Checking models…'
          : provider.state === 'key_rejected'
            ? 'Primary unavailable'
            : provider.state === 'unverified'
              ? `${provider.defaultModel ?? 'gpt-6.2-sol'} (unverified)`
              : 'No ready models'}
      </span>
    );
  }

  const rec = readyModels.find((m) => m.id === provider.defaultModel);
  const pick = (id: string) => {
    setModel(id);
    setOpen(false);
    setQ('');
  };

  return (
    <div className="relative min-w-0 max-w-[180px] shrink" ref={box}>
      <button className="btn-ghost flex w-full max-w-full items-center gap-1 overflow-hidden !px-2 text-xs" onClick={() => setOpen((o) => !o)} aria-haspopup="listbox" aria-expanded={open} title={model}>
        <span className="min-w-0 flex-1 truncate text-left">{current?.name ?? model}</span>
        <ChevronDown size={12} className={`shrink-0 transition-transform duration-150 ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="hairline absolute bottom-full left-0 z-50 mb-2 flex max-h-[min(360px,48vh)] w-[min(380px,calc(100vw-48px))] animate-pop flex-col overflow-hidden rounded-xl border bg-raised shadow-2xl">
          <div className="hairline flex items-center gap-2 border-b px-3 py-2">
            <Search size={13} className="shrink-0 text-faint" />
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${provider.models.length} models`} className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-faint" aria-label="Search models" />
            <button onClick={() => setFrontierOnly((v) => !v)} aria-pressed={frontierOnly} className={`rounded-md px-2 py-0.5 font-mono text-[10px] uppercase transition-colors duration-[120ms] ${frontierOnly ? 'bg-accent/15 text-accent' : 'text-faint hover:text-dim'}`} title="Show flagship frontier models only">
              Frontier
            </button>
            <button onClick={() => setFreeOnly((v) => !v)} aria-pressed={freeOnly} className={`rounded-md px-2 py-0.5 font-mono text-[10px] uppercase transition-colors duration-[120ms] ${freeOnly ? 'bg-ok/15 text-ok' : 'text-faint hover:text-dim'}`}>
              Free
            </button>
          </div>
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto p-1" role="listbox">
            {rec && !q && !freeOnly && (
              <div className="mb-1">
                <p className="label-mono px-2.5 pb-1 pt-2">Recommended for HINA</p>
                <Row m={rec} active={rec.id === model} recommended onPick={() => pick(rec.id)} />
              </div>
            )}
            {groups.map(([vendor, ms]) => (
              <div key={vendor} className="mb-1">
                <p className="label-mono px-2.5 pb-1 pt-2">{vendor}</p>
                {ms.map((m) => (
                  <Row key={m.id} m={m} active={m.id === model} recommended={m.id === provider.defaultModel} onPick={() => pick(m.id)} />
                ))}
              </div>
            ))}
            {!groups.length && <p className="px-3 py-6 text-center text-xs text-faint">No models match</p>}
          </div>
          {current && (
            <div className="hairline border-t px-3 py-2 font-mono text-[10px] text-faint">
              {price(current)} · {ctx(current.context)} context{current.maxOutput ? ` · ${ctx(current.maxOutput)} out` : ''}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
