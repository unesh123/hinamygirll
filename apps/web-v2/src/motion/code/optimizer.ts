/**
 * Deterministic Pattern-Search Numeric Optimizer (`optimizer.ts`).
 * Tunes `P('key', default, min, max)` values in `render(k, t, s)` against
 * deterministic QA metrics (no ML deps, fully cached, zero randomness).
 */

export interface Param {
  key: string;
  value: number;
  min: number;
  max: number;
  step: number;
  minStep: number;
}

const P_RE = /P\(\s*'([^']+)'\s*,\s*(-?\d*\.?\d+)\s*,\s*(-?\d*\.?\d+)\s*,\s*(-?\d*\.?\d+)\s*\)/g;
const r4 = (x: number) => Math.round(x * 1e4) / 1e4;
const clampN = (x: number, a: number, b: number) => Math.min(b, Math.max(a, x));

export function discoverParams(src: string): Param[] {
  const m = new Map<string, Param>();
  for (const x of src.matchAll(P_RE)) {
    const [, key, d, lo, hi] = x;
    const min = +lo;
    const max = +hi;
    if (!m.has(key) && max > min) {
      m.set(key, { key, value: +d, min, max, step: (max - min) / 8, minStep: (max - min) / 128 });
    }
  }
  return [...m.values()].sort((a, b) => a.key.localeCompare(b.key));
}

export const bakeParams = (src: string, v: Record<string, number>) =>
  src.replace(P_RE, (all, k, _d, lo, hi) => (k in v ? `P('${k}', ${r4(v[k])}, ${lo}, ${hi})` : all));

export const qaObjective = (r: { overall: number; categories: Record<string, number> }) =>
  r.overall - 2 * Object.values(r.categories).reduce((s, c) => s + Math.max(0, 7 - c), 0);

export async function optimizeParams(o: {
  src: string;
  evaluate: (vals: Record<string, number>, times: number[]) => Promise<{ overall: number; pass: boolean; categories: Record<string, number> }>;
  times: number[];
  shots: { id: string; start: number; end: number }[];
  budget?: number;
}) {
  const params = discoverParams(o.src);
  const values: Record<string, number> = Object.fromEntries(params.map(p => [p.key, p.value]));
  const cache = new Map<string, { overall: number; pass: boolean; categories: Record<string, number> }>();
  let evals = 0;
  const budget = o.budget ?? 80;

  const evalAt = async (vals: Record<string, number>, ts: number[]) => {
    const key = JSON.stringify([Object.keys(vals).sort().map(k => [k, r4(vals[k])]), ts]);
    if (cache.has(key)) return cache.get(key)!;
    evals++;
    const r = await o.evaluate({ ...vals }, ts);
    cache.set(key, r);
    return r;
  };
  const shotTimes = (sid: string) => {
    const sh = o.shots.find(s => s.id === sid);
    return sh ? o.times.filter(t => t >= sh.start && t < sh.end) : o.times;
  };

  const before = await evalAt(values, o.times);
  const groups = new Map<string, Param[]>();
  for (const p of params) {
    const g = p.key.split('.')[0];
    groups.set(g, [...(groups.get(g) ?? []), p]);
  }

  for (const [gid, ps] of [...groups.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    const ts = gid === 'G' ? o.times : shotTimes(gid);
    if (!ts.length) continue;
    let bestJ = qaObjective(await evalAt(values, ts));
    const step: Record<string, number> = Object.fromEntries(ps.map(p => [p.key, p.step]));
    while (evals < budget) {
      let improved = false;
      for (const p of ps) {
        for (const dir of [1, -1]) {
          if (evals >= budget) break;
          const v = r4(clampN(values[p.key] + dir * step[p.key], p.min, p.max));
          if (v === values[p.key]) continue;
          const j = qaObjective(await evalAt({ ...values, [p.key]: v }, ts));
          if (j > bestJ + 1e-6) {
            values[p.key] = v;
            bestJ = j;
            improved = true;
            break;
          }
        }
      }
      if (!improved) {
        let alive = false;
        for (const p of ps) {
          step[p.key] /= 2;
          if (step[p.key] >= p.minStep) alive = true;
        }
        if (!alive) break;
      }
    }
  }

  const after = await evalAt(values, o.times);
  const regress = Object.keys(before.categories).some(k => after.categories[k] < before.categories[k] - 0.3);
  const accept = qaObjective(after) > qaObjective(before) + 1e-6 && !regress;
  const final = accept ? after : before;
  return {
    src: accept ? bakeParams(o.src, values) : o.src,
    before: before.overall,
    after: final.overall,
    pass: final.pass,
    report: final,
    evals,
    values: accept ? values : null,
  };
}
