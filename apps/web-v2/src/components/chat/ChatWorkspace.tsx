import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertTriangle, Brain, FolderOpen, PanelRight, Plug, Terminal, Users } from 'lucide-react';
import Composer from '@/components/chat/Composer';
import ComputerModal from '@/components/chat/ComputerModal';
import Inspector, { type InspectorTab } from '@/components/chat/Inspector';
import McpManagerModal from '@/components/chat/McpManagerModal';
import PlatformHubModal from '@/components/chat/PlatformHubModal';
import ResourceLibraryModal from '@/components/chat/ResourceLibraryModal';
import WorkersModal from '@/components/chat/WorkersModal';
import MessageItem from '@/components/chat/MessageItem';
import { extractCodeBlocks } from '@/components/chat/Markdown';
import type { ConversationsApi } from '@/hooks/useConversations';
import { isApprovedModelId, pickVisionModel, type ProviderStatus } from '@/lib/agent';
import { load, save } from '@/lib/storage';
import type { Attachment, Depth } from '@/lib/types';

const SUGGESTIONS = [
  { k: '3D Motion', t: 'Create a 12-second 3D orbital crystal core animation with gyroscopic rings, perspective grid, and floating telemetry cards' },
  { k: 'Build', t: 'Build a multi-page editorial college website prototype with programme filters, admissions guide, and validated enquiry form' },
  { k: '2.5D World', t: 'Create a 10-second 2.5D parallax dawn mountain animation with a running character and warm cinematic score' },
  { k: 'Data', t: 'Compare spring vs bezier easing for UI motion in a table and a chart' },
];

const FILMS = [
  { k: 'Dawn', t: 'Create a 5-second vertical sunrise video over layered mountains with golden light and a slow camera push.' },
  { k: 'Character', t: 'Create a 6-second video of a little robot in a rainy city.' },
  { k: 'Paper', t: 'Create a 5-second paper typography video with original random text and a robot.' },
  { k: 'Night', t: 'Make a 7-second space video about a robot exploring the moon.' },
];

interface Props {
  api: ConversationsApi;
  provider: ProviderStatus;
  onOpenMotion: (title: string, spec?: unknown) => void;
  onOpenCinema: (brief: string, storyboard?: unknown) => void;
  onOpenBuild: (html: string, title: string) => void;
  onToggleTheme: () => void;
  model: string;
  setModel: (id: string) => void;
}

export default function ChatWorkspace({ api, provider, onOpenMotion, onOpenCinema, onOpenBuild, onToggleTheme, model, setModel }: Props) {
  const [depth, setDepth] = useState<Depth>(() => load<Depth>('hina.depth', 'balanced'));
  const [agent, setAgent] = useState(() => load('hina.agentMode', true));
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [mcpOpen, setMcpOpen] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [computerOpen, setComputerOpen] = useState(false);
  const [workersOpen, setWorkersOpen] = useState(false);
  const [platformOpen, setPlatformOpen] = useState(false);
  const [projectId, setProjectId] = useState(() => load('hina.activeProjectId', 'default'));
  const [tab, setTab] = useState<InspectorTab>('run');
  const [runId, setRunId] = useState<string | null>(null);
  const [width, setWidth] = useState(() => load('hina.inspectorWidth', 400));
  const [seed, setSeed] = useState<{ text: string; n: number }>();
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const messages = api.active?.messages ?? [];
  const visionModel = useMemo(() => pickVisionModel(provider, model), [provider, model]);
  const hasEdit = messages.some((m) => m.agent?.artifacts.some((x) => !!(x.data as { edit?: unknown } | null)?.edit));
  const wantsAgent = (t: string, a: Attachment[]) =>
    agent ||
    a.some((x) => x.role === 'footage' || x.role === 'soundtrack') ||
    (a.some((x) => /^(image|video|audio)\//.test(x.type)) && /video|mp4|animat|make|build|create|recreate|copy|launch|promo|edit|cut/i.test(t)) ||
    /\b(build|create|make|design|prototype|develop|scaffold)\b[\s\S]{0,120}\b(website|web\s*app|webpage|landing\s*page|site|portal|dashboard|prototype|multi-page|homepage|storefront)\b/i.test(t) ||
    (hasEdit && /reveal|beat|cut|clip|shot|edit|hook|trim|faster|slower|song|music|title/i.test(t));
  const streaming = Boolean(api.streamingId && messages.some((m) => m.id === api.streamingId));

  useEffect(() => {
    save('hina.depth', depth);
  }, [depth]);

  useEffect(() => {
    save('hina.activeProjectId', projectId);
  }, [projectId]);

  useEffect(() => {
    save('hina.agentMode', agent);
  }, [agent]);

  useEffect(() => {
    if (streaming && provider.provider !== 'offline-film' && window.innerWidth >= 1100) {
      setInspectorOpen(true);
      setTab('run');
      setRunId(null);
    }
  }, [streaming,provider.provider]);

  const lastMsg = messages[messages.length - 1];
  useEffect(() => {
    if (!streaming && lastMsg?.role === 'assistant' && extractCodeBlocks(lastMsg.content).some((b) => b.lang === 'html')) {
      setInspectorOpen(true);
      setTab('artifacts');
    }
  }, [streaming, lastMsg?.id, lastMsg?.role, lastMsg?.content]);

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [lastMsg?.content, messages.length]);

  const onCommand = useCallback(
    (id: string, arg: string) => {
      const clean = arg.trim();
      if (id === 'build' || id === 'forge' || id === 'site') {
        if (clean) {
          setAgent(true);
          api.send(clean, [], model, depth, provider.approvedModels, true, visionModel);
        } else {
          onOpenBuild('', 'Untitled Prototype');
        }
      } else if (id === 'motion') onOpenMotion(clean || 'HINA');
      else if (id === 'cinema') onOpenCinema(clean);
      else if (id === 'memory' || id === 'autopilot') setPlatformOpen(true);
      else if (id === 'persistent' || id === 'max' || id === 'ultra' || id === 'deep' || id === 'balanced' || id === 'fast') setDepth(id);
      else if (id === 'new') api.newConversation();
      else if (id === 'theme') onToggleTheme();
    },
    [api, depth, model, onOpenBuild, onOpenCinema, onOpenMotion, onToggleTheme, provider.approvedModels, visionModel],
  );

  const startResize = (e: React.PointerEvent) => {
    const startX = e.clientX;
    const startW = width;
    const move = (ev: PointerEvent) => setWidth(Math.min(720, Math.max(300, startW - (ev.clientX - startX))));
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      setWidth((w) => (save('hina.inspectorWidth', w), w));
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const activeStreamMsg = api.streamingId ? messages.find((m) => m.id === api.streamingId) : undefined;
  const activeRunPaused = Boolean(activeStreamMsg?.run?.paused);

  const composer = (large: boolean) => (
    <Composer
      large={large}
      seed={seed}
      streaming={streaming}
      paused={activeRunPaused}
      provider={provider}
      model={model}
      setModel={setModel}
      depth={depth}
      setDepth={setDepth}
      agent={agent}
      setAgent={setAgent}
      onSend={(t: string, a: Attachment[]) => api.send(t, a, model, depth, provider.approvedModels, wantsAgent(t, a), visionModel)}
      onCommand={onCommand}
      onStop={api.stop}
      onPause={provider.provider === 'offline-film' ? undefined : () => void api.pause()}
      onResume={provider.provider === 'offline-film' ? undefined : () => void api.resume()}
      onSteer={provider.provider === 'offline-film' ? undefined : (t: string) => void api.steer(t)}
    />
  );

  const unapprovedReply = messages.find(
    (m) => m.role === 'assistant' && m.run?.model && (m.run.unapproved || m.run.lite || !isApprovedModelId(m.run.model, provider.approvedModels)),
  );

  const unapprovedBanner = unapprovedReply?.run?.model ? (
    <div role="alert" className="mb-3 flex items-start gap-3 rounded-xl border border-err/50 bg-err/10 px-4 py-3 text-sm text-err">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      <div>
        <div className="font-medium">Unapproved model reported by backend</div>
        <p className="mt-0.5 text-err/90">
          Reply used <span className="font-mono">{unapprovedReply.run.model}</span>, which is not in the approved model list. No silent fallback is permitted; inspect backend configuration.
        </p>
      </div>
    </div>
  ) : null;

  const banner = (
    <>
      {unapprovedBanner}
      {provider.state === 'not_configured' || provider.state === 'unreachable' || provider.state === 'key_rejected' || provider.state === 'unverified' ? (
        <div className={`mb-3 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${provider.state === 'key_rejected' ? 'border-err/40 bg-err/[0.08]' : 'border-warn/30 bg-warn/[0.06]'}`}>
          <AlertTriangle size={16} className={`mt-0.5 shrink-0 ${provider.state === 'key_rejected' ? 'text-err' : 'text-warn'}`} />
          <div>
            <div className="font-medium text-ink">
              {provider.state === 'not_configured'
                ? 'No approved AI provider ready'
                : provider.state === 'key_rejected'
                  ? 'Locked primary provider unavailable (no fallback)'
                  : provider.state === 'unverified'
                    ? `Primary configured (${provider.defaultModel ?? 'gpt-6.2-sol'}) — awaiting live check`
                    : 'HINA server unreachable'}
            </div>
            <p className="mt-0.5 text-dim">
              {provider.state === 'not_configured'
                ? (provider.error ?? 'Configure OPENAI_API_KEY in apps/api/.env.local.')
                : provider.state === 'key_rejected' || provider.state === 'unverified'
                  ? (provider.error ?? 'Check locked primary provider in apps/api.')
                  : 'The HINA backend (apps/api) could not be reached. Check that apps/api is running and reload.'}
            </p>
          </div>
        </div>
      ) : null}
    </>
  );

  return (
    <div className="flex h-full min-h-0">
      <div className="relative flex min-w-0 flex-1 flex-col">
        <div className="hairline absolute right-3 top-2.5 z-10 flex items-center gap-0.5 rounded-xl border bg-bg/85 px-1.5 py-1 shadow-sm backdrop-blur-md sm:gap-1">
          {provider.provider !== 'offline-film' && (
            <>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setLibraryOpen(true)} aria-label="Open resource library and skills" title="Library & Skills">
                <FolderOpen size={14} />
                <span className="hidden md:inline">Library</span>
              </button>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setComputerOpen(true)} aria-label="Open persistent computer workspace" title="Persistent Computer">
                <Terminal size={14} />
                <span className="hidden md:inline">Computer</span>
              </button>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setWorkersOpen(true)} aria-label="Open parallel workers workspace" title="Parallel Workers">
                <Users size={14} />
                <span className="hidden md:inline">Workers</span>
              </button>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setPlatformOpen(true)} aria-label="Open Memory and Autopilot hub" title="Memory, Autopilot & Browser Tasks">
                <Brain size={14} />
                <span className="hidden md:inline">Memory</span>
              </button>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setMcpOpen(true)} aria-label="Manage MCP connections" title="MCP Connections">
                <Plug size={14} />
                <span className="hidden md:inline">MCP</span>
              </button>
            </>
          )}
          {!inspectorOpen && messages.length > 0 && (
            <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setInspectorOpen(true)} aria-label="Open inspector" title="Inspector">
              <PanelRight size={15} />
              <span className="hidden md:inline">Inspector</span>
            </button>
          )}
        </div>
        {typeof document !== 'undefined' &&
          (mcpOpen || computerOpen || workersOpen || libraryOpen || platformOpen) &&
          createPortal(
            <>
              {mcpOpen && <McpManagerModal onClose={() => setMcpOpen(false)} />}
              {platformOpen && <PlatformHubModal onClose={() => setPlatformOpen(false)} projectId={projectId} />}
              {computerOpen && (
                <ComputerModal
                  onClose={() => setComputerOpen(false)}
                  projectId={projectId}
                  onSelectProject={setProjectId}
                  conversationId={api.active?.id}
                />
              )}
              {workersOpen && (
                <WorkersModal
                  onClose={() => setWorkersOpen(false)}
                  projectId={projectId}
                  conversationId={api.active?.id}
                />
              )}
              {libraryOpen && (
                <ResourceLibraryModal
                  onClose={() => setLibraryOpen(false)}
                  onInsertReference={(refText) => setSeed({ text: `${refText} `, n: Date.now() })}
                  conversationId={api.active?.id}
                  projectId={projectId}
                />
              )}
            </>,
            document.body,
          )}

        {messages.length === 0 ? (
          <div className="scroll-thin flex flex-1 flex-col items-center justify-start overflow-y-auto px-4 pb-10 pt-16 sm:justify-center sm:px-6 sm:py-10">
            <div className="w-full max-w-[760px]">
              <div className="label-mono mb-5 flex items-center gap-2">
                <span className={`h-1.5 w-1.5 rounded-full ${provider.state === 'connected' ? 'bg-ok' : provider.state === 'checking' ? 'bg-faint' : provider.state === 'key_rejected' ? 'bg-err' : 'bg-warn'}`} />
                {provider.state === 'connected'
                  ? `Connected · HINA Cloud · ${provider.models.filter((m) => m.usable).length} active model${provider.models.filter((m) => m.usable).length === 1 ? '' : 's'}`
                  : provider.state === 'checking'
                    ? 'Connecting to HINA Cloud'
                    : provider.state === 'unverified'
                      ? 'Awaiting HINA Cloud check'
                      : provider.state === 'key_rejected'
                        ? 'HINA Cloud unavailable'
                        : 'HINA Cloud offline'}
              </div>
              <h1 className="font-display text-[clamp(40px,6vw,72px)] font-medium leading-[1.02] tracking-[-0.04em]">
                What should we
                <br />
                <span className="text-dim">{provider.provider === 'offline-film' ? 'animate' : 'make real'}</span>
                <span className="text-accent">?</span>
              </h1>
              <div className="mt-10">
                {banner}
                {composer(true)}
              </div>
              <div className="hairline mt-8 grid border-t sm:grid-cols-2">
                {(provider.provider === 'offline-film' ? FILMS : SUGGESTIONS).map((s, i) => (
                  <button
                    key={s.k}
                    onClick={() => setSeed({ text: s.t, n: Date.now() })}
                    className={`hairline group animate-rise border-b py-4 text-left transition-colors duration-[120ms] sm:px-4 ${i % 2 === 0 ? 'sm:border-r sm:pl-0' : ''}`}
                    style={{ animationDelay: `${120 + i * 50}ms` }}
                  >
                    <div className="label-mono mb-1 transition-colors duration-[120ms] group-hover:text-accent">{s.k}</div>
                    <div className="text-sm text-dim transition-colors duration-[120ms] group-hover:text-ink">{s.t}</div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <>
            <div
              ref={scroller}
              onScroll={(e) => {
                const el = e.currentTarget;
                stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
              }}
              className="scroll-thin flex-1 overflow-y-auto"
            >
              <div className="mx-auto w-full max-w-[760px] space-y-8 px-4 pb-10 pt-14 sm:px-6">
                {messages.map((m, i) => (
                  <MessageItem
                    key={m.id}
                    message={m}
                    prev={messages[i - 1]}
                    streaming={streaming}
                    viaProxy={provider.viaProxy}
                    modelVendor={m.run?.model ? provider.models.find((mo) => mo.id === m.run?.model)?.vendor : undefined}
                    approvedModels={provider.approvedModels}
                    onRetry={() => api.retry(m.id, model, depth, provider.approvedModels, visionModel)}
                    onBranch={() => api.branchFrom(m.id)}
                    onEdit={(t) => api.editAndResend(m.id, t, model, depth, provider.approvedModels, agent, visionModel)}
                    onOpenMotion={onOpenMotion}
                    onOpenCinema={onOpenCinema}
                    onOpenBuild={onOpenBuild}
                    onApprove={api.active ? (approvalId, approved, argumentsHash) => void api.resolveApproval(api.active!.id, m.id, approvalId, approved, argumentsHash) : undefined}
                    onInspect={() => {
                      setRunId(m.run?.id ?? null);
                      setTab('run');
                      setInspectorOpen(true);
                    }}
                  />
                ))}
              </div>
            </div>
            <div className="mx-auto w-full max-w-[760px] px-4 pb-4 sm:px-6">
              {banner}
              {composer(false)}
              <p className="mt-2 text-center font-mono text-[10px] text-faint">Enter to send · Shift+Enter for a new line · / for commands · ⌘K for everything</p>
            </div>
          </>
        )}
      </div>

      {inspectorOpen && (
        <>
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize inspector"
            onPointerDown={startResize}
            className="hairline group relative hidden w-px cursor-col-resize border-l lg:block"
          >
            <div className="absolute inset-y-0 -left-1 w-2 transition-colors duration-[120ms] group-hover:bg-accent/40" />
          </div>
          <div className="fixed inset-y-0 left-14 right-0 z-30 animate-fade bg-black/40 lg:static lg:inset-auto lg:z-auto lg:animate-none lg:bg-transparent" onClick={(e) => e.target === e.currentTarget && setInspectorOpen(false)}>
            <div
              className="ml-auto h-full w-full max-w-full animate-rise sm:max-w-md lg:w-[var(--inspector-w)] lg:max-w-none"
              style={{ ['--inspector-w' as string]: `${width}px` }}
            >
              <Inspector messages={messages} runId={runId} tab={tab} setTab={setTab} onOpenBuild={onOpenBuild} onClose={() => setInspectorOpen(false)} />
            </div>
          </div>
        </>
      )}
    </div>
  );
}
