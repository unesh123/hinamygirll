import { useRef } from 'react';
import { cubicBezier, EASE_PRESETS, type Bezier } from '@/motion/math';

const S = 200;
const PAD = 40;

export function CurveEditor({ value, onChange }: { value: Bezier; onChange: (b: Bezier, tag?: string) => void }) {
  const svg = useRef<SVGSVGElement>(null);
  const [x1, y1, x2, y2] = value;
  const toPx = (x: number, y: number) => [PAD + x * S, PAD + (1 - y) * S];
  const f = cubicBezier(value);
  const path = Array.from({ length: 61 }, (_, i) => {
    const x = i / 60;
    const [px, py] = toPx(x, f(x));
    return `${i ? 'L' : 'M'}${px.toFixed(1)},${py.toFixed(1)}`;
  }).join(' ');
  const vel = Array.from({ length: 41 }, (_, i) => {
    const x = i / 40;
    const d = (f(Math.min(1, x + 0.01)) - f(Math.max(0, x - 0.01))) / 0.02;
    return [x, d] as const;
  });
  const maxV = Math.max(1, ...vel.map((v) => Math.abs(v[1])));

  const drag = (which: 1 | 2) => (e: React.PointerEvent) => {
    e.preventDefault();
    const rect = svg.current!.getBoundingClientRect();
    const scale = (S + PAD * 2) / rect.width;
    const move = (ev: PointerEvent) => {
      const x = Math.min(1, Math.max(0, ((ev.clientX - rect.left) * scale - PAD) / S));
      const y = Math.min(2, Math.max(-1, 1 - ((ev.clientY - rect.top) * scale - PAD) / S));
      const r = (n: number) => Math.round(n * 100) / 100;
      onChange(which === 1 ? [r(x), r(y), x2, y2] : [x1, y1, r(x), r(y)], 'curve');
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const [h1x, h1y] = toPx(x1, y1);
  const [h2x, h2y] = toPx(x2, y2);
  const [ax, ay] = toPx(0, 0);
  const [bx, by] = toPx(1, 1);

  return (
    <div>
      <svg ref={svg} viewBox={`0 0 ${S + PAD * 2} ${S + PAD * 2}`} className="hairline w-full touch-none overflow-visible rounded-lg border bg-bg" aria-label="Bezier easing editor">
        {[0.25, 0.5, 0.75].map((g) => (
          <g key={g} stroke="rgb(var(--line) / 0.06)">
            <line x1={PAD + g * S} x2={PAD + g * S} y1={PAD} y2={PAD + S} />
            <line y1={PAD + g * S} y2={PAD + g * S} x1={PAD} x2={PAD + S} />
          </g>
        ))}
        <rect x={PAD} y={PAD} width={S} height={S} fill="none" stroke="rgb(var(--line) / 0.12)" />
        <polyline
          fill="none"
          stroke="rgb(var(--violet) / 0.5)"
          strokeWidth={1}
          strokeDasharray="2 3"
          points={vel.map(([x, d]) => `${PAD + x * S},${PAD + S - (Math.abs(d) / maxV) * S}`).join(' ')}
        />
        <line x1={ax} y1={ay} x2={h1x} y2={h1y} stroke="rgb(var(--accent) / 0.6)" />
        <line x1={bx} y1={by} x2={h2x} y2={h2y} stroke="rgb(var(--cyan) / 0.6)" />
        <path d={path} fill="none" stroke="rgb(var(--ink))" strokeWidth={2} />
        <circle cx={h1x} cy={h1y} r={7} fill="rgb(var(--accent))" className="cursor-grab" onPointerDown={drag(1)} />
        <circle cx={h2x} cy={h2y} r={7} fill="rgb(var(--cyan))" className="cursor-grab" onPointerDown={drag(2)} />
        <text x={PAD} y={PAD + S + 18} fontSize="10" className="fill-faint font-mono">time →</text>
        <text x={PAD + S} y={PAD - 10} fontSize="10" textAnchor="end" className="fill-faint font-mono">velocity · dashed</text>
      </svg>
      <div className="mt-2 grid grid-cols-4 gap-1">
        {value.map((n, i) => (
          <input
            key={i}
            type="number"
            step={0.01}
            value={n}
            aria-label={['x1', 'y1', 'x2', 'y2'][i]}
            onChange={(e) => {
              const v = [...value] as Bezier;
              v[i] = i % 2 === 0 ? Math.min(1, Math.max(0, Number(e.target.value))) : Number(e.target.value);
              onChange(v, 'curve-num');
            }}
            className="field text-center"
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        {EASE_PRESETS.map((p) => (
          <button
            key={p.name}
            onClick={() => onChange(p.v)}
            className={`rounded px-2 py-0.5 font-mono text-[10px] transition-colors duration-[120ms] ${p.v.join() === value.join() ? 'bg-accent/15 text-accent' : 'bg-line/[0.05] text-dim hover:text-ink'}`}
          >
            {p.name}
          </button>
        ))}
      </div>
    </div>
  );
}

export function FunctionPlot({ fn, label, xMax = 2 }: { fn: (t: number) => number; label: string; xMax?: number }) {
  const W = 260, H = 90;
  const pts = Array.from({ length: 121 }, (_, i) => [(i / 120) * xMax, fn((i / 120) * xMax)] as const);
  const lo = Math.min(0, ...pts.map((p) => p[1]));
  const hi = Math.max(1, ...pts.map((p) => p[1]));
  const y = (v: number) => H - 6 - ((v - lo) / (hi - lo || 1)) * (H - 12);
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} className="hairline w-full rounded-md border bg-bg">
        <line x1={0} x2={W} y1={y(1)} y2={y(1)} stroke="rgb(var(--line) / 0.12)" strokeDasharray="3 3" />
        <line x1={0} x2={W} y1={y(0)} y2={y(0)} stroke="rgb(var(--line) / 0.08)" />
        <polyline fill="none" stroke="rgb(var(--accent))" strokeWidth={1.5} points={pts.map(([t, v]) => `${(t / xMax) * W},${y(v)}`).join(' ')} />
      </svg>
      <figcaption className="mt-1 font-mono text-[10px] text-faint">{label}</figcaption>
    </figure>
  );
}
