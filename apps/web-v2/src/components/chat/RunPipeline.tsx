import type { Run, Stage } from '@/lib/types';

export const STAGES: Stage[] = ['understanding', 'planning', 'executing', 'inspecting', 'refining', 'completed'];

export type StageState = 'done' | 'active' | 'skipped' | 'pending' | 'failed';

export function stageStates(run: Run): Record<Stage, StageState> {
  const seen = run.events.filter((e) => e.kind === 'stage').map((e) => e.stage!);
  const last = seen[seen.length - 1];
  const lastIdx = last ? STAGES.indexOf(last) : -1;
  const out = {} as Record<Stage, StageState>;
  for (const [i, s] of STAGES.entries()) {
    if (seen.includes(s)) {
      if (s === last && run.status === 'running') out[s] = 'active';
      else if (s === last && run.status !== 'completed' && s !== 'completed') out[s] = 'failed';
      else out[s] = 'done';
    } else out[s] = i < lastIdx ? 'skipped' : 'pending';
  }
  return out;
}

export const statusLabel: Record<Run['status'], string> = {
  running: 'Running',
  completed: 'Completed',
  error: 'Error',
  cancelled: 'Cancelled',
  partial: 'Partial',
};

export const statusColor: Record<Run['status'], string> = {
  running: 'text-accent',
  completed: 'text-ok',
  error: 'text-err',
  cancelled: 'text-warn',
  partial: 'text-warn',
};

export function RunPipeline({ run }: { run: Run }) {
  const st = stageStates(run);
  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-1 font-mono text-[10.5px] uppercase tracking-wider">
      {STAGES.filter((s) => st[s] !== 'skipped' && !(run.status !== 'running' && st[s] === 'pending')).map((s, i, arr) => (
        <span key={s} className="flex items-center gap-1">
          <span
            className={`flex items-center gap-1.5 ${
              st[s] === 'active' ? 'text-accent' : st[s] === 'done' ? 'text-dim' : st[s] === 'failed' ? 'text-err' : 'text-faint/60'
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                st[s] === 'active' ? 'animate-pulseDot bg-accent' : st[s] === 'done' ? 'bg-ok' : st[s] === 'failed' ? 'bg-err' : 'bg-faint/40'
              }`}
            />
            {s}
          </span>
          {i < arr.length - 1 && <span className="text-faint/40">→</span>}
        </span>
      ))}
      {run.status !== 'running' && run.status !== 'completed' && <span className={`ml-2 ${statusColor[run.status]}`}>{statusLabel[run.status]}</span>}
    </div>
  );
}
