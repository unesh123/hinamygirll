import { useState } from 'react';

interface Series {
  name: string;
  values: number[];
}
interface ChartSpec {
  type: 'bar' | 'line';
  title?: string;
  labels: string[];
  series: Series[];
}

const COLORS = ['rgb(var(--accent))', 'rgb(var(--cyan))', 'rgb(var(--violet))', 'rgb(var(--ok))'];

export function parseChart(src: string): ChartSpec | null {
  try {
    const j = JSON.parse(src);
    if (!Array.isArray(j?.labels) || !Array.isArray(j?.series)) return null;
    const series = j.series.filter((s: Series) => Array.isArray(s?.values)).slice(0, 4);
    if (!series.length) return null;
    return { type: j.type === 'line' ? 'line' : 'bar', title: typeof j.title === 'string' ? j.title : undefined, labels: j.labels.map(String), series };
  } catch {
    return null;
  }
}

export default function Chart({ spec }: { spec: ChartSpec }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 560;
  const H = 220;
  const P = 28;
  const max = Math.max(1, ...spec.series.flatMap((s) => s.values.map(Number)));
  const n = spec.labels.length;
  const step = (W - P * 2) / Math.max(1, n);
  const y = (v: number) => H - P - (v / max) * (H - P * 2);

  return (
    <figure className="hairline my-3 rounded-lg border p-4">
      <div className="mb-2 flex items-center justify-between">
        <figcaption className="font-display text-sm font-medium">{spec.title ?? 'Chart'}</figcaption>
        <div className="flex gap-3">
          {spec.series.map((s, i) => (
            <span key={s.name} className="flex items-center gap-1.5 font-mono text-micro text-dim">
              <span className="h-2 w-2 rounded-full" style={{ background: COLORS[i] }} />
              {s.name}
            </span>
          ))}
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" onMouseLeave={() => setHover(null)}>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => (
          <g key={f}>
            <line x1={P} x2={W - P} y1={y(max * f)} y2={y(max * f)} stroke="rgb(var(--line) / 0.08)" />
            <text x={P - 6} y={y(max * f) + 3} textAnchor="end" className="fill-faint font-mono" fontSize="9">
              {Math.round(max * f)}
            </text>
          </g>
        ))}
        {spec.labels.map((l, i) => (
          <g key={l + i} onMouseEnter={() => setHover(i)}>
            <rect x={P + i * step} y={P} width={step} height={H - P * 2} fill={hover === i ? 'rgb(var(--line) / 0.04)' : 'transparent'} />
            <text x={P + i * step + step / 2} y={H - 10} textAnchor="middle" className="fill-faint font-mono" fontSize="9">
              {l.slice(0, 10)}
            </text>
          </g>
        ))}
        {spec.type === 'bar'
          ? spec.series.map((s, si) => {
              const bw = (step * 0.7) / spec.series.length;
              return s.values.slice(0, n).map((v, i) => (
                <rect
                  key={`${si}-${i}`}
                  x={P + i * step + step * 0.15 + si * bw}
                  y={y(Number(v))}
                  width={bw - 2}
                  height={H - P - y(Number(v))}
                  rx={2}
                  fill={COLORS[si]}
                  opacity={hover == null || hover === i ? 1 : 0.4}
                  className="pointer-events-none transition-opacity duration-[120ms]"
                />
              ));
            })
          : spec.series.map((s, si) => (
              <polyline
                key={si}
                fill="none"
                stroke={COLORS[si]}
                strokeWidth={1.75}
                className="pointer-events-none"
                points={s.values.slice(0, n).map((v, i) => `${P + i * step + step / 2},${y(Number(v))}`).join(' ')}
              />
            ))}
        {hover != null && (
          <g className="pointer-events-none">
            <rect x={Math.min(P + hover * step + step / 2 + 8, W - 130)} y={P} width={120} height={14 + spec.series.length * 14} rx={4} fill="rgb(var(--raised))" />
            {spec.series.map((s, si) => (
              <text key={si} x={Math.min(P + hover * step + step / 2 + 16, W - 122)} y={P + 16 + si * 14} fontSize="10" className="fill-ink font-mono">
                {s.name}: {s.values[hover] ?? '—'}
              </text>
            ))}
          </g>
        )}
      </svg>
    </figure>
  );
}
