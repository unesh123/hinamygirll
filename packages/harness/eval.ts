import assert from 'node:assert/strict';
import { Harness, MemoryStore, MemoryControl, HarnessError } from './harness.ts';
import type { Flow, ToolDef, LLMResult, Schema } from './harness.ts';
import { createRemakeFlow, createCodeFlow } from './flows.ts';
import type { HarnessApi } from './flows.ts';
import { parseDraw, fallbackDraw, assembleRender } from '../../apps/web-v2/src/motion/code/shotGen.ts';
import { groundingCheck } from '../../apps/web-v2/src/motion/code/blueprint.ts';
import { HINA_FX_SOURCE } from '../../apps/web-v2/src/motion/code/hinaFx.ts';
import { optimizeParams } from '../../apps/web-v2/src/motion/code/optimizer.ts';

const gHfx: Record<string, any> = {};
new Function('globalThis', HINA_FX_SOURCE)(gHfx);
const HFX = gHfx.HFX;

let n = 0;
const tc = (name: string, args: unknown): LLMResult => ({ content: '', finishReason: 'tool_calls', toolCalls: [{ id: `c${++n}`, name, arguments: JSON.stringify(args) }] });
const LENGTH: LLMResult = { content: '', finishReason: 'length', toolCalls: [] };
const err = (status: number, message: string) => Object.assign(new Error(message), { status });
const EMPTY: Schema = { type: 'object', properties: {}, additionalProperties: false };

function rig(flowFactory: (api: HarnessApi) => Flow, fakes: Record<string, (a: any) => Promise<any>>, script: (LLMResult | Error)[] = []) {
  const store = new MemoryStore();
  const control = new MemoryControl();
  const sleeps: number[] = [];
  const counts: Record<string, number> = {};
  const requests: string[] = [];
  const noopApi = {} as HarnessApi;
  const baseFlow = flowFactory(noopApi);
  const f: Flow = {
    ...baseFlow,
    tools: baseFlow.tools.map((t) => ({
      ...t,
      run: async (a: any) => {
        counts[t.name] = (counts[t.name] ?? 0) + 1;
        if (!fakes[t.name]) throw new Error(`unexpected tool ${t.name}`);
        return fakes[t.name](a);
      },
    })),
  };
  const llm = {
    async chat(req: any) {
      requests.push(JSON.stringify(req.messages));
      const r = script.shift();
      if (!r) throw new Error('LLM script exhausted');
      if (r instanceof Error) throw r;
      return r;
    },
  };
  const h = new Harness(f, { store, control, llm, now: () => 0, sleep: async (ms) => { sleeps.push(ms); } });
  return { h, store, control, sleeps, counts, requests };
}

const remakeFakes = (over: Record<string, (a: any) => Promise<any>> = {}) => ({
  asset_preflight: async () => ({ ok: true, path: '/a/ref.mp4', probe: { format: { duration: '14.2' } } }),
  analyze_reference: async () => ({ ok: true, pack: '/p/pack.json', shots: 6, bpm: 130.4 }),
  build_blueprint: async () => ({ bpPath: '/p/bp.json' }),
  generate_shots: async () => ({ srcPath: '/p/src.js', fallbacks: [] }),
  run_qa: async () => ({ reportPath: '/p/qa.json', overall: 8.9, pass: true, categories: {} }),
  optimize_params: async () => ({ srcPath: '/p/src2.js', reportPath: '/p/qa2.json', before: 7.9, after: 8.7, pass: true }),
  critic_patch: async () => ({ srcPath: '/p/src3.js', applied: 1 }),
  render_and_ship: async () => ({ ok: true, out: '/out/x.mp4', errors: [] }),
  ...over,
});
const PLAN = (verify = ['npx tsc --noEmit --pretty false']) => tc('submit_plan', { steps: ['do it'], verify });
const DONE = () => tc('step_done', { summary: 'ok' });
const states = (cp: any) => cp.history.map((h: any) => h.to).join('>');

const cases: [string, () => Promise<void>][] = [];
const t = (name: string, fn: () => Promise<void>) => cases.push([name, fn]);

t('01 404 missing asset -> HALTED in 1 step, zero web/LLM calls', async () => {
  const r = rig(createRemakeFlow, remakeFakes({ asset_preflight: async () => { throw err(404, "Video asset 'asset-24ad18f49ebc' not found."); } }));
  const cp = await r.h.start('r01', { assetId: 'asset-24ad18f49ebc' });
  assert.equal(cp.state, 'HALTED');
  assert.equal(cp.halt?.cls, 'MISSING_INPUT');
  assert.equal(cp.history.length, 1);
  assert.deepEqual(Object.keys(r.counts), ['asset_preflight']);
  assert.equal(cp.budget.llmCalls, 0);
  assert.match(cp.halt!.userMessage, /re-attach/);
});

t('02 transient 503 -> bounded exponential backoff -> ships', async () => {
  let k = 0;
  const r = rig(createRemakeFlow, remakeFakes({ asset_preflight: async () => { if (++k < 3) throw err(503, 'upstream overloaded'); return { ok: true, path: '/a', probe: {} }; } }));
  const cp = await r.h.start('r02', { assetId: 'asset-abc' });
  assert.equal(cp.status, 'shipped');
  assert.equal(r.counts.asset_preflight, 3);
  assert.equal(r.sleeps.length, 2);
  assert.ok(r.sleeps[1] > r.sleeps[0]);
});

t('03 duplicate tool error trips circuit breaker on #2; #3 never executes', async () => {
  const r = rig(
    createCodeFlow,
    {
      apply_patches: async () => { throw new HarnessError('BAD_SCHEMA', 'patch[0] src/a.ts: find not found'); },
      sandbox_exec: async () => ({ ok: true, diagnostics: [] }),
    },
    [
      PLAN(),
      tc('apply_patches', { patches: [{ path: 'src/a.ts', find: 'x', replace: 'y' }] }),
      tc('apply_patches', { patches: [{ path: 'src/a.ts', find: 'x', replace: 'y' }] }),
      tc('apply_patches', { patches: [{ path: 'src/a.ts', find: 'x', replace: 'y' }] }),
      DONE(),
    ],
  );
  const cp = await r.h.start('r03', { task: 'edit' });
  assert.equal(r.counts.apply_patches, 2);
  assert.ok(cp.blocked.includes('apply_patches'));
  assert.match(r.requests[4], /circuit breaker/);
  assert.equal(cp.status, 'shipped');
});

t('04 MAX_TOKENS once -> shrink-and-continue (same step)', async () => {
  const r = rig(createCodeFlow, { sandbox_exec: async () => ({ ok: true, diagnostics: [] }) }, [PLAN(), LENGTH, DONE()]);
  const cp = await r.h.start('r04', { task: 't' });
  assert.equal(cp.status, 'shipped');
  assert.match(r.requests[2], /max tokens/i);
});

t('05 MAX_TOKENS twice -> REPAIR path (not a loop)', async () => {
  const r = rig(createCodeFlow, { sandbox_exec: async () => ({ ok: true, diagnostics: [] }) }, [PLAN(), LENGTH, LENGTH, DONE()]);
  const cp = await r.h.start('r05', { task: 't' });
  assert.equal(states(cp), 'EXECUTE>REPAIR>VERIFY>SHIP');
  assert.match(cp.history[1].reason, /MAX_TOKENS/);
  assert.equal(cp.status, 'shipped');
});

t('06 per-shot truncation -> parse fails, deterministic fallback compiles', async () => {
  const bad = parseDraw('<<<DRAW\nfunction draw(g, tl, k, s) {\n  g.fillStyle = "#000"; g.fillRect(0, 0, 1080');
  assert.equal(bad.ok, false);
  const bp: any = {
    meta: { durationSec: 1.5, fps: 30, width: 1080, height: 1920, bpm: 120, beatOffsetSec: 0 },
    globalStyle: { fonts: [], palette: [], texture: {} },
    shots: [
      {
        id: 'S01', start: 0, end: 1.5, startBeat: 0, background: { kind: 'solid', colors: ['#111111'] },
        camera: { move: 'static' }, transitionOut: { type: 'hardCut', durSec: 0 },
        text: [{ id: 'T1', content: 'क्षत्रिय', script: 'devanagari', fontRole: 'headline', inSec: 0.2, outSec: 1.4, box: { cx: 0.5, cy: 0.4, w: 0.7, h: 0.1, align: 'center' }, sizePctH: 6, color: '#FFFFFF', animIn: { type: 'clusterRise', unit: 'cluster', durSec: 0.5, easing: 'outExpo' } }],
      },
    ],
  };
  const src = assembleRender(bp, { S01: fallbackDraw(bp.shots[0], bp) });
  assert.doesNotThrow(() => new Function('HFX', src + '\n;return render;'));
  assert.match(src, /"unit":"cluster"/);
});

t('07 BAD_SCHEMA tool args -> validator feedback, no execution, then success', async () => {
  const r = rig(
    createCodeFlow,
    { apply_patches: async () => ({ ok: true }), sandbox_exec: async () => ({ ok: true, diagnostics: [] }) },
    [PLAN(), tc('apply_patches', { patches: [{ find: 'a', replace: 'b' }] }), tc('apply_patches', { patches: [{ path: 'a.ts', find: 'a', replace: 'b' }] }), DONE()],
  );
  const cp = await r.h.start('r07', { task: 't' });
  assert.equal(r.counts.apply_patches, 1);
  assert.match(r.requests[2], /\.path: required/);
  assert.equal(cp.status, 'shipped');
});

t('08 illegal transition is rejected by code', async () => {
  const flowFactory = () => ({ name: 'bad', start: 'PLAN' as const, tools: [], allow: {}, handlers: { PLAN: async () => ({ next: 'SHIP' as const, reason: 'skip verify' }) } });
  const r = rig(flowFactory, {});
  const cp = await r.h.start('r08', {});
  assert.equal(cp.state, 'HALTED');
  assert.match(cp.halt!.message, /illegal transition PLAN→SHIP/);
});

t('09 QA fail -> optimize -> pass; and repair budget halts at 3', async () => {
  let q = 0;
  const ok = rig(createRemakeFlow, remakeFakes({ run_qa: async () => (++q === 1 ? { reportPath: 'r', overall: 7.6, pass: false, categories: {} } : { reportPath: 'r', overall: 8.8, pass: true, categories: {} }) }));
  const cp1 = await ok.h.start('r09a', { assetId: 'asset-a' });
  assert.equal(states(cp1), 'ANALYZE>PLAN>EXECUTE>VERIFY>REPAIR>VERIFY>SHIP');
  assert.equal(cp1.status, 'shipped');
  const never = rig(createRemakeFlow, remakeFakes({
    run_qa: async () => ({ reportPath: 'r', overall: 7, pass: false, categories: {} }),
    optimize_params: async () => ({ srcPath: 's', reportPath: 'r', before: 7, after: 7, pass: false }),
    critic_patch: async () => ({ srcPath: 's', applied: 0 }),
  }));
  const cp2 = await never.h.start('r09b', { assetId: 'asset-b' });
  assert.equal(cp2.halt?.cls, 'BUDGET');
  assert.equal(cp2.budget.repairs, 3);
});

t('10 multi-file build: induced TS2322 + pytest failure -> diagnose, patch, re-test, pass', async () => {
  const fsMem: Record<string, string> = {
    'web/src/a.ts': 'export const n: number = "x";\n',
    'api/calc.py': 'def add(a, b):\n    return a - b\n',
  };
  const fakes = {
    read_files: async (a: any) => Object.fromEntries(a.paths.map((p: string) => [p, fsMem[p] ?? null])),
    search_code: async () => [],
    apply_patches: async (a: any) => {
      const next = { ...fsMem };
      a.patches.forEach((p: any, i: number) => {
        const cur = next[p.path];
        if (cur == null) throw new HarnessError('BAD_SCHEMA', `patch[${i}] ${p.path}: file not found`);
        const k = cur.split(p.find).length - 1;
        if (k !== 1) throw new HarnessError('BAD_SCHEMA', `patch[${i}] ${p.path}: find matches ${k} times`);
        next[p.path] = cur.replace(p.find, () => p.replace);
      });
      Object.assign(fsMem, next);
      return { ok: true, changed: a.patches.map((p: any) => p.path) };
    },
    sandbox_exec: async () => {
      const diagnostics: any[] = [];
      if (fsMem['web/src/a.ts'].includes('"x"')) diagnostics.push({ tool: 'tsc', file: 'web/src/a.ts', line: 1, col: 14, code: 'TS2322', message: "Type 'string' is not assignable to type 'number'." });
      if (fsMem['api/calc.py'].includes('a - b')) diagnostics.push({ tool: 'pytest', file: 'api/test_calc.py', line: 3, code: 'FAILED', message: 'test_add: assert 0 == 4' });
      return { ok: diagnostics.length === 0, diagnostics };
    },
  };
  const r = rig(createCodeFlow, fakes, [
    PLAN(['npx tsc --noEmit --pretty false', 'python -m pytest -q -rf --tb=short']),
    DONE(),
    tc('apply_patches', { patches: [
      { path: 'web/src/a.ts', find: 'number = "x"', replace: 'number = 1' },
      { path: 'api/calc.py', find: 'return a - b', replace: 'return a + b' },
    ] }),
    DONE(),
  ]);
  const cp = await r.h.start('r10', { task: 'make build green' });
  assert.equal(states(cp), 'EXECUTE>VERIFY>REPAIR>VERIFY>SHIP');
  assert.match(r.requests[2], /TS2322/);
  assert.match(r.requests[2], /test_add/);
  assert.equal(fsMem['api/calc.py'].includes('a + b'), true);
  assert.equal(r.counts.sandbox_exec, 2);
  assert.equal(cp.status, 'shipped');
});

t('11 crash mid external side effect -> resume reconciles, never repeats; no reconcile -> refuses', async () => {
  let effects = 0;
  const mk = (run: ToolDef['run'], reconcile?: ToolDef['reconcile']): Flow => ({
    name: 'crash', start: 'PREFLIGHT', allow: { PREFLIGHT: ['charge'] },
    tools: [{ name: 'charge', description: 'external side effect', schema: EMPTY, effect: 'external', timeoutMs: 60_000, run, reconcile }],
    handlers: {
      PREFLIGHT: async (c) => { c.data.receipt = await c.tool('charge', {}); return { next: 'PLAN', reason: 'charged' }; },
      PLAN: async () => ({ next: 'EXECUTE', reason: 'p' }),
      EXECUTE: async () => ({ next: 'VERIFY', reason: 'e' }),
      VERIFY: async () => ({ next: 'SHIP', reason: 'v' }),
      SHIP: async () => ({ next: 'SHIP', reason: 'done', done: true }),
    },
  });
  const deps = (store: MemoryStore) => ({ store, control: new MemoryControl(), llm: { chat: async () => { throw new Error('no llm'); } }, sleep: async () => {} });

  const s1 = new MemoryStore();
  const h1 = new Harness(mk(async () => { effects++; return new Promise(() => {}); }), deps(s1));
  const p1 = h1.start('r11', {}).catch(() => null);
  for (let i = 0; i < 200 && ![...s1.m.values()].some((v) => v.includes('"status":"started"')); i++) await new Promise((res) => setTimeout(res, 1));
  const snapshot = new Map(s1.m);
  h1.abort('r11');
  await p1;

  const s2 = new MemoryStore();
  s2.m = new Map(snapshot);
  const cp = await new Harness(mk(async () => { effects++; return { id: 'DUPLICATE' }; }, async () => ({ id: 'rcpt-1' })), deps(s2)).resume('r11');
  assert.equal(effects, 1);
  assert.equal(cp.status, 'shipped');
  assert.deepEqual(cp.data.receipt, { id: 'rcpt-1' });

  const s3 = new MemoryStore();
  s3.m = new Map(snapshot);
  const cp3 = await new Harness(mk(async () => { effects++; return {}; }), deps(s3)).resume('r11');
  assert.equal(effects, 1);
  assert.equal(cp3.state, 'HALTED');
  assert.match(cp3.halt!.message, /refusing to repeat/);
});

t('12 pause -> resume, cancel -> HALTED, replan steer mid-EXECUTE -> PLAN sees steer', async () => {
  const p = rig(createCodeFlow, { sandbox_exec: async () => ({ ok: true, diagnostics: [] }) }, [PLAN(), DONE()]);
  p.control.get('r12').pause = true;
  let cp = await p.h.start('r12', { task: 't' });
  assert.equal(cp.status, 'paused');
  assert.equal(cp.step, 0);
  assert.equal(p.requests.length, 0);
  p.control.get('r12').pause = false;
  cp = await p.h.resume('r12');
  assert.equal(cp.status, 'shipped');

  const c = rig(createRemakeFlow, remakeFakes());
  c.control.get('r12b').cancel = true;
  const cp2 = await c.h.start('r12b', { assetId: 'asset-c' });
  assert.equal(cp2.halt?.cls, 'CANCELLED');
  assert.equal(Object.keys(c.counts).length, 0);

  let s!: ReturnType<typeof rig>;
  s = rig(createCodeFlow, {
    read_files: async () => { s.control.get('r12c').steers.push({ id: 'st1', text: 'use Three.js instead of Canvas 2D', replan: true }); return {}; },
    sandbox_exec: async () => ({ ok: true, diagnostics: [] }),
  }, [PLAN(), tc('read_files', { paths: ['web/src/a.ts'] }), PLAN(), DONE()]);
  const cp3 = await s.h.start('r12c', { task: 't' });
  assert.equal(states(cp3), 'EXECUTE>PLAN>EXECUTE>VERIFY>SHIP');
  assert.match(s.requests[2], /Three\.js/);
  assert.equal(cp3.data.pendingSteer, undefined);
});

t('13 Devanagari conjuncts intact + no invented on-screen text + numeric optimizer', async () => {
  assert.deepEqual(HFX.clusters('क्षत्रिय'), ['क्ष', 'त्रि', 'य']);
  const sh = HFX.clusters('श्रृंगार');
  assert.equal(sh.join(''), 'श्रृंगार');
  assert.ok(sh.every((c: string) => !/^[\u0900-\u0903\u093A-\u094F]/.test(c)), 'no cluster may start with a matra/virama/anusvara');
  const pack = {
    words: [{ w: 'कान्छी', start: 0.4, end: 0.8 }],
    shots: [{ id: 'S01', frames: [{ ocr: [{ text: 'कान्छी मायालु' }] }] }, { id: 'S02', frames: [{ ocr: [] }] }],
  };
  const bp = { shots: [{ id: 'S01', text: [{ id: 'T1', content: 'कान्छी मायालु' }] }, { id: 'S02', text: [{ id: 'T2', content: 'LOVE YOU FOREVER' }] }] };
  const g = groundingCheck(bp, pack);
  assert.equal(g.ok, false);
  assert.equal(g.errors.length, 1);
  assert.match(g.errors[0], /T2/);
  // Verify optimizer tunes P() params deterministically toward target
  const opt = await optimizeParams({
    src: "const y = P('S01.y', 100, 0, 1000);",
    times: [0.5],
    shots: [{ id: 'S01', start: 0, end: 2 }],
    evaluate: async (vals) => {
      const dist = Math.abs((vals['S01.y'] ?? 100) - 500) / 500;
      const sc = Math.max(4, Math.min(10, 10 - dist * 6));
      return { overall: sc, pass: sc >= 8.5, categories: { composition: sc } };
    },
  });
  assert.ok(opt.after > opt.before, `expected optimizer improvement ${opt.before} -> ${opt.after}`);
  assert.equal(HFX.tint('#ff0000', 0, 0, 0), '#ff0000');
});

const t0 = Date.now();
let fail = 0;
for (const [name, fn] of cases) {
  const s = Date.now();
  try {
    await Promise.race([fn(), new Promise((_, rej) => setTimeout(() => rej(new Error('case timeout 5s')), 5000))]);
    console.log(`PASS ${name} (${Date.now() - s}ms)`);
  } catch (e: any) {
    fail++;
    console.log(`FAIL ${name}\n    ${e.message}`);
  }
}
console.log(`\n${cases.length - fail}/${cases.length} passed in ${Date.now() - t0}ms`);
process.exit(fail ? 1 : 0);
