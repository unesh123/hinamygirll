import { memo, useState } from 'react';
import { Activity, AlertTriangle, Check, Copy, Download, Film, GitBranch, Pencil, RotateCcw, ShieldAlert, ShieldCheck, Wand2 } from 'lucide-react';
import Markdown, { extractCodeBlocks } from '@/components/chat/Markdown';
import { AttachmentPreview } from '@/components/chat/attachments';
import { AgentTrace } from '@/components/chat/AgentTrace';
import AgentRunView, { LiveHtmlPreviewCard } from '@/components/chat/AgentRunView';
import { isApprovedModelId } from '@/lib/agent';
import type { Message } from '@/lib/types';

export function motionTitleFrom(text: string) {
  const quoted = text.match(/["“']([^"”']{2,40})["”']/);
  if (quoted) return quoted[1];
  return text.trim().split(/\s+/).slice(0, 4).join(' ') || 'HINA';
}

interface Props {
  message: Message;
  prev?: Message;
  streaming: boolean;
  viaProxy?: boolean;
  modelVendor?: string;
  approvedModels?: string[];
  onRetry: () => void;
  onBranch: () => void;
  onEdit: (text: string) => void;
  onOpenMotion: (title: string, spec?: unknown) => void;
  onOpenCinema: (brief: string, storyboard?: unknown) => void;
  onOpenBuild: (html: string, title: string) => void;
  onApprove?: (approvalId: string, approved: boolean, argumentsHash?: string) => void;
  onInspect: () => void;
}

function MessageItem({ message: m, prev, streaming, viaProxy, modelVendor, approvedModels, onRetry, onBranch, onEdit, onOpenMotion, onOpenCinema, onOpenBuild, onApprove, onInspect }: Props) {
  const [copied, setCopied] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(m.content);

  if (m.role === 'user') {
    return (
      <div className="group flex animate-rise flex-col items-end gap-2">
        {m.attachments?.length ? (
          <div className="flex max-w-[85%] flex-wrap justify-end gap-2">
            {m.attachments.map((a) => <AttachmentPreview key={a.id} a={a} />)}
          </div>
        ) : null}
        {editing ? (
          <div className="hairline w-full max-w-[85%] rounded-2xl border bg-surface p-3">
            <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={3} className="w-full resize-none bg-transparent text-[15px] outline-none" autoFocus />
            <div className="mt-2 flex justify-end gap-2">
              <button className="btn-ghost text-xs" onClick={() => setEditing(false)}>Cancel</button>
              <button
                className="btn-primary text-xs"
                disabled={!draft.trim() || streaming}
                onClick={() => {
                  onEdit(draft.trim());
                  setEditing(false);
                }}
              >
                Resend
              </button>
            </div>
          </div>
        ) : (
          m.content && <div className="max-w-[85%] whitespace-pre-wrap rounded-[22px] bg-raised px-5 py-3 text-[15px] font-medium leading-[1.55] text-ink shadow-[0_1px_0_rgb(var(--line)/0.06)_inset]">{m.content}</div>
        )}
        {!editing && (
          <div className="flex gap-0.5 opacity-0 transition-opacity duration-[120ms] group-hover:opacity-100 focus-within:opacity-100">
            <button className="btn-ghost !p-1.5" onClick={() => setEditing(true)} aria-label="Edit and resend" title="Edit and resend" disabled={streaming}>
              <Pencil size={13} />
            </button>
            <button className="btn-ghost !p-1.5" onClick={onBranch} aria-label="Branch from here" title="Branch conversation from here">
              <GitBranch size={13} />
            </button>
          </div>
        )}
      </div>
    );
  }

  const running = m.run?.status === 'running';
  const errorText = m.run?.events.find((e) => e.kind === 'error')?.detail;
  const approvals = (m.run?.events ?? []).filter((e) => e.kind === 'approval' && e.approval);
  const claims = (m.run?.events ?? []).filter((e) => e.kind === 'ledger' && e.claim).map((e) => e.claim!);
  const serverArtifacts = m.run?.artifacts ?? [];
  // Stage 3 wires "Open in HINA Motion" strictly from real backend `artifact.created` events.
  const showMotion = Boolean(
    prev &&
      !running &&
      !m.agent &&
      (serverArtifacts.some((a) => a.kind === 'motion') || m.run?.events.some((e) => e.detail === 'motion:artifact')),
  );

  return (
    <div className="group animate-rise">
      <div className="min-w-0">
        {m.agent ? (
          <AgentRunView agent={m.agent} running={running} onOpenMotion={onOpenMotion} onOpenCinema={onOpenCinema} onOpenBuild={onOpenBuild} />
        ) : (
          m.run && m.run.model !== 'Spark-X2.5-1.7B' && <AgentTrace message={m} prev={prev} />
        )}
        {m.run?.fallbackUsed && (
          <div role="status" className="mb-3 flex items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs text-warn">
            <AlertTriangle size={14} className="shrink-0" />
            <span>
              Fallback triggered: <span className="font-mono">{m.run.fallbackUsed.from}</span> →{' '}
              <span className="font-mono">{m.run.fallbackUsed.to}</span> ({m.run.fallbackUsed.reason})
            </span>
          </div>
        )}
        {approvals.map((ev) => {
          const ap = ev.approval!;
          return (
            <div key={ap.approvalId} className="mb-3 rounded-xl border border-warn/40 bg-warn/[0.07] p-3 text-sm">
              <div className="flex items-center gap-2 font-medium text-ink">
                <ShieldAlert size={15} className="shrink-0 text-warn" />
                <span>Approval required · {ap.action}</span>
                <span className="ml-auto rounded bg-warn/15 px-1.5 py-0.5 font-mono text-[10px] uppercase text-warn">{ap.risk}</span>
              </div>
              <p className="mt-1 text-xs text-dim">{ap.details}</p>
              {ap.costEstimate && <p className="mt-1 font-mono text-[11px] text-faint">Estimated cost: {ap.costEstimate}</p>}
              {ap.resolved ? (
                <div className={`mt-2 font-mono text-xs uppercase ${ap.resolved === 'approved' ? 'text-ok' : 'text-err'}`}>
                  Decision: {ap.resolved}
                </div>
              ) : (
                onApprove && (
                  <div className="mt-2.5 flex gap-2">
                    <button
                      onClick={() => onApprove(ap.approvalId, true, ap.argumentsHash)}
                      className="btn-primary !px-3 !py-1 text-xs"
                    >
                      Approve
                    </button>
                    <button
                      onClick={() => onApprove(ap.approvalId, false, ap.argumentsHash)}
                      className="btn-ghost border border-line/20 !px-3 !py-1 text-xs hover:!text-err"
                    >
                      Deny
                    </button>
                  </div>
                )
              )}
            </div>
          );
        })}
        {m.content ? <Markdown text={m.content} /> : null}
        {running && m.content && <span className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulseDot bg-accent" />}
        {!running && !m.agent && (() => {
          const htmlBlock = extractCodeBlocks(m.content).find(
            (b) => (b.lang === 'html' || b.lang === '') && /<(?:!doctype\s+html|html\b)/i.test(b.body) && !/\{%\s*(?:for|if|block|extends)\b/.test(b.body),
          );
          if (!htmlBlock) return null;
          const previewTitle = htmlBlock.body.match(/<title>([^<]{1,80})<\/title>/i)?.[1]?.trim() || 'Live HTML Prototype';
          return (
            <div className="hairline mt-3 rounded-xl border bg-surface p-3.5">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="truncate text-[13.5px] font-medium text-ink">{previewTitle}</span>
                <span className="rounded bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] uppercase text-accent">Live Preview</span>
              </div>
              <LiveHtmlPreviewCard html={htmlBlock.body} title={previewTitle} onOpen={() => onOpenBuild(htmlBlock.body, previewTitle)} />
            </div>
          );
        })()}
        {serverArtifacts.length > 0 && (
          <div className="mt-3 space-y-2.5">
            {serverArtifacts
              .filter((art) => art.kind !== 'diff')
              .map((art) => {
                const out = (art.meta?.output && typeof art.meta.output === 'object' ? art.meta.output : {}) as Record<string, unknown>;
                const isVideo = art.kind === 'video' || art.kind === 'motion';
                const dims = out.width && out.height ? `${out.width}×${out.height}` : '';
                const fps = out.fps ? `${out.fps}fps` : '';
                const dur = out.duration_seconds ? `${out.duration_seconds}s` : '';
                const receiptStr = [dims, fps, dur].filter(Boolean).join(' · ');
                const href = art.url || art.previewUrl || '';
                return (
                  <div key={art.artifactId} className="hairline overflow-hidden rounded-xl border bg-raised/50 p-3">
                    {isVideo && art.url && (
                      <video src={art.url} controls playsInline className="mb-2.5 max-h-96 w-full max-w-md rounded-lg border border-line/15 bg-black" />
                    )}
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <Film size={14} className="text-accent" />
                        <span className="font-medium text-ink">
                          {String(art.meta?.filename ?? art.meta?.title ?? art.meta?.filePath ?? art.artifactId)}
                        </span>
                        <span className="rounded bg-line/[0.08] px-1.5 py-0.5 font-mono text-[10px] uppercase text-dim">
                          {art.kind} v{art.version}
                        </span>
                        {receiptStr && <span className="font-mono text-[11px] text-faint">{receiptStr}</span>}
                      </div>
                      {href && (
                        <a
                          href={href}
                          download={href.startsWith('/api/local-film/') ? String(art.meta?.filename ?? '') : undefined}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded-md border border-line/20 px-2 py-1 font-mono text-[11px] text-ink hover:border-accent/50"
                        >
                          <Download size={12} /> Download
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
          </div>
        )}
        {claims.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {claims.map((cl, idx) => (
              <span
                key={`${cl.label}-${idx}`}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] ${
                  cl.label === 'VERIFIED'
                    ? 'border-ok/30 bg-ok/10 text-ok'
                    : cl.label === 'IMAGINED'
                      ? 'border-err/30 bg-err/10 text-err'
                      : 'border-line/20 bg-line/[0.05] text-dim'
                }`}
                title={cl.evidenceRef ? `Evidence: ${cl.evidenceRef}` : undefined}
              >
                <ShieldCheck size={11} />
                <span className="font-mono text-[10px] font-semibold">{cl.label}</span>
                <span>{cl.text}</span>
              </span>
            ))}
          </div>
        )}
        {errorText && m.run?.status === 'error' && (
          <div className="mt-3 rounded-lg border border-err/30 bg-err/[0.06] px-3 py-2 text-sm text-err">{errorText}</div>
        )}
        {showMotion && (
          <button
            onClick={() => onOpenMotion(motionTitleFrom(prev!.content))}
            className="hairline mt-4 inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm text-ink transition-colors duration-[120ms] hover:border-accent/60 hover:bg-accent/[0.06]"
          >
            <Wand2 size={14} className="text-accent" />
            Open in HINA Motion
            <span className="font-mono text-micro text-faint">“{motionTitleFrom(prev!.content)}”</span>
          </button>
        )}
        {!running && (
          <div className="mt-2 flex items-center gap-0.5">
            <div className="flex gap-0.5 opacity-0 transition-opacity duration-[120ms] group-hover:opacity-100 focus-within:opacity-100">
            <button
              className="btn-ghost !p-1.5"
              aria-label="Copy response"
              onClick={async () => {
                await navigator.clipboard.writeText(m.content);
                setCopied(true);
                setTimeout(() => setCopied(false), 1400);
              }}
            >
              {copied ? <Check size={13} className="text-ok" /> : <Copy size={13} />}
            </button>
            <button className="btn-ghost !p-1.5" onClick={onRetry} aria-label="Retry" title="Retry" disabled={streaming}>
              <RotateCcw size={13} />
            </button>
            <button className="btn-ghost !p-1.5" onClick={onBranch} aria-label="Branch from here" title="Branch from here">
              <GitBranch size={13} />
            </button>
            <button className="btn-ghost !p-1.5" onClick={onInspect} aria-label="Run details" title="Run details">
              <Activity size={13} />
            </button>
            </div>
            {m.run?.model && (
              <span className="ml-1 flex min-w-0 items-center gap-1.5">
                <span className="truncate rounded-md border border-line/10 bg-line/[0.04] px-1.5 py-0.5 font-mono text-[10.5px] text-dim" title="Actual model ID returned by backend">
                  model: {m.run.model}
                </span>
                {(() => {
                  const vendor = modelVendor?.toLowerCase();
                  if (vendor === 'adaptionlabs') {
                    return (
                      <span className="shrink-0 rounded-md border border-accent/35 bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] text-accent" title="Routed through Adaption Labs">
                        via Adaption Labs
                      </span>
                    );
                  }
                  if (vendor === 'databricks') {
                    return (
                      <span className="shrink-0 rounded-md border border-accent/35 bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] text-accent" title="Routed through Databricks AI Gateway">
                        via Databricks
                      </span>
                    );
                  }
                  if (vendor === 'gemini') {
                    return (
                      <span className="shrink-0 rounded-md border border-accent/35 bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] text-accent" title="Routed through Gemini">
                        via Gemini
                      </span>
                    );
                  }
                  if (vendor === 'xkiro' || (!vendor && viaProxy)) {
                    return (
                      <span className="shrink-0 rounded-md border border-warn/35 bg-warn/10 px-1.5 py-0.5 font-mono text-[10px] text-warn" title="Routed through xKiro proxy">
                        via xKiro proxy
                      </span>
                    );
                  }
                  return null;
                })()}
                {(m.run.unapproved || m.run.lite || !isApprovedModelId(m.run.model, approvedModels)) && (
                  <span className="flex shrink-0 items-center gap-1 rounded-md border border-err/40 bg-err/10 px-1.5 py-0.5 text-[10.5px] font-medium text-err" title="WARNING: Backend reported a non-approved or denylisted model.">
                    <AlertTriangle size={11} /> Unapproved model
                  </span>
                )}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default memo(MessageItem);
