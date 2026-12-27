import { useCallback, useEffect, useState } from 'react';
import {
  Archive,
  CheckCircle2,
  Cpu,
  Download,
  FileCode2,
  FolderPlus,
  History,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Share2,
  Square,
  Terminal,
  Trash2,
  X,
  XCircle,
} from 'lucide-react';
import {
  createComputerProject,
  createProjectSnapshot,
  deleteProjectFile,
  execInProject,
  listComputerProjects,
  listExecHistory,
  listProjectFiles,
  listProjectSnapshots,
  listRunningProcesses,
  projectZipExportUrl,
  publishFileToLibrary,
  readProjectFile,
  restoreProjectSnapshot,
  stopRunningProcess,
  writeProjectFile,
  type ActiveProcess,
  type ComputerFileEntry,
  type ComputerProject,
  type ComputerSnapshot,
  type ExecReceipt,
} from '@/lib/computerClient';
import { getLocalRuntimes, type LocalRuntimeInfo } from '@/lib/resourceClient';

type CompTab = 'files' | 'terminal' | 'snapshots' | 'runtimes';

const fmtBytes = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(2)} MB` : `${Math.max(0, Math.round(b / 1e3))} KB`);

export default function ComputerModal({
  onClose,
  projectId,
  onSelectProject,
  conversationId,
}: {
  onClose: () => void;
  projectId: string;
  onSelectProject: (id: string) => void;
  conversationId?: string | null;
}) {
  const [tab, setTab] = useState<CompTab>('files');
  const [projects, setProjects] = useState<ComputerProject[]>([]);
  const [currentProj, setCurrentProj] = useState<ComputerProject | null>(null);
  const [newProjName, setNewProjName] = useState('');
  const [files, setFiles] = useState<ComputerFileEntry[]>([]);
  const [manifests, setManifests] = useState<{ path: string; preview: string }[]>([]);
  const [activePath, setActivePath] = useState('');
  const [editorText, setEditorText] = useState('');
  const [newFilePath, setNewFilePath] = useState('');
  const [cmdInput, setCmdInput] = useState('python3 --version');
  const [history, setHistory] = useState<ExecReceipt[]>([]);
  const [processes, setProcesses] = useState<ActiveProcess[]>([]);
  const [snapshots, setSnapshots] = useState<ComputerSnapshot[]>([]);
  const [snapLabel, setSnapLabel] = useState('');
  const [runtimes, setRuntimes] = useState<LocalRuntimeInfo[]>([]);
  const [installedCount, setInstalledCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  const loadWorkspace = useCallback(async () => {
    setError('');
    try {
      const [projs, tree, hist, procs, snaps, rts] = await Promise.all([
        listComputerProjects(),
        listProjectFiles(projectId),
        listExecHistory(projectId),
        listRunningProcesses(projectId),
        listProjectSnapshots(projectId),
        getLocalRuntimes(),
      ]);
      setProjects(projs);
      setCurrentProj(tree.project);
      setFiles(tree.files);
      setManifests(tree.manifests);
      setHistory(hist);
      setProcesses(procs);
      setSnapshots(snaps);
      setRuntimes(rts.runtimes ?? []);
      setInstalledCount(rts.installed_count ?? 0);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [projectId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const openFile = async (path: string) => {
    setError('');
    try {
      const f = await readProjectFile(projectId, path);
      setActivePath(f.path);
      setEditorText(f.content);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const saveFile = async (targetPath?: string) => {
    const p = (targetPath || activePath || newFilePath).trim();
    if (!p) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await writeProjectFile(projectId, p, editorText, conversationId);
      setActivePath(p);
      setNewFilePath('');
      setNotice(`Saved ${p}`);
      await loadWorkspace();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const removeFile = async (path: string) => {
    setBusy(true);
    setError('');
    try {
      await deleteProjectFile(projectId, path);
      if (activePath === path) {
        setActivePath('');
        setEditorText('');
      }
      await loadWorkspace();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const createProj = async () => {
    const slug = newProjName.trim();
    if (!slug) return;
    setBusy(true);
    setError('');
    try {
      const created = await createComputerProject(slug, slug, conversationId);
      setNewProjName('');
      onSelectProject(created.project_id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const runCommand = async () => {
    if (!cmdInput.trim()) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const receipt = await execInProject(projectId, cmdInput.trim(), true);
      setNotice(`Command finished (${receipt.backend_type}, exit ${receipt.exit_code}, ${receipt.duration_ms} ms)`);
      await loadWorkspace();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const takeSnapshot = async () => {
    setBusy(true);
    setError('');
    try {
      const s = await createProjectSnapshot(projectId, snapLabel.trim() || 'Manual checkpoint');
      setSnapLabel('');
      setNotice(`Snapshot ${s.snapshot_id} saved (${s.file_count} files)`);
      await loadWorkspace();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const restoreSnap = async (snapId: string) => {
    setBusy(true);
    setError('');
    try {
      await restoreProjectSnapshot(projectId, snapId);
      setNotice(`Restored snapshot ${snapId} (auto-backup created)`);
      if (activePath) {
        await openFile(activePath).catch(() => {
          setActivePath('');
          setEditorText('');
        });
      }
      await loadWorkspace();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const publishToLib = async () => {
    if (!activePath) return;
    setBusy(true);
    setError('');
    try {
      const res = await publishFileToLibrary(projectId, activePath, conversationId);
      setNotice(`Published ${activePath} to Library (${res.resource_id})`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const usedBytes = currentProj?.storage_usage_bytes ?? 0;
  const quotaBytes = currentProj?.quota_bytes ?? 100 * 1024 * 1024;
  const usagePct = Math.min(100, Math.round((usedBytes / Math.max(1, quotaBytes)) * 100));

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Persistent Personal Computer">
      <div className="hairline flex h-[86vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-surface shadow-2xl">
        <div className="hairline flex flex-wrap items-center gap-2 border-b px-4 py-3">
          <Terminal size={15} className="text-accent" />
          <h2 className="font-display text-sm font-semibold text-ink">Persistent Computer</h2>
          <select
            value={projectId}
            onChange={(e) => onSelectProject(e.target.value)}
            aria-label="Active workspace project"
            className="field !py-1 !text-xs font-mono"
          >
            {projects.map((p) => (
              <option key={p.project_id} value={p.project_id}>
                {p.project_id} ({p.file_count} files)
              </option>
            ))}
            {!projects.some((p) => p.project_id === projectId) && <option value={projectId}>{projectId}</option>}
          </select>

          <div className="flex items-center gap-1 rounded-lg bg-bg p-0.5">
            {([
              ['files', 'Files & Editor'],
              ['terminal', 'Sandbox Terminal'],
              ['snapshots', 'Snapshots'],
              ['runtimes', `Runtimes (${installedCount}/${runtimes.length || 8})`],
            ] as [CompTab, string][]).map(([id, label]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`rounded-md px-2.5 py-1 text-xs ${tab === id ? 'bg-surface font-medium text-ink' : 'text-faint hover:text-dim'}`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="ml-auto flex items-center gap-1.5">
            <span className="hidden font-mono text-[10.5px] text-faint sm:inline">
              {fmtBytes(usedBytes)} / {fmtBytes(quotaBytes)} ({usagePct}%)
            </span>
            <a href={projectZipExportUrl(projectId)} download className="btn-ghost !px-2 !py-1 text-xs">
              <Download size={12} /> Export ZIP
            </a>
            <button onClick={() => void loadWorkspace()} className="btn-ghost !p-1.5" aria-label="Refresh workspace">
              <RefreshCw size={13} />
            </button>
            <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close computer workspace">
              <X size={15} />
            </button>
          </div>
        </div>

        {error && <div className="mx-4 mt-2.5 rounded-lg border border-err/30 bg-err/10 px-3 py-1.5 text-xs text-err">{error}</div>}
        {notice && <div className="mx-4 mt-2.5 rounded-lg border border-ok/30 bg-ok/10 px-3 py-1.5 text-xs text-ok">{notice}</div>}

        {tab === 'files' && (
          <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[270px_1fr]">
            <div className="hairline scroll-thin flex flex-col overflow-y-auto border-b p-3 md:border-b-0 md:border-r">
              <div className="mb-2 flex items-center gap-1">
                <input
                  value={newProjName}
                  onChange={(e) => setNewProjName(e.target.value)}
                  placeholder="New project slug…"
                  className="field flex-1 !py-1 !text-xs"
                />
                <button onClick={() => void createProj()} disabled={busy || !newProjName.trim()} className="btn-ghost !px-2 !py-1 text-xs" aria-label="Create project">
                  <FolderPlus size={13} />
                </button>
              </div>
              <div className="mb-2 flex items-center gap-1">
                <input
                  value={newFilePath}
                  onChange={(e) => setNewFilePath(e.target.value)}
                  placeholder="src/main.py…"
                  aria-label="New file path"
                  className="field flex-1 !py-1 !text-xs font-mono"
                />
                <button
                  onClick={() => {
                    if (newFilePath.trim()) {
                      setActivePath(newFilePath.trim());
                      setEditorText('');
                    }
                  }}
                  className="btn-primary !px-2 !py-1 text-xs"
                  aria-label="New file"
                >
                  <Plus size={12} />
                </button>
              </div>

              <div className="mt-1 space-y-1">
                {files.filter((f) => f.type === 'file').length === 0 ? (
                  <p className="p-2 text-xs text-faint">Empty project volume. Create a file or import from Library.</p>
                ) : (
                  files
                    .filter((f) => f.type === 'file')
                    .map((f) => (
                      <div
                        key={f.path}
                        className={`flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs ${activePath === f.path ? 'bg-accent/15 text-ink' : 'text-dim hover:bg-line/[0.05]'}`}
                      >
                        <button onClick={() => void openFile(f.path)} className="flex min-w-0 flex-1 items-center gap-1.5 text-left font-mono text-[11px]">
                          <FileCode2 size={12} className="shrink-0 text-accent" />
                          <span className="truncate">{f.path}</span>
                        </button>
                        <span className="font-mono text-[10px] text-faint">{fmtBytes(f.size_bytes)}</span>
                        <button onClick={() => void removeFile(f.path)} className="text-faint hover:text-err" aria-label={`Delete ${f.path}`}>
                          <Trash2 size={11} />
                        </button>
                      </div>
                    ))
                )}
              </div>

              {manifests.length > 0 && (
                <div className="mt-auto border-t border-line/10 pt-2">
                  <div className="font-mono text-[10px] uppercase text-faint">Detected manifests</div>
                  {manifests.map((m) => (
                    <div key={m.path} className="font-mono text-[10.5px] text-ok">{m.path}</div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex min-h-0 flex-col p-4">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-xs text-ink">{activePath || 'Select or create a file to edit'}</span>
                {activePath && (
                  <div className="flex items-center gap-1.5">
                    <button onClick={() => void publishToLib()} disabled={busy} className="btn-ghost !px-2.5 !py-1 text-xs">
                      <Share2 size={12} /> Sync to Library
                    </button>
                    <button onClick={() => void saveFile()} disabled={busy} className="btn-primary !px-3 !py-1 text-xs">
                      <Save size={12} /> Save file
                    </button>
                  </div>
                )}
              </div>
              <textarea
                value={editorText}
                onChange={(e) => setEditorText(e.target.value)}
                placeholder="Write code, config, or tests stored in your persistent project volume…"
                aria-label="Workspace code editor"
                className="field min-h-0 flex-1 resize-none font-mono !text-xs leading-relaxed"
              />
            </div>
          </div>
        )}

        {tab === 'terminal' && (
          <div className="scroll-thin flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
            <div className="flex items-center gap-2">
              <input
                value={cmdInput}
                onChange={(e) => setCmdInput(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void runCommand()}
                placeholder="python3 -m unittest discover -s tests -v"
                aria-label="Sandbox terminal command"
                className="field flex-1 font-mono !text-xs"
              />
              <button onClick={() => void runCommand()} disabled={busy} className="btn-primary !px-3 !py-1.5 text-xs">
                <Play size={12} /> Run in Docker Sandbox
              </button>
            </div>
            <p className="font-mono text-[10.5px] text-faint">
              Commands execute inside disposable non-root Docker containers (--network=none, --cap-drop=ALL, --pull=never) mounted against your persistent project files. Fails closed (HTTP 503) if Docker is unavailable.
            </p>

            {processes.length > 0 && (
              <div className="rounded-xl border border-warn/30 bg-warn/10 p-3">
                <div className="mb-1.5 font-mono text-xs font-medium text-warn">Running processes ({processes.length})</div>
                {processes.map((p) => (
                  <div key={p.exec_id} className="flex items-center justify-between font-mono text-xs text-ink">
                    <span>{p.command.join(' ')} ({p.backend_type})</span>
                    <button onClick={() => void stopRunningProcess(p.exec_id).then(loadWorkspace)} className="btn-ghost !px-2 !py-0.5 text-err">
                      <Square size={11} /> Stop
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              {history.length === 0 ? (
                <p className="text-xs text-faint">No execution receipts recorded for {projectId} yet.</p>
              ) : (
                history.map((h) => (
                  <div key={h.exec_id} className="hairline rounded-xl border bg-bg/60 p-3 font-mono text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <span className="font-semibold text-ink">$ {h.command.join(' ')}</span>
                      <span className={h.exit_code === 0 ? 'text-ok' : 'text-err'}>
                        exit {h.exit_code} · {h.backend_type} · {h.duration_ms} ms
                      </span>
                    </div>
                    {(h.stdout || h.stderr) && (
                      <pre className="mt-2 max-h-44 overflow-auto whitespace-pre-wrap rounded bg-black/30 p-2 text-[11px] text-dim">
                        {[h.stdout, h.stderr].filter(Boolean).join('\n')}
                      </pre>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {tab === 'snapshots' && (
          <div className="scroll-thin flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
            <div className="flex items-center gap-2">
              <input
                value={snapLabel}
                onChange={(e) => setSnapLabel(e.target.value)}
                placeholder="Snapshot label (e.g., before refactor)…"
                aria-label="Snapshot label"
                className="field flex-1 !text-xs"
              />
              <button onClick={() => void takeSnapshot()} disabled={busy} className="btn-primary !px-3 !py-1.5 text-xs">
                <Archive size={12} /> Create snapshot
              </button>
            </div>
            <div className="space-y-2">
              {snapshots.length === 0 ? (
                <p className="text-xs text-faint">No snapshots yet. Create a checkpoint to enable instant version rollback.</p>
              ) : (
                snapshots.map((s) => (
                  <div key={s.snapshot_id} className="hairline flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-bg/50 px-3 py-2.5">
                    <div>
                      <div className="text-xs font-medium text-ink">{s.label}</div>
                      <div className="font-mono text-[10.5px] text-faint">
                        {s.snapshot_id} · {s.file_count} files · {fmtBytes(s.workspace_bytes)} · {new Date(s.created_at).toLocaleString()}
                      </div>
                    </div>
                    <button onClick={() => void restoreSnap(s.snapshot_id)} disabled={busy} className="btn-ghost !px-2.5 !py-1 text-xs">
                      <RotateCcw size={12} /> Restore
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {tab === 'runtimes' && (
          <div className="scroll-thin flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
            <div className="flex items-center gap-2 text-xs text-dim">
              <Cpu size={14} className="text-accent" />
              <span>Honest live probe of installed host runtimes (zero unauthorized installs or image pulls).</span>
              <History size={13} className="ml-auto text-faint" />
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {runtimes.map((rt) => (
                <div key={rt.name} className="hairline flex items-start gap-2.5 rounded-xl border bg-bg/50 px-3 py-2.5">
                  {rt.installed ? (
                    <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-ok" />
                  ) : (
                    <XCircle size={14} className="mt-0.5 shrink-0 text-faint" />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-medium text-ink">{rt.name}</span>
                      <span className={`font-mono text-[10px] ${rt.installed ? 'text-ok' : 'text-faint'}`}>{rt.status}</span>
                    </div>
                    <div className="truncate font-mono text-[10.5px] text-dim">{rt.version || 'Not found on PATH'}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
