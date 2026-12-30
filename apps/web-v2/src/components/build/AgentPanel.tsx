import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Bot, Check, CheckCircle2, ChevronRight, Circle, CircleStop, Loader2, Play, Plus, RotateCcw, XCircle } from 'lucide-react';
import type { AgentRun, AgentStep, useBuildAgent } from '@/hooks/useBuildAgent';
import type { TaskProgress } from '@/lib/agent';

const LIMITS = [5, 10, 25, 50];
const EXAMPLES = [
  'Turn this into a complete SaaS landing page with pricing, FAQ, testimonials and a working signup form',
  'Add a dark/light theme toggle that remembers the choice, and fix any layout issues on mobile',
  'Build a kanban board with drag and drop, local saving and keyboard shortcuts',
];

const clock = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
};

function StepCard({ s, onOpenFile }: { s: AgentStep; onOpenFile: (p: string) => void }) {
  const [open, setOpen] = useState(false);
  const errors = s.problems.filter((p) => p.startsWith('[error]')).length;
  return (
    <li className="relative animate-rise pb-4 pl-6">
      <span className="absolute left-[7px] top-5 h-[calc(100%-12px)] w-px bg-line/10" />
      <span className={`absolute left-0 top-1 grid h-[15px] w-[15px] place-items-center rounded-full border ${s.error ? 'border-err/50 bg-err/10' : errors ? 'border-warn/50 bg-warn/10' : 'border-ok/50 bg-ok/10'}`}>
        {s.error ? <XCircle size={9} className="text-err" /> : <Check size={9} className={errors ? 'text-warn' : 'text-ok'} />}
      </span>
      <div className="flex items-baseline gap-2">
        <span className="font-mono text-[10px] text-faint">STEP {s.n}</span>
        <span className="ml-auto font-mono text-[10px] text-faint">{clock(s.ms)}</span>
      </div>
      {s.error ? (
        <p className="mt-0.5 text-xs leading-[1.5] text-err">{s.error}</p>
      ) : (
        <>
          <p className="mt-0.5 text-[13px] leading-[1.5] text-ink">{s.summary}</p>
          {s.thought && <p className="mt-1 text-xs leading-[1.5] text-dim">{s.thought}</p>}
          {s.changed.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {s.changed.map((f) => (
                <button key={f} onClick={() => onOpenFile(f)} className="rounded bg-accent/10 px-1.5 py-0.5 font-mono text-[10.5px] text-accent transition-colors duration-[120ms] hover:bg-accent/20">
                  {f}
                </button>
              ))}
            </div>
          )}
          {s.problems.length > 0 && (
            <button onClick={() => setOpen((v) => !v)} className="mt-1.5 flex items-center gap-1 text-[11px] text-warn hover:underline" aria-expanded={open}>
              <ChevronRight size={11} className={`transition-transform duration-[140ms] ${open ? 'rotate-90' : ''}`} />
              {s.problems.length} console problem{s.problems.length > 1 ? 's' : ''} after this step
            </button>
          )}
          {open && (
            <pre className="scroll-thin mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words rounded bg-line/[0.05] p-2 font-mono text-[10.5px] leading-[1.5] text-dim">{s.problems.join('\n')}</pre>
          )}
          <div className="mt-1 truncate font-mono text-[10px] text-faint">{s.model}</div>
        </>
      )}
    </li>
  );
}

function RunView({ run, progress, onOpenFile }: { run: AgentRun; progress: TaskProgress | null; onOpenFile: (p: string) => void }) {
  const [now, setNow] = useState(Date.now());
  const end = useRef<HTMLDivElement>(null);
  const running = run.status === 'running';
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [running]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' });
  }, [run.steps.length]);

  const done = run.plan.filter((p) => p.done).length;
  const pct = run.plan.length ? done / run.plan.length : run.current / run.maxSteps;

  return (
    <>
      <div className="hairline border-b px-3 pb-3">
        <p className="line-clamp-3 text-[13px] leading-[1.5] text-ink">{run.goal}</p>
        <div className="mt-2.5 h-1 overflow-hidden rounded-full bg-line/10">
          <div className={`h-full transition-[width] duration-300 ${run.status === 'failed' ? 'bg-err' : run.status === 'done' ? 'bg-ok' : 'bg-accent'}`} style={{ width: `${Math.max(4, pct * 100)}%` }} />
        </div>
        <div className="mt-1.5 flex justify-between font-mono text-[10px] text-faint">
          <span>
            Step {Math.max(run.current, run.steps.length)} / {run.maxSteps}
            {run.plan.length > 0 && ` · plan ${done}/${run.plan.length}`}
          </span>
          <span>{clock((run.endedAt ?? now) - run.startedAt)}</span>
        </div>
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {run.plan.length > 0 && (
          <div className="mb-4">
            <p className="label-mono mb-1.5">Plan</p>
            <ul className="space-y-1">
              {run.plan.map((p, i) => (
                <li key={i} className={`flex items-start gap-2 text-xs leading-[1.5] ${p.done ? 'text-faint line-through decoration-line/30' : 'text-dim'}`}>
                  {p.done ? <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-ok" /> : <Circle size={13} className="mt-0.5 shrink-0 text-faint" />}
                  {p.title}
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="label-mono mb-2">Activity</p>
        <ol>
          {run.steps.map((s) => (
            <StepCard key={s.n} s={s} onOpenFile={onOpenFile} />
          ))}
          {running && (
            <li className="relative pl-6 text-xs text-dim">
              <Loader2 size={14} className="absolute left-0 top-0.5 animate-spin text-accent" />
              {run.steps.length === 0 && run.current === 0
                ? 'Running the project to read its console'
                : progress?.phase === 'writing'
                  ? `Step ${run.current}: writing code · ${(progress.chars / 1000).toFixed(1)}k characters`
                  : progress
                    ? `Step ${run.current}: reasoning about the next change`
                    : `Step ${run.current}: reading the project, then testing in the preview`}
            </li>
          )}
        </ol>
        {run.note && !running && (
          <div className={`mt-2 flex items-start gap-2 rounded-md px-2.5 py-2 text-xs leading-[1.5] ${run.status === 'done' ? 'bg-ok/[0.08] text-ink' : run.status === 'failed' ? 'bg-err/[0.08] text-err' : 'bg-line/[0.05] text-dim'}`}>
            {run.status === 'failed' ? <AlertTriangle size={13} className="mt-0.5 shrink-0" /> : <CheckCircle2 size={13} className={`mt-0.5 shrink-0 ${run.status === 'done' ? 'text-ok' : 'text-faint'}`} />}
            {run.note}
          </div>
        )}
        <div ref={end} />
      </div>
    </>
  );
}

interface Props {
  agent: ReturnType<typeof useBuildAgent>;
  aiReady: boolean;
  onOpenFile: (path: string) => void;
  models: string[];
  model: string;
  onModel: (id: string) => void;
}

export default function AgentPanel({ agent, aiReady, onOpenFile, models, model, onModel }: Props) {
  const { run } = agent;
  const [goal, setGoal] = useState('');
  const [limit, setLimit] = useState(10);
  const [composing, setComposing] = useState(!run);
  const running = run?.status === 'running';
  const [confirmRevert, setConfirmRevert] = useState(false);

  const begin = () => {
    if (!goal.trim() || !aiReady) return;
    setComposing(false);
    agent.start(goal.trim(), limit);
    setGoal('');
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 px-3 py-2.5">
        <span className={`h-1.5 w-1.5 rounded-full ${running ? 'bg-accent' : run?.status === 'done' ? 'bg-ok' : run?.status === 'failed' ? 'bg-err' : 'bg-faint'}`} />
        <span className="label-mono">{running ? 'Agent working' : run && !composing ? `Agent ${run.status}` : 'Autonomous agent'}</span>
        {running && (
          <button onClick={agent.stop} className="ml-auto inline-flex items-center gap-1 rounded-md border border-err/30 px-2 py-0.5 text-[11px] text-err transition-colors duration-[120ms] hover:bg-err/10">
            <CircleStop size={12} /> Stop
          </button>
        )}
      </div>

      {run && !composing ? (
        <>
          <RunView run={run} progress={agent.progress} onOpenFile={onOpenFile} />
          {!running && (
            <div className="hairline flex flex-wrap gap-1.5 border-t p-2.5">
              {run.status !== 'done' && (
                <button onClick={() => agent.start(run.goal, 10, true)} disabled={!aiReady} className="btn-primary !py-1 text-xs">
                  <Play size={12} /> Continue +10
                </button>
              )}
              <button onClick={() => setComposing(true)} className="btn-ghost text-xs">
                <Plus size={12} /> New task
              </button>
              {agent.canRevert &&
                (confirmRevert ? (
                  <button
                    onClick={() => {
                      agent.revert();
                      setConfirmRevert(false);
                    }}
                    className="btn-ghost text-xs !text-err"
                  >
                    Confirm revert
                  </button>
                ) : (
                  <button onClick={() => setConfirmRevert(true)} className="btn-ghost text-xs" title="Put every file back the way it was before this run">
                    <RotateCcw size={12} /> Revert run
                  </button>
                ))}
            </div>
          )}
        </>
      ) : (
        <div className="scroll-thin flex min-h-0 flex-1 flex-col overflow-y-auto px-3 pb-3">
          <p className="text-xs leading-[1.5] text-dim">
            Give HINA a goal. It writes a plan, edits the files, runs the preview, reads real console errors and fixes them, step after step, until the plan is done or the step limit is reached. It keeps working if you switch to another workspace.
          </p>
          <textarea
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) begin();
            }}
            disabled={!aiReady}
            maxLength={6000}
            rows={5}
            placeholder={aiReady ? 'Describe the result you want, in as much detail as you like' : 'The agent needs the AI provider to be connected.'}
            className="field mt-3 resize-none text-sm leading-[1.5]"
            aria-label="Agent goal"
          />
          <div className="mt-2.5 flex items-center gap-1.5">
            <span className="text-[11px] text-faint">Max steps</span>
            {LIMITS.map((n) => (
              <button key={n} onClick={() => setLimit(n)} aria-pressed={limit === n} className={`rounded px-2 py-0.5 font-mono text-[11px] transition-colors duration-[120ms] ${limit === n ? 'bg-accent/15 text-accent' : 'text-faint hover:text-ink'}`}>
                {n}
              </button>
            ))}
          </div>
          {models.length > 0 && (
            <label className="mt-2.5 flex items-center gap-2">
              <span className="shrink-0 text-[11px] text-faint">Model</span>
              <select value={model} onChange={(e) => onModel(e.target.value)} className="field min-w-0 flex-1 !py-1 font-mono !text-[11px]" aria-label="Build model">
                {models.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="mt-3 flex gap-1.5">
            <button onClick={begin} disabled={!aiReady || !goal.trim()} className="btn-primary flex-1 justify-center text-xs">
              <Bot size={13} /> Start agent
            </button>
            {run && (
              <button onClick={() => setComposing(false)} className="btn-ghost text-xs">
                Last run
              </button>
            )}
          </div>
          <p className="label-mono mb-1.5 mt-5">Try</p>
          <div className="space-y-1">
            {EXAMPLES.map((t) => (
              <button key={t} onClick={() => setGoal(t)} className="w-full rounded-md px-2 py-1.5 text-left text-xs leading-[1.5] text-dim transition-colors duration-[120ms] hover:bg-line/[0.05] hover:text-ink">
                {t}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
