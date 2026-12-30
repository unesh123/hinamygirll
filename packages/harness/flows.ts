import { HarnessError } from './harness.ts';
import type { Flow, ToolDef } from './harness.ts';

const S = (properties: Record<string, any>, required = Object.keys(properties)) => ({
  type: 'object' as const,
  properties,
  required,
  additionalProperties: false,
});
const str = { type: 'string' as const, minLength: 1 };

export interface HarnessApi {
  preflight(assetId: string): Promise<any>;
  analyze(path: string): Promise<any>;
  blueprint(packPath: string): Promise<any>;
  generateShots(bpPath: string): Promise<any>;
  qa(a: any): Promise<any>;
  optimize(a: any): Promise<any>;
  critic(a: any): Promise<any>;
  ship(a: any): Promise<any>;
  readFiles(paths: string[]): Promise<any>;
  search(query: string, glob?: string): Promise<any>;
  applyPatches(patches: any[]): Promise<any>;
  sandboxExec(commands: string[]): Promise<any>;
}

const noop = async () => { throw new HarnessError('CAPABILITY_MISSING', 'adapter not wired'); };
export const defaultApi: HarnessApi = {
  preflight: noop, analyze: noop, blueprint: noop, generateShots: noop, qa: noop, optimize: noop, critic: noop, ship: noop,
  readFiles: noop, search: noop, applyPatches: noop, sandboxExec: noop,
};

export function createRemakeFlow(api: HarnessApi = defaultApi): Flow {
  const remakeTools: ToolDef[] = [
    { name: 'asset_preflight', description: 'Resolve and ffprobe an uploaded asset.', schema: S({ assetId: { ...str, pattern: '^asset-[a-z0-9]+$' } }), effect: 'pure', timeoutMs: 30_000, run: a => api.preflight(a.assetId) },
    { name: 'analyze_reference', description: 'Cuts, beats, words, OCR, flow, keyframes, QA ref frames.', schema: S({ path: str }), effect: 'idempotent', timeoutMs: 15 * 60_000, run: a => api.analyze(a.path) },
    { name: 'build_blueprint', description: 'Blueprint from pack (validated).', schema: S({ packPath: str }), effect: 'pure', timeoutMs: 10 * 60_000, run: a => api.blueprint(a.packPath) },
    { name: 'generate_shots', description: 'Per-shot DRAW generation with deterministic fallback.', schema: S({ bpPath: str }), effect: 'pure', timeoutMs: 15 * 60_000, run: a => api.generateShots(a.bpPath) },
    { name: 'run_qa', description: 'Deterministic QA vs reference.', schema: S({ srcPath: str, packPath: str, bpPath: str }), effect: 'pure', timeoutMs: 5 * 60_000, run: a => api.qa(a) },
    { name: 'optimize_params', description: 'Numeric pattern search on P() params.', schema: S({ srcPath: str, packPath: str, bpPath: str }), effect: 'pure', timeoutMs: 10 * 60_000, run: a => api.optimize(a) },
    { name: 'critic_patch', description: 'LLM critic -> deterministic patches.', schema: S({ srcPath: str, reportPath: str }), effect: 'pure', timeoutMs: 5 * 60_000, run: a => api.critic(a) },
    { name: 'render_and_ship', description: 'Render frames, mux, validate.', schema: S({ srcPath: str, packPath: str, outPath: str }), effect: 'idempotent', timeoutMs: 30 * 60_000, run: a => api.ship(a) },
  ];
  return {
    name: 'remake_video',
    start: 'PREFLIGHT',
    tools: remakeTools,
    allow: {
      PREFLIGHT: ['asset_preflight'],
      ANALYZE: ['analyze_reference', 'build_blueprint'],
      EXECUTE: ['generate_shots'],
      VERIFY: ['run_qa'],
      REPAIR: ['optimize_params', 'critic_patch', 'run_qa'],
      SHIP: ['render_and_ship'],
    },
    handlers: {
      async PREFLIGHT(c) {
        const r = await c.tool('asset_preflight', { assetId: c.input.assetId });
        if (!r.ok) throw new HarnessError('MISSING_INPUT', r.reason ?? 'asset missing');
        c.data.asset = r;
        return { next: 'ANALYZE', reason: `asset ok ${r.probe?.format?.duration ?? ''}s` };
      },
      async ANALYZE(c) {
        const a = await c.tool('analyze_reference', { path: c.data.asset.path });
        if (!a.ok) throw new HarnessError(/not found|missing/i.test(a.error) ? 'MISSING_INPUT' : 'FATAL', a.error);
        c.data.packPath = a.pack;
        c.data.bpPath = (await c.tool('build_blueprint', { packPath: a.pack })).bpPath;
        return { next: 'PLAN', reason: `${a.shots} shots, ${a.bpm} BPM` };
      },
      async PLAN(c) {
        c.data.plan = { mode: 'per-shot', passes: ['generate', 'qa', 'optimize', 'critic'] };
        return { next: 'EXECUTE', reason: 'deterministic plan' };
      },
      async EXECUTE(c) {
        const g = await c.tool('generate_shots', { bpPath: c.data.bpPath });
        c.data.srcPath = g.srcPath;
        c.data.fallbacks = g.fallbacks;
        return { next: 'VERIFY', reason: `${g.fallbacks.length} fallback shots` };
      },
      async VERIFY(c) {
        const q = await c.tool('run_qa', { srcPath: c.data.srcPath, packPath: c.data.packPath, bpPath: c.data.bpPath });
        c.data.reportPath = q.reportPath;
        c.data.qa = { overall: q.overall, pass: q.pass, categories: q.categories };
        return q.pass ? { next: 'SHIP', reason: `QA ${q.overall}` } : { next: 'REPAIR', reason: `QA ${q.overall} < 8.5` };
      },
      async REPAIR(c) {
        const args = { srcPath: c.data.srcPath, packPath: c.data.packPath, bpPath: c.data.bpPath };
        const o = await c.tool('optimize_params', args);
        c.data.srcPath = o.srcPath;
        if (!o.pass) {
          const p = await c.tool('critic_patch', { srcPath: o.srcPath, reportPath: o.reportPath });
          if (p.applied > 0) c.data.srcPath = p.srcPath;
        }
        return { next: 'VERIFY', reason: `optimized ${o.before}->${o.after}` };
      },
      async SHIP(c) {
        const r = await c.tool('render_and_ship', { srcPath: c.data.srcPath, packPath: c.data.packPath, outPath: `out/${c.cp.runId}.mp4` });
        if (r.shipped === false || !r.ok || (r.errors && r.errors.length)) {
          throw new HarnessError('FATAL', `ship validation failed: ${(r.errors || []).join('; ')}`, r);
        }
        c.data.output = r;
        return { next: 'SHIP', reason: 'shipped', done: true };
      },
    },
  };
}

export function createCodeFlow(api: HarnessApi = defaultApi): Flow {
  const codeTools: ToolDef[] = [
    { name: 'read_files', description: 'Read workspace files.', schema: S({ paths: { type: 'array', items: str, minItems: 1, maxItems: 20 } }), effect: 'pure', timeoutMs: 20_000, run: a => api.readFiles(a.paths) },
    { name: 'search_code', description: 'Search code in workspace.', schema: S({ query: str, glob: { type: 'string' } }, ['query']), effect: 'pure', timeoutMs: 20_000, run: a => api.search(a.query, a.glob) },
    {
      name: 'apply_patches',
      description: 'Atomic multi-file search/replace patches. find must match exactly once.',
      effect: 'idempotent',
      timeoutMs: 60_000,
      schema: S({ patches: { type: 'array', minItems: 1, maxItems: 30, items: S({ path: str, find: { type: 'string' }, replace: { type: 'string' }, create: { type: 'string' }, delete: { type: 'boolean' } }, ['path']) } }),
      run: a => api.applyPatches(a.patches),
    },
    {
      name: 'sandbox_exec',
      description: 'Run build/test commands in the isolated sandbox.',
      effect: 'pure',
      timeoutMs: 10 * 60_000,
      schema: S({ commands: { type: 'array', minItems: 1, maxItems: 6, items: { type: 'string', enum: ['npm ci', 'npx tsc --noEmit --pretty false', 'npx vite build', 'python -m pytest -q -rf --tb=short', 'npm test'] } } }),
      run: a => api.sandboxExec(a.commands),
    },
  ];
  const DONE = { name: 'step_done', description: 'Call when the step is complete.', schema: S({ summary: { type: 'string', maxLength: 600 } }) };
  const PLAN_DONE = { name: 'submit_plan', description: 'Submit the plan.', schema: S({ steps: { type: 'array', minItems: 1, maxItems: 8, items: { type: 'string', maxLength: 200 } }, verify: { type: 'array', items: { type: 'string' }, minItems: 1 } }) };
  return {
    name: 'code_project',
    start: 'PLAN',
    tools: codeTools,
    allow: {
      PLAN: ['read_files', 'search_code'],
      EXECUTE: ['read_files', 'search_code', 'apply_patches'],
      VERIFY: ['sandbox_exec'],
      REPAIR: ['read_files', 'search_code', 'apply_patches'],
    },
    handlers: {
      async PLAN(c) {
        c.data.plan = await c.agent({
          system: 'You plan code changes. Read before planning. Plans list concrete file-level steps and the exact verify commands.',
          context: c.input.task,
          tools: ['read_files', 'search_code'],
          exit: PLAN_DONE,
          maxTurns: 8,
        });
        return { next: 'EXECUTE', reason: `${c.data.plan.steps.length} steps` };
      },
      async EXECUTE(c) {
        await c.agent({
          system: 'Implement the plan with apply_patches only. Never rewrite whole files; small unique find strings.',
          context: JSON.stringify({ task: c.input.task, plan: c.data.plan }),
          tools: ['read_files', 'search_code', 'apply_patches'],
          exit: DONE,
          maxTurns: 16,
        });
        return { next: 'VERIFY', reason: 'implementation done' };
      },
      async VERIFY(c) {
        const r = await c.tool('sandbox_exec', { commands: c.data.plan.verify });
        c.data.verify = r;
        return r.ok ? { next: 'SHIP', reason: 'all checks green' } : { next: 'REPAIR', reason: `${(r.diagnostics || []).length} diagnostics` };
      },
      async REPAIR(c) {
        const diag = (c.data.verify?.diagnostics ?? []).slice(0, 25);
        await c.agent({
          system: 'Fix ONLY the listed diagnostics with minimal apply_patches. Read the referenced lines first. Do not touch unrelated code.',
          context: JSON.stringify({ diagnostics: diag, lastError: c.data.lastError ?? null }),
          tools: ['read_files', 'search_code', 'apply_patches'],
          exit: DONE,
          maxTurns: 12,
        });
        return { next: 'VERIFY', reason: 'repair patches applied' };
      },
      async SHIP() { return { next: 'SHIP', reason: 'verified', done: true }; },
    },
  };
}

export const remakeFlow = createRemakeFlow();
export const codeFlow = createCodeFlow();
