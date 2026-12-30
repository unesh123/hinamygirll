import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Brain, Check, ChevronDown, Clapperboard, Code2, Download, ExternalLink, Globe, Loader2, Monitor, RotateCw, Smartphone, Star, Wand2, X } from 'lucide-react';
import { withIsolatedStorage } from '@/components/build/Preview';
import { pageHtml } from '@/lib/director';
import { isCodingReceipt, type CodingProjectReceipt } from '@/lib/codingTool';
import { isVideoData } from '@/lib/videoTool';
import VideoCard from '@/components/chat/VideoCard';
import { secs as fmt, Shimmer, useNow } from '@/components/chat/AgentTrace';
import type { AgentRun, AgentStep, Artifact, ToolCall, ToolLog } from '@/lib/types';

interface Props {
  agent: AgentRun;
  running: boolean;
  onOpenMotion: (title: string, spec?: unknown) => void;
  onOpenCinema: (brief: string, storyboard?: unknown) => void;
  onOpenBuild: (html: string, title: string) => void;
}

type Raw = Record<string, unknown>;

const secs = (c: ToolCall, now: number) => (((c.endedAt ?? now) - c.startedAt) / 1000).toFixed(1);
const kChars = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

function ScoreBadge({ score }: { score?: number }) {
  if (score == null) return <span className="font-mono text-micro text-faint">not reviewed</span>;
  const tone = score >= 9 ? 'text-ok bg-ok/10' : score >= 7 ? 'text-warn bg-warn/10' : 'text-err bg-err/10';
  return (
    <span className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-[10.5px] font-medium ${tone}`}>
      <Star size={10} fill="currentColor" /> {score}/10
    </span>
  );
}

const DIFF_VERB: Record<NonNullable<ToolCall['fileDiff']>['action'], { label: string; tone: string }> = {
  read: { label: 'Analyzed', tone: 'text-dim' },
  created: { label: 'Created', tone: 'text-ok' },
  edited: { label: 'Edited', tone: 'text-accent' },
  ran: { label: 'Ran', tone: 'text-warn' },
  built: { label: 'Scaffolded', tone: 'text-ok' },
};

function CallRow({ c, now }: { c: ToolCall; now: number }) {
  const running = c.status === 'running';
  const diff = c.fileDiff;
  const verb = diff ? DIFF_VERB[diff.action] : null;
  return (
    <li className={`flex items-start gap-2.5 rounded-md px-1.5 py-1 text-[13px] transition-colors duration-200 ${running ? 'bg-accent/[0.05]' : ''}`}>
      <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
        {running ? <Loader2 size={13} className="animate-spin text-accent" /> : c.status === 'done' ? <Check size={13} className="text-ok" /> : <X size={13} className="text-err" />}
      </span>
      <span className="min-w-0 flex-1">
        {diff && verb ? (
          <span className="flex flex-wrap items-center gap-1.5 text-[12.5px]">
            <span className={`font-medium ${verb.tone}`}>{verb.label}</span>
            <span className="inline-flex max-w-full items-center gap-1 rounded border border-line/15 bg-bg/70 px-1.5 py-0.5 font-mono text-[11px] text-ink">
              <Code2 size={10} className="shrink-0 text-accent" />
              <span className="truncate">{diff.path}</span>
            </span>
            {diff.added != null && diff.added > 0 && <span className="font-mono text-[11px] font-medium text-ok">+{diff.added}</span>}
            {diff.removed != null && diff.removed > 0 && <span className="font-mono text-[11px] font-medium text-err">-{diff.removed}</span>}
            {c.model && <span className="truncate font-mono text-[10px] text-faint">· {c.model}</span>}
          </span>
        ) : (
          <span className="flex items-center gap-1.5 text-ink">
            <Shimmer text={c.label} on={running} />
            {c.model && <span className="truncate font-mono text-[10px] text-faint">· {c.model}</span>}
          </span>
        )}
        {running && !!c.chars && <span className="block font-mono text-micro text-accent/80">writing · {kChars(c.chars)} chars</span>}
        {c.summary && <span className={`block truncate text-micro ${c.status === 'error' ? 'text-err' : 'text-faint'}`}>{c.summary}</span>}
        {!!c.log?.length && <LogRows list={c.log} />}
        {!!c.sources?.length && <SourceChips sources={c.sources} />}
      </span>
      <span className="shrink-0 font-mono text-micro text-faint">{secs(c, now)}s</span>
    </li>
  );
}

function LogRows({ list }: { list: ToolLog[] }) {
  return (
    <ul className="mt-1 space-y-0.5 border-l border-line/10 pl-2">
      {list.map((item, i) => (
        <li key={i} className="flex items-start gap-1.5 text-[11px] leading-[1.45]">
          {item.status === 'running' ? (
            <Loader2 size={10} className="mt-0.5 shrink-0 animate-spin text-accent" />
          ) : item.status === 'done' ? (
            <Check size={10} className="mt-0.5 shrink-0 text-ok" />
          ) : item.status === 'warn' ? (
            <AlertTriangle size={10} className="mt-0.5 shrink-0 text-warn" />
          ) : (
            <X size={10} className="mt-0.5 shrink-0 text-err" />
          )}
          <span className="min-w-0 flex-1 text-dim">
            <span className={item.status === 'error' ? 'text-err' : 'text-ink'}>{item.label}</span>
            {item.detail && <span className="ml-1 text-faint">· {item.detail}</span>}
            {item.progress != null && <span className="ml-1 font-mono text-accent">{Math.round(item.progress * 100)}%</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

const safeHref = (u: string) => (/^https?:\/\//i.test(u) ? u : undefined);
const host = (u: string) => {
  try {
    return new URL(u).hostname.replace(/^www\./, '');
  } catch {
    return u;
  }
};

function SourceChips({ sources }: { sources: NonNullable<ToolCall['sources']> }) {
  return (
    <span className="mt-1 flex flex-wrap gap-1">
      {sources.slice(0, 4).map((s) => (
        <a
          key={s.url}
          href={safeHref(s.url)}
          target="_blank"
          rel="noopener noreferrer"
          title={s.title}
          className="inline-flex max-w-[180px] items-center gap-1 rounded-md border border-line/10 bg-line/[0.03] px-1.5 py-0.5 text-[10.5px] text-dim transition-colors duration-150 hover:border-accent/40 hover:text-ink"
        >
          <Globe size={10} className="shrink-0 text-accent" />
          <span className="truncate">{host(s.url)}</span>
        </a>
      ))}
    </span>
  );
}

function ThoughtToggle({ s }: { s: AgentStep }) {
  const [open, setOpen] = useState(false);
  if (!s.thinkMs) return null;
  const words = s.reasoning ? s.reasoning.trim().split(/\s+/).filter(Boolean).length : 0;
  return (
    <div>
      <button onClick={() => s.reasoning && setOpen((v) => !v)} className={`flex items-center gap-1.5 text-micro text-faint ${s.reasoning ? 'hover:text-ink' : 'cursor-default'}`} aria-expanded={open}>
        <Brain size={11} className={s.reasoning ? 'text-accent' : undefined} />
        {s.reasoning ? (open ? 'Hide reasoning' : `Show reasoning · ${fmt(s.thinkMs)}${words ? ` · ${words} words` : ''}`) : `Thought for ${fmt(s.thinkMs)}`}
        {s.reasoning && <ChevronDown size={11} className={`transition-transform duration-[180ms] ${open ? 'rotate-180' : ''}`} />}
      </button>
      {open && s.reasoning && (
        <div className="scroll-thin mt-1.5 max-h-96 animate-fade overflow-y-auto whitespace-pre-wrap rounded-lg border-l-2 border-accent/40 bg-line/[0.02] px-3 py-2 text-[12px] leading-[1.6] text-dim">{s.reasoning}</div>
      )}
    </div>
  );
}

function LiveThinking({ live, now }: { live: NonNullable<AgentRun['live']>; now: number }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [live.reasoning]);
  const tail = live.reasoning.trim();
  const words = tail ? tail.split(/\s+/).filter(Boolean).length : 0;
  return (
    <li className="animate-fade">
      <div className="flex items-center gap-2 text-[13px]">
        <Brain size={13} className="text-accent" />
        <Shimmer text={live.narration ? 'Planning the next move' : tail ? 'Extended reasoning' : 'Thinking deeply'} on />
        <span className="font-mono text-micro text-faint">{fmt(now - live.startedAt)}{words ? ` · ${words} words` : ''}</span>
      </div>
      {tail && (
        <div
          ref={box}
          className="scroll-thin mt-1.5 max-h-72 overflow-y-auto whitespace-pre-wrap rounded-lg border-l-2 border-accent/40 bg-line/[0.02] px-3 py-2 text-[12px] leading-[1.6] text-dim"
        >
          {tail.slice(-6000)}
        </div>
      )}
      {live.narration && (
        <p className="mt-1 text-[13px] leading-[1.5] text-ink">
          {live.narration}
          <span className="ml-0.5 inline-block h-3.5 w-[2px] translate-y-0.5 animate-pulseDot bg-accent" />
        </p>
      )}
    </li>
  );
}

function MotionCard({ a, onOpen }: { a: Artifact; onOpen: () => void }) {
  const d = (a.data ?? {}) as Raw;
  const pal = (d.palette ?? {}) as Record<string, string>;
  return (
    <>
      <div className="relative flex aspect-video items-center justify-center overflow-hidden rounded-lg" style={{ background: pal.bg ?? '#0b0b0c' }}>
        <div className="absolute inset-x-0 top-1/2 h-px opacity-40" style={{ background: pal.accent }} />
        <div className="relative px-4 text-center">
          <div className="font-display text-xl font-bold uppercase leading-tight tracking-[0.08em]" style={{ color: pal.ink ?? '#fff' }}>{a.title}</div>
          {typeof d.subtitle === 'string' && d.subtitle && <div className="mt-1 text-micro uppercase tracking-[0.2em]" style={{ color: pal.accent }}>{d.subtitle}</div>}
        </div>
      </div>
      <div className="mt-2 flex items-center gap-2 text-micro text-dim">
        <span className="rounded bg-line/[0.06] px-1.5 py-0.5 font-mono">{String(d.preset ?? '')}</span>
        <span className="font-mono">{String(d.duration ?? '')}s · {String(d.aspect ?? '')}</span>
        <span className="ml-auto flex gap-1">
          {[pal.bg, pal.ink, pal.accent].filter(Boolean).map((c) => <span key={c} className="h-3 w-3 rounded-full border border-line/20" style={{ background: c }} />)}
        </span>
      </div>
      <OpenButton icon={<Wand2 size={13} />} label="Open in HINA Motion" onClick={onOpen} />
    </>
  );
}

function StoryCard({ a, onOpen }: { a: Artifact; onOpen: () => void }) {
  const d = (a.data ?? {}) as Raw;
  const shots = (Array.isArray(d.shots) ? d.shots : []) as Raw[];
  const total = shots.reduce((s, x) => s + (Number(x.duration) || 0), 0);
  return (
    <>
      {typeof d.logline === 'string' && <p className="text-[13px] leading-[1.5] text-dim">{d.logline}</p>}
      <ol className="mt-2 space-y-1">
        {shots.slice(0, 5).map((s, i) => (
          <li key={i} className="flex items-center gap-2 text-[12.5px]">
            <span className="w-5 shrink-0 font-mono text-micro text-faint">{String(i + 1).padStart(2, '0')}</span>
            <span className="shrink-0 rounded bg-accent/10 px-1.5 font-mono text-[10px] text-accent">{String(s.framing ?? '')}</span>
            <span className="truncate text-ink">{String(s.title ?? '')}</span>
            <span className="ml-auto shrink-0 font-mono text-micro text-faint">{String(s.lens ?? '')}mm</span>
          </li>
        ))}
      </ol>
      <div className="mt-2 font-mono text-micro text-faint">{shots.length} shots · {total.toFixed(1)}s{shots.length > 5 ? ` · +${shots.length - 5} more` : ''}</div>
      <OpenButton icon={<Clapperboard size={13} />} label="Open in HINA Cinema" onClick={onOpen} />
    </>
  );
}

export function LiveHtmlPreviewCard({ html, title, onOpen }: { html: string; title: string; onOpen: () => void }) {
  const [viewport, setViewport] = useState<'desktop' | 'mobile'>('desktop');
  const [interactive, setInteractive] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);
  const isolatedDoc = useMemo(() => withIsolatedStorage(html), [html]);

  const downloadHtml = () => {
    const slug = (title || 'prototype').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'prototype';
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${slug}.html`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  };

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line/10 bg-bg/60 px-2.5 py-1.5 text-xs">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              setInteractive(true);
              setViewport('desktop');
            }}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${interactive && viewport === 'desktop' ? 'bg-accent/15 text-accent' : 'text-dim hover:text-ink'}`}
            title="Interactive desktop preview"
          >
            <Monitor size={12} /> Desktop
          </button>
          <button
            type="button"
            onClick={() => {
              setInteractive(true);
              setViewport('mobile');
            }}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${interactive && viewport === 'mobile' ? 'bg-accent/15 text-accent' : 'text-dim hover:text-ink'}`}
            title="Interactive 390px mobile preview"
          >
            <Smartphone size={12} /> Mobile
          </button>
          <button
            type="button"
            onClick={() => setInteractive((v) => !v)}
            className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${!interactive ? 'bg-accent/15 text-accent' : 'text-dim hover:text-ink'}`}
            title="Toggle scaled overview thumbnail"
          >
            {interactive ? 'Live' : 'Overview'}
          </button>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setReloadKey((k) => k + 1)}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 font-mono text-[11px] text-dim transition-colors hover:text-ink"
            title="Reload preview"
            aria-label="Reload preview"
          >
            <RotateCw size={12} />
          </button>
          <button
            type="button"
            onClick={downloadHtml}
            className="inline-flex items-center gap-1 rounded-md border border-line/15 px-2 py-1 font-mono text-[11px] text-ink transition-colors hover:border-accent/50"
            title="Download standalone HTML"
          >
            <Download size={12} /> HTML
          </button>
        </div>
      </div>

      {interactive ? (
        <div className="flex justify-center overflow-hidden rounded-lg border border-line/15 bg-neutral-900/40 p-0">
          <iframe
            key={`live-${viewport}-${reloadKey}`}
            title={title}
            srcDoc={isolatedDoc}
            sandbox="allow-scripts allow-forms allow-modals"
            className={`border-0 bg-white transition-[width] duration-150 ${viewport === 'mobile' ? 'h-[560px] w-[390px] max-w-full shadow-xl' : 'h-[480px] w-full'}`}
          />
        </div>
      ) : (
        <div className="relative aspect-video overflow-hidden rounded-lg border border-line/10 bg-white">
          <iframe
            key={`thumb-${reloadKey}`}
            title={title}
            srcDoc={isolatedDoc}
            sandbox="allow-scripts"
            className="pointer-events-none absolute left-0 top-0 h-[400%] w-[400%] origin-top-left border-0"
            style={{ transform: 'scale(0.25)' }}
          />
        </div>
      )}

      <OpenButton icon={<Code2 size={13} />} label="Open in HINA Build" onClick={onOpen} />
    </div>
  );
}

function PageCard({ a, onOpen }: { a: Artifact; onOpen: () => void }) {
  return <LiveHtmlPreviewCard html={pageHtml(a)} title={a.title} onOpen={onOpen} />;
}

function OpenButton({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="hairline mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[13px] text-ink transition-colors duration-[120ms] hover:border-accent/60 hover:bg-accent/[0.06]">
      <span className="text-accent">{icon}</span>
      {label}
      <ExternalLink size={12} className="text-faint" />
    </button>
  );
}

function ProjectCard({ receipt }: { receipt: CodingProjectReceipt }) {
  const [showDiff, setShowDiff] = useState(false);
  return (
    <div className="space-y-2 text-[12.5px]">
      <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10.5px]">
        <span className="rounded bg-accent/10 px-1.5 py-0.5 text-accent">{receipt.backendType}</span>
        <span className={`rounded px-1.5 py-0.5 ${receipt.state === 'COMPLETED' ? 'bg-ok/10 text-ok' : 'bg-err/10 text-err'}`}>{receipt.state}</span>
        <span className="text-faint">{receipt.filesChanged.length} file{receipt.filesChanged.length === 1 ? '' : 's'} · {receipt.repairIterations} repair{receipt.repairIterations === 1 ? '' : 's'}</span>
      </div>
      {!!receipt.filesChanged.length && (
        <ul className="space-y-0.5 font-mono text-[11px] text-dim">
          {receipt.filesChanged.slice(0, 8).map((f) => (
            <li key={f} className="truncate">{f}</li>
          ))}
        </ul>
      )}
      {!!receipt.verificationEvidence.length && (
        <div className="rounded-lg border border-ok/25 bg-ok/[0.06] px-2.5 py-1.5 font-mono text-[11px] text-ok">
          {receipt.verificationEvidence[0]}
        </div>
      )}
      {!!receipt.stepResults.length && (
        <div className="space-y-1">
          {receipt.stepResults.map((s) => (
            <div key={s.step_id} className="space-y-0.5">
              <div className="flex items-center gap-2 font-mono text-[10.5px] text-dim">
                <span className={s.exit_code === 0 ? 'text-ok' : 'text-err'}>exit {s.exit_code ?? '?'}</span>
                <span>{s.action_type}</span>
                {typeof s.duration_ms === 'number' && <span className="ml-auto text-faint">{s.duration_ms.toFixed(0)}ms</span>}
              </div>
              {s.exit_code !== 0 && (s.stderr || s.stdout) && (
                <pre className="scroll-thin max-h-24 overflow-auto rounded bg-err/[0.06] px-2 py-1 font-mono text-[10px] text-err">
                  {(s.stderr || s.stdout || '').slice(0, 600)}
                </pre>
              )}
            </div>
          ))}
        </div>
      )}
      {receipt.error && (
        <div className="rounded-lg border border-err/25 bg-err/[0.06] px-2.5 py-1.5 font-mono text-[11px] text-err">
          {receipt.error}
        </div>
      )}
      {receipt.diffSummary && (
        <div>
          <button onClick={() => setShowDiff((v) => !v)} className="text-micro text-dim hover:text-ink">
            {showDiff ? 'Hide diff' : 'Show diff'}
          </button>
          {showDiff && (
            <pre className="scroll-thin mt-1 max-h-48 overflow-auto rounded-lg bg-bg p-2 font-mono text-[10.5px] text-dim">
              {receipt.diffSummary}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}

function ArtifactCard({ a, inProgress, ...p }: { a: Artifact; inProgress?: boolean } & Omit<Props, 'agent' | 'running'>) {
  const [showFixes, setShowFixes] = useState(false);
  return (
    <div className={`hairline animate-rise rounded-xl border bg-surface p-3 ${inProgress ? 'opacity-80' : ''}`}>
      <div className="mb-2 flex items-center gap-2">
        <span className="label-mono text-faint">
          {a.kind === 'video' ? 'Video' : a.kind === 'motion' ? 'Motion title' : a.kind === 'storyboard' ? 'Storyboard' : a.kind === 'project' ? 'Project' : 'Web page'}
        </span>
        <span className="font-mono text-micro text-faint">v{a.version}</span>
        {inProgress && (
          <span className="inline-flex items-center gap-1 rounded-md bg-warn/10 px-1.5 py-0.5 font-mono text-[10.5px] text-warn">
            <Loader2 size={9} className="animate-spin" /> Draft · still refining
          </span>
        )}
        <span className="ml-auto"><ScoreBadge score={a.score} /></span>
      </div>
      {a.kind !== 'motion' && <div className="mb-1.5 truncate font-display text-[15px] font-medium text-ink">{a.title}</div>}
      {a.kind === 'video' && isVideoData(a.data) && <VideoCard data={a.data} onOpen={() => p.onOpenMotion(a.title, { video: a.data })} />}
      {a.kind === 'motion' && <MotionCard a={a} onOpen={() => p.onOpenMotion(a.title, a.data)} />}
      {a.kind === 'storyboard' && <StoryCard a={a} onOpen={() => p.onOpenCinema(String((a.data as Raw)?.logline ?? a.title), a.data)} />}
      {a.kind === 'page' && <PageCard a={a} onOpen={() => p.onOpenBuild(pageHtml(a), a.title)} />}
      {a.kind === 'project' && isCodingReceipt(a.data) && <ProjectCard receipt={a.data} />}
      {!!a.fixes?.length && (
        <div className="mt-2">
          <button onClick={() => setShowFixes((v) => !v)} className="flex items-center gap-1 text-micro text-dim hover:text-ink">
            <ChevronDown size={12} className={`transition-transform duration-[180ms] ${showFixes ? 'rotate-180' : ''}`} />
            Critic notes ({a.fixes.length})
          </button>
          {showFixes && (
            <ul className="mt-1.5 space-y-1 border-l border-line/10 pl-3 text-[12.5px] leading-[1.5] text-dim">
              {a.fixes.map((f, i) => <li key={i}>{f}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export default function AgentRunView({ agent, running, ...open }: Props) {
  const [expanded, setExpanded] = useState(true);
  const now = useNow(running);
  const toolCount = agent.steps.reduce((n, s) => n + s.calls.length, 0);
  const doneCount = agent.plan.filter((p) => p.done).length;
  const elapsed = agent.startedAt ? (agent.endedAt ?? (running ? now : agent.startedAt)) - agent.startedAt : 0;
  return (
    <div className="mb-4 space-y-3">
      <div className="hairline overflow-hidden rounded-xl border bg-surface/60">
        <button onClick={() => setExpanded((v) => !v)} className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left">
          {running ? <Loader2 size={14} className="animate-spin text-accent" /> : <Wand2 size={14} className="text-accent" />}
          <span className="text-[13px] font-medium text-ink"><Shimmer text={running ? 'HINA is working' : 'HINA worked autonomously'} on={running} /></span>
          <span className="font-mono text-micro text-faint">
            {agent.steps.length} step{agent.steps.length === 1 ? '' : 's'} · {toolCount} tool run{toolCount === 1 ? '' : 's'}
            {elapsed >= 1000 ? ` · ${fmt(elapsed)}` : ''}
          </span>
          <ChevronDown size={14} className={`ml-auto text-faint transition-transform duration-[180ms] ${expanded ? 'rotate-180' : ''}`} />
        </button>
        {agent.plan.length > 0 && (
          <div className="h-0.5 bg-line/[0.06]">
            <div className="h-full bg-accent transition-[width] duration-500 ease-out" style={{ width: `${(doneCount / agent.plan.length) * 100}%` }} />
          </div>
        )}
        {expanded && (
          <div className="border-t border-line/[0.06] px-3.5 pb-3 pt-2.5">
            {!!agent.skillsUsed?.length && (
              <div className="mb-2.5 flex flex-wrap items-center gap-1.5" data-testid="skills-used-receipt">
                <span className="font-mono text-[10px] uppercase tracking-wider text-faint">Skill lifecycle:</span>
                {agent.skillsUsed.map((sk) => {
                  const st = sk.stage || 'SUPPLIED_TO_MODEL';
                  const tone =
                    st === 'VERIFIED'
                      ? 'border-ok/30 bg-ok/10 text-ok'
                      : st === 'FAILED'
                        ? 'border-err/30 bg-err/10 text-err'
                        : 'border-accent/30 bg-accent/10 text-accent';
                  return (
                    <span key={sk.id} className={`rounded-md border px-2 py-0.5 font-mono text-[10.5px] ${tone}`}>
                      {sk.name} ({sk.scope}{sk.version ? ` · v${sk.version}` : ''} · {st})
                    </span>
                  );
                })}
              </div>
            )}
            {agent.plan.length > 0 && (
              <ul className="mb-3 space-y-1.5">
                {agent.plan.map((p, i) => {
                  const firstPending = agent.plan.findIndex((x) => !x.done);
                  const isActive = running && !p.done && (p.status === 'in_progress' || i === firstPending);
                  const isFailed = p.status === 'failed';
                  return (
                    <li key={i} className="flex items-center gap-2 text-[13px]" title={p.title}>
                      <span
                        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                          p.done
                            ? 'border-ok/60 bg-ok/15'
                            : isFailed
                              ? 'border-err/60 bg-err/15'
                              : isActive
                                ? 'border-accent/60 bg-accent/15'
                                : 'border-line/25'
                        }`}
                      >
                        {p.done ? (
                          <Check size={10} className="text-ok" />
                        ) : isFailed ? (
                          <X size={10} className="text-err" />
                        ) : isActive ? (
                          <Loader2 size={10} className="animate-spin text-accent" />
                        ) : null}
                      </span>
                      <span className={`truncate ${p.done ? 'text-dim' : isActive ? 'font-medium text-ink' : isFailed ? 'text-err' : 'text-faint'}`}>
                        {p.title}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
            {!!agent.acceptance?.length && (
              <div className="mb-3 flex flex-wrap items-center gap-1.5" data-testid="acceptance-checks">
                <span className="font-mono text-[10px] uppercase tracking-wider text-faint">Checks:</span>
                {agent.acceptance.map((ck, idx) => (
                  <span
                    key={idx}
                    className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[10px] ${ck.passed ? 'border-ok/30 bg-ok/10 text-ok' : 'border-warn/30 bg-warn/10 text-warn'}`}
                    title={ck.detail ? `${ck.label}: ${ck.detail}` : ck.label}
                  >
                    {ck.passed ? <Check size={9} /> : <span className="h-1.5 w-1.5 rounded-full bg-warn" />}
                    {ck.label}{ck.detail ? ` (${ck.detail})` : ''}
                  </span>
                ))}
              </div>
            )}
            <ol className="space-y-2.5">
              {agent.steps.map((s, i) => (
                <li key={s.id} className="animate-fade">
                  <div className="flex items-baseline gap-2">
                    <span className="label-mono text-faint">Step {i + 1}</span>
                    {s.calls.length > 1 && <span className="font-mono text-micro text-accent">{s.calls.length} in parallel</span>}
                  </div>
                  <ThoughtToggle s={s} />
                  {s.thought && <p className="mt-0.5 text-[13px] leading-[1.5] text-dim">{s.thought}</p>}
                  {s.calls.length > 0 && <ul className="mt-1 space-y-0.5 border-l border-line/10 pl-1.5">{s.calls.map((c) => <CallRow key={c.id} c={c} now={now} />)}</ul>}
                </li>
              ))}
              {running && agent.thinking && (agent.live ? (
                <LiveThinking live={agent.live} now={now} />
              ) : (
                <li className="flex items-center gap-2 text-[13px] text-dim">
                  <Loader2 size={13} className="animate-spin text-accent" /> <Shimmer text="Deciding the next move" on />
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
      {agent.artifacts.length > 0 && (
        <div className={`grid gap-3 ${agent.artifacts.length > 1 ? 'sm:grid-cols-2' : ''}`}>
          {agent.artifacts.map((a) => <ArtifactCard key={a.id} a={a} inProgress={running} {...open} />)}
        </div>
      )}
    </div>
  );
}
