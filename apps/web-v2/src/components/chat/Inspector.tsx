import { useMemo, useState } from 'react';
import { Activity, CheckCircle2, Code2, Download, Globe, Monitor, ShieldCheck, Smartphone, SquareArrowOutUpRight, Tablet, X, XCircle } from 'lucide-react';
import { extractCodeBlocks } from '@/components/chat/Markdown';
import CodeBlock from '@/components/chat/CodeBlock';
import SourcesView from '@/components/chat/SourcesView';
import { RunPipeline, statusColor, statusLabel } from '@/components/chat/RunPipeline';
import { getDepthProfile } from '@/lib/depth';
import type { ArtifactRecord, Message, Run } from '@/lib/types';

type Tab = 'run' | 'artifacts' | 'sources';
const VIEWPORTS = [
  { id: 'desktop', icon: Monitor, w: '100%' },
  { id: 'tablet', icon: Tablet, w: '768px' },
  { id: 'mobile', icon: Smartphone, w: '390px' },
] as const;

function RunView({ run }: { run: Run }) {
  const dur = ((run.endedAt ?? Date.now()) - run.startedAt) / 1000;
  const usage = [...run.events].reverse().find((e) => e.kind === 'usage');
  const plan = [...run.events].reverse().find((e) => e.kind === 'plan');
  const inspectEv = [...run.events].reverse().find((e) => e.kind === 'inspect' && e.checks?.length);
  const claims = run.events.filter((e) => e.kind === 'ledger' && e.claim).map((e) => e.claim!);
  const renderEv = [...run.events].reverse().find((e) => e.kind === 'render' && e.render)?.render;

  const dp = getDepthProfile(run.depth);
  const stats: [string, string][] = [
    ['Status', run.paused && run.status === 'running' ? 'Paused' : statusLabel[run.status]],
    ['Model', run.model],
    ['Depth', `${dp.label} (${dp.maxSteps}st · Bo${dp.bestOfN})`],
    ['Duration', `${dur.toFixed(2)}s`],
    ['Stream frames', String(run.chunks)],
    ['Tokens in / out', usage ? `${usage.input} / ${usage.output}` : '—'],
  ];

  return (
    <div className="space-y-6 p-4">
      <RunPipeline run={run} />
      <dl className="hairline grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-line/[0.06]">
        {stats.map(([k, v]) => (
          <div key={k} className="bg-surface px-3 py-2.5">
            <dt className="label-mono">{k}</dt>
            <dd className={`mt-0.5 truncate font-mono text-xs ${k === 'Status' ? statusColor[run.status] : 'text-ink'}`}>{v}</dd>
          </div>
        ))}
      </dl>

      {plan?.planItems?.length ? (
        <section>
          <h3 className="label-mono mb-2">Plan</h3>
          <ol className="space-y-1.5">
            {plan.planItems.map((it, i) => (
              <li key={it.id} className="flex items-start gap-2.5 text-sm text-dim">
                <span className="font-mono text-xs text-faint">{String(i + 1).padStart(2, '0')}</span>
                <span className="min-w-0 flex-1">
                  <span className={it.status === 'failed' ? 'text-err' : it.status === 'done' ? 'text-ink' : ''}>{it.title}</span>
                  {it.note && <span className="block font-mono text-[11px] text-faint">{it.note}</span>}
                </span>
                <span className={`font-mono text-[10px] uppercase ${it.status === 'done' ? 'text-ok' : it.status === 'failed' ? 'text-err' : it.status === 'in_progress' ? 'text-accent' : 'text-faint'}`}>
                  {it.status}
                </span>
              </li>
            ))}
          </ol>
        </section>
      ) : plan?.steps?.length ? (
        <section>
          <h3 className="label-mono mb-2">Plan</h3>
          <ol className="space-y-1.5">
            {plan.steps.map((s, i) => (
              <li key={i} className="flex gap-3 text-sm text-dim">
                <span className="font-mono text-xs text-faint">{String(i + 1).padStart(2, '0')}</span>
                {s}
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {renderEv && (
        <section>
          <h3 className="label-mono mb-2">Render progress</h3>
          <div className="hairline rounded-lg border bg-surface p-3 text-xs">
            <div className="flex justify-between font-mono text-dim">
              <span>{renderEv.stage}</span>
              <span>
                frame {renderEv.frame}/{renderEv.totalFrames}
                {renderEv.fps ? ` · ${renderEv.fps}fps` : ''}
              </span>
            </div>
          </div>
        </section>
      )}

      {inspectEv?.checks?.length ? (
        <section>
          <h3 className="label-mono mb-2">Verification checks</h3>
          <ul className="space-y-1.5">
            {inspectEv.checks.map((c, idx) => (
              <li key={idx} className="flex items-center gap-2 text-xs">
                {c.ok ? <CheckCircle2 size={13} className="text-ok" /> : <XCircle size={13} className="text-err" />}
                <span className="font-mono text-ink">{c.name}</span>
                {c.value != null && <span className="ml-auto font-mono text-faint">{String(c.value)}</span>}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {claims.length > 0 && (
        <section>
          <h3 className="label-mono mb-2">Ledger claims</h3>
          <ul className="space-y-1.5">
            {claims.map((cl, i) => (
              <li key={i} className="flex items-start gap-2 text-xs text-dim">
                <ShieldCheck size={13} className={cl.label === 'VERIFIED' ? 'mt-0.5 text-ok' : 'mt-0.5 text-faint'} />
                <span>
                  <span className="mr-1.5 font-mono text-[10px] font-semibold text-ink">{cl.label}</span>
                  {cl.text}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3 className="label-mono mb-2">Event log</h3>
        <ol className="hairline relative space-y-3 border-l pl-4">
          {run.events.map((e, i) => (
            <li key={i} className="relative animate-fade">
              <span
                className={`absolute -left-[19px] top-1.5 h-1.5 w-1.5 rounded-full ${
                  e.kind === 'error' || e.tool?.status === 'failed'
                    ? 'bg-err'
                    : e.kind === 'cancelled' || e.kind === 'partial' || e.kind === 'fallback' || e.kind === 'approval'
                      ? 'bg-warn'
                      : 'bg-accent'
                }`}
              />
              <div className="flex items-baseline justify-between gap-2">
                <span className="font-mono text-xs text-ink">
                  {e.kind === 'stage' ? e.stage : e.kind === 'tool' ? `${e.tool?.name ?? 'tool'} (${e.tool?.status})` : e.kind}
                </span>
                <span className="font-mono text-[10px] text-faint">+{((e.at - run.startedAt) / 1000).toFixed(2)}s</span>
              </div>
              {e.detail && <p className={`mt-0.5 text-xs ${e.kind === 'error' ? 'text-err' : 'text-dim'}`}>{e.detail}</p>}
              {e.tool?.argsPreview && <p className="mt-0.5 truncate font-mono text-[11px] text-faint">{e.tool.argsPreview}</p>}
              {e.tool?.output && <p className="mt-0.5 truncate font-mono text-[11px] text-dim">{e.tool.output}</p>}
              {e.fileChange && (
                <p className="mt-0.5 font-mono text-[11px] text-dim">
                  {e.fileChange.path} (+{e.fileChange.additions}/-{e.fileChange.deletions})
                </p>
              )}
              {e.critique && (
                <p className="mt-0.5 text-xs text-dim">
                  Critique #{e.critique.round} {e.critique.score != null ? `· score ${e.critique.score}` : ''} ({e.critique.issues?.length ?? 0} issues)
                </p>
              )}
              {e.repair && (
                <p className="mt-0.5 text-xs text-dim">
                  Repair {e.repair.round}/{e.repair.maxRounds}: {e.repair.action}
                </p>
              )}
              {e.kind === 'usage' && <p className="mt-0.5 text-xs text-dim">{e.input} input · {e.output} output tokens</p>}
            </li>
          ))}
          {!run.events.length && <li className="text-xs text-faint">Waiting for the first event from the server…</li>}
        </ol>
      </section>
    </div>
  );
}

interface ArtifactEntry {
  key: string;
  source: 'server' | 'markdown';
  lang: string;
  body: string;
  server?: ArtifactRecord;
  at: number;
}

function ArtifactsView({ messages, onOpenBuild }: { messages: Message[]; onOpenBuild: (html: string, title: string) => void }) {
  const versions = useMemo<ArtifactEntry[]>(() => {
    const out: ArtifactEntry[] = [];
    for (const m of messages) {
      if (m.role !== 'assistant') continue;
      for (const a of m.run?.artifacts ?? []) {
        out.push({
          key: `srv-${m.id}-${a.artifactId}-${a.version}`,
          source: 'server',
          lang: a.kind,
          body: String(a.meta?.content ?? a.meta?.diff ?? ''),
          server: a,
          at: m.createdAt,
        });
      }
      if (m.run?.status !== 'running') {
        extractCodeBlocks(m.content).forEach((b, i) => {
          out.push({
            key: `${m.id}-${i}`,
            source: 'markdown',
            lang: b.lang,
            body: b.body,
            at: m.createdAt,
          });
        });
      }
    }
    return out;
  }, [messages]);

  const [sel, setSel] = useState<string | null>(null);
  const [view, setView] = useState<'preview' | 'code'>('preview');
  const [vp, setVp] = useState<(typeof VIEWPORTS)[number]['id']>('desktop');
  const current = versions.find((v) => v.key === sel) ?? versions[versions.length - 1];

  if (!current)
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-8 text-center">
        <Code2 size={20} className="text-faint" />
        <p className="text-sm text-dim">No artifacts yet</p>
        <p className="max-w-[220px] text-xs text-faint">Server artifacts, videos, diffs, and web pages HINA writes in this session appear here.</p>
      </div>
    );

  const isHtml = current.lang === 'html' && Boolean(current.body || current.server?.previewUrl);
  const isMedia = current.lang === 'video' || current.lang === 'motion';
  const dlUrl = current.server?.url || current.server?.previewUrl || '';

  return (
    <div className="flex h-full flex-col">
      <div className="hairline flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <select value={current.key} onChange={(e) => setSel(e.target.value)} className="field !w-auto max-w-[160px]" aria-label="Artifact version">
          {versions.map((v, i) => (
            <option key={v.key} value={v.key} className="bg-surface">
              v{v.server?.version ?? i + 1} · {v.lang || 'text'}
            </option>
          ))}
        </select>
        {isHtml && (
          <>
            <div className="flex rounded-md bg-line/[0.05] p-0.5">
              {(['preview', 'code'] as const).map((t) => (
                <button key={t} onClick={() => setView(t)} className={`rounded px-2 py-0.5 text-xs capitalize ${view === t ? 'bg-surface text-ink' : 'text-faint'}`}>
                  {t}
                </button>
              ))}
            </div>
            {current.body && (
              <button
                onClick={() => onOpenBuild(current.body, `Chat artifact v${versions.indexOf(current) + 1}`)}
                className="btn-ghost !px-1.5 !py-1 text-xs"
                title="Edit this page in HINA Build"
              >
                <SquareArrowOutUpRight size={13} /> Build
              </button>
            )}
            {view === 'preview' && (
              <div className="ml-auto flex">
                {VIEWPORTS.map(({ id, icon: I }) => (
                  <button key={id} onClick={() => setVp(id)} className={`btn-ghost !p-1.5 ${vp === id ? '!text-accent' : ''}`} aria-label={`${id} viewport`}>
                    <I size={14} />
                  </button>
                ))}
              </div>
            )}
          </>
        )}
        {dlUrl && (
          <a href={dlUrl} target="_blank" rel="noreferrer" className="btn-ghost ml-auto !px-2 !py-1 text-xs">
            <Download size={13} /> Download
          </a>
        )}
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-auto">
        {isMedia && current.server?.url ? (
          <div className="flex flex-col items-center justify-center gap-3 p-4">
            <video src={current.server.url} controls playsInline className="hairline max-h-[65vh] w-full rounded-md border bg-black" />
          </div>
        ) : isHtml && view === 'preview' ? (
          <div className="flex h-full justify-center bg-raised/40 p-3">
            <iframe
              title="Artifact preview"
              sandbox="allow-scripts"
              src={current.body ? undefined : current.server?.previewUrl}
              srcDoc={current.body || undefined}
              className="hairline h-full rounded-md border bg-white transition-[width] duration-[260ms] ease-out"
              style={{ width: VIEWPORTS.find((v) => v.id === vp)!.w, maxWidth: '100%' }}
            />
          </div>
        ) : (
          <div className="p-3">
            <CodeBlock code={current.body || JSON.stringify(current.server?.meta ?? {}, null, 2)} lang={current.lang === 'diff' ? 'diff' : current.lang} />
          </div>
        )}
      </div>
    </div>
  );
}

interface Props {
  messages: Message[];
  runId: string | null;
  onClose: () => void;
  tab: Tab;
  setTab: (t: Tab) => void;
  onOpenBuild: (html: string, title: string) => void;
}

export default function Inspector({ messages, runId, onClose, tab, setTab, onOpenBuild }: Props) {
  const runs = messages.filter((m) => m.run).map((m) => m.run!);
  const run = runs.find((r) => r.id === runId) ?? runs[runs.length - 1];
  return (
    <aside className="flex h-full min-w-0 flex-col bg-surface" aria-label="Execution inspector">
      <div className="hairline flex items-center justify-between border-b px-2 py-1.5">
        <div className="flex">
          {([
            ['run', 'Execution', Activity],
            ['artifacts', 'Artifacts', Code2],
            ['sources', 'Sources', Globe],
          ] as const).map(([id, label, I]) => (
            <button key={id} onClick={() => setTab(id)} className={`btn-ghost text-xs ${tab === id ? '!text-ink bg-line/[0.06]' : ''}`}>
              <I size={13} />
              {label}
            </button>
          ))}
        </div>
        <button className="btn-ghost !p-1.5" onClick={onClose} aria-label="Close inspector">
          <X size={14} />
        </button>
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        {tab === 'run' ? (
          run ? <RunView run={run} /> : <p className="p-6 text-center text-sm text-faint">Execution events will appear here once HINA starts working.</p>
        ) : tab === 'artifacts' ? (
          <ArtifactsView messages={messages} onOpenBuild={onOpenBuild} />
        ) : (
          <SourcesView />
        )}
      </div>
    </aside>
  );
}

export type InspectorTab = Tab;
