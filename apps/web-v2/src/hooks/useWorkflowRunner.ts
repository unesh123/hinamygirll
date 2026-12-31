import { useCallback, useEffect, useRef, useState } from 'react';
import { executeWorkflow, isWorkflow, type StepResult, type Workflow } from '@/canvas/workflow';
import { workflowAi } from '@/lib/agent';
import { authHeaders, getBackendUrl } from '@/lib/backend';
import { load, save } from '@/lib/storage';

export const WORKFLOW_KEY = 'hina.canvas';
const LAST_KEY = 'hina.canvas.lastScheduled';

export type RunStatus = 'running' | 'success' | 'error' | 'cancelled';
export interface WorkflowRun {
  id: string;
  workflow: string;
  trigger: 'manual' | 'schedule';
  status: RunStatus;
  steps: StepResult[];
  started_at: string;
  finished_at: string | null;
}

const clip = (s: StepResult): StepResult => ({ ...s, output: s.output?.slice(0, 4000) });
const apiBase = () => getBackendUrl();

/** Executes Canvas workflows independently of which workspace is on screen, and keeps run history in apps/api. */
export function useWorkflowRunner(model: string, aiReady: boolean) {
  const [run, setRun] = useState<WorkflowRun | null>(null);
  const [history, setHistory] = useState<WorkflowRun[]>([]);
  const [historyError, setHistoryError] = useState('');
  const ctrl = useRef<AbortController | null>(null);
  const cfg = useRef({ model, aiReady });
  cfg.current = { model, aiReady };

  const refresh = useCallback(async () => {
    try {
      const res = await fetch(`${apiBase()}/api/v1/storage/canvas/runs?limit=30`, {
        headers: authHeaders(),
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = (await res.json()) as { items?: WorkflowRun[] };
      setHistoryError('');
      setHistory(json.items ?? []);
    } catch (e) {
      setHistoryError(`Run history could not be loaded (${(e as Error).message}). Workflows still run, but past runs are not shown.`);
    }
  }, []);

  useEffect(() => {
    if (import.meta.env.VITE_OFFLINE_FILM === '1') return;
    refresh();
  }, [refresh]);

  const start = useCallback(
    async (wf: Workflow, trigger: 'manual' | 'schedule') => {
      if (ctrl.current) return;
      const ac = new AbortController();
      ctrl.current = ac;
      const started_at = new Date().toISOString();
      const steps = new Map<string, StepResult>();
      let current: WorkflowRun = { id: `local-${Date.now()}`, workflow: wf.name, trigger, status: 'running', steps: [], started_at, finished_at: null };
      setRun(current);

      let rowId: string | undefined;
      try {
        const ins = await fetch(`${apiBase()}/api/v1/storage/canvas/runs`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...authHeaders() },
          body: JSON.stringify({ workflow: wf.name, trigger, status: 'running', started_at }),
        });
        if (ins.ok) {
          const j = (await ins.json()) as { item?: { id?: string } };
          rowId = j.item?.id;
          if (rowId) current = { ...current, id: rowId };
        }
      } catch {
        /* run continues locally even if history storage is offline */
      }

      const push = (patch: Partial<WorkflowRun>) => {
        current = { ...current, ...patch };
        setRun(current);
      };

      let status: RunStatus;
      try {
        status = await executeWorkflow(wf, {
          signal: ac.signal,
          ai: (prompt, input, signal) => {
            if (!cfg.current.aiReady) return Promise.reject(new Error('No AI provider is connected, so AI steps cannot run yet.'));
            return workflowAi(prompt, input, cfg.current.model, signal);
          },
          onStep: (s) => {
            steps.set(s.id, s);
            push({ steps: [...steps.values()] });
          },
        });
      } catch (e) {
        status = 'error';
        steps.set('_workflow', { id: '_workflow', title: 'Workflow', kind: 'trigger', status: 'error', error: (e as Error).message });
        push({ steps: [...steps.values()] });
      }
      const finished_at = new Date().toISOString();
      push({ status, finished_at });
      ctrl.current = null;
      if (rowId) {
        try {
          await fetch(`${apiBase()}/api/v1/storage/canvas/runs/${encodeURIComponent(rowId)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json', ...authHeaders() },
            body: JSON.stringify({ status, finished_at, steps: current.steps.map(clip) }),
          });
          refresh();
        } catch {
          /* ignore */
        }
      }
    },
    [refresh],
  );

  const cancel = useCallback(() => ctrl.current?.abort(), []);

  const deleteRun = useCallback(
    async (id: string) => {
      setHistory((h) => h.filter((r) => r.id !== id));
      try {
        const res = await fetch(`${apiBase()}/api/v1/storage/canvas/runs/${encodeURIComponent(id)}`, {
          method: 'DELETE',
          headers: authHeaders(),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
      } catch {
        setHistoryError('That run could not be deleted. Try again.');
        refresh();
      }
    },
    [refresh],
  );

  useEffect(() => {
    if (import.meta.env.VITE_OFFLINE_FILM === '1') return;
    const tick = () => {
      const wf = load<unknown>(WORKFLOW_KEY, null);
      if (!isWorkflow(wf) || ctrl.current) return;
      const mins = wf.nodes.filter((n) => n.kind === 'trigger' && n.config.mode === 'schedule').map((n) => Math.max(1, Number(n.config.every) || 15));
      if (!mins.length) return;
      const last = load<number>(LAST_KEY, 0);
      if (!last) return save(LAST_KEY, Date.now());
      if (Date.now() - last < Math.min(...mins) * 60_000) return;
      save(LAST_KEY, Date.now());
      start(wf, 'schedule');
    };
    const id = setInterval(tick, 20_000);
    return () => clearInterval(id);
  }, [start]);

  return { run, history, historyError, start, cancel, deleteRun, running: run?.status === 'running' };
}

export type WorkflowRunner = ReturnType<typeof useWorkflowRunner>;
