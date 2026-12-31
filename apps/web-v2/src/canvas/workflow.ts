export type NodeKind = 'trigger' | 'ai' | 'http' | 'transform' | 'condition' | 'delay' | 'handoff' | 'output' | 'note';
export type Branch = 'true' | 'false';
type Value = string | number | boolean;

export interface WfNode {
  id: string;
  kind: NodeKind;
  x: number;
  y: number;
  title: string;
  config: Record<string, Value>;
}
export interface WfEdge {
  id: string;
  from: string;
  to: string;
  branch?: Branch;
}
export interface Workflow {
  name: string;
  nodes: WfNode[];
  edges: WfEdge[];
  view: { x: number; y: number; k: number };
}

export interface Field {
  key: string;
  label: string;
  type: 'text' | 'textarea' | 'number' | 'select' | 'toggle';
  options?: { value: string; label: string }[];
  placeholder?: string;
  help?: string;
  min?: number;
  max?: number;
  show?: (c: Record<string, Value>) => boolean;
}

export interface NodeDef {
  label: string;
  desc: string;
  defaults: Record<string, Value>;
  fields: Field[];
}

const VARS_HELP = 'Use {{input}} for the previous step, {{node:Step title}} for any earlier step, {{now}} for the time.';

export const NODE_DEFS: Record<NodeKind, NodeDef> = {
  trigger: {
    label: 'Trigger',
    desc: 'Starts the workflow by hand or on a schedule',
    defaults: { mode: 'manual', every: 15, payload: '' },
    fields: [
      { key: 'mode', label: 'Starts', type: 'select', options: [{ value: 'manual', label: 'When I press Run' }, { value: 'schedule', label: 'On a schedule' }] },
      { key: 'every', label: 'Every (minutes)', type: 'number', min: 1, max: 1440, show: (c) => c.mode === 'schedule', help: 'Scheduled runs happen while HINA is open in a browser tab.' },
      { key: 'payload', label: 'Starting data', type: 'textarea', placeholder: 'Text passed to the next step', help: 'Available to the next step as {{input}}.' },
    ],
  },
  ai: {
    label: 'AI agent',
    desc: 'Runs an instruction through your connected model',
    defaults: { prompt: '' },
    fields: [{ key: 'prompt', label: 'Instruction', type: 'textarea', placeholder: 'Summarize {{input}} in three bullet points', help: VARS_HELP }],
  },
  http: {
    label: 'Web request',
    desc: 'Calls a URL and passes on the response',
    defaults: { method: 'GET', url: '', body: '' },
    fields: [
      { key: 'method', label: 'Method', type: 'select', options: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((m) => ({ value: m, label: m })) },
      { key: 'url', label: 'URL', type: 'text', placeholder: 'https://example.com/api', help: 'Sent from your browser, so the site must allow cross-origin requests.' },
      { key: 'body', label: 'Body', type: 'textarea', placeholder: '{"text": "{{input}}"}', show: (c) => c.method !== 'GET', help: VARS_HELP },
    ],
  },
  transform: {
    label: 'Transform',
    desc: 'Reshapes text or pulls a value out of JSON',
    defaults: { mode: 'template', template: '{{input}}', path: '', pattern: '', lines: 5 },
    fields: [
      {
        key: 'mode',
        label: 'Operation',
        type: 'select',
        options: [
          { value: 'template', label: 'Fill a template' },
          { value: 'json', label: 'Pick a JSON field' },
          { value: 'regex', label: 'Extract with a pattern' },
          { value: 'lines', label: 'Keep first lines' },
          { value: 'upper', label: 'UPPERCASE' },
          { value: 'lower', label: 'lowercase' },
          { value: 'trim', label: 'Trim whitespace' },
        ],
      },
      { key: 'template', label: 'Template', type: 'textarea', show: (c) => c.mode === 'template', help: VARS_HELP },
      { key: 'path', label: 'Field path', type: 'text', placeholder: 'data.items.0.title', show: (c) => c.mode === 'json' },
      { key: 'pattern', label: 'Pattern', type: 'text', placeholder: 'Price: (\\d+)', show: (c) => c.mode === 'regex', help: 'Returns the first group, or the whole match.' },
      { key: 'lines', label: 'Lines', type: 'number', min: 1, max: 500, show: (c) => c.mode === 'lines' },
    ],
  },
  condition: {
    label: 'Condition',
    desc: 'Sends data down the yes or no path',
    defaults: { op: 'contains', value: '' },
    fields: [
      {
        key: 'op',
        label: 'Check that the input',
        type: 'select',
        options: [
          { value: 'contains', label: 'contains' },
          { value: 'equals', label: 'equals' },
          { value: 'regex', label: 'matches pattern' },
          { value: 'longer', label: 'is longer than (characters)' },
          { value: 'notempty', label: 'is not empty' },
        ],
      },
      { key: 'value', label: 'Value', type: 'text', show: (c) => c.op !== 'notempty' },
    ],
  },
  delay: {
    label: 'Wait',
    desc: 'Pauses before the next step',
    defaults: { seconds: 5 },
    fields: [{ key: 'seconds', label: 'Seconds', type: 'number', min: 1, max: 600 }],
  },
  handoff: {
    label: 'Send to studio',
    desc: 'Hands the result to Cinema, Motion, or Build',
    defaults: { target: 'cinema' },
    fields: [
      {
        key: 'target',
        label: 'Studio',
        type: 'select',
        options: [
          { value: 'cinema', label: 'Cinema (as a storyboard brief)' },
          { value: 'motion', label: 'Motion (as a title)' },
          { value: 'build', label: 'Build (as a web prototype brief)' },
        ],
        help: 'After the run, open the result directly in that studio from the run panel.',
      },
    ],
  },
  output: {
    label: 'Output',
    desc: 'Collects the final result',
    defaults: {},
    fields: [],
  },
  note: {
    label: 'Note',
    desc: 'A comment on the board. Never runs.',
    defaults: { text: '' },
    fields: [{ key: 'text', label: 'Note', type: 'textarea' }],
  },
};

export const NODE_KINDS = Object.keys(NODE_DEFS) as NodeKind[];
export const hasInput = (k: NodeKind) => k !== 'trigger' && k !== 'note';
export const hasOutput = (k: NodeKind) => k !== 'output' && k !== 'note';

export function summary(n: WfNode): string {
  const c = n.config;
  switch (n.kind) {
    case 'trigger':
      return c.mode === 'schedule' ? `Every ${c.every} min` : 'Manual run';
    case 'ai':
      return String(c.prompt || 'No instruction yet');
    case 'http':
      return c.url ? `${c.method} ${c.url}` : 'No URL yet';
    case 'transform':
      return NODE_DEFS.transform.fields[0].options!.find((o) => o.value === c.mode)?.label ?? '';
    case 'condition':
      return c.op === 'notempty' ? 'Input is not empty' : `Input ${c.op} "${c.value}"`;
    case 'delay':
      return `${c.seconds}s`;
    case 'handoff':
      return c.target === 'motion' ? 'To Motion' : c.target === 'build' ? 'To Build' : 'To Cinema';
    case 'output':
      return 'Final result';
    case 'note':
      return String(c.text || '');
  }
}

export type StepStatus = 'running' | 'success' | 'error' | 'skipped';
export interface StepResult {
  id: string;
  title: string;
  kind: NodeKind;
  status: StepStatus;
  output?: string;
  error?: string;
  branch?: Branch;
  ms?: number;
  target?: string;
}

export interface ExecOptions {
  signal: AbortSignal;
  ai: (prompt: string, input: string, signal: AbortSignal) => Promise<string>;
  onStep: (s: StepResult) => void;
}

const MAX_OUT = 50_000;

export function interpolate(tpl: string, input: string, outputs: Map<string, string>) {
  return tpl.replace(/\{\{\s*(input|now|node:([^}]+?))\s*\}\}/g, (_, k: string, name?: string) =>
    k === 'input' ? input : k === 'now' ? new Date().toISOString() : (outputs.get((name ?? '').trim().toLowerCase()) ?? ''),
  );
}

function order(nodes: WfNode[], edges: WfEdge[]): WfNode[] {
  const live = nodes.filter((n) => n.kind !== 'note');
  const ids = new Set(live.map((n) => n.id));
  const indeg = new Map(live.map((n) => [n.id, 0]));
  const valid = edges.filter((e) => ids.has(e.from) && ids.has(e.to));
  for (const e of valid) indeg.set(e.to, (indeg.get(e.to) ?? 0) + 1);
  const queue = live.filter((n) => !indeg.get(n.id));
  const out: WfNode[] = [];
  while (queue.length) {
    const n = queue.shift()!;
    out.push(n);
    for (const e of valid.filter((x) => x.from === n.id)) {
      indeg.set(e.to, indeg.get(e.to)! - 1);
      if (!indeg.get(e.to)) queue.push(live.find((x) => x.id === e.to)!);
    }
  }
  if (out.length !== live.length) throw new Error('The workflow has a loop. Remove a connection so every path moves forward.');
  return out;
}

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((res, rej) => {
    const t = setTimeout(res, ms);
    signal.addEventListener('abort', () => (clearTimeout(t), rej(new DOMException('Cancelled', 'AbortError'))), { once: true });
  });

function pickPath(v: unknown, path: string): unknown {
  return path.split('.').filter(Boolean).reduce<unknown>((acc, k) => (acc != null && typeof acc === 'object' ? (acc as Record<string, unknown>)[k] : undefined), v);
}

async function runNode(n: WfNode, input: string, outputs: Map<string, string>, o: ExecOptions): Promise<{ output: string; branch?: Branch }> {
  const c = n.config;
  const fill = (s: Value | undefined) => interpolate(String(s ?? ''), input, outputs);
  switch (n.kind) {
    case 'trigger':
      return { output: fill(c.payload) };
    case 'ai': {
      const prompt = fill(c.prompt);
      if (!prompt.trim()) throw new Error('Add an instruction to this AI step.');
      return { output: await o.ai(prompt, input, o.signal) };
    }
    case 'http': {
      const url = fill(c.url).trim();
      let parsed: URL;
      try {
        parsed = new URL(url);
      } catch {
        throw new Error('Enter a full URL starting with https://');
      }
      if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') throw new Error('Only web addresses (http or https) are allowed.');
      const method = String(c.method || 'GET');
      const body = method === 'GET' ? undefined : fill(c.body);
      let res: Response;
      try {
        res = await fetch(parsed, {
          method,
          body,
          headers: body && /^\s*[[{]/.test(body) ? { 'Content-Type': 'application/json' } : undefined,
          signal: AbortSignal.any([o.signal, AbortSignal.timeout(20000)]),
        });
      } catch (e) {
        if (o.signal.aborted) throw e;
        throw new Error((e as Error).name === 'TimeoutError' ? 'The site took longer than 20 seconds to answer.' : 'The site could not be reached, or it does not allow requests from the browser.');
      }
      const text = await res.text();
      if (!res.ok) throw new Error(`The site answered with error ${res.status}.`);
      return { output: text.slice(0, MAX_OUT) };
    }
    case 'transform': {
      switch (c.mode) {
        case 'json': {
          let data: unknown;
          try {
            data = JSON.parse(input);
          } catch {
            throw new Error('The input is not JSON, so a field cannot be picked from it.');
          }
          const v = pickPath(data, String(c.path ?? ''));
          if (v === undefined) throw new Error(`No field found at "${c.path}".`);
          return { output: typeof v === 'string' ? v : JSON.stringify(v, null, 2) };
        }
        case 'regex': {
          let re: RegExp;
          try {
            re = new RegExp(String(c.pattern ?? ''), 'm');
          } catch {
            throw new Error('The pattern is not valid.');
          }
          const m = input.match(re);
          return { output: m ? (m[1] ?? m[0]) : '' };
        }
        case 'lines':
          return { output: input.split('\n').slice(0, Number(c.lines) || 5).join('\n') };
        case 'upper':
          return { output: input.toUpperCase() };
        case 'lower':
          return { output: input.toLowerCase() };
        case 'trim':
          return { output: input.trim() };
        default:
          return { output: fill(c.template) };
      }
    }
    case 'condition': {
      const v = fill(c.value);
      let ok: boolean;
      if (c.op === 'equals') ok = input.trim() === v.trim();
      else if (c.op === 'regex') {
        try {
          ok = new RegExp(v, 'i').test(input);
        } catch {
          throw new Error('The pattern is not valid.');
        }
      } else if (c.op === 'longer') ok = input.length > (Number(v) || 0);
      else if (c.op === 'notempty') ok = input.trim().length > 0;
      else ok = input.toLowerCase().includes(v.toLowerCase());
      return { output: input, branch: ok ? 'true' : 'false' };
    }
    case 'delay':
      await sleep(Math.min(600, Math.max(1, Number(c.seconds) || 1)) * 1000, o.signal);
      return { output: input };
    default:
      return { output: input };
  }
}

/** Runs every step reachable from the triggers in dependency order. */
export async function executeWorkflow(wf: Workflow, o: ExecOptions): Promise<'success' | 'error' | 'cancelled'> {
  const steps = order(wf.nodes, wf.edges);
  if (!steps.some((n) => n.kind === 'trigger')) throw new Error('Add a Trigger step so the workflow knows where to start.');
  const results = new Map<string, { output: string; branch?: Branch }>();
  const outputs = new Map<string, string>();
  let failed = false;

  for (const n of steps) {
    const base = { id: n.id, title: n.title, kind: n.kind, target: n.kind === 'handoff' ? String(n.config.target) : undefined };
    if (o.signal.aborted) return 'cancelled';
    const incoming = wf.edges.filter((e) => e.to === n.id && results.has(e.from) && (!e.branch || results.get(e.from)!.branch === e.branch));
    if (failed || (n.kind !== 'trigger' && !incoming.length)) {
      o.onStep({ ...base, status: 'skipped' });
      continue;
    }
    const input = incoming.map((e) => results.get(e.from)!.output).filter(Boolean).join('\n\n');
    const t0 = performance.now();
    o.onStep({ ...base, status: 'running' });
    try {
      const r = await runNode(n, input, outputs, o);
      results.set(n.id, r);
      outputs.set(n.title.trim().toLowerCase(), r.output);
      o.onStep({ ...base, status: 'success', output: r.output, branch: r.branch, ms: Math.round(performance.now() - t0) });
    } catch (e) {
      if (o.signal.aborted) {
        o.onStep({ ...base, status: 'skipped', error: 'Cancelled' });
        return 'cancelled';
      }
      failed = true;
      o.onStep({ ...base, status: 'error', error: (e as Error).message, ms: Math.round(performance.now() - t0) });
    }
  }
  return failed ? 'error' : 'success';
}

const uid = () => Math.random().toString(36).slice(2, 10);
export const newId = uid;

export function makeNode(kind: NodeKind, x: number, y: number, title?: string, config?: Record<string, Value>): WfNode {
  return { id: uid(), kind, x, y, title: title ?? NODE_DEFS[kind].label, config: { ...NODE_DEFS[kind].defaults, ...config } };
}

export function starterWorkflow(): Workflow {
  const t = makeNode('trigger', 0, 120, 'Start', { payload: 'A 20 second launch film for HINA OS, an AI creative studio. Confident, cinematic, minimal.' });
  const a = makeNode('ai', 290, 120, 'Logline', { prompt: 'Write one cinematic logline (max 30 words) for this idea: {{input}}' });
  const c = makeNode('condition', 580, 120, 'Has logline', { op: 'notempty' });
  const b = makeNode('ai', 870, 40, 'Shot brief', { prompt: 'Turn this logline into a storyboard brief of 6 shots with framing, motion and mood, one line each:\n{{input}}' });
  const h = makeNode('handoff', 1160, 40, 'To Cinema', { target: 'cinema' });
  const out = makeNode('output', 870, 240, 'Fallback', {});
  const note = makeNode('note', 0, -60, 'How it works', { text: 'Press Run. Each step passes its result to the next. Open the finished brief in Cinema from the run panel.' });
  return {
    name: 'Launch film pipeline',
    nodes: [note, t, a, c, b, h, out],
    edges: [
      { id: uid(), from: t.id, to: a.id },
      { id: uid(), from: a.id, to: c.id },
      { id: uid(), from: c.id, to: b.id, branch: 'true' },
      { id: uid(), from: c.id, to: out.id, branch: 'false' },
      { id: uid(), from: b.id, to: h.id },
    ],
    view: { x: 60, y: 140, k: 0.85 },
  };
}

export function isWorkflow(v: unknown): v is Workflow {
  const w = v as Workflow;
  return !!w && Array.isArray(w.nodes) && Array.isArray(w.edges) && !!w.view && w.nodes.every((n) => n && n.kind in NODE_DEFS && typeof n.config === 'object');
}
