import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Clock, GitBranch, Loader2, Pause, Play, RefreshCw, Square, Users, X, XCircle } from 'lucide-react';
import { controlWorkerRun, listWorkerRuns, startWorkerRun, writeProjectFile, type WorkerRunDoc } from '@/lib/computerClient';

export default function WorkersModal({
  onClose,
  projectId,
  conversationId,
}: {
  onClose: () => void;
  projectId: string;
  conversationId?: string | null;
}) {
  const [runs, setRuns] = useState<WorkerRunDoc[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    try {
      const list = await listWorkerRuns();
      setRuns(list);
      if (!selectedId && list.length > 0) setSelectedId(list[0].run_id);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [selectedId]);

  useEffect(() => {
    void refresh();
    const id = window.setInterval(() => void refresh(), 2500);
    return () => window.clearInterval(id);
  }, [refresh]);

  const launchThreeWorkerBenchmark = async () => {
    setBusy(true);
    setError('');
    try {
      await writeProjectFile(
        projectId,
        'tests/test_worker_suite.py',
        [
          'import time, unittest',
          'class WorkerSuite(unittest.TestCase):',
          '    def test_parallel_sum(self):',
          '        time.sleep(0.3)',
          '        self.assertEqual(sum(range(51)), 1275)',
          'if __name__ == "__main__":',
          '    unittest.main()',
        ].join('\n'),
        conversationId,
      );
      const created = await startWorkerRun({
        title: `3-Worker Concurrent Pipeline (${projectId})`,
        project_id: projectId,
        conversation_id: conversationId || undefined,
        max_concurrency: 4,
        workers: [
          {
            worker_id: 'w1_docs',
            name: 'Document Analyst',
            responsibility: 'Synthesize project architecture & test manifest',
            kind: 'document_analysis',
            params: {
              inline_text: `# Project ${projectId}\n## Parallel Execution\nVerifies concurrent document, Docker sandbox, and procedural media workers.\n`,
              min_work_seconds: 0.4,
              output_path: 'reports/w1_architecture_digest.md',
            },
            target_paths: ['reports/w1_architecture_digest.md'],
          },
          {
            worker_id: 'w2_tests',
            name: 'Docker Sandbox Tester',
            responsibility: 'Execute unit tests inside hardened python:3.11-slim container',
            kind: 'sandbox_exec',
            params: {
              command: ['python3', '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
              require_high_security: true,
              receipt_output_path: 'reports/w2_docker_test_receipt.json',
            },
            target_paths: ['reports/w2_docker_test_receipt.json'],
          },
          {
            worker_id: 'w3_media',
            name: 'Procedural Media Renderer',
            responsibility: 'Render & verify 720x1280 bt709 MP4 + AAC audio',
            kind: 'procedural_media',
            params: {
              duration_sec: 2.0,
              width: 720,
              height: 1280,
              output_path: 'renders/w3_procedural_reel.mp4',
            },
            target_paths: ['renders/w3_procedural_reel.mp4'],
          },
          {
            worker_id: 'w4_review',
            name: 'Independent Artifact Verifier',
            responsibility: 'Verify all 3 concurrent worker artifacts after DAG wave completes',
            kind: 'artifact_review',
            depends_on: ['w1_docs', 'w2_tests', 'w3_media'],
          },
        ],
      });
      setSelectedId(created.run_id);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const act = async (runId: string, action: 'pause' | 'resume' | 'cancel') => {
    setBusy(true);
    setError('');
    try {
      await controlWorkerRun(runId, action);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const current = runs.find((r) => r.run_id === selectedId) ?? runs[0] ?? null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Parallel Workers Workspace">
      <div className="hairline flex h-[84vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-surface shadow-2xl">
        <div className="hairline flex flex-wrap items-center gap-2 border-b px-4 py-3">
          <Users size={15} className="text-accent" />
          <h2 className="font-display text-sm font-semibold text-ink">Parallel Workers</h2>
          <span className="rounded bg-bg px-2 py-0.5 font-mono text-[10px] text-dim">
            project: {projectId}
          </span>
          <div className="ml-auto flex items-center gap-1.5">
            <button onClick={() => void launchThreeWorkerBenchmark()} disabled={busy} className="btn-primary !px-2.5 !py-1 text-xs">
              <Play size={12} /> Run 3 Concurrent Local Workers
            </button>
            <button onClick={() => void refresh()} className="btn-ghost !p-1.5" aria-label="Refresh worker runs">
              <RefreshCw size={13} />
            </button>
            <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close workers panel">
              <X size={15} />
            </button>
          </div>
        </div>

        {error && <div className="mx-4 mt-2.5 rounded-lg border border-err/30 bg-err/10 px-3 py-1.5 text-xs text-err">{error}</div>}

        <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[260px_1fr]">
          <div className="hairline scroll-thin overflow-y-auto border-b p-2.5 md:border-b-0 md:border-r">
            {runs.length === 0 ? (
              <p className="p-2 text-xs text-faint">No worker runs yet. Launch a concurrent DAG pipeline above.</p>
            ) : (
              runs.map((r) => (
                <button
                  key={r.run_id}
                  onClick={() => setSelectedId(r.run_id)}
                  className={`mb-1.5 w-full rounded-xl p-2.5 text-left transition-colors ${current?.run_id === r.run_id ? 'bg-accent/15 text-ink' : 'hover:bg-line/[0.05] text-dim'}`}
                >
                  <div className="truncate text-xs font-medium text-ink">{r.title}</div>
                  <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[10px] text-faint">
                    <span className={r.status === 'completed' ? 'text-ok' : r.status === 'failed' ? 'text-err' : 'text-accent'}>
                      {r.status}
                    </span>
                    <span>·</span>
                    <span>{r.workers.length} workers</span>
                  </div>
                </button>
              ))
            )}
          </div>

          <div className="scroll-thin flex min-h-0 flex-col gap-3 overflow-y-auto p-4">
            {!current ? (
              <div className="flex flex-1 items-center justify-center text-xs text-faint">
                Select or launch a multi-worker DAG run to inspect real concurrent worker timelines and verified artifacts.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-display text-sm font-semibold text-ink">{current.title}</div>
                    <div className="font-mono text-[10.5px] text-faint">
                      {current.run_id} · mode={current.execution_classification} · status={current.status}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {current.status === 'running' && (
                      <button onClick={() => void act(current.run_id, 'pause')} className="btn-ghost !px-2 !py-1 text-xs">
                        <Pause size={12} /> Pause
                      </button>
                    )}
                    {(current.status === 'paused' || current.status === 'interrupted' || current.status === 'failed') && (
                      <button onClick={() => void act(current.run_id, 'resume')} className="btn-ghost !px-2 !py-1 text-xs text-ok">
                        <Play size={12} /> Resume
                      </button>
                    )}
                    {(current.status === 'running' || current.status === 'paused') && (
                      <button onClick={() => void act(current.run_id, 'cancel')} className="btn-ghost !px-2 !py-1 text-xs text-err">
                        <Square size={12} /> Cancel
                      </button>
                    )}
                  </div>
                </div>

                {current.review_summary && (
                  <div className="rounded-xl border border-ok/30 bg-ok/10 px-3 py-2 font-mono text-[11px] text-ink">
                    Verdict: <strong>{current.review_summary.verdict}</strong> · Verified artifacts: {current.review_summary.verified_file_count} · Peak concurrent workers: {current.review_summary.max_concurrent_workers} · Overlap verified: {String(current.review_summary.overlapping_concurrency_verified)}
                  </div>
                )}

                <div className="space-y-2.5">
                  {current.workers.map((w) => (
                    <div key={w.worker_id} className="hairline rounded-xl border bg-bg/50 p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        {w.status === 'completed' ? (
                          <CheckCircle2 size={14} className="text-ok" />
                        ) : w.status === 'running' ? (
                          <Loader2 size={14} className="animate-spin text-accent" />
                        ) : w.status === 'failed' ? (
                          <XCircle size={14} className="text-err" />
                        ) : (
                          <Clock size={14} className="text-faint" />
                        )}
                        <span className="text-xs font-semibold text-ink">{w.name}</span>
                        <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-[10px] text-dim">{w.kind}</span>
                        <span className="rounded border border-line/15 px-1.5 py-0.5 font-mono text-[10px] text-faint">{w.execution_mode}</span>
                        <span className="ml-auto font-mono text-[10.5px] text-dim">
                          {w.status} · {w.elapsed_ms} ms
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-dim">{w.responsibility}</p>
                      {w.depends_on.length > 0 && (
                        <div className="mt-1 flex items-center gap-1 font-mono text-[10px] text-faint">
                          <GitBranch size={11} /> depends on: {w.depends_on.join(', ')}
                        </div>
                      )}
                      {w.output?.summary && (
                        <div className="mt-1.5 rounded bg-surface/80 px-2.5 py-1 font-mono text-[11px] text-ok">{w.output.summary}</div>
                      )}
                      {w.generated_files.length > 0 && (
                        <div className="mt-1 font-mono text-[10.5px] text-accent">
                          Files: {w.generated_files.join(', ')}
                        </div>
                      )}
                      {w.tool_activity.length > 0 && (
                        <div className="mt-1 font-mono text-[10px] text-faint">
                          Activity: {w.tool_activity.join(' -> ')}
                        </div>
                      )}
                      {w.errors.length > 0 && (
                        <div className="mt-1 font-mono text-[10.5px] text-err">
                          Errors: {w.errors.join(' | ')}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
