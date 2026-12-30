import { uid } from '@/lib/types';

export interface BuildFile {
  path: string;
  content: string;
}

export interface BuildProject {
  id: string;
  name: string;
  files: BuildFile[];
  updatedAt: number;
}

export type Lang = 'html' | 'css' | 'js';

export const ENTRY = 'index.html';
export const VALID_PATH = /^[A-Za-z0-9_-][\w.-]{0,40}\.(html|css|js)$/;
const MAX_FILES = 16;
const MAX_FILE_BYTES = 200_000;

export const langOf = (path: string): Lang => (path.endsWith('.css') ? 'css' : path.endsWith('.js') ? 'js' : 'html');

const page = (title: string, body: string) => `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${title}</title>
  <link rel="stylesheet" href="style.css" />
</head>
<body>
${body}
  <script src="script.js"></script>
</body>
</html>
`;

export interface Template {
  id: string;
  name: string;
  description: string;
  files: BuildFile[];
}

export const TEMPLATES: Template[] = [
  {
    id: 'blank',
    name: 'Blank page',
    description: 'HTML, CSS and JavaScript, wired together.',
    files: [
      { path: 'index.html', content: page('Untitled', '  <main>\n    <h1>Hello, world</h1>\n    <p>Start editing to see changes live.</p>\n  </main>\n') },
      { path: 'style.css', content: 'body {\n  margin: 0;\n  min-height: 100vh;\n  display: grid;\n  place-items: center;\n  font-family: system-ui, sans-serif;\n  background: #0b0d10;\n  color: #e8eaed;\n}\n\nh1 {\n  font-size: 48px;\n  letter-spacing: -0.02em;\n  margin: 0 0 8px;\n}\n\np {\n  color: #9aa3ad;\n}\n' },
      { path: 'script.js', content: "console.log('Page ready');\n" },
    ],
  },
  {
    id: 'landing',
    name: 'Product landing',
    description: 'Hero, feature grid and an email sign-up with validation.',
    files: [
      {
        path: 'index.html',
        content: page(
          'Northwind',
          `  <header class="nav">
    <strong>Northwind</strong>
    <nav><a href="#features">Features</a><a href="#join">Join</a></nav>
  </header>
  <section class="hero">
    <p class="eyebrow">Now in early access</p>
    <h1>Plan less.<br />Ship more.</h1>
    <p class="lede">A calm workspace for small teams who would rather build than hold meetings.</p>
    <a class="cta" href="#join">Request access</a>
  </section>
  <section id="features" class="grid">
    <article><h3>Focus mode</h3><p>One task on screen, everything else quietly waits.</p></article>
    <article><h3>Async standups</h3><p>Two lines a day, read in thirty seconds.</p></article>
    <article><h3>Honest roadmaps</h3><p>Dates come from velocity, not optimism.</p></article>
  </section>
  <section id="join" class="join">
    <h2>Get early access</h2>
    <form id="form">
      <input id="email" type="email" placeholder="you@company.com" required />
      <button type="submit">Join</button>
    </form>
    <p id="msg" role="status"></p>
  </section>
`,
        ),
      },
      {
        path: 'style.css',
        content: `* { box-sizing: border-box; }
body { margin: 0; font-family: system-ui, sans-serif; background: #f7f7f5; color: #16181d; line-height: 1.5; }
.nav { display: flex; justify-content: space-between; align-items: center; padding: 20px 6vw; }
.nav a { margin-left: 24px; color: #4a5160; text-decoration: none; }
.nav a:hover { color: #0a66ff; }
.hero { padding: 12vh 6vw 10vh; max-width: 880px; }
.eyebrow { font: 600 12px/1 ui-monospace, monospace; text-transform: uppercase; letter-spacing: 0.12em; color: #0a66ff; }
h1 { font-size: clamp(44px, 8vw, 88px); line-height: 1.02; letter-spacing: -0.035em; margin: 16px 0; }
.lede { font-size: 20px; color: #4a5160; max-width: 520px; }
.cta { display: inline-block; margin-top: 24px; padding: 14px 22px; border-radius: 10px; background: #16181d; color: #fff; text-decoration: none; transition: transform .15s; }
.cta:hover { transform: translateY(-2px); }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; padding: 0 6vw 10vh; }
.grid article { background: #fff; border: 1px solid #e6e6e1; border-radius: 14px; padding: 24px; }
.grid h3 { margin: 0 0 8px; }
.grid p { margin: 0; color: #4a5160; }
.join { padding: 8vh 6vw 14vh; background: #16181d; color: #fff; }
form { display: flex; gap: 8px; max-width: 440px; margin-top: 16px; }
input { flex: 1; padding: 12px 14px; border-radius: 10px; border: 1px solid #333; background: #0f1115; color: #fff; }
button { padding: 12px 18px; border: 0; border-radius: 10px; background: #0a66ff; color: #fff; cursor: pointer; }
#msg { min-height: 24px; color: #7fd3a8; }
`,
      },
      {
        path: 'script.js',
        content: `const form = document.getElementById('form');
const msg = document.getElementById('msg');

form.addEventListener('submit', (e) => {
  e.preventDefault();
  const email = document.getElementById('email').value.trim();
  msg.textContent = 'Thanks! We will write to ' + email + ' soon.';
  console.log('Sign-up captured locally (no server):', email);
  form.reset();
});
`,
      },
    ],
  },
  {
    id: 'generative',
    name: 'Generative canvas',
    description: 'A full-screen particle flow field that reacts to the pointer.',
    files: [
      { path: 'index.html', content: page('Flow field', '  <canvas id="c"></canvas>\n  <p class="hint">Move the pointer</p>\n') },
      { path: 'style.css', content: 'html, body { margin: 0; height: 100%; background: #05070a; overflow: hidden; }\ncanvas { display: block; width: 100%; height: 100%; }\n.hint { position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%); margin: 0; font: 12px ui-monospace, monospace; color: #5b6573; letter-spacing: 0.1em; text-transform: uppercase; }\n' },
      {
        path: 'script.js',
        content: `const c = document.getElementById('c');
const ctx = c.getContext('2d');
let w, h;
const mouse = { x: -1e4, y: -1e4 };
const resize = () => { w = c.width = innerWidth * devicePixelRatio; h = c.height = innerHeight * devicePixelRatio; };
addEventListener('resize', resize);
addEventListener('pointermove', (e) => { mouse.x = e.clientX * devicePixelRatio; mouse.y = e.clientY * devicePixelRatio; });
resize();

const N = 1400;
const ps = Array.from({ length: N }, () => ({ x: Math.random() * w, y: Math.random() * h, life: Math.random() * 200 }));

function field(x, y, t) {
  return Math.sin(x * 0.0021 + t) * 2.2 + Math.cos(y * 0.0017 - t * 0.7) * 2.2;
}

function frame(ms) {
  const t = ms * 0.0002;
  ctx.fillStyle = 'rgba(5,7,10,0.08)';
  ctx.fillRect(0, 0, w, h);
  for (const p of ps) {
    const a = field(p.x, p.y, t);
    let vx = Math.cos(a) * 1.6, vy = Math.sin(a) * 1.6;
    const dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
    if (d2 < 40000) { vx += dx / Math.sqrt(d2 + 1) * 3; vy += dy / Math.sqrt(d2 + 1) * 3; }
    p.x += vx; p.y += vy; p.life--;
    if (p.life < 0 || p.x < 0 || p.x > w || p.y < 0 || p.y > h) { p.x = Math.random() * w; p.y = Math.random() * h; p.life = 120 + Math.random() * 160; }
    ctx.fillStyle = \`hsl(\${195 + (p.x / w) * 40}, 90%, \${55 + (p.y / h) * 20}%)\`;
    ctx.fillRect(p.x, p.y, 1.6 * devicePixelRatio, 1.6 * devicePixelRatio);
  }
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
console.log(N + ' particles running');
`,
      },
    ],
  },
];

export function newProject(templateId = 'blank', name?: string): BuildProject {
  const t = TEMPLATES.find((x) => x.id === templateId) ?? TEMPLATES[0];
  return { id: uid(), name: name ?? t.name, files: t.files.map((f) => ({ ...f })), updatedAt: Date.now() };
}

export function projectFromHtml(html: string, name: string): BuildProject {
  return { id: uid(), name, files: [{ path: ENTRY, content: html }], updatedAt: Date.now() };
}

const CONSOLE_BRIDGE = `<script>(function(){function f(v){if(v instanceof Error)return v.name+': '+v.message;if(v&&typeof v==='object'){try{return JSON.stringify(v)}catch(e){return String(v)}}return String(v)}
function s(l,a){try{parent.postMessage({__hina:1,level:l,text:Array.prototype.map.call(a,f).join(' ')},'*')}catch(e){}}
['log','info','warn','error','debug'].forEach(function(l){var o=console[l];console[l]=function(){s(l,arguments);if(o)o.apply(console,arguments)}});
addEventListener('error',function(e){s('error',[e.message+(e.lineno?' (line '+e.lineno+')':'')])});
addEventListener('unhandledrejection',function(e){s('error',['Unhandled promise rejection: '+f(e.reason)])});})();</script>`;

const neutralise = (code: string, tag: string) => code.replace(new RegExp(`</${tag}`, 'gi'), `<\\/${tag}`);
const local = (ref: string) => ref.replace(/^\.\//, '');

/** Inlines local stylesheets and scripts into the entry page so it runs as one sandboxed document. */
export function bundle(files: BuildFile[], withConsole: boolean): string {
  const byPath = new Map(files.map((f) => [f.path, f.content]));
  let html = byPath.get(ENTRY) ?? '';
  html = html.replace(/<link\b[^>]*>/gi, (tag) => {
    if (!/rel=["']?stylesheet/i.test(tag)) return tag;
    const href = tag.match(/href=["']([^"']+)["']/i)?.[1];
    const css = href != null ? byPath.get(local(href)) : undefined;
    return css == null ? tag : `<style>\n${neutralise(css, 'style')}\n</style>`;
  });
  html = html.replace(/<script\b([^>]*?)\bsrc=["']([^"']+)["']([^>]*)>\s*<\/script>/gi, (tag, a: string, src: string, b: string) => {
    const js = byPath.get(local(src));
    return js == null ? tag : `<script${`${a}${b}`.replace(/\s+$/, '')}>\n${neutralise(js, 'script')}\n</script>`;
  });
  if (!withConsole) return html;
  return /<head[^>]*>/i.test(html) ? html.replace(/<head[^>]*>/i, (m) => `${m}\n${CONSOLE_BRIDGE}`) : CONSOLE_BRIDGE + html;
}

/** Validates an AI edit and merges it into the project's files. Throws when nothing usable came back. */
export function applyAiFiles(files: BuildFile[], raw: unknown): { files: BuildFile[]; summary: string; changed: string[] } {
  const r = (raw ?? {}) as { files?: unknown; summary?: unknown };
  if (!Array.isArray(r.files)) throw new Error('HINA did not return any files.');
  const incoming = r.files
    .filter((f): f is BuildFile => !!f && typeof f.path === 'string' && typeof f.content === 'string')
    .map((f) => ({ path: local(f.path.trim()), content: f.content.slice(0, MAX_FILE_BYTES) }))
    .filter((f) => VALID_PATH.test(f.path));
  if (!incoming.length) throw new Error('HINA returned no valid files.');
  const out = [...files];
  for (const f of incoming) {
    const i = out.findIndex((x) => x.path === f.path);
    if (i >= 0) out[i] = f;
    else if (out.length < MAX_FILES) out.push(f);
  }
  return { files: out, summary: typeof r.summary === 'string' ? r.summary.slice(0, 400) : '', changed: incoming.map((f) => f.path) };
}

export const bytes = (n: number) => (n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`);
