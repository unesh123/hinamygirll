import { useRef, useState } from 'react';
import { Loader2, Play, Square, Terminal, Trash2, X } from 'lucide-react';
import { streamSandboxExec } from '@/lib/deployClient';

interface TermLine {
  id: number;
  kind: 'cmd' | 'stdout' | 'stderr' | 'meta' | 'error';
  text: string;
}

const QUICK_CMDS = ['ls -la', 'git status', 'python3 --version', 'node --version', 'pytest -q'];

interface Props {
  projectId: string;
  onSyncFirst?: () => Promise<void>;
  onClose: () => void;
}

export default function TerminalDrawer({ projectId, onSyncFirst, onClose }: Props) {
  const [cmd, setCmd] = useState('ls -la');
  const [lines, setLines] = useState<TermLine[]>([
    { id: 0, kind: 'meta', text: `Connected to isolated sandbox workspace: ${projectId} (SSE streaming)` },
  ]);
  const [running, setRunning] = useState(false);
  const [exitCode, setExitCode] = useState<number | null>(null);
  const seqRef = useRef(1);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const push = (kind: TermLine['kind'], text: string) => {
    setLines((prev) => [...prev.slice(-400), { id: seqRef.current++, kind, text }]);
    requestAnimationFrame(() => endRef.current?.scrollIntoView({ behavior: 'auto' }));
  };

  const runCommand = async (rawCmd: string) => {
    const trimmed = rawCmd.trim();
    if (!trimmed || running) return;
    setRunning(true);
    setExitCode(null);
    push('cmd', `$ ${trimmed}`);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      if (onSyncFirst) {
        push('meta', 'Syncing project files to sandbox...');
        await onSyncFirst();
      }
      await streamSandboxExec(
        projectId,
        trimmed,
        (ev) => {
          if (ev.type === 'stdout' && ev.line !== undefined) push('stdout', ev.line);
          else if (ev.type === 'stderr' && ev.line !== undefined) push('stderr', ev.line);
          else if (ev.type === 'error' && ev.message) push('error', ev.message);
          else if (ev.type === 'meta' && ev.files_written !== undefined) {
            push('meta', `Synced ${ev.files_written} files (${ev.persistent ? 'persistent volume' : 'ephemeral'})`);
          } else if (ev.type === 'done') {
            setExitCode(ev.exit_code ?? -1);
            push(
              (ev.exit_code ?? -1) === 0 ? 'meta' : 'error',
              `exit ${ev.exit_code ?? -1}${ev.duration_ms ? ` · ${Math.round(ev.duration_ms)}ms` : ''}`,
            );
          }
        },
        ctrl.signal,
      );
    } catch (e) {
      if ((e as Error).name === 'AbortError') push('meta', 'Stopped by user.');
      else push('error', (e as Error).message);
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  };

  const stop = () => {
    abortRef.current?.abort();
  };

  return (
    <div className="hairline flex h-56 shrink-0 flex-col border-t bg-surface">
      <div className="hairline flex flex-wrap items-center gap-1.5 border-b px-2.5 py-1 text-[11px]">
        <Terminal size={12} className="text-accent" />
        <span className="font-medium text-ink">Sandbox Terminal</span>
        {exitCode !== null && (
          <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${exitCode === 0 ? 'bg-ok/15 text-ok' : 'bg-err/15 text-err'}`}>
            exit {exitCode}
          </span>
        )}
        <div className="ml-2 hidden items-center gap-1 md:flex">
          {QUICK_CMDS.map((q) => (
            <button
              key={q}
              disabled={running}
              onClick={() => {
                setCmd(q);
                void runCommand(q);
              }}
              className="rounded border border-line/15 px-1.5 py-0.5 font-mono text-[10px] text-faint hover:bg-line/[0.06] hover:text-ink disabled:opacity-40"
            >
              {q}
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-1">
          {running && (
            <button onClick={stop} className="btn-ghost !px-1.5 !py-0.5 text-[10px] text-err">
              <Square size={10} /> Stop
            </button>
          )}
          <button onClick={() => setLines([])} className="btn-ghost !p-1" title="Clear output" aria-label="Clear terminal">
            <Trash2 size={12} />
          </button>
          <button onClick={onClose} className="btn-ghost !p-1" title="Close terminal" aria-label="Close terminal">
            <X size={12} />
          </button>
        </div>
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto bg-bg px-3 py-2 font-mono text-[11px] leading-5">
        {lines.map((ln) => (
          <div
            key={ln.id}
            className={`whitespace-pre-wrap break-words ${
              ln.kind === 'cmd'
                ? 'font-semibold text-accent'
                : ln.kind === 'stderr' || ln.kind === 'error'
                  ? 'text-err'
                  : ln.kind === 'meta'
                    ? 'text-faint'
                    : 'text-ink'
            }`}
          >
            {ln.text || ' '}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void runCommand(cmd);
        }}
        className="hairline flex items-center gap-2 border-t bg-surface px-2.5 py-1.5"
      >
        <span className="font-mono text-xs text-accent">$</span>
        <input
          value={cmd}
          onChange={(e) => setCmd(e.target.value)}
          disabled={running}
          placeholder="Run sandbox command (npm run build, npx tsc --noEmit, pytest -q, git status...)"
          className="min-w-0 flex-1 bg-transparent font-mono text-xs text-ink outline-none placeholder:text-faint"
        />
        <button type="submit" disabled={running || !cmd.trim()} className="btn-primary !px-2 !py-0.5 text-[11px]">
          {running ? <Loader2 size={11} className="animate-spin" /> : <Play size={11} />} Run
        </button>
      </form>
    </div>
  );
}
