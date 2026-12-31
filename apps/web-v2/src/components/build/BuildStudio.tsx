import { useCallback, useEffect, useRef, useState } from 'react';
import { Bot, Check, CloudDownload, CloudUpload, Code2, Copy, Download, Eye, FileDiff, FileJson, FolderArchive, FolderTree, HardDrive, Loader2, Play, Redo2, Rocket, Terminal, Undo2, Wand2, X, Zap } from 'lucide-react';
import AgentPanel from '@/components/build/AgentPanel';
import CodeEditor from '@/components/build/CodeEditor';
import DeployDrawer from '@/components/build/DeployDrawer';
import DiffViewer from '@/components/build/DiffViewer';
import FilesPanel from '@/components/build/FilesPanel';
import Preview, { type LogLine } from '@/components/build/Preview';
import TemplatePicker from '@/components/build/TemplatePicker';
import TerminalDrawer from '@/components/build/TerminalDrawer';
import { useBuild } from '@/hooks/useBuild';
import { useBuildAgent, type AgentRun } from '@/hooks/useBuildAgent';
import { applyAiFiles, bundle, bytes, ENTRY, langOf, newProject, projectFromHtml, type BuildFile } from '@/build/model';
import { editBuild, type ProviderStatus } from '@/lib/agent';
import { createComputerProject, createProjectSnapshot, downloadProjectZip, listProjectFiles, readProjectFile, writeProjectFile } from '@/lib/computerClient';
import { authHeaders, getBackendUrl } from '@/lib/backend';
import { load, save } from '@/lib/storage';

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'project';

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

const MENU_ITEM = 'flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-dim hover:bg-line/[0.06] hover:text-ink';
const SETTLE_MS = 2500;

interface Props {
  provider: ProviderStatus;
  model: string;
  incoming?: { html: string; title: string; n: number };
  visible?: boolean;
  onAgentChange?: (run: AgentRun | null) => void;
}

export default function BuildStudio({ provider, model, incoming, visible = true, onAgentChange }: Props) {
  const b = useBuild();
  const p = b.active;
  const [side, setSide] = useState<'files' | 'agent'>(() => load('hina.build.side', 'files'));
  const [buildModelPref, setBuildModelPref] = useState(() => load('hina.build.model', ''));
  const usableIds = provider.models.filter((m) => m.usable).map((m) => m.id);
  const buildModel = usableIds.includes(buildModelPref) ? buildModelPref : model;
  const pickBuildModel = (id: string) => {
    setBuildModelPref(id);
    save('hina.build.model', id);
  };
  const [file, setFile] = useState(ENTRY);
  const [autorun, setAutorun] = useState(() => load('hina.build.autorun', true));
  const [doc, setDoc] = useState(() => bundle(p.files, true));
  const [runKey, setRunKey] = useState(0);
  const [cursor, setCursor] = useState<[number, number]>([1, 1]);
  const [view, setView] = useState<'code' | 'preview'>('code');
  const [picker, setPicker] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [computerMenuOpen, setComputerMenuOpen] = useState(false);
  const [syncingComputer, setSyncingComputer] = useState(false);
  const [copied, setCopied] = useState(false);
  const [ask, setAsk] = useState('');
  const [asking, setAsking] = useState(false);
  const [expandedPreview, setExpandedPreview] = useState(false);
  const [openTabs, setOpenTabs] = useState<string[]>([ENTRY]);
  const [diffMode, setDiffMode] = useState(false);
  const [terminalOpen, setTerminalOpen] = useState(false);
  const [deployOpen, setDeployOpen] = useState(false);
  const [baselineByProject, setBaselineByProject] = useState<Record<string, BuildFile[]>>({});
  const [aiNote, setAiNote] = useState<{ ok: boolean; text: string; changed?: string[] } | null>(null);
  const filesRef = useRef(p.files);
  filesRef.current = p.files;
  const projectRef = useRef(p.id);
  projectRef.current = p.id;
  const logsRef = useRef<LogLine[]>([]);
  const visibleRef = useRef(visible);
  visibleRef.current = visible;

  const baselineFiles = baselineByProject[p.id] ?? p.files;
  useEffect(() => {
    setBaselineByProject((prev) => (prev[p.id] ? prev : { ...prev, [p.id]: p.files.map((f) => ({ ...f })) }));
    // snapshot initial project state once per project id
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.id]);

  const openTab = useCallback((path: string) => {
    setFile(path);
    setDiffMode(false);
    setOpenTabs((prev) => (prev.includes(path) ? prev : [...prev, path]));
  }, []);

  const closeTab = useCallback(
    (path: string) => {
      setOpenTabs((prev) => {
        const next = prev.filter((t) => t !== path);
        const safe = next.length ? next : [p.files[0]?.path ?? ENTRY];
        if (path === file) setFile(safe[safe.length - 1]);
        return safe;
      });
    },
    [file, p.files],
  );

  const dirtySet = new Set(
    p.files
      .filter((f) => {
        const bf = baselineFiles.find((x) => x.path === f.path);
        return !bf || bf.content !== f.content;
      })
      .map((f) => f.path),
  );
  const visibleTabs = openTabs.filter((t) => p.files.some((f) => f.path === t));
  const tabsToShow = visibleTabs.length ? visibleTabs : [p.files[0]?.path ?? ENTRY];

  const current = p.files.find((f) => f.path === file) ?? p.files.find((f) => f.path === ENTRY) ?? p.files[0];
  const aiReady = provider.state === 'connected';

  const runFiles = useCallback((files: BuildFile[]) => {
    logsRef.current = [];
    setDoc(bundle(files, true));
    setRunKey((k) => k + 1);
  }, []);

  const runPreview = useCallback(
    async (files: BuildFile[]) => {
      runFiles(files);
      await new Promise((r) => setTimeout(r, SETTLE_MS));
      return logsRef.current
        .filter((l) => l.level === 'error' || l.level === 'warn')
        .slice(-30)
        .map((l) => `[${l.level}] ${l.text.slice(0, 300)}`);
    },
    [runFiles],
  );

  const agent = useBuildAgent({
    model: buildModel,
    projectId: () => projectRef.current,
    getFiles: () => filesRef.current,
    setFiles: (files) => b.setFiles(() => files),
    runPreview,
  });
  const agentRunning = agent.run?.status === 'running';

  useEffect(() => {
    onAgentChange?.(agent.run);
  }, [agent.run, onAgentChange]);

  useEffect(() => {
    save('hina.build.side', side);
  }, [side]);

  useEffect(() => {
    save('hina.build.autorun', autorun);
  }, [autorun]);
  useEffect(() => {
    setFile(ENTRY);
    setOpenTabs(p.files.slice(0, 4).map((f) => f.path));
    setDiffMode(false);
    // reset open tabs when switching active project
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.id]);

  const run = useCallback(() => runFiles(filesRef.current), [runFiles]);

  useEffect(() => {
    if (!autorun || agentRunning) return;
    const t = setTimeout(run, 650);
    return () => clearTimeout(t);
  }, [p.files, autorun, run, agentRunning]);

  useEffect(() => {
    run();
  }, [p.id, run]);

  useEffect(() => {
    if (incoming && load<number>('hina.build.consumed', 0) !== incoming.n) {
      save('hina.build.consumed', incoming.n);
      b.add(projectFromHtml(incoming.html, incoming.title));
    }
    // b.add is stable; only a new hand-off should trigger this
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incoming]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      if (!mod || !visibleRef.current) return;
      const k = e.key.toLowerCase();
      if (k === 's') {
        e.preventDefault();
        run();
        return;
      }
      const tag = (e.target as HTMLElement).tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA') return;
      if (k === 'z') {
        e.preventDefault();
        if (e.shiftKey) b.redo();
        else b.undo();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [b, run]);

  const runAsk = async () => {
    if (!ask.trim() || asking) return;
    setAsking(true);
    setAiNote(null);
    try {
      const raw = await editBuild(ask, p.files, buildModel);
      const res = applyAiFiles(p.files, raw);
      b.setFiles(() => res.files);
      if (!res.changed.includes(file)) setFile(res.changed[0]);
      setAiNote({ ok: true, text: res.summary || 'Changes applied.', changed: res.changed });
      setAsk('');
    } catch (e) {
      setAiNote({ ok: false, text: (e as Error).message });
    } finally {
      setAsking(false);
    }
  };

  const copyFile = async () => {
    try {
      await navigator.clipboard.writeText(current.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      download(current.path, current.content, 'text/plain');
    }
  };

  const computerWorkspaceId = slug(p.name || 'build-project');

  const syncWorkspaceSilent = useCallback(async () => {
    await createComputerProject(computerWorkspaceId, p.name || computerWorkspaceId).catch(() => undefined);
    await Promise.all(filesRef.current.map((f) => writeProjectFile(computerWorkspaceId, f.path, f.content)));
  }, [computerWorkspaceId, p.name]);

  const pushToComputer = async () => {
    setSyncingComputer(true);
    setComputerMenuOpen(false);
    setAiNote(null);
    try {
      await createComputerProject(computerWorkspaceId, p.name || computerWorkspaceId).catch(() => undefined);
      await Promise.all(p.files.map((f) => writeProjectFile(computerWorkspaceId, f.path, f.content)));
      const snap = await createProjectSnapshot(computerWorkspaceId, `BuildStudio sync (${p.files.length} files)`).catch(() => null);
      setAiNote({
        ok: true,
        text: `Synced ${p.files.length} file(s) to Persistent Computer workspace "${computerWorkspaceId}"${snap ? ` · checkpoint ${snap.snapshot_id}` : ''}.`,
      });
    } catch (e) {
      setAiNote({ ok: false, text: `Computer sync failed: ${(e as Error).message}` });
    } finally {
      setSyncingComputer(false);
    }
  };

  const pullFromComputer = async () => {
    setSyncingComputer(true);
    setComputerMenuOpen(false);
    setAiNote(null);
    try {
      const listing = await listProjectFiles(computerWorkspaceId);
      const textEntries = listing.files.filter(
        (e) => e.type === 'file' && e.size_bytes <= 400_000 && /\.(html?|css|js|mjs|ts|tsx|json|md|svg|txt)$/i.test(e.path),
      );
      if (!textEntries.length) {
        setAiNote({ ok: false, text: `No web files found in Persistent Computer workspace "${computerWorkspaceId}" yet.` });
        return;
      }
      const loaded = await Promise.all(
        textEntries.slice(0, 24).map(async (e) => {
          const r = await readProjectFile(computerWorkspaceId, e.path);
          return { path: r.path, content: r.content } as BuildFile;
        }),
      );
      b.setFiles(() => loaded);
      setFile(loaded.find((f) => f.path === ENTRY)?.path ?? loaded[0].path);
      runFiles(loaded);
      setAiNote({ ok: true, text: `Loaded ${loaded.length} file(s) from Persistent Computer workspace "${computerWorkspaceId}".` });
    } catch (e) {
      setAiNote({ ok: false, text: `Load from Computer failed: ${(e as Error).message}` });
    } finally {
      setSyncingComputer(false);
    }
  };

  const downloadActiveBuildZip = async () => {
    setExportOpen(false);
    setSyncingComputer(true);
    setAiNote(null);
    try {
      const base = getBackendUrl().replace(/\/+$/, '');
      if (!base) throw new Error('Backend URL is not configured.');
      const res = await fetch(`${base}/api/v1/preview/publish`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          title: p.name || 'hina-build',
          slug: `${slug(p.name || 'hina-build')}-${p.id.slice(-6).toLowerCase()}`,
          files: p.files.map((f) => ({ path: f.path, content: f.content })),
        }),
      });
      if (!res.ok) {
        const txt = await res.text().catch(() => '');
        throw new Error(`Publish for ZIP failed (HTTP ${res.status}): ${txt.slice(0, 180)}`);
      }
      const pub = (await res.json()) as { slug?: string; zipUrl?: string; url?: string };
      const zipEndpoint = pub.zipUrl || (pub.slug ? `${base}/api/v1/preview/${encodeURIComponent(pub.slug)}/download.zip` : '');
      if (!zipEndpoint) throw new Error('ZIP URL missing from publish response.');
      const zr = await fetch(zipEndpoint, { headers: authHeaders() });
      if (!zr.ok) throw new Error(`ZIP download failed (HTTP ${zr.status}).`);
      const blob = await zr.blob();
      if (!blob.size) throw new Error('Exported ZIP is empty.');
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = dlUrl;
      a.download = `${slug(p.name || 'hina-build')}.zip`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(dlUrl), 2500);
      setAiNote({ ok: true, text: `Downloaded ${slug(p.name || 'hina-build')}.zip (${p.files.length} files, ${Math.round(blob.size / 1024 * 10) / 10} KB).` });
    } catch (e) {
      setAiNote({ ok: false, text: (e as Error).message });
    } finally {
      setSyncingComputer(false);
    }
  };

  const handleComputerZip = async () => {
    setComputerMenuOpen(false);
    setSyncingComputer(true);
    setAiNote(null);
    try {
      const r = await downloadProjectZip(computerWorkspaceId);
      setAiNote({ ok: true, text: `Downloaded ${r.filename} (${Math.round(r.bytes / 1024 * 10) / 10} KB).` });
    } catch (e) {
      setAiNote({ ok: false, text: (e as Error).message });
    } finally {
      setSyncingComputer(false);
    }
  };

  const total = p.files.reduce((n, f) => n + f.content.length, 0);

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      <div className={`hairline flex shrink-0 flex-col border-b lg:border-b-0 lg:border-r ${expandedPreview ? 'hidden' : ''}`}>
        <div className={`flex min-h-0 flex-1 flex-col ${side === 'agent' ? 'lg:w-[340px]' : 'lg:w-60'} max-h-[50vh] lg:max-h-none`}>
          <div className="hairline flex shrink-0 gap-0.5 border-b p-1" role="tablist" aria-label="Side panel">
            {([
              ['files', 'Files', FolderTree],
              ['agent', 'Agent', Bot],
            ] as const).map(([id, label, I]) => (
              <button
                key={id}
                role="tab"
                aria-selected={side === id}
                onClick={() => setSide(id)}
                className={`flex flex-1 items-center justify-center gap-1.5 rounded-md py-1.5 text-xs transition-colors duration-[120ms] ${side === id ? 'bg-line/[0.07] text-ink' : 'text-faint hover:text-ink'}`}
              >
                <I size={13} /> {label}
                {id === 'agent' && agentRunning && <span className="h-1.5 w-1.5 rounded-full bg-accent" />}
              </button>
            ))}
          </div>
          {side === 'files' ? (
            <FilesPanel b={b} file={current.path} onOpenFile={openTab} onNewProject={() => setPicker(true)} />
          ) : (
            <AgentPanel agent={agent} aiReady={aiReady} onOpenFile={openTab} models={usableIds} model={buildModel} onModel={pickBuildModel} />
          )}
        </div>
      </div>

      <section className={`min-h-0 min-w-0 flex-1 flex-col ${expandedPreview ? 'hidden' : view === 'preview' ? 'hidden lg:flex' : 'flex'}`} aria-label="Code">
        <div className="hairline flex flex-wrap items-center gap-2 border-b px-3 py-2">
          <input
            value={p.name}
            maxLength={60}
            onChange={(e) => b.rename(e.target.value)}
            placeholder="Untitled project"
            className="min-w-[120px] flex-1 bg-transparent font-display text-lg font-medium tracking-tight text-ink outline-none placeholder:text-faint"
            aria-label="Project name"
          />
          <div className="flex items-center gap-0.5">
            <button className="btn-ghost !p-1.5" onClick={b.undo} disabled={!b.canUndo} aria-label="Undo" title="Undo (⌘Z)">
              <Undo2 size={14} />
            </button>
            <button className="btn-ghost !p-1.5" onClick={b.redo} disabled={!b.canRedo} aria-label="Redo" title="Redo (⌘⇧Z)">
              <Redo2 size={14} />
            </button>
            <button onClick={() => setAutorun((v) => !v)} aria-pressed={autorun} className={`btn-ghost text-xs ${autorun ? '!text-accent' : ''}`} title="Refresh the preview as you type">
              <Zap size={13} />
              <span className="hidden sm:inline">Live</span>
            </button>
            <div className="relative">
              <button
                className="btn-ghost text-xs"
                disabled={syncingComputer}
                onClick={() => setComputerMenuOpen((v) => !v)}
                aria-expanded={computerMenuOpen}
                title={`Sync with Persistent Computer workspace (${computerWorkspaceId})`}
              >
                {syncingComputer ? <Loader2 size={13} className="animate-spin text-accent" /> : <HardDrive size={13} />}
                <span className="hidden sm:inline">Computer</span>
              </button>
              {computerMenuOpen && (
                <div className="hairline absolute right-0 top-full z-20 mt-1 w-64 animate-pop rounded-lg border bg-raised p-1 shadow-xl" onMouseLeave={() => setComputerMenuOpen(false)}>
                  <div className="px-2.5 py-1 font-mono text-[10px] text-faint">workspace: {computerWorkspaceId}</div>
                  <button className={MENU_ITEM} onClick={() => void pushToComputer()}>
                    <CloudUpload size={13} className="text-accent" /> Save files & checkpoint to Computer
                  </button>
                  <button className={MENU_ITEM} onClick={() => void pullFromComputer()}>
                    <CloudDownload size={13} /> Load files from Computer
                  </button>
                  <button className={MENU_ITEM} onClick={() => void handleComputerZip()}>
                    <FolderArchive size={13} /> Export Computer workspace (.zip)
                  </button>
                </div>
              )}
            </div>
            <div className="relative">
              <button className="btn-ghost text-xs" onClick={() => setExportOpen((v) => !v)} aria-expanded={exportOpen}>
                <Download size={14} />
                <span className="hidden sm:inline">Export</span>
              </button>
              {exportOpen && (
                <div className="hairline absolute right-0 top-full z-20 mt-1 w-56 animate-pop rounded-lg border bg-raised p-1 shadow-xl" onMouseLeave={() => setExportOpen(false)}>
                  <button className={MENU_ITEM} onClick={() => void downloadActiveBuildZip()}>
                    <FolderArchive size={13} className="text-accent" /> Download project as ZIP (.zip)
                  </button>
                  <button className={MENU_ITEM} onClick={() => download(`${slug(p.name)}.html`, bundle(p.files, false), 'text/html')}>
                    <Download size={13} /> Download as one HTML file
                  </button>
                  <button className={MENU_ITEM} onClick={copyFile}>
                    {copied ? <Check size={13} className="text-ok" /> : <Copy size={13} />} {copied ? `Copied ${current.path}` : `Copy ${current.path}`}
                  </button>
                  <button className={MENU_ITEM} onClick={() => download(`${slug(p.name)}.hina-build.json`, JSON.stringify(p, null, 2), 'application/json')}>
                    <FileJson size={13} /> Download project file
                  </button>
                </div>
              )}
            </div>
            <button
              onClick={() => setDiffMode((v) => !v)}
              aria-pressed={diffMode}
              className={`btn-ghost text-xs ${diffMode ? '!text-accent' : ''}`}
              title="Compare live edits against baseline snapshot"
            >
              <FileDiff size={13} />
              <span className="hidden sm:inline">Diff</span>
              {dirtySet.size > 0 && <span className="rounded bg-accent/20 px-1 font-mono text-[10px] text-accent">{dirtySet.size}</span>}
            </button>
            <button
              onClick={() => setTerminalOpen((v) => !v)}
              aria-pressed={terminalOpen}
              className={`btn-ghost text-xs ${terminalOpen ? '!text-accent' : ''}`}
              title="Toggle isolated sandbox streaming terminal"
            >
              <Terminal size={13} />
              <span className="hidden sm:inline">Terminal</span>
            </button>
            <button
              onClick={() => setDeployOpen(true)}
              className="btn-ghost text-xs"
              title="Deploy to Vercel, GitHub PR, or SFTP/FTPS"
            >
              <Rocket size={13} className="text-accent" />
              <span className="hidden sm:inline">Deploy</span>
            </button>
            <button className="btn-primary ml-1 !py-1 text-xs" onClick={run} title="Run (⌘S)">
              <Play size={13} /> Run
            </button>
          </div>
        </div>

        <div className="hairline scroll-thin flex shrink-0 overflow-x-auto border-b bg-surface" role="tablist" aria-label="Open files">
          {tabsToShow.map((tabPath) => (
            <div
              key={tabPath}
              className={`group relative flex shrink-0 items-center border-r border-line/10 transition-colors duration-[120ms] ${
                tabPath === current.path && !diffMode ? 'bg-bg text-ink' : 'text-faint hover:text-ink'
              }`}
            >
              {tabPath === current.path && !diffMode && <span className="absolute inset-x-0 top-0 h-0.5 bg-accent" />}
              <button
                role="tab"
                aria-selected={tabPath === current.path && !diffMode}
                onClick={() => openTab(tabPath)}
                className="flex items-center gap-1.5 py-2 pl-3 pr-1.5 font-mono text-xs"
              >
                {dirtySet.has(tabPath) && <span className="h-1.5 w-1.5 rounded-full bg-accent" title="Modified vs baseline" />}
                <span>{tabPath}</span>
              </button>
              {tabsToShow.length > 1 && (
                <button
                  onClick={() => closeTab(tabPath)}
                  className="mr-1.5 rounded p-0.5 text-faint opacity-60 hover:bg-line/10 hover:text-ink hover:opacity-100"
                  aria-label={`Close ${tabPath}`}
                >
                  <X size={11} />
                </button>
              )}
            </div>
          ))}
        </div>

        {diffMode ? (
          <DiffViewer
            baseline={baselineFiles}
            current={p.files}
            activePath={current.path}
            onSelectFile={(path) => setFile(path)}
            onResetBaseline={() => setBaselineByProject((prev) => ({ ...prev, [p.id]: p.files.map((f) => ({ ...f })) }))}
          />
        ) : (
          <CodeEditor
            key={`${p.id}-${current.path}`}
            value={current.content}
            lang={langOf(current.path)}
            onChange={(v) => b.writeFile(current.path, v)}
            onRun={run}
            onUndo={b.undo}
            onRedo={b.redo}
            onCursor={(l, c) => setCursor([l, c])}
          />
        )}

        {terminalOpen && (
          <TerminalDrawer
            projectId={computerWorkspaceId}
            onSyncFirst={syncWorkspaceSilent}
            onClose={() => setTerminalOpen(false)}
          />
        )}

        <div className="hairline border-t bg-surface p-2">
          {aiNote && (
            <div className={`mb-2 flex animate-fade items-start gap-2 rounded-md px-2.5 py-2 text-xs ${aiNote.ok ? 'bg-ok/[0.08] text-ink' : 'bg-err/[0.08] text-err'}`}>
              <span className="min-w-0 flex-1 leading-relaxed">
                {aiNote.text}
                {aiNote.changed && <span className="ml-1 font-mono text-[10.5px] text-faint">({aiNote.changed.join(', ')})</span>}
              </span>
              {aiNote.ok && (
                <button onClick={() => (b.undo(), setAiNote(null))} className="shrink-0 font-medium text-accent hover:underline">
                  Undo
                </button>
              )}
              <button onClick={() => setAiNote(null)} className="shrink-0 text-faint hover:text-ink" aria-label="Dismiss">
                <X size={12} />
              </button>
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              runAsk();
            }}
            className="hairline flex items-center gap-2 rounded-lg border bg-bg px-2.5 py-1.5 transition-colors duration-[120ms] focus-within:border-accent/60"
          >
            <Wand2 size={14} className={aiReady ? 'text-accent' : 'text-faint'} />
            <input
              value={ask}
              onChange={(e) => setAsk(e.target.value)}
              disabled={!aiReady || asking || agentRunning}
              maxLength={4000}
              placeholder={agentRunning ? 'The agent is working on this project. Stop it to make quick edits.' : aiReady ? 'Ask HINA to change this project, e.g. "add a dark mode toggle"' : 'AI edits need a connected AI provider. Editing by hand works.'}
              className="min-w-0 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-faint disabled:cursor-not-allowed"
              aria-label="Ask HINA to change the code"
            />
            <button type="submit" disabled={!aiReady || asking || !ask.trim()} className="btn-primary !px-2.5 !py-1 text-xs">
              {asking ? <Loader2 size={13} className="animate-spin" /> : 'Apply'}
            </button>
          </form>
        </div>

        <div className="hairline flex h-7 shrink-0 items-center gap-4 border-t bg-surface px-3 font-mono text-[10.5px] text-faint">
          <span>
            Ln {cursor[0]}, Col {cursor[1]}
          </span>
          <span className="uppercase">{langOf(current.path)}</span>
          <span>{current.content.split('\n').length} lines</span>
          <span className="ml-auto">{bytes(total)} total</span>
          <span className="hidden sm:inline">⌘S run · ⌘/ comment · Tab indent</span>
        </div>
      </section>

      <section className={`min-h-0 flex-1 ${expandedPreview ? 'block' : `lg:max-w-[48%] lg:flex-none lg:basis-[46%] ${view === 'code' ? 'hidden lg:block' : 'block'}`}`} aria-label="Preview">
        <Preview doc={doc} runKey={runKey} onReload={run} onLog={(l) => logsRef.current.push(l)} expanded={expandedPreview} onExpand={() => setExpandedPreview((v) => !v)} />
      </section>

      <div className="hairline fixed bottom-4 left-1/2 z-20 flex -translate-x-1/2 rounded-full border bg-raised p-1 shadow-xl lg:hidden">
        {([
          ['code', 'Code', Code2],
          ['preview', 'Preview', Eye],
        ] as const).map(([id, label, I]) => (
          <button key={id} onClick={() => setView(id)} aria-pressed={view === id} className={`flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs transition-colors duration-[140ms] ${view === id ? 'bg-ink text-bg' : 'text-dim'}`}>
            <I size={13} /> {label}
          </button>
        ))}
      </div>

      {picker && (
        <TemplatePicker
          onClose={() => setPicker(false)}
          onPick={(id) => {
            b.add(newProject(id));
            setPicker(false);
          }}
        />
      )}

      {deployOpen && (
        <DeployDrawer
          projectId={computerWorkspaceId}
          onSyncFirst={syncWorkspaceSilent}
          onClose={() => setDeployOpen(false)}
        />
      )}
    </div>
  );
}
