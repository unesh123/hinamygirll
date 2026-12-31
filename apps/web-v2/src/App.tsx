import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Clapperboard, Code2, Command as CmdIcon, CreditCard, Loader2, MessageSquare, Moon, PanelLeft, Plus, Server, Spline, Sun, Workflow } from 'lucide-react';
import ChatWorkspace from '@/components/chat/ChatWorkspace';
import Intro from '@/components/intro/Intro';
import BackendDialog from '@/components/shell/BackendDialog';
import CommandPalette, { type Command } from '@/components/shell/CommandPalette';
import ErrorBoundary from '@/components/shell/ErrorBoundary';
import PricingModal from '@/components/shell/PricingModal';
import Sidebar from '@/components/shell/Sidebar';
import { useConversations } from '@/hooks/useConversations';
import { useTheme } from '@/hooks/useTheme';
import { fetchProviderStatus, chooseModel, type ProviderStatus } from '@/lib/agent';
import { checkBackend, getBackendUrl, setBackendUrl, type BackendState } from '@/lib/backend';
import { load, save } from '@/lib/storage';
import type { Mode } from '@/lib/types';
import type { AgentRun } from '@/hooks/useBuildAgent';
import { useWorkflowRunner } from '@/hooks/useWorkflowRunner';

const MotionStudio = lazy(() => import('@/components/motion/MotionStudio'));
const CinemaStudio = lazy(() => import('@/components/cinema/CinemaStudio'));
const BuildStudio = lazy(() => import('@/components/build/BuildStudio'));
const CanvasBoard = lazy(() => import('@/components/canvas/CanvasBoard'));
const AdminPortalPage = lazy(() => import('@/components/shell/AdminPortalPage'));

const MODES: { id: Mode; label: string; icon: typeof MessageSquare; key: string }[] = [
  { id: 'chat', label: 'Chat', icon: MessageSquare, key: '1' },
  { id: 'motion', label: 'Motion', icon: Spline, key: '2' },
  { id: 'cinema', label: 'Cinema', icon: Clapperboard, key: '3' },
  { id: 'build', label: 'Build', icon: Code2, key: '4' },
  { id: 'canvas', label: 'Canvas', icon: Workflow, key: '5' },
];
const MODE_LABEL: Record<Exclude<Mode, 'chat'>, string> = { motion: 'Motion', cinema: 'Cinema', build: 'Build', canvas: 'Canvas' };
const MODE_STORAGE: Record<Mode, string> = { chat: 'hina.conversations', motion: 'hina.motion', cinema: 'hina.cinema', build: 'hina.build', canvas: 'hina.canvas' };

const fmtTokens = (n: number) => (n >= 1_000_000 ? `${Math.round(n / 100_000) / 10}M` : n >= 1000 ? `${Math.round(n / 1000)}K` : String(n));

function BackendPill({ state, onClick }: { state: BackendState; onClick: () => void }) {
  const [dot, label] = {
    off: ['bg-faint', 'Backend not connected'],
    checking: ['bg-faint', 'Backend checking'],
    online: ['bg-ok', 'HINA backend'],
    offline: ['bg-err', 'Backend offline'],
  }[state];
  return (
    <button onClick={onClick} className="hairline inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-[11px] font-medium text-dim transition-colors duration-[120ms] hover:text-ink" title="HINA backend settings">
      <Server size={11} className="sm:hidden" />
      <span className={`hidden h-1.5 w-1.5 rounded-full sm:inline-block ${dot}`} />
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}

function StatusPill({ p, fallback }: { p: ProviderStatus; fallback: boolean }) {
  const publicLabel = p.viaProxy || (p.provider ?? '').toLowerCase() === 'xkiro' ? 'HINA Cloud' : [p.provider, p.plan].filter(Boolean).join(' ') || 'Connected';
  const map = {
    checking: ['bg-faint', 'Checking'],
    connected: ['bg-ok', publicLabel],
    unverified: ['bg-warn', p.viaProxy || (p.provider ?? '').toLowerCase() === 'xkiro' ? 'HINA Cloud' : `${p.provider ?? 'Primary'} unverified`],
    key_rejected: ['bg-err', 'Unavailable'],
    not_configured: ['bg-warn', 'Not configured'],
    unreachable: ['bg-err', 'Offline'],
  } as const;
  const [dot, label] = map[p.state];
  const detail =
    p.state === 'connected'
      ? ['HINA Cloud', `${p.models.length} models`, p.freeTokens && `${fmtTokens(p.freeTokens.remaining)} free tokens left today`].filter(Boolean).join(' · ')
      : (p.error ?? 'Service status');
  return (
    <span className="hairline hidden items-center gap-2 rounded-full border px-2.5 py-1 font-mono text-[10px] uppercase text-dim sm:inline-flex" title={detail}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {fallback && !p.viaProxy && <span className="text-faint">secondary ·</span>}
      {label}
    </span>
  );
}

function MainCustomerApp() {
  const [intro, setIntro] = useState(() => !load('hina.introSeen', false));
  const { theme, toggle } = useTheme();
  const api = useConversations();
  const [mode, setMode] = useState<Mode>(() => load<Mode>('hina.mode', 'chat'));
  const [sidebar, setSidebar] = useState(() => load('hina.sidebar', true));
  const [mobileNav, setMobileNav] = useState(false);
  const [palette, setPalette] = useState(false);
  const [provider, setProvider] = useState<ProviderStatus>({ state: 'checking', models: [] });
  const [incoming, setIncoming] = useState<{ title: string; spec?: unknown; n: number }>();
  const [brief, setBrief] = useState<{ brief: string; storyboard?: unknown; n: number }>();
  const [page, setPage] = useState<{ html: string; title: string; n: number }>();
  const [savedModel, setSavedModel] = useState(() => load('hina.model', ''));
  const model = chooseModel(provider, savedModel);
  const runner = useWorkflowRunner(model, provider.state === 'connected');
  const setModel = useCallback((id: string) => {
    save('hina.model', id);
    setSavedModel(id);
  }, []);

  const [backendUrl, setBackend] = useState(getBackendUrl);
  const [backendState, setBackendState] = useState<BackendState>('checking');
  const [backendOpen, setBackendOpen] = useState(false);
  const [pricingOpen, setPricingOpen] = useState(false);
  const [buildMounted, setBuildMounted] = useState(mode === 'build');
  const [agentRun, setAgentRun] = useState<AgentRun | null>(null);
  useEffect(() => {
    if (mode === 'build') setBuildMounted(true);
  }, [mode]);

  useEffect(() => {
    setProvider({ state: 'checking', models: [] });
    fetchProviderStatus().then(setProvider);
  }, [backendUrl]);
  useEffect(() => {
    let alive = true;
    setBackendState('checking');
    checkBackend(backendUrl).then((r) => {
      if (alive) setBackendState(r.ok ? 'online' : backendUrl ? 'offline' : 'off');
    });
    return () => {
      alive = false;
    };
  }, [backendUrl]);
  useEffect(() => {
    save('hina.mode', mode);
  }, [mode]);
  useEffect(() => {
    save('hina.sidebar', sidebar);
  }, [sidebar]);

  const saveBackend = useCallback((url: string) => {
    setBackendUrl(url);
    setBackend(getBackendUrl());
    setBackendOpen(false);
  }, []);

  const finishIntro = useCallback(() => {
    save('hina.introSeen', true);
    setIntro(false);
  }, []);

  const openMotion = useCallback((title: string, spec?: unknown) => {
    setIncoming({ title, spec, n: Date.now() });
    setMode('motion');
  }, []);

  const openCinema = useCallback((text: string, storyboard?: unknown) => {
    if (text || storyboard) setBrief({ brief: text, storyboard, n: Date.now() });
    setMode('cinema');
  }, []);

  const openBuild = useCallback((html: string, title: string) => {
    setPage({ html, title, n: Date.now() });
    setMode('build');
  }, []);

  const toggleSidebar = useCallback(() => {
    if (window.innerWidth < 1024) setMobileNav((v) => !v);
    else setSidebar((v) => !v);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      if (!mod) return;
      const k = e.key.toLowerCase();
      if (k === 'k') {
        e.preventDefault();
        setPalette((v) => !v);
      } else if (k === 'b') {
        e.preventDefault();
        toggleSidebar();
      } else if (k === 'o' && e.shiftKey) {
        e.preventDefault();
        api.newConversation();
        setMode('chat');
      } else if (['1', '2', '3', '4', '5'].includes(e.key)) {
        e.preventDefault();
        setMode(MODES[Number(e.key) - 1].id);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [api, toggleSidebar]);

  const commands = useMemo<Command[]>(
    () => [
      { id: 'mode-chat', group: 'Workspaces', label: 'Go to Chat', icon: MessageSquare, hint: '⌘1', run: () => setMode('chat') },
      { id: 'mode-motion', group: 'Workspaces', label: 'Go to HINA Motion', icon: Spline, hint: '⌘2', run: () => setMode('motion') },
      { id: 'mode-cinema', group: 'Workspaces', label: 'Go to HINA Cinema', icon: Clapperboard, hint: '⌘3', run: () => setMode('cinema') },
      { id: 'mode-build', group: 'Workspaces', label: 'Go to HINA Build', icon: Code2, hint: '⌘4', run: () => setMode('build') },
      { id: 'mode-canvas', group: 'Workspaces', label: 'Go to HINA Canvas', icon: Workflow, hint: '⌘5', run: () => setMode('canvas') },
      { id: 'new', group: 'Actions', label: 'New session', icon: Plus, hint: '⌘⇧O', run: () => (api.newConversation(), setMode('chat')) },
      { id: 'theme', group: 'Actions', label: theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme', icon: theme === 'dark' ? Sun : Moon, run: toggle },
      { id: 'sidebar', group: 'Actions', label: 'Toggle sidebar', icon: PanelLeft, hint: '⌘B', run: toggleSidebar },
      { id: 'backend', group: 'Actions', label: 'HINA backend settings', icon: Server, run: () => setBackendOpen(true) },
      { id: 'intro', group: 'Actions', label: 'Replay opening sequence', icon: Spline, run: () => setIntro(true) },
      ...[...api.conversations]
        .sort((a, b) => b.updatedAt - a.updatedAt)
        .slice(0, 30)
        .map((c) => ({ id: `c-${c.id}`, group: 'Sessions', label: c.title, icon: MessageSquare, run: () => (api.select(c.id), setMode('chat')) })),
    ],
    [api, theme, toggle, toggleSidebar],
  );

  const showSidebar = mode === 'chat';

  return (
    <div className="flex h-full overflow-hidden bg-bg text-ink">
      {intro && <Intro onDone={finishIntro} />}

      <aside className="hairline z-20 flex w-14 shrink-0 flex-col items-center border-r bg-bg py-3" aria-label="Workspaces">
        <button onClick={() => setPalette(true)} className="mb-4 flex h-9 w-9 items-center justify-center rounded-lg font-display text-[15px] font-semibold tracking-tight text-ink transition-transform duration-150 hover:scale-105" aria-label="HINA — open command palette">
          H<span className="text-accent">.</span>
        </button>
        <div className="flex flex-col gap-1">
          {MODES.map((m) => (
            <button
              key={m.id}
              onClick={() => setMode(m.id)}
              aria-pressed={mode === m.id}
              title={`${m.label} (⌘${m.key})`}
              className={`group relative flex h-10 w-10 flex-col items-center justify-center rounded-lg transition-colors duration-[120ms] ${mode === m.id ? 'bg-line/[0.08] text-ink' : 'text-faint hover:bg-line/[0.04] hover:text-ink'}`}
            >
              {mode === m.id && <span className="absolute -left-2 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-accent" />}
              <m.icon size={17} />
              <span className="mt-0.5 text-[8.5px] font-medium tracking-wide">{m.label}</span>
            </button>
          ))}
        </div>
        <div className="mt-auto flex flex-col gap-1">
          <button onClick={() => setPalette(true)} className="btn-ghost !p-2.5" aria-label="Command palette" title="Command palette (⌘K)">
            <CmdIcon size={16} />
          </button>
          <button onClick={toggle} className="btn-ghost !p-2.5" aria-label="Toggle theme" title="Toggle theme">
            {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </div>
      </aside>

      {showSidebar && sidebar && (
        <div className="hairline hidden w-64 shrink-0 animate-fade border-r lg:block">
          <Sidebar api={api} onPicked={() => undefined} />
        </div>
      )}
      {showSidebar && mobileNav && (
        <div className="fixed inset-0 z-40 animate-fade bg-black/50 lg:hidden" onClick={(e) => e.target === e.currentTarget && setMobileNav(false)}>
          <div className="h-full w-72 max-w-[85vw] animate-rise shadow-2xl">
            <Sidebar api={api} onPicked={() => setMobileNav(false)} />
          </div>
        </div>
      )}

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="hairline flex h-12 shrink-0 items-center gap-2 border-b px-3">
          {showSidebar && (
            <button onClick={toggleSidebar} className="btn-ghost !p-1.5" aria-label="Toggle sidebar" title="Toggle sidebar (⌘B)">
              <PanelLeft size={16} />
            </button>
          )}
          <span className="font-display text-sm font-medium tracking-tight">
            HINA <span className="text-faint">/</span> <span className="text-dim">{mode === 'chat' ? api.active?.title ?? 'New session' : MODE_LABEL[mode]}</span>
          </span>
          <div className="ml-auto flex items-center gap-2">
            <BackendPill state={backendState} onClick={() => setBackendOpen(true)} />
            {agentRun?.status === 'running' && mode !== 'build' && (
              <button onClick={() => setMode('build')} className="hidden animate-fade items-center gap-1.5 rounded-full border border-accent/30 bg-accent/[0.08] px-2.5 py-1 font-mono text-[10.5px] text-accent transition-colors duration-[120ms] hover:bg-accent/15 sm:inline-flex" title="The Build agent is working in the background">
                <span className="h-1.5 w-1.5 rounded-full bg-accent" />
                Agent · step {Math.max(1, agentRun.current)}/{agentRun.maxSteps}
              </button>
            )}
            <StatusPill p={provider} fallback={!!backendUrl} />
            <button
              onClick={() => setPricingOpen(true)}
              className="hairline inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium text-ink transition-colors duration-[120ms] hover:border-accent/60 hover:text-accent"
              title="HINA Plans & QR Checkout"
              aria-label="Open HINA plans and pricing"
            >
              <CreditCard size={12} className="text-accent" />
              <span className="hidden sm:inline">Plans</span>
            </button>
            <button onClick={() => setPalette(true)} className="hairline hidden items-center gap-2 rounded-md border px-2.5 py-1 text-xs text-faint transition-colors duration-[120ms] hover:text-ink md:inline-flex">
              Search or run
              <kbd className="font-mono text-[10px]">⌘K</kbd>
            </button>
          </div>
        </header>

        {mode !== 'build' && (
        <div key={mode} className="min-h-0 flex-1 animate-fade">
          <ErrorBoundary label={mode === 'chat' ? 'Chat' : MODE_LABEL[mode]} storagePrefix={MODE_STORAGE[mode]}>
          {mode === 'chat' ? (
            <ChatWorkspace api={api} provider={provider} model={model} setModel={setModel} onOpenMotion={openMotion} onOpenCinema={openCinema} onOpenBuild={openBuild} onToggleTheme={toggle} />
          ) : (
            <Suspense
              fallback={
                <div className="flex h-full items-center justify-center gap-2 text-sm text-faint">
                  <Loader2 size={14} className="animate-spin" /> Loading workspace
                </div>
              }
            >
              {mode === 'motion' ? (
                <MotionStudio
                  provider={provider}
                  model={model}
                  incoming={incoming}
                  backendUrl={backendState === 'online' ? backendUrl : ''}
                  backendOnline={backendState === 'online'}
                  onConnectBackend={() => setBackendOpen(true)}
                />
              ) : mode === 'cinema' ? (
                <CinemaStudio provider={provider} model={model} incoming={brief} />
              ) : (
                <CanvasBoard
                  runner={runner}
                  onHandoff={(target, text) => {
                    if (target === 'motion') {
                      openMotion(text.slice(0, 80));
                    } else if (target === 'build') {
                      const isHtml = /<!doctype html|<html[\s>]/i.test(text);
                      const safe = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
                      const html = isHtml
                        ? text
                        : `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Canvas Build Brief</title><style>body{margin:0;font-family:system-ui,sans-serif;background:#0b0f19;color:#f1f5f9;padding:40px 20px}.card{max-width:760px;margin:0 auto;border:1px solid #1e293b;background:#111827;border-radius:14px;padding:28px}.badge{display:inline-block;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#38bdf8;border:1px solid #1d4ed8;padding:4px 10px;border-radius:999px;margin-bottom:14px}pre{white-space:pre-wrap;line-height:1.6;font-family:inherit;font-size:15px;margin:12px 0 0}</style></head><body><main class="card"><span class="badge">Canvas → Build Brief (Prototype)</span><h1>Ready to Build</h1><pre>${safe}</pre></main></body></html>`;
                      openBuild(html, 'Canvas Build Brief');
                    } else {
                      openCinema(text);
                    }
                  }}
                />
              )}
            </Suspense>
          )}
          </ErrorBoundary>
        </div>
        )}
        {buildMounted && (
          <div className={mode === 'build' ? 'min-h-0 flex-1 animate-fade' : 'hidden'}>
            <ErrorBoundary label={MODE_LABEL.build} storagePrefix={MODE_STORAGE.build}>
              <Suspense
                fallback={
                  <div className="flex h-full items-center justify-center gap-2 text-sm text-faint">
                    <Loader2 size={14} className="animate-spin" /> Loading workspace
                  </div>
                }
              >
                <BuildStudio provider={provider} model={model} incoming={page} visible={mode === 'build'} onAgentChange={setAgentRun} />
              </Suspense>
            </ErrorBoundary>
          </div>
        )}
      </main>

      {palette && <CommandPalette commands={commands} onClose={() => setPalette(false)} />}
      {backendOpen && <BackendDialog url={backendUrl} onSave={saveBackend} onClose={() => setBackendOpen(false)} />}
      {pricingOpen && <PricingModal onClose={() => setPricingOpen(false)} />}
    </div>
  );
}

export default function App() {
  const path = typeof window !== 'undefined' ? window.location.pathname : '/';
  const configuredAdminPath = String(import.meta.env.VITE_ADMIN_PATH ?? '/admin').trim().replace(/\/+$/, '') || '/admin';
  const normalizedTarget = configuredAdminPath.startsWith('/') ? configuredAdminPath : `/${configuredAdminPath}`;
  const isAdminRoute = path.toLowerCase() === normalizedTarget.toLowerCase() || path.toLowerCase().startsWith(`${normalizedTarget.toLowerCase()}/`);
  useEffect(() => {
    if (isAdminRoute && path !== normalizedTarget) {
      window.history.replaceState(null, '', normalizedTarget + window.location.search + window.location.hash);
    }
  }, [isAdminRoute, path, normalizedTarget]);
  if (isAdminRoute) {
    return (
      <Suspense
        fallback={
          <div className="flex min-h-screen items-center justify-center bg-[#0b1020] text-sm text-slate-300">
            <Loader2 size={16} className="mr-2 animate-spin" /> Loading Command Center…
          </div>
        }
      >
        <AdminPortalPage />
      </Suspense>
    );
  }
  return <MainCustomerApp />;
}
