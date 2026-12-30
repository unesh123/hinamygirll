// HINA Harness v2 — FSM + native tool calling + durable replay checkpoints. Node 20+, zero deps.
import { createHash } from 'node:crypto';
import { promises as fs } from 'node:fs';
import path from 'node:path';

export type State = 'PREFLIGHT' | 'ANALYZE' | 'PLAN' | 'EXECUTE' | 'VERIFY' | 'REPAIR' | 'SHIP' | 'HALTED';
export const TRANSITIONS: Record<State, readonly State[]> = {
  PREFLIGHT: ['ANALYZE', 'PLAN', 'HALTED'],
  ANALYZE: ['PLAN', 'HALTED'],
  PLAN: ['EXECUTE', 'HALTED'],
  EXECUTE: ['VERIFY', 'PLAN', 'REPAIR', 'HALTED'],
  VERIFY: ['SHIP', 'REPAIR', 'HALTED'],
  REPAIR: ['EXECUTE', 'VERIFY', 'PLAN', 'HALTED'],
  SHIP: ['REPAIR', 'HALTED'],
  HALTED: [],
};

export type ErrClass = 'RETRYABLE' | 'MISSING_INPUT' | 'BAD_SCHEMA' | 'MAX_TOKENS' | 'AUTH' | 'CAPABILITY_MISSING' | 'FATAL';
export class HarnessError extends Error {
  public cls: ErrClass;
  public detail: unknown;
  constructor(cls: ErrClass, message: string, detail: unknown = null) {
    super(message);
    this.cls = cls;
    this.detail = detail;
  }
}
export class ReplanSignal extends Error {
  public steer: string;
  constructor(steer: string) {
    super('replan requested');
    this.steer = steer;
  }
}

export function classify(e: any): ErrClass {
  if (e instanceof HarnessError) return e.cls;
  const s = Number(e?.status ?? e?.statusCode ?? 0);
  const m = String(e?.message ?? e).toLowerCase();
  if (s === 401 || s === 403 || /invalid api key|unauthori[sz]ed|forbidden|permission denied/.test(m)) return 'AUTH';
  if (/no endpoints found|does not support (tools|tool use|images|vision)|model .*not found|not supported|unsupported/.test(m) || s === 501) return 'CAPABILITY_MISSING';
  if (/max_tokens|finish_reason[^a-z]*length|truncated/.test(m)) return 'MAX_TOKENS';
  if (s === 404 || /not found|missing_file|no such file|enoent/.test(m)) return 'MISSING_INPUT';
  if (s === 429 || (s >= 500 && s < 600) || /timeout|timed out|econnreset|econnrefused|socket hang up|overloaded|rate.?limit|etimedout/.test(m)) return 'RETRYABLE';
  if (s === 400 || s === 422 || /schema|validation|invalid json|unexpected token|is not valid json/.test(m)) return 'BAD_SCHEMA';
  return 'FATAL';
}

export const POLICY: Record<ErrClass, { attempts: number; baseMs: number }> = {
  RETRYABLE: { attempts: 4, baseMs: 500 },
  MISSING_INPUT: { attempts: 1, baseMs: 0 },
  BAD_SCHEMA: { attempts: 1, baseMs: 0 },
  MAX_TOKENS: { attempts: 1, baseMs: 0 },
  AUTH: { attempts: 1, baseMs: 0 },
  CAPABILITY_MISSING: { attempts: 1, baseMs: 0 },
  FATAL: { attempts: 1, baseMs: 0 },
};

const USER_MSG: Record<string, string> = {
  MISSING_INPUT: "I can't access a required input on the server (the file may have been removed). Please re-attach it and I'll continue from this exact step.",
  AUTH: 'The model/API credentials were rejected. An admin needs to fix the API key; your run is saved and will resume.',
  CAPABILITY_MISSING: "The selected model doesn't support a capability this task needs (tools or vision). Switch model and resume.",
  BUDGET: 'I hit the safety budget for this run without a passing result. The report shows exactly what failed.',
  CANCELLED: 'Stopped.',
  FATAL: 'The run failed with an unrecoverable error. Details are in the run log.',
  RETRYABLE: 'An upstream service kept failing. Your run is saved; resume to continue.',
  BAD_SCHEMA: 'The model kept producing invalid tool calls. Your run is saved; try a different model.',
  MAX_TOKENS: 'The model kept running out of output length.',
};

export type Schema = {
  type?: 'object' | 'string' | 'number' | 'integer' | 'boolean' | 'array';
  description?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean;
  enum?: unknown[];
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  pattern?: string;
  items?: Schema;
  minItems?: number;
  maxItems?: number;
};

export function validate(v: unknown, s: Schema, p = '$'): string[] {
  const t = s.type;
  if (t) {
    const ok =
      t === 'array' ? Array.isArray(v)
      : t === 'integer' ? Number.isInteger(v)
      : t === 'number' ? typeof v === 'number' && Number.isFinite(v)
      : t === 'object' ? v !== null && typeof v === 'object' && !Array.isArray(v)
      : typeof v === t;
    if (!ok) return [`${p}: expected ${t}, got ${Array.isArray(v) ? 'array' : v === null ? 'null' : typeof v}`];
  }
  const e: string[] = [];
  if (s.enum && !s.enum.includes(v)) e.push(`${p}: must be one of ${JSON.stringify(s.enum)}`);
  if (typeof v === 'number') {
    if (s.minimum != null && v < s.minimum) e.push(`${p}: < minimum ${s.minimum}`);
    if (s.maximum != null && v > s.maximum) e.push(`${p}: > maximum ${s.maximum}`);
  }
  if (typeof v === 'string') {
    if (s.minLength != null && v.length < s.minLength) e.push(`${p}: shorter than ${s.minLength}`);
    if (s.maxLength != null && v.length > s.maxLength) e.push(`${p}: longer than ${s.maxLength}`);
    if (s.pattern && !new RegExp(s.pattern).test(v)) e.push(`${p}: does not match ${s.pattern}`);
  }
  if (Array.isArray(v)) {
    if (s.minItems != null && v.length < s.minItems) e.push(`${p}: fewer than ${s.minItems} items`);
    if (s.maxItems != null && v.length > s.maxItems) e.push(`${p}: more than ${s.maxItems} items`);
    if (s.items) v.forEach((x, i) => e.push(...validate(x, s.items!, `${p}[${i}]`)));
  }
  if (t === 'object' && v) {
    const o = v as Record<string, unknown>;
    for (const r of s.required ?? []) if (!(r in o)) e.push(`${p}.${r}: required`);
    for (const [k, x] of Object.entries(o)) {
      const ps = s.properties?.[k];
      if (ps) e.push(...validate(x, ps, `${p}.${k}`));
      else if (s.additionalProperties === false) e.push(`${p}.${k}: not allowed`);
    }
  }
  return e;
}

export interface ToolCall { id: string; name: string; arguments: string }
export interface Msg { role: 'system' | 'user' | 'assistant' | 'tool'; content: string; tool_calls?: ToolCall[]; tool_call_id?: string }
export interface LLMResult { content: string; toolCalls: ToolCall[]; finishReason: string }
export interface LLM {
  chat(req: { messages: Msg[]; tools: { name: string; description: string; parameters: Schema }[]; maxTokens: number; signal: AbortSignal }): Promise<LLMResult>;
}
export interface ToolDef<A = any, R = any> {
  name: string;
  description: string;
  schema: Schema;
  effect: 'pure' | 'idempotent' | 'external';
  timeoutMs: number;
  run(args: A, ctx: RunCtx): Promise<R>;
  reconcile?(args: A, idemKey: string, ctx: RunCtx): Promise<R | undefined>;
}
export interface OpRecord {
  key: string; kind: string; name: string; status: 'started' | 'done' | 'failed';
  attempt: number; result?: unknown; error?: { cls: ErrClass; message: string };
  state: State; step: number; seq: number; at: number;
}
export interface Steer { id: string; text: string; replan?: boolean }
export interface Checkpoint {
  version: 2; runId: string; flow: string; state: State; step: number;
  status: 'running' | 'paused' | 'shipped' | 'halted';
  input: Record<string, any>; data: Record<string, any>;
  ops: Record<string, OpRecord>; failSigs: Record<string, number>; blocked: string[]; steersSeen: string[];
  history: { from: State; to: State; reason: string; step: number; at: number }[];
  halt?: { cls: ErrClass | 'CANCELLED' | 'BUDGET'; message: string; userMessage: string };
  budget: { steps: number; maxSteps: number; llmCalls: number; maxLlmCalls: number; repairs: number; maxRepairs: number };
  updatedAt: number;
}
export interface Store { load(id: string): Promise<Checkpoint | null>; save(cp: Checkpoint): Promise<void> }
export interface Control { read(runId: string): Promise<{ pause: boolean; cancel: boolean; steers: Steer[] }> }
export interface HandlerResult { next: State; reason: string; done?: boolean }
export type Handler = (c: RunCtx) => Promise<HandlerResult>;
export interface Flow {
  name: string; start: State; handlers: Partial<Record<State, Handler>>;
  tools: ToolDef[]; allow: Partial<Record<State, string[]>>;
}
export interface Deps {
  store: Store; control: Control; llm: LLM;
  now?: () => number; sleep?: (ms: number) => Promise<void>; log?: (e: Record<string, unknown>) => void;
}

export class FileStore implements Store {
  private dir: string;
  constructor(dir: string) { this.dir = dir; }
  private f(id: string) { return path.join(this.dir, `${id.replace(/[^\w-]/g, '_')}.json`); }
  async load(id: string) {
    try { return JSON.parse(await fs.readFile(this.f(id), 'utf8')) as Checkpoint; }
    catch (e: any) { if (e.code === 'ENOENT') return null; throw e; }
  }
  async save(cp: Checkpoint) {
    await fs.mkdir(this.dir, { recursive: true });
    const tmp = `${this.f(cp.runId)}.${process.pid}.tmp`;
    await fs.writeFile(tmp, JSON.stringify(cp));
    await fs.rename(tmp, this.f(cp.runId));
  }
}

export class MemoryStore implements Store {
  m = new Map<string, string>();
  async load(id: string) { const s = this.m.get(id); return s ? (JSON.parse(s) as Checkpoint) : null; }
  async save(cp: Checkpoint) { this.m.set(cp.runId, JSON.stringify(cp)); }
}

export class MemoryControl implements Control {
  s = new Map<string, { pause: boolean; cancel: boolean; steers: Steer[] }>();
  get(id: string) {
    if (!this.s.has(id)) this.s.set(id, { pause: false, cancel: false, steers: [] });
    return this.s.get(id)!;
  }
  async read(id: string) { const c = this.get(id); return { pause: c.pause, cancel: c.cancel, steers: [...c.steers] }; }
}

const canonical = (v: unknown): string =>
  v === null || typeof v !== 'object' ? JSON.stringify(v)
  : Array.isArray(v) ? `[${v.map(canonical).join(',')}]`
  : `{${Object.keys(v as object).sort().map(k => `${JSON.stringify(k)}:${canonical((v as any)[k])}`).join(',')}}`;
const sha = (...parts: unknown[]) => createHash('sha256').update(parts.map(p => (typeof p === 'string' ? p : canonical(p))).join('\u0001')).digest('hex').slice(0, 24);
const unit = (s: string) => parseInt(sha(s).slice(0, 8), 16) / 0xffffffff;
export const errorSignature = (tool: string, msg: string) =>
  `${tool}::${msg.toLowerCase().replace(/asset-[a-z0-9]+/g, 'asset-*').replace(/\d+(\.\d+)?/g, 'N').replace(/\s+/g, ' ').slice(0, 120)}`;
const clip = (v: unknown, n = 6000) => { const s = typeof v === 'string' ? v : JSON.stringify(v); return s.length > n ? s.slice(0, n) + `…[+${s.length - n} chars]` : s; };

export class RunCtx {
  private seq = 0;
  public cp: Checkpoint;
  private h: Harness;
  public signal: AbortSignal;
  constructor(cp: Checkpoint, h: Harness, signal: AbortSignal) {
    this.cp = cp;
    this.h = h;
    this.signal = signal;
  }
  get state() { return this.cp.state; }
  get data() { return this.cp.data; }
  get input() { return this.cp.input; }

  async op<T>(kind: string, name: string, args: unknown, fn: () => Promise<T>, o: { effect?: ToolDef['effect']; timeoutMs?: number; reconcile?: (key: string) => Promise<T | undefined> } = {}): Promise<T> {
    const seq = ++this.seq;
    const key = sha(this.cp.runId, this.cp.step, seq, kind, name, args ?? null);
    const prev = this.cp.ops[key];
    if (prev?.status === 'done') return prev.result as T;
    if (prev?.status === 'started' && o.effect === 'external') {
      const r = o.reconcile ? await o.reconcile(key) : undefined;
      if (r !== undefined) {
        Object.assign(prev, { status: 'done', result: r });
        await this.h.persist(this.cp);
        return r;
      }
      throw new HarnessError('FATAL', `interrupted external side effect "${name}" cannot be verified; refusing to repeat it`);
    }
    const rec: OpRecord = { key, kind, name, status: 'started', attempt: 0, state: this.cp.state, step: this.cp.step, seq, at: this.h.now() };
    this.cp.ops[key] = rec;
    await this.h.persist(this.cp);
    for (;;) {
      rec.attempt++;
      try {
        const result = await this.h.withTimeout(fn, o.timeoutMs ?? 120_000, this.signal);
        Object.assign(rec, { status: 'done', result, error: undefined });
        await this.h.persist(this.cp);
        return result;
      } catch (e: any) {
        const cls = classify(e);
        if (cls === 'RETRYABLE' && rec.attempt < POLICY.RETRYABLE.attempts && !this.signal.aborted) {
          const ms = Math.min(8000, POLICY.RETRYABLE.baseMs * 2 ** (rec.attempt - 1) * (0.75 + 0.5 * unit(key + rec.attempt)));
          await this.h.sleep(ms);
          continue;
        }
        Object.assign(rec, { status: 'failed', error: { cls, message: String(e?.message ?? e) } });
        await this.h.persist(this.cp);
        throw e instanceof HarnessError ? e : new HarnessError(cls, String(e?.message ?? e), e?.detail ?? null);
      }
    }
  }

  async tool<R = any>(name: string, args: Record<string, unknown>): Promise<R> {
    const t = this.h.tools.get(name);
    if (!t) throw new HarnessError('CAPABILITY_MISSING', `tool "${name}" is not registered`);
    const allowed = this.h.flow.allow[this.cp.state] ?? [];
    if (!allowed.includes(name)) throw new HarnessError('BAD_SCHEMA', `tool "${name}" not allowed in ${this.cp.state}; allowed: ${allowed.join(', ') || 'none'}`);
    if (this.cp.blocked.includes(name)) throw new HarnessError('BAD_SCHEMA', `tool "${name}" is blocked by the circuit breaker; change strategy`);
    const errs = validate(args, t.schema);
    if (errs.length) throw new HarnessError('BAD_SCHEMA', `invalid arguments for ${name}: ${errs.join('; ')}`, errs);
    try {
      return await this.op('tool', name, args, () => t.run(args, this), {
        effect: t.effect, timeoutMs: t.timeoutMs, reconcile: t.reconcile ? k => t.reconcile!(args, k, this) : undefined,
      });
    } catch (e: any) {
      const cls = classify(e);
      const sig = errorSignature(name, String(e.message));
      this.cp.failSigs[sig] = (this.cp.failSigs[sig] ?? 0) + 1;
      if (this.cp.failSigs[sig] >= 2 && !this.cp.blocked.includes(name)) this.cp.blocked.push(name);
      this.h.log({ ev: 'tool_error', tool: name, cls, sig, count: this.cp.failSigs[sig] });
      await this.h.persist(this.cp);
      throw e;
    }
  }

  async pullSteer(): Promise<Steer | null> {
    return this.op('steer', 'poll', null, async () => {
      const c = await this.h.control.read(this.cp.runId);
      const s = c.steers.find(x => !this.cp.steersSeen.includes(x.id)) ?? null;
      if (s) this.cp.steersSeen.push(s.id);
      return s;
    });
  }

  async llm(messages: Msg[], tools: ToolDef[] | { name: string; description: string; schema: Schema }[], maxTokens = 8000): Promise<LLMResult> {
    if (this.cp.budget.llmCalls >= this.cp.budget.maxLlmCalls) throw new HarnessError('FATAL', 'LLM call budget exhausted');
    const specs = tools.map(t => ({ name: t.name, description: t.description, parameters: t.schema }));
    return this.op('llm', 'chat', { m: messages, t: specs.map(s => s.name), maxTokens }, async () => {
      this.cp.budget.llmCalls++;
      return this.h.llmClient.chat({ messages, tools: specs, maxTokens, signal: this.signal });
    }, { timeoutMs: 180_000 });
  }

  async agent(o: { system: string; context: string; tools: string[]; exit: { name: string; description: string; schema: Schema }; maxTurns?: number; maxTokens?: number }) {
    const msgs: Msg[] = [{ role: 'system', content: o.system }, { role: 'user', content: o.context }];
    if (this.cp.state === 'PLAN' && this.cp.data.pendingSteer) {
      msgs.push({ role: 'user', content: `[USER STEER — replan around this] ${this.cp.data.pendingSteer}` });
    }
    const defs = o.tools.map(n => this.h.tools.get(n)).filter(Boolean) as ToolDef[];
    let shrunk = false;
    let noTool = 0;
    for (let turn = 0; turn < (o.maxTurns ?? 12); turn++) {
      const st = await this.pullSteer();
      if (st) {
        if (st.replan && TRANSITIONS[this.cp.state].includes('PLAN') && this.cp.state !== 'PLAN') throw new ReplanSignal(st.text);
        msgs.push({ role: 'user', content: `[USER STEER — highest priority] ${st.text}` });
      }
      const res = await this.llm(msgs, [...defs, o.exit], o.maxTokens ?? 8000);
      if (res.finishReason === 'length') {
        if (shrunk) throw new HarnessError('MAX_TOKENS', 'model output truncated twice');
        shrunk = true;
        msgs.push({ role: 'user', content: 'Your last response hit max tokens and was discarded. Do a smaller step: one tool call, minimal content; split large files into multiple patches.' });
        continue;
      }
      if (!res.toolCalls.length) {
        if (++noTool >= 2) throw new HarnessError('BAD_SCHEMA', 'model answered without calling tools twice');
        msgs.push({ role: 'assistant', content: res.content || '' }, { role: 'user', content: `Call a tool. When the step is complete, call ${o.exit.name}.` });
        continue;
      }
      msgs.push({ role: 'assistant', content: res.content || '', tool_calls: res.toolCalls });
      for (const tc of res.toolCalls) {
        const reply = (v: unknown) => msgs.push({ role: 'tool', tool_call_id: tc.id, content: clip(v) });
        let args: any;
        try { args = JSON.parse(tc.arguments || '{}'); }
        catch (e: any) { reply({ error: 'BAD_SCHEMA', message: `arguments are not valid JSON: ${e.message}` }); continue; }
        if (tc.name === o.exit.name) {
          const errs = validate(args, o.exit.schema);
          if (!errs.length) return args;
          reply({ error: 'BAD_SCHEMA', message: errs.join('; ') });
          continue;
        }
        try { reply({ ok: true, result: await this.tool(tc.name, args) }); }
        catch (e: any) {
          const cls = classify(e);
          if (cls === 'MISSING_INPUT' || cls === 'AUTH' || cls === 'CAPABILITY_MISSING') throw e;
          reply({ error: cls, message: String(e.message), blocked: this.cp.blocked });
        }
      }
    }
    throw new HarnessError('FATAL', `agent exceeded ${o.maxTurns ?? 12} turns in ${this.cp.state}`);
  }
}

export class Harness {
  public flow: Flow;
  private d: Deps;
  tools: Map<string, ToolDef>;
  control: Control;
  llmClient: LLM;
  now: () => number;
  sleep: (ms: number) => Promise<void>;
  log: (e: Record<string, unknown>) => void;
  private aborts = new Map<string, AbortController>();

  constructor(flow: Flow, d: Deps) {
    this.flow = flow;
    this.d = d;
    this.tools = new Map(flow.tools.map(t => [t.name, t]));
    this.control = d.control;
    this.llmClient = d.llm;
    this.now = d.now ?? Date.now;
    this.sleep = d.sleep ?? (ms => new Promise(r => setTimeout(r, ms)));
    this.log = d.log ?? (() => {});
  }
  async persist(cp: Checkpoint) { cp.updatedAt = this.now(); await this.d.store.save(cp); }

  async withTimeout<T>(fn: () => Promise<T>, ms: number, signal: AbortSignal): Promise<T> {
    if (signal.aborted) throw new HarnessError('FATAL', 'aborted');
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      return await Promise.race([
        fn(),
        new Promise<never>((_, rej) => {
          timer = setTimeout(() => rej(new HarnessError('RETRYABLE', `timeout after ${ms}ms`)), ms);
          signal.addEventListener('abort', () => rej(new HarnessError('FATAL', 'aborted')), { once: true });
        }),
      ]);
    } finally { if (timer) clearTimeout(timer); }
  }

  async start(runId: string, input: Record<string, any>, budget: Partial<Checkpoint['budget']> = {}) {
    const existing = await this.d.store.load(runId);
    if (existing) return this.resume(runId);
    const cp: Checkpoint = {
      version: 2, runId, flow: this.flow.name, state: this.flow.start, step: 0, status: 'running',
      input, data: {}, ops: {}, failSigs: {}, blocked: [], steersSeen: [], history: [],
      budget: { steps: 0, maxSteps: 40, llmCalls: 0, maxLlmCalls: 60, repairs: 0, maxRepairs: 3, ...budget },
      updatedAt: this.now(),
    };
    await this.persist(cp);
    return this.resume(runId);
  }

  abort(runId: string) { this.aborts.get(runId)?.abort(); }

  async resume(runId: string): Promise<Checkpoint> {
    const cp = await this.d.store.load(runId);
    if (!cp) throw new Error(`run ${runId} not found`);
    if (cp.version !== 2 || cp.flow !== this.flow.name) throw new Error(`checkpoint ${runId} is ${cp.flow}@v${cp.version}`);
    if (cp.status === 'shipped' || cp.status === 'halted') return cp;
    cp.status = 'running';
    const ac = new AbortController();
    this.aborts.set(runId, ac);
    try {
      while (true) {
        const ctl = await this.control.read(runId);
        if (ctl.cancel) { this.halt(cp, 'CANCELLED', 'cancelled by user'); break; }
        if (ctl.pause) { cp.status = 'paused'; break; }
        if (cp.budget.steps >= cp.budget.maxSteps) { this.halt(cp, 'BUDGET', 'step budget exhausted'); break; }
        const pendingReplan = ctl.steers.find(s => s.replan && !cp.steersSeen.includes(s.id));
        if (pendingReplan && (cp.state === 'EXECUTE' || cp.state === 'REPAIR')) {
          cp.steersSeen.push(pendingReplan.id);
          cp.data.pendingSteer = pendingReplan.text;
          this.go(cp, 'PLAN', `steer: ${pendingReplan.text}`);
          await this.persist(cp);
          continue;
        }
        const handler = this.flow.handlers[cp.state];
        if (!handler) { this.halt(cp, 'FATAL', `no handler for ${cp.state}`); break; }
        let out: HandlerResult;
        try { out = await handler(new RunCtx(cp, this, ac.signal)); }
        catch (e: any) { out = this.onError(cp, e); }
        if (out.done) { cp.status = 'shipped'; this.log({ ev: 'shipped', runId }); break; }
        this.go(cp, out.next, out.reason);
        await this.persist(cp);
        if (cp.state === 'HALTED') break;
      }
    } finally { this.aborts.delete(runId); }
    await this.persist(cp);
    return cp;
  }

  private onError(cp: Checkpoint, e: any): HandlerResult {
    if (e instanceof ReplanSignal) {
      cp.data.pendingSteer = e.steer;
      return { next: 'PLAN', reason: `steer: ${e.steer}` };
    }
    const cls = classify(e);
    const msg = String(e?.message ?? e);
    this.log({ ev: 'handler_error', state: cp.state, cls, msg });
    if (cls === 'MISSING_INPUT' || cls === 'AUTH' || cls === 'CAPABILITY_MISSING' || !TRANSITIONS[cp.state].includes('REPAIR')) {
      cp.halt = { cls, message: msg, userMessage: USER_MSG[cls] };
      return { next: 'HALTED', reason: `${cls}: ${msg}` };
    }
    cp.data.lastError = { cls, message: msg, detail: e?.detail ?? null, state: cp.state, step: cp.step };
    return { next: 'REPAIR', reason: `${cls}: ${msg}` };
  }

  private go(cp: Checkpoint, to: State, reason: string) {
    const from = cp.state;
    if (!TRANSITIONS[from].includes(to)) {
      cp.halt = { cls: 'FATAL', message: `illegal transition ${from}→${to}`, userMessage: USER_MSG.FATAL };
      reason = `illegal transition ${from}→${to} (${reason})`;
      to = 'HALTED';
    } else if (to === 'REPAIR') {
      if (cp.budget.repairs >= cp.budget.maxRepairs) {
        cp.halt = { cls: 'BUDGET', message: 'repair budget exhausted', userMessage: USER_MSG.BUDGET };
        reason = `repair budget exhausted (${reason})`;
        to = 'HALTED';
      } else cp.budget.repairs++;
    }
    cp.history.push({ from, to, reason, step: cp.step, at: this.now() });
    cp.state = to;
    if (from === 'PLAN') delete cp.data.pendingSteer;
    cp.step++;
    cp.budget.steps++;
    if (to === 'HALTED') cp.status = 'halted';
    this.log({ ev: 'transition', from, to, reason });
  }

  private halt(cp: Checkpoint, cls: 'CANCELLED' | 'BUDGET' | ErrClass, message: string) {
    cp.halt = { cls, message, userMessage: USER_MSG[cls] ?? message };
    cp.history.push({ from: cp.state, to: 'HALTED', reason: message, step: cp.step, at: this.now() });
    cp.state = 'HALTED';
    cp.status = 'halted';
  }
}
