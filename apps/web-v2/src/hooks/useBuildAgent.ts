import { useCallback, useEffect, useRef, useState } from 'react';
import { applyAiFiles, type BuildFile } from '@/build/model';
import { agentStep, type TaskProgress } from '@/lib/agent';
import { load, save } from '@/lib/storage';
import { uid } from '@/lib/types';

export interface PlanItem {
  title: string;
  done: boolean;
}

export interface AgentStep {
  n: number;
  thought: string;
  summary: string;
  changed: string[];
  problems: string[];
  model: string;
  at: number;
  ms: number;
  error?: string;
}

export type AgentStatus = 'running' | 'done' | 'stopped' | 'failed';

export interface AgentRun {
  id: string;
  goal: string;
  projectId: string;
  maxSteps: number;
  status: AgentStatus;
  current: number;
  plan: PlanItem[];
  steps: AgentStep[];
  startedAt: number;
  endedAt?: number;
  note?: string;
}

interface Deps {
  model: string;
  projectId: () => string;
  getFiles: () => BuildFile[];
  setFiles: (files: BuildFile[]) => void;
  runPreview: (files: BuildFile[]) => Promise<string[]>;
}

const KEY = 'hina.build.agent';
const MAX_FAILURES = 3;
const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const t = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => (clearTimeout(t), resolve()), { once: true });
  });

function parsePlan(raw: unknown, fallback: PlanItem[]): PlanItem[] {
  if (!Array.isArray(raw)) return fallback;
  const out = raw
    .filter((p): p is { title: string; done?: unknown } => !!p && typeof (p as { title?: unknown }).title === 'string')
    .slice(0, 12)
    .map((p) => ({ title: p.title.slice(0, 90), done: p.done === true }));
  return out.length ? out : fallback;
}

function restore(): AgentRun | null {
  const r = load<AgentRun | null>(KEY, null);
  if (!r || typeof r.goal !== 'string' || !Array.isArray(r.steps)) return null;
  return r.status === 'running' ? { ...r, status: 'stopped', note: 'Interrupted because the page was closed or reloaded.' } : r;
}

export function useBuildAgent(deps: Deps) {
  const [run, setRun] = useState<AgentRun | null>(restore);
  const [progress, setProgress] = useState<TaskProgress | null>(null);
  const d = useRef(deps);
  d.current = deps;
  const ctrl = useRef<AbortController | null>(null);
  const snapshot = useRef<{ runId: string; files: BuildFile[] } | null>(null);

  useEffect(() => {
    save(KEY, run);
  }, [run]);

  useEffect(() => {
    return () => ctrl.current?.abort();
  }, []);

  const runRef = useRef(run);
  runRef.current = run;

  const start = useCallback(async (goal: string, maxSteps: number, resume = false) => {
    if (ctrl.current) return;
    const ac = new AbortController();
    ctrl.current = ac;
    const projectId = d.current.projectId();
    const initial = d.current.getFiles();
    const prev = resume && runRef.current?.projectId === projectId ? runRef.current : null;
    const base = prev?.steps.length ?? 0;
    let r: AgentRun = prev
      ? { ...prev, maxSteps: base + maxSteps, status: 'running', note: undefined, endedAt: undefined }
      : { id: uid(), goal, projectId, maxSteps, status: 'running', current: 0, plan: [], steps: [], startedAt: Date.now() };
    if (!prev || snapshot.current?.runId !== r.id) snapshot.current = { runId: r.id, files: initial };
    const put = (fn: (x: AgentRun) => AgentRun) => {
      r = fn(r);
      setRun(r);
    };
    const finish = (status: AgentStatus, note?: string) => put((x) => ({ ...x, status, note, endedAt: Date.now() }));
    put((x) => x);

    try {
      let problems = await d.current.runPreview(initial);
      let failures = 0;
      for (let n = base + 1; n <= base + maxSteps; n++) {
        if (ac.signal.aborted) break;
        if (d.current.projectId() !== projectId) return finish('stopped', 'Stopped because you switched to another project.');
        put((x) => ({ ...x, current: n }));
        setProgress(null);
        const t0 = Date.now();
        try {
          const out = await agentStep(
            { goal, files: d.current.getFiles(), plan: r.plan, log: r.steps.map((s) => (s.error ? `Failed: ${s.error}` : s.summary)), console: problems, step: n, maxSteps: r.maxSteps, model: d.current.model },
            setProgress,
            ac.signal,
          );
          setProgress(null);
          const res = (out.result ?? {}) as { thought?: unknown; summary?: unknown; files?: unknown; done?: unknown };
          let changed: string[] = [];
          let files = d.current.getFiles();
          if (Array.isArray(res.files) && res.files.length) {
            const applied = applyAiFiles(files, res);
            files = applied.files;
            changed = applied.changed;
            d.current.setFiles(files);
          }
          problems = await d.current.runPreview(files);
          failures = 0;
          const step: AgentStep = {
            n,
            thought: typeof res.thought === 'string' ? res.thought.slice(0, 400) : '',
            summary: typeof res.summary === 'string' && res.summary ? res.summary.slice(0, 400) : changed.length ? 'Updated files.' : 'Reviewed the project.',
            changed,
            problems,
            model: out.model,
            at: Date.now(),
            ms: Date.now() - t0,
          };
          put((x) => ({ ...x, plan: parsePlan((res as { plan?: unknown }).plan, x.plan), steps: [...x.steps, step] }));
          const hasErrors = problems.some((p) => p.startsWith('[error]'));
          if (res.done === true && !hasErrors) return finish('done', `Finished in ${n} step${n > 1 ? 's' : ''}.`);
        } catch (e) {
          if (ac.signal.aborted) break;
          failures++;
          const msg = (e as Error).message || 'Step failed.';
          put((x) => ({ ...x, steps: [...x.steps, { n, thought: '', summary: '', changed: [], problems: [], model: d.current.model, at: Date.now(), ms: Date.now() - t0, error: msg }] }));
          if (failures >= MAX_FAILURES) return finish('failed', `Stopped after ${MAX_FAILURES} failed steps in a row: ${msg}`);
          await sleep(1500 * failures, ac.signal);
        }
      }
      if (ac.signal.aborted) finish('stopped', 'Stopped by you. Changes made so far are kept.');
      else finish('stopped', `Reached the ${r.maxSteps}-step limit. Continue to keep going.`);
    } finally {
      ctrl.current = null;
      setProgress(null);
    }
  }, []);

  const stop = useCallback(() => ctrl.current?.abort(), []);

  const revert = useCallback(() => {
    if (!run || snapshot.current?.runId !== run.id || d.current.projectId() !== run.projectId) return false;
    d.current.setFiles(snapshot.current.files);
    setRun((x) => (x ? { ...x, note: 'All changes from this run were reverted.' } : x));
    return true;
  }, [run]);

  const clear = useCallback(() => {
    if (!ctrl.current) setRun(null);
  }, []);

  return { run, progress, start, stop, revert, clear, canRevert: !!run && snapshot.current?.runId === run.id && run.status !== 'running' };
}
