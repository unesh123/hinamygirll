import { useState } from 'react';
import { ArrowUpRight, Check, ChevronDown, CircleSlash, Loader2, Square, Trash2, X } from 'lucide-react';
import type { StepResult } from '@/canvas/workflow';
import { NODE_META } from '@/components/canvas/nodeMeta';
import type { WorkflowRun, WorkflowRunner } from '@/hooks/useWorkflowRunner';

const STATUS_STYLE: Record<WorkflowRun['status'], string> = {
  running: 'text-accent',
  success: 'text-ok',
  error: 'text-err',
  cancelled: 'text-faint',
};

const when = (iso: string) => new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const took = (r: WorkflowRun) => (r.finished_at ? `${((new Date(r.finished_at).getTime() - new Date(r.started_at).getTime()) / 1000).toFixed(1)}s` : '');

function StepRow({ s, onHandoff }: { s: StepResult; onHandoff: (target: string, text: string) => void }) {
  const [open, setOpen] = useState(s.status === 'error');
  const M = NODE_META[s.kind];
  const body = s.error ?? s.output;
  return (
    <li className="hairline rounded-lg border bg-bg/60">
      <button onClick={() => setOpen((v) => !v)} disabled={!body} className="flex w-full items-center gap-2 px-2.5 py-2 text-left">
        <span className="flex h-5 w-5 shrink-0 items-center justify-center">
          {s.status === 'running' ? <Loader2 size={13} className="animate-spin text-accent" /> : s.status === 'success' ? <Check size={13} className="text-ok" /> : s.status === 'error' ? <X size={13} className="text-err" /> : <CircleSlash size={12} className="text-faint" />}
        </span>
        <M.icon size={12} className={M.tone} />
        <span className={`min-w-0 flex-1 truncate text-xs ${s.status === 'skipped' ? 'text-faint' : 'text-ink'}`}>{s.title}</span>
        {s.branch && <span className={`font-mono text-[10px] ${s.branch === 'true' ? 'text-ok' : 'text-err'}`}>{s.branch === 'true' ? 'yes' : 'no'}</span>}
        {s.ms != null && <span className="font-mono text-[10px] text-faint">{s.ms < 1000 ? `${s.ms}ms` : `${(s.ms / 1000).toFixed(1)}s`}</span>}
        {body && <ChevronDown size={12} className={`text-faint transition-transform duration-150 ${open ? 'rotate-180' : ''}`} />}
      </button>
      {open && body && (
        <div className="animate-fade px-2.5 pb-2.5">
          <pre className={`scroll-thin max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md bg-line/[0.05] p-2 font-mono text-[10.5px] leading-relaxed ${s.error ? 'text-err' : 'text-dim'}`}>{body}</pre>
          {s.target && s.status === 'success' && s.output && (
            <button onClick={() => onHandoff(s.target!, s.output!)} className="btn-primary mt-2 !py-1 text-[11px]">
              Open in {s.target === 'motion' ? 'Motion' : s.target === 'build' ? 'Build' : 'Cinema'} <ArrowUpRight size={11} />
            </button>
          )}
        </div>
      )}
    </li>
  );
}

export default function RunPanel({ runner, onHandoff, onClose }: { runner: WorkflowRunner; onHandoff: (target: string, text: string) => void; onClose: () => void }) {
  const [viewId, setViewId] = useState<string | null>(null);
  const live = runner.run;
  const shown = (live?.status === 'running' && live) || (viewId && runner.history.find((r) => r.id === viewId)) || live;

  return (
    <div className="flex h-full flex-col bg-surface">
      <div className="hairline flex items-center gap-2 border-b px-4 py-3">
        <p className="font-display text-sm font-medium tracking-tight">Runs</p>
        {runner.running && (
          <button onClick={runner.cancel} className="btn-ghost ml-auto !py-1 text-[11px] hover:!text-err">
            <Square size={11} /> Stop
          </button>
        )}
        <button onClick={onClose} className={`btn-ghost !p-1.5 ${runner.running ? '' : 'ml-auto'}`} aria-label="Close runs">
          <X size={14} />
        </button>
      </div>

      <div className="scroll-thin flex-1 overflow-y-auto p-3">
        {shown ? (
          <div key={shown.id} className="animate-fade">
            <div className="mb-2 flex items-baseline gap-2">
              <span className={`font-mono text-[10px] uppercase tracking-wider ${STATUS_STYLE[shown.status]}`}>{shown.status}</span>
              <span className="truncate text-xs text-dim">{shown.workflow}</span>
              <span className="ml-auto shrink-0 font-mono text-[10px] text-faint">
                {shown.trigger} · {took(shown) || when(shown.started_at)}
              </span>
            </div>
            {shown.steps.length ? (
              <ul className="space-y-1.5">
                {shown.steps.map((s) => (
                  <StepRow key={s.id} s={s} onHandoff={onHandoff} />
                ))}
              </ul>
            ) : (
              <p className="text-xs text-faint">Starting…</p>
            )}
          </div>
        ) : (
          <div className="py-10 text-center">
            <p className="font-display text-sm tracking-tight">No runs yet</p>
            <p className="mt-1 text-xs text-dim">Press Run to execute the workflow. Each step's result appears here.</p>
          </div>
        )}

        <div className="hairline mt-5 border-t pt-3">
          <p className="label-mono mb-2">History</p>
          {runner.historyError && <p className="mb-2 text-[11px] text-err">{runner.historyError}</p>}
          {!runner.history.length && !runner.historyError && <p className="text-[11px] text-faint">Finished runs are saved here.</p>}
          <ul className="space-y-0.5">
            {runner.history.map((r) => (
              <li key={r.id} className={`group flex items-center rounded-md transition-colors duration-[120ms] ${shown?.id === r.id ? 'bg-line/[0.07]' : 'hover:bg-line/[0.04]'}`}>
                <button onClick={() => setViewId(r.id)} className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left">
                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${r.status === 'success' ? 'bg-ok' : r.status === 'error' ? 'bg-err' : r.status === 'running' ? 'bg-accent' : 'bg-faint'}`} />
                  <span className="min-w-0 flex-1 truncate text-xs text-dim">{r.workflow}</span>
                  <span className="shrink-0 font-mono text-[10px] text-faint">{when(r.started_at)}</span>
                </button>
                <button onClick={() => runner.deleteRun(r.id)} className="btn-ghost mr-1 !p-1 opacity-0 transition-opacity duration-[120ms] hover:!text-err focus:opacity-100 group-hover:opacity-100" aria-label="Delete run">
                  <Trash2 size={11} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
