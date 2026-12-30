import { useCallback, useEffect, useState } from 'react';
import { Brain, CalendarClock, Globe, Loader2, Pause, Play, Plus, RefreshCw, Search, Trash2, X } from 'lucide-react';
import {
  controlAutopilotSchedule,
  createAutopilotSchedule,
  createBrowserTask,
  createMemory,
  deleteMemory,
  getBrowserTask,
  listAutopilotJobs,
  listAutopilotSchedules,
  listMemories,
  runAutopilotJobNow,
  searchMemories,
  type AutopilotJob,
  type AutopilotSchedule,
  type BrowserTaskSummary,
  type MemoryItem,
  type MemoryScope,
  type MemoryType,
} from '@/lib/platformClient';

interface Props {
  onClose: () => void;
  projectId: string;
}

type Tab = 'memory' | 'autopilot' | 'browser';

export default function PlatformHubModal({ onClose, projectId }: Props) {
  const [tab, setTab] = useState<Tab>('memory');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Memory state
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [memQuery, setMemQuery] = useState('');
  const [memText, setMemText] = useState('');
  const [memScope, setMemScope] = useState<MemoryScope>('user');
  const [memType, setMemType] = useState<MemoryType>('preference');

  // Autopilot state
  const [schedules, setSchedules] = useState<AutopilotSchedule[]>([]);
  const [jobs, setJobs] = useState<AutopilotJob[]>([]);
  const [schedName, setSchedName] = useState('');
  const [schedGoal, setSchedGoal] = useState('');
  const [schedMinutes, setSchedMinutes] = useState(60);

  // Browser operator state
  const [brObjective, setBrObjective] = useState('');
  const [brUrl, setBrUrl] = useState('');
  const [brTasks, setBrTasks] = useState<BrowserTaskSummary[]>([]);

  const refreshMemory = useCallback(async (q = '') => {
    setBusy(true);
    setError('');
    try {
      if (q.trim()) {
        const hits = await searchMemories(q.trim(), { projectId, limit: 25 });
        setMemories(hits.map((h) => h.record));
      } else {
        setMemories(await listMemories({ limit: 40 }));
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [projectId]);

  const refreshAutopilot = useCallback(async () => {
    setBusy(true);
    setError('');
    try {
      const [s, j] = await Promise.all([listAutopilotSchedules(), listAutopilotJobs()]);
      setSchedules(s);
      setJobs(j);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (tab === 'memory') void refreshMemory();
    else if (tab === 'autopilot') void refreshAutopilot();
  }, [tab, refreshMemory, refreshAutopilot]);

  const handleAddMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!memText.trim()) return;
    setBusy(true);
    setError('');
    try {
      await createMemory({
        content: memText.trim(),
        scope: memScope,
        memoryType: memType,
        projectId: memScope === 'project' ? projectId : undefined,
      });
      setMemText('');
      setNotice('Saved to durable memory.');
      await refreshMemory(memQuery);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleAddSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!schedName.trim() || !schedGoal.trim()) return;
    setBusy(true);
    setError('');
    try {
      await createAutopilotSchedule({
        name: schedName.trim(),
        goal: schedGoal.trim(),
        intervalSeconds: Math.max(1, schedMinutes) * 60,
        timezone: 'Asia/Kathmandu',
      });
      setSchedName('');
      setSchedGoal('');
      setNotice('Recurring Autopilot schedule active (Asia/Kathmandu).');
      await refreshAutopilot();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchBrowser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!brObjective.trim()) return;
    setBusy(true);
    setError('');
    try {
      const created = await createBrowserTask(brObjective.trim(), brUrl.trim() || undefined);
      const detail = await getBrowserTask(created.taskId).catch(() => created);
      setBrTasks((prev) => [detail, ...prev.filter((t) => t.taskId !== detail.taskId)]);
      setBrObjective('');
      setNotice(`Browser session ${detail.taskId} (${detail.state}) initialized.`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Memory, Autopilot & Browser Hub">
      <div className="hairline flex h-[84vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border bg-surface shadow-2xl">
        <div className="hairline flex flex-wrap items-center gap-2 border-b px-4 py-3">
          <Brain size={15} className="text-accent" />
          <h2 className="font-display text-sm font-semibold text-ink">Memory & Autopilot</h2>
          <div className="ml-2 flex items-center gap-1 rounded-lg bg-bg p-0.5" role="tablist">
            {([
              ['memory', 'Memory', Brain],
              ['autopilot', 'Autopilot', CalendarClock],
              ['browser', 'Browser Tasks', Globe],
            ] as const).map(([id, label, Icon]) => (
              <button
                key={id}
                role="tab"
                aria-selected={tab === id}
                onClick={() => {
                  setError('');
                  setNotice('');
                  setTab(id);
                }}
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs transition-colors ${tab === id ? 'bg-surface font-medium text-ink shadow-sm' : 'text-faint hover:text-dim'}`}
              >
                <Icon size={12} /> {label}
              </button>
            ))}
          </div>
          <button
            onClick={() => (tab === 'memory' ? void refreshMemory(memQuery) : tab === 'autopilot' ? void refreshAutopilot() : undefined)}
            disabled={busy}
            className="btn-ghost ml-auto !px-2 !py-1 text-xs"
            title="Refresh"
          >
            <RefreshCw size={12} className={busy ? 'animate-spin' : ''} /> Refresh
          </button>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close Memory and Autopilot hub">
            <X size={15} />
          </button>
        </div>

        <div className="scroll-thin flex-1 space-y-4 overflow-y-auto p-4">
          {error && <div className="rounded-lg border border-err/30 bg-err/10 px-3 py-2 text-xs text-err">{error}</div>}
          {notice && <div className="rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok">{notice}</div>}

          {tab === 'memory' && (
            <>
              <form onSubmit={(e) => void handleAddMemory(e)} className="hairline space-y-2.5 rounded-xl border bg-bg/50 p-3">
                <div className="text-xs font-medium text-ink">Save durable memory (recalled automatically across chats)</div>
                <textarea
                  value={memText}
                  onChange={(e) => setMemText(e.target.value)}
                  rows={2}
                  placeholder="e.g. Prefer 60fps 3D orbital graphics with dark obsidian palettes and zero katana text templates."
                  className="field w-full resize-none !text-xs"
                  required
                />
                <div className="flex flex-wrap items-center gap-2">
                  <select value={memScope} onChange={(e) => setMemScope(e.target.value as MemoryScope)} className="field !py-1 !text-xs" aria-label="Memory scope">
                    <option value="user">Personal (all chats)</option>
                    <option value="project">Project ({projectId})</option>
                  </select>
                  <select value={memType} onChange={(e) => setMemType(e.target.value as MemoryType)} className="field !py-1 !text-xs" aria-label="Memory type">
                    <option value="preference">Preference</option>
                    <option value="fact">Fact</option>
                    <option value="instruction">Instruction</option>
                    <option value="procedure">Procedure</option>
                  </select>
                  <button type="submit" disabled={busy || !memText.trim()} className="btn-primary ml-auto !px-3 !py-1.5 text-xs">
                    <Plus size={12} /> Save memory
                  </button>
                </div>
              </form>

              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <Search size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
                  <input
                    value={memQuery}
                    onChange={(e) => setMemQuery(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && void refreshMemory(memQuery)}
                    placeholder="Hybrid FTS + semantic memory search…"
                    className="field w-full !py-1.5 !pl-7 !text-xs"
                  />
                </div>
                <button onClick={() => void refreshMemory(memQuery)} disabled={busy} className="btn-ghost border border-line/15 !px-3 !py-1.5 text-xs">
                  Search
                </button>
              </div>

              <div className="space-y-2">
                {memories.length === 0 ? (
                  <p className="py-8 text-center text-xs text-faint">No saved memories match yet. Save preferences above or ask HINA in Chat to remember something.</p>
                ) : (
                  memories.map((m) => (
                    <div key={m.id} className="hairline flex items-start justify-between gap-3 rounded-xl border bg-bg/40 p-3">
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                          <span className="rounded bg-accent/15 px-1.5 py-0.5 uppercase text-accent">{m.scope}</span>
                          <span className="rounded bg-line/[0.07] px-1.5 py-0.5 uppercase text-dim">{m.memory_type}</span>
                          {m.project_id && <span className="text-faint">project:{m.project_id}</span>}
                        </div>
                        <p className="text-xs leading-relaxed text-ink">{m.content}</p>
                      </div>
                      <button
                        onClick={() => void deleteMemory(m.id).then(() => refreshMemory(memQuery)).catch((e: Error) => setError(e.message))}
                        className="btn-ghost shrink-0 !p-1.5 text-faint hover:!text-err"
                        aria-label="Delete memory"
                        title="Delete memory"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </>
          )}

          {tab === 'autopilot' && (
            <>
              <form onSubmit={(e) => void handleAddSchedule(e)} className="hairline space-y-2.5 rounded-xl border bg-bg/50 p-3">
                <div className="text-xs font-medium text-ink">Schedule recurring proactive work (Asia/Kathmandu)</div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <input value={schedName} onChange={(e) => setSchedName(e.target.value)} placeholder="Schedule title (e.g. Daily Repo Audit)" className="field sm:col-span-2 !text-xs" required />
                  <label className="flex items-center gap-2 text-xs text-dim">
                    <span className="shrink-0">Every (min)</span>
                    <input type="number" min={1} max={10080} value={schedMinutes} onChange={(e) => setSchedMinutes(Number(e.target.value) || 60)} className="field w-full !py-1 !text-xs font-mono" />
                  </label>
                </div>
                <textarea value={schedGoal} onChange={(e) => setSchedGoal(e.target.value)} rows={2} placeholder="Goal to execute autonomously on schedule…" className="field w-full resize-none !text-xs" required />
                <div className="flex flex-wrap justify-end gap-2">
                  <button
                    type="button"
                    disabled={busy || !schedGoal.trim()}
                    onClick={() =>
                      void runAutopilotJobNow(schedGoal.trim())
                        .then(() => {
                          setNotice('One-shot background job queued.');
                          return refreshAutopilot();
                        })
                        .catch((e: Error) => setError(e.message))
                    }
                    className="btn-ghost border border-line/15 !px-3 !py-1.5 text-xs"
                  >
                    Run once now
                  </button>
                  <button type="submit" disabled={busy || !schedName.trim() || !schedGoal.trim()} className="btn-primary !px-3 !py-1.5 text-xs">
                    <Plus size={12} /> Create schedule
                  </button>
                </div>
              </form>

              <div className="space-y-2">
                <h3 className="label-mono">Active & Paused Schedules ({schedules.length})</h3>
                {schedules.length === 0 ? (
                  <p className="py-4 text-center text-xs text-faint">No recurring schedules configured yet.</p>
                ) : (
                  schedules.map((s) => (
                    <div key={s.schedule_id} className="hairline flex items-center justify-between gap-3 rounded-xl border bg-bg/40 p-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-xs font-semibold text-ink">{s.name}</span>
                          <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] uppercase ${s.status === 'ACTIVE' ? 'bg-ok/15 text-ok' : 'bg-warn/15 text-warn'}`}>{s.status}</span>
                          <span className="font-mono text-[10px] text-faint">{s.timezone}</span>
                        </div>
                        <p className="mt-0.5 truncate text-xs text-dim">{s.goal}</p>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          onClick={() =>
                            void controlAutopilotSchedule(s.schedule_id, s.status === 'ACTIVE' ? 'pause' : 'resume')
                              .then(refreshAutopilot)
                              .catch((e: Error) => setError(e.message))
                          }
                          className="btn-ghost !p-1.5"
                          title={s.status === 'ACTIVE' ? 'Pause schedule' : 'Resume schedule'}
                        >
                          {s.status === 'ACTIVE' ? <Pause size={13} /> : <Play size={13} />}
                        </button>
                        <button
                          onClick={() => void controlAutopilotSchedule(s.schedule_id, 'delete').then(refreshAutopilot).catch((e: Error) => setError(e.message))}
                          className="btn-ghost !p-1.5 text-faint hover:!text-err"
                          title="Delete schedule"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>

              {jobs.length > 0 && (
                <div className="space-y-1.5">
                  <h3 className="label-mono">Recent Background Jobs ({jobs.length})</h3>
                  {jobs.slice(0, 8).map((j) => (
                    <div key={j.job_id} className="hairline flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs">
                      <span className="truncate text-ink">{j.goal}</span>
                      <span className="shrink-0 rounded bg-line/[0.07] px-1.5 py-0.5 font-mono text-[10px] uppercase text-dim">{j.status}</span>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}

          {tab === 'browser' && (
            <>
              <form onSubmit={(e) => void handleLaunchBrowser(e)} className="hairline space-y-2.5 rounded-xl border bg-bg/50 p-3">
                <div className="text-xs font-medium text-ink">Launch isolated autonomous browser session (approval-gated for external actions)</div>
                <input value={brObjective} onChange={(e) => setBrObjective(e.target.value)} placeholder="Objective (e.g. Inspect homepage headings and verify responsive layout)" className="field w-full !text-xs" required />
                <div className="flex flex-wrap items-center gap-2">
                  <input value={brUrl} onChange={(e) => setBrUrl(e.target.value)} placeholder="Optional start URL (https://…)" className="field flex-1 !text-xs font-mono" />
                  <button type="submit" disabled={busy || !brObjective.trim()} className="btn-primary !px-3 !py-1.5 text-xs">
                    {busy ? <Loader2 size={12} className="animate-spin" /> : <Globe size={12} />} Launch session
                  </button>
                </div>
              </form>

              <div className="space-y-2">
                {brTasks.length === 0 ? (
                  <p className="py-6 text-center text-xs text-faint">No active browser sessions in this tab yet. Launch one above to inspect tabs and approval gates.</p>
                ) : (
                  brTasks.map((t) => (
                    <div key={t.taskId} className="hairline space-y-1 rounded-xl border bg-bg/40 p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{t.objective}</span>
                        <span className="rounded bg-accent/15 px-1.5 py-0.5 font-mono text-[10px] uppercase text-accent">{t.state}</span>
                      </div>
                      <div className="font-mono text-[11px] text-faint">
                        {t.taskId} {t.currentUrl || t.startUrl ? `· ${t.currentUrl || t.startUrl}` : ''} · {t.tabs?.length ?? 0} tab(s)
                      </div>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
