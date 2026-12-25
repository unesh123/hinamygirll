export interface StockItem {
  id: string;
  pack: string;
  name: string;
  background: string;
  size?: string;
  search: string;
}

const PALETTES: { name: string; c: [string, string, string, string] }[] = [
  { name: 'Ember', c: ['#1a0a05', '#7a1f0c', '#ff6a2b', '#ffc46b'] },
  { name: 'Lagoon', c: ['#021a1f', '#05505c', '#14b8a6', '#a7f3d0'] },
  { name: 'Midnight', c: ['#03050d', '#0b1f4a', '#2563eb', '#93c5fd'] },
  { name: 'Rosewood', c: ['#1a0610', '#6b1030', '#e11d48', '#fecdd3'] },
  { name: 'Moss', c: ['#060f08', '#1f3d24', '#4d7c0f', '#d9f99d'] },
  { name: 'Dune', c: ['#1c120a', '#6b4423', '#d4a373', '#fefae0'] },
  { name: 'Steel', c: ['#0a0c0f', '#2a3139', '#64748b', '#e2e8f0'] },
  { name: 'Citrus', c: ['#141003', '#5c4a06', '#eab308', '#fef9c3'] },
  { name: 'Aurora', c: ['#020b10', '#064e3b', '#10b981', '#67e8f9'] },
  { name: 'Coral', c: ['#1a0c08', '#7c2d12', '#fb7185', '#fed7aa'] },
  { name: 'Ink', c: ['#000000', '#111111', '#3f3f46', '#a1a1aa'] },
  { name: 'Ice', c: ['#06121c', '#0c4a6e', '#38bdf8', '#f0f9ff'] },
  { name: 'Copper', c: ['#120805', '#5a2a12', '#b45309', '#fcd34d'] },
  { name: 'Orchard', c: ['#100806', '#7f1d1d', '#f97316', '#bef264'] },
  { name: 'Harbor', c: ['#050a12', '#1e3a5f', '#0ea5e9', '#fde68a'] },
  { name: 'Smoke', c: ['#0b0b0c', '#27272a', '#71717a', '#fafafa'] },
];

const rand = (n: number) => {
  const x = Math.sin(n * 78.233) * 43758.5453;
  return x - Math.floor(x);
};

const svg = (body: string, w = 400, h = 400) => `url("data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'>${body}</svg>`)}")`;

const item = (pack: string, id: string, name: string, background: string, size?: string): StockItem => ({ id: `${pack.toLowerCase().replace(/\s+/g, '-')}.${id}`, pack, name, background, size, search: `${pack} ${name}`.toLowerCase() });

function meshes(): StockItem[] {
  const layouts = ['Corner glow', 'Split', 'Orbit', 'Horizon'];
  return PALETTES.flatMap((p, pi) =>
    layouts.map((l, li) => {
      const [a, b, c, d] = p.c;
      const x = Math.round(rand(pi * 4 + li) * 70 + 15);
      const bg =
        li === 0
          ? `radial-gradient(ellipse at ${x}% 20%, ${c}cc, transparent 55%), radial-gradient(ellipse at 90% 90%, ${b}, transparent 60%), linear-gradient(160deg, ${a}, ${b})`
          : li === 1
            ? `linear-gradient(115deg, ${a} 0%, ${b} 45%, ${c} 46%, ${d}44 100%)`
            : li === 2
              ? `radial-gradient(circle at ${x}% 55%, ${d}aa 0, ${c}88 12%, ${b} 35%, ${a} 70%)`
              : `linear-gradient(180deg, ${a} 0%, ${b} 52%, ${c} 58%, ${d}55 62%, ${a} 100%)`;
      return item('Gradient meshes', `${p.name.toLowerCase()}-${li}`, `${p.name} ${l.toLowerCase()}`, bg);
    }),
  );
}

function skies(): StockItem[] {
  const times: [string, string, string, string][] = [
    ['Pre-dawn', '#0b1026', '#2a2f5e', '#c0748e'],
    ['Dawn', '#1d2b53', '#7e5a9b', '#ffb38a'],
    ['Sunrise', '#3a6ea5', '#f4a261', '#ffe8a3'],
    ['Morning', '#4a90d9', '#9cc9f0', '#e8f4ff'],
    ['Noon', '#1e6fd9', '#5ea8f2', '#cfe8ff'],
    ['Haze', '#9fb3c8', '#cfd8e0', '#f2efe6'],
    ['Golden hour', '#3d5a80', '#ee9b00', '#ffd97a'],
    ['Sunset', '#2b1e4f', '#d1495b', '#ffb347'],
    ['Dusk', '#141e3c', '#5c4d7d', '#e07a5f'],
    ['Blue hour', '#0a1a3a', '#1f4e8c', '#7fb0e0'],
    ['Night', '#02040a', '#0b1530', '#23365e'],
    ['Storm', '#1b1f24', '#3c4650', '#7a8794'],
  ];
  return times.flatMap(([n, top, mid, low], i) => [
    item('Skies', `${i}-clear`, n, `linear-gradient(180deg, ${top} 0%, ${mid} 55%, ${low} 100%)`),
    item('Skies', `${i}-sun`, `${n} with sun`, `radial-gradient(circle at ${30 + rand(i) * 40}% 78%, #fff8e1 0, #fff8e1 3%, ${low}cc 6%, transparent 30%), linear-gradient(180deg, ${top} 0%, ${mid} 55%, ${low} 100%)`),
  ]);
}

function bokeh(): StockItem[] {
  const dens = [
    ['Sparse', 14],
    ['Field', 28],
    ['Dense', 48],
  ] as const;
  return PALETTES.slice(0, 8).flatMap((p, pi) =>
    dens.map(([label, n], di) => {
      const circles = Array.from({ length: n }, (_, i) => {
        const s = pi * 100 + di * 10 + i;
        const r = 8 + rand(s) * 38;
        const col = rand(s + 3) > 0.5 ? p.c[2] : p.c[3];
        return `<circle cx='${(rand(s + 1) * 400).toFixed(1)}' cy='${(rand(s + 2) * 400).toFixed(1)}' r='${r.toFixed(1)}' fill='${col}' fill-opacity='${(0.12 + rand(s + 4) * 0.35).toFixed(2)}' filter='url(#b)'/>`;
      }).join('');
      const bg = svg(`<defs><filter id='b'><feGaussianBlur stdDeviation='3'/></filter></defs><rect width='400' height='400' fill='${p.c[0]}'/><rect width='400' height='400' fill='${p.c[1]}' fill-opacity='0.5'/>${circles}`);
      return item('Bokeh', `${p.name.toLowerCase()}-${di}`, `${p.name} ${label.toLowerCase()}`, bg, 'cover');
    }),
  );
}

function patterns(): StockItem[] {
  const kinds: [string, (f: string, b: string) => string, string][] = [
    ['Grid', (f, b) => `linear-gradient(${f}33 1px, transparent 1px), linear-gradient(90deg, ${f}33 1px, transparent 1px), ${b}`, '32px 32px, 32px 32px, auto'],
    ['Dots', (f, b) => `radial-gradient(${f}55 1.2px, transparent 1.6px), ${b}`, '18px 18px, auto'],
    ['Stripes', (f, b) => `repeating-linear-gradient(45deg, ${f}22 0 10px, transparent 10px 24px), ${b}`, ''],
    ['Rings', (f, b) => `repeating-radial-gradient(circle at 50% 50%, ${f}2a 0 2px, transparent 2px 22px), ${b}`, ''],
    ['Checker', (f, b) => `conic-gradient(${f}22 25%, transparent 0 50%, ${f}22 0 75%, transparent 0), ${b}`, '48px 48px, auto'],
    ['Scan', (f, b) => `repeating-linear-gradient(0deg, ${f}26 0 1px, transparent 1px 6px), ${b}`, ''],
  ];
  return kinds.flatMap(([n, fn, size]) =>
    PALETTES.slice(0, 8).map((p) => item('Patterns', `${n.toLowerCase()}-${p.name.toLowerCase()}`, `${n} ${p.name.toLowerCase()}`, fn(p.c[3], `linear-gradient(160deg, ${p.c[0]}, ${p.c[1]})`), size || undefined)),
  );
}

function textures(): StockItem[] {
  const kinds: [string, string, number][] = [
    ['Paper', 'fractalNoise', 0.8],
    ['Concrete', 'fractalNoise', 0.35],
    ['Marble', 'turbulence', 0.012],
    ['Smoke', 'fractalNoise', 0.008],
  ];
  const tints = ['#efe6d6', '#8f8a84', '#2a2d33', '#1f3a4a', '#5a2a22', '#e8e4f0'];
  return kinds.flatMap(([n, type, freq], ki) =>
    tints.map((tint, ti) =>
      item(
        'Textures',
        `${n.toLowerCase()}-${ti}`,
        `${n} ${['ivory', 'stone', 'graphite', 'slate', 'oxide', 'mist'][ti]}`,
        svg(`<filter id='t'><feTurbulence type='${type}' baseFrequency='${freq}' numOctaves='${ki === 2 ? 4 : 3}' seed='${ki * 7 + ti}'/><feColorMatrix type='saturate' values='0'/><feComponentTransfer><feFuncA type='linear' slope='${ki === 3 ? 0.9 : 0.45}'/></feComponentTransfer></filter><rect width='400' height='400' fill='${tint}'/><rect width='400' height='400' filter='url(#t)' style='mix-blend-mode:${ti < 2 || ti === 5 ? 'multiply' : 'screen'}'/>`),
        'cover',
      ),
    ),
  );
}

function light(): StockItem[] {
  const colors: [string, string][] = [
    ['Warm', '255,170,90'],
    ['Daylight', '235,245,255'],
    ['Cyan', '60,220,240'],
    ['Magenta', '255,60,170'],
    ['Amber', '255,190,40'],
    ['Red', '255,50,50'],
  ];
  const kinds: [string, (c: string) => string][] = [
    ['Spotlight', (c) => `radial-gradient(ellipse 35% 60% at 50% 10%, rgba(${c},.75), transparent 70%), #050506`],
    ['Window beams', (c) => `repeating-linear-gradient(115deg, rgba(${c},.0) 0 40px, rgba(${c},.28) 40px 70px, rgba(${c},0) 70px 120px), radial-gradient(ellipse at 20% 0%, rgba(${c},.35), transparent 70%), #060607`],
    ['Haze glow', (c) => `radial-gradient(ellipse at 50% 60%, rgba(${c},.55), rgba(${c},.1) 45%, transparent 75%), #070708`],
    ['Rim light', (c) => `radial-gradient(ellipse 30% 80% at 100% 50%, rgba(${c},.7), transparent 70%), radial-gradient(ellipse 25% 70% at 0% 50%, rgba(${c},.25), transparent 70%), #040405`],
  ];
  return kinds.flatMap(([n, fn]) => colors.map(([cn, c]) => item('Light', `${n.toLowerCase().replace(/\s+/g, '-')}-${cn.toLowerCase()}`, `${n} ${cn.toLowerCase()}`, fn(c))));
}

export const STOCK: StockItem[] = [...meshes(), ...skies(), ...bokeh(), ...patterns(), ...textures(), ...light()];
export const STOCK_PACKS = [...new Set(STOCK.map((s) => s.pack))].map((name) => ({ name, count: STOCK.filter((s) => s.pack === name).length }));
const BY_ID = new Map(STOCK.map((s) => [s.id, s]));
export const getStock = (id: string | undefined) => (id ? BY_ID.get(id) : undefined);
