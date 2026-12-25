import { memo, useEffect, useState, type CSSProperties, type ReactNode } from 'react';
import { Check, Star } from 'lucide-react';
import TitleLayer from '@/components/cinema/TitleLayer';
import { transitionFrame, type Frame } from '@/cinema/fx/transitions';
import { lookStyles, renderEffects, type EffectInstance } from '@/cinema/fx/looks';
import { getStock } from '@/cinema/fx/stock';
import { newTitle, type AnimId } from '@/cinema/fx/titles';

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** Loops 0..1 over `period` seconds (with a short hold at the end) while active. */
export function useLoop(active: boolean, period = 1.3, idle = 0.5) {
  const [t, setT] = useState(idle);
  useEffect(() => {
    if (!active || reduced()) {
      setT(idle);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const s = ((now - start) / 1000) % (period + 0.45);
      setT(Math.min(1, s / period));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [active, period, idle]);
  return t;
}

export function TransitionStage({ frame, a, b, className = '' }: { frame: Frame; a: ReactNode; b: ReactNode; className?: string }) {
  return (
    <div className={`absolute inset-0 overflow-hidden ${className}`}>
      <div className="absolute inset-0" style={{ willChange: 'transform, opacity', ...frame.a, zIndex: frame.aOnTop ? 2 : 1 }}>
        {a}
      </div>
      <div className="absolute inset-0" style={{ willChange: 'transform, opacity', ...frame.b, zIndex: frame.aOnTop ? 1 : 2 }}>
        {b}
      </div>
      {frame.over && <div className="pointer-events-none absolute inset-0" style={{ ...frame.over, zIndex: 3 }} />}
    </div>
  );
}

const DEMO_A = getStock('gradient-meshes.ember-0');
const DEMO_B = getStock('gradient-meshes.lagoon-2');
const DEMO_PLATE = getStock('skies.7-sun');

function Pane({ bg, label }: { bg?: string; label: string }) {
  return (
    <div className="absolute inset-0 flex items-center justify-center" style={{ background: bg }}>
      <span className="font-display text-2xl font-medium text-white/85 drop-shadow">{label}</span>
    </div>
  );
}

/** Silhouetted city skyline over a sunset; used to preview grades and effects. */
function DemoScene({ style }: { style?: CSSProperties }) {
  return (
    <div className="absolute inset-0" style={style}>
      <div className="absolute inset-0" style={{ background: DEMO_PLATE?.background }} />
      <svg viewBox="0 0 160 90" preserveAspectRatio="none" className="absolute inset-0 h-full w-full" aria-hidden>
        <path d="M0 90 L0 62 L10 62 L10 50 L18 50 L18 58 L26 58 L26 40 L34 40 L34 56 L44 56 L44 46 L52 46 L52 30 L58 30 L58 52 L70 52 L70 60 L80 60 L80 44 L90 44 L90 56 L100 56 L100 36 L106 36 L106 54 L118 54 L118 48 L128 48 L128 60 L140 60 L140 50 L150 50 L150 64 L160 64 L160 90 Z" fill="#07070a" />
        <path d="M60 90 Q66 70 70 72 Q74 70 80 90 Z" fill="#000" />
        <circle cx="70" cy="68" r="2.4" fill="#000" />
      </svg>
    </div>
  );
}

interface ShellProps {
  name: string;
  meta?: string;
  fav: boolean;
  applied?: boolean;
  onFav: () => void;
  onApply: () => void;
  children: (hover: boolean) => ReactNode;
}

function Shell({ name, meta, fav, applied, onFav, onApply, children }: ShellProps) {
  const [hover, setHover] = useState(false);
  return (
    <div
      className={`group relative overflow-hidden rounded-lg border bg-surface transition-[border-color,transform,box-shadow] duration-[140ms] ease-out hover:-translate-y-0.5 hover:shadow-[0_14px_30px_-20px_rgb(0_0_0/0.7)] ${applied ? 'border-accent/70' : 'hairline hover:border-line/30'}`}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
    >
      <button onClick={onApply} onFocus={() => setHover(true)} onBlur={() => setHover(false)} className="block w-full text-left" title={`Apply ${name}`}>
        <div className="relative aspect-video overflow-hidden bg-black" style={{ containerType: 'inline-size' }}>
          {children(hover)}
          {applied && (
            <span className="absolute left-1.5 top-1.5 flex items-center gap-1 rounded bg-accent px-1.5 py-0.5 font-mono text-[9px] text-white">
              <Check size={9} /> Applied
            </span>
          )}
        </div>
        <div className="px-2.5 py-2">
          <div className="truncate text-[12px] text-ink">{name}</div>
          {meta && <div className="truncate font-mono text-[10px] text-faint">{meta}</div>}
        </div>
      </button>
      <button
        onClick={onFav}
        className={`absolute right-1.5 top-1.5 rounded-md bg-black/50 p-1 backdrop-blur transition-[opacity,color] duration-[120ms] ${fav ? 'text-[#f2b544] opacity-100' : 'text-white/80 opacity-0 hover:text-white focus:opacity-100 group-hover:opacity-100'}`}
        aria-label={fav ? `Remove ${name} from favorites` : `Add ${name} to favorites`}
        aria-pressed={fav}
      >
        <Star size={12} fill={fav ? 'currentColor' : 'none'} />
      </button>
    </div>
  );
}

type Common = Omit<ShellProps, 'children'>;

function TransitionPreview({ id, hover }: { id: string; hover: boolean }) {
  const t = useLoop(hover, 1.1, 0.45);
  return <TransitionStage frame={transitionFrame(id, t)} a={<Pane bg={DEMO_A?.background} label="A" />} b={<Pane bg={DEMO_B?.background} label="B" />} />;
}
export const TransitionCard = memo(function TransitionCard({ id, ...rest }: Common & { id: string }) {
  return <Shell {...rest}>{(hover) => <TransitionPreview id={id} hover={hover} />}</Shell>;
});

function TitlePreview({ font, treatment, anim, hover, text }: { font: string; treatment: string; anim: AnimId; hover: boolean; text: string }) {
  const k = useLoop(hover, 1.2, 1);
  return (
    <>
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_30%_20%,#2a2f3a,#0a0a0c_70%)]" />
      <TitleLayer title={newTitle({ text, font, treatment, anim, size: 13 })} k={k} />
    </>
  );
}
export const TitleStyleCard = memo(function TitleStyleCard({ font, treatment, anim, sample, ...rest }: Common & { font: string; treatment: string; anim: AnimId; sample: string }) {
  return <Shell {...rest}>{(hover) => <TitlePreview font={font} treatment={treatment} anim={anim} hover={hover} text={sample} />}</Shell>;
});

export const LookCard = memo(function LookCard({ look, ...rest }: Common & { look: string }) {
  const s = lookStyles(look, 1);
  return (
    <Shell {...rest}>
      {(hover) => (
        <>
          <DemoScene style={{ filter: s.filter }} />
          {s.tint && <div className="absolute inset-0" style={s.tint} />}
          <div className="absolute inset-y-0 left-0 overflow-hidden transition-[width] duration-[260ms] ease-out" style={{ width: hover ? '50%' : '0%' }}>
            <div className="absolute inset-y-0 left-0" style={{ width: '200%' }}>
              <DemoScene />
            </div>
            <span className="absolute bottom-1 left-1.5 font-mono text-[9px] text-white/80">Before</span>
          </div>
        </>
      )}
    </Shell>
  );
});

function EffectsPreview({ effects, look, hover }: { effects: EffectInstance[]; look?: string; hover: boolean }) {
  const t = useLoop(hover, 3, 0.3);
  const s = lookStyles(look, 1);
  const r = renderEffects(effects, t * 3);
  return (
    <>
      <div className="absolute inset-0" style={{ filter: [s.filter, ...r.frame.filter].filter(Boolean).join(' ') || undefined, transform: r.frame.transform.join(' ') || undefined }}>
        <DemoScene />
      </div>
      {s.tint && <div className="absolute inset-0" style={s.tint} />}
      {r.overlays.map((o, i) => (
        <div key={i} className="absolute inset-0" style={o} />
      ))}
    </>
  );
}
export const EffectsCard = memo(function EffectsCard({ effects, look, ...rest }: Common & { effects: EffectInstance[]; look?: string }) {
  return <Shell {...rest}>{(hover) => <EffectsPreview effects={effects} look={look} hover={hover} />}</Shell>;
});

export const StockCard = memo(function StockCard({ background, size, ...rest }: Common & { background: string; size?: string }) {
  return <Shell {...rest}>{(hover) => <div className="absolute inset-0 transition-transform duration-[420ms] ease-out" style={{ background, backgroundSize: size ?? 'cover', transform: hover ? 'scale(1.08)' : 'scale(1)' }} />}</Shell>;
});
