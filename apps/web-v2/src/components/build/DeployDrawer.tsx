import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  ExternalLink,
  GitPullRequest,
  History,
  KeyRound,
  Loader2,
  RefreshCw,
  Rocket,
  Server,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import {
  deleteVaultCredential,
  executeLiveDeploy,
  executeSftpSync,
  fetchDeployHistory,
  fetchDeployProviders,
  fetchVaultCredentials,
  pollVercelStatus,
  requestDeployPreview,
  requestSftpPlan,
  saveVaultCredential,
  verifyFullstack,
  type DeployManifest,
  type DeployProviderStatus,
  type DeployReceipt,
  type SftpPlan,
  type SftpProtocol,
  type VaultCredentialStatus,
} from '@/lib/deployClient';

type Tab = 'vercel' | 'github' | 'sftp' | 'vault' | 'history';

const VAULT_GROUPS = [
  { key: 'VERCEL_TOKEN', label: 'Vercel Token', placeholder: 'vercel_pat_...' },
  { key: 'VERCEL_TEAM_ID', label: 'Vercel Team ID (optional)', placeholder: 'team_...' },
  { key: 'GITHUB_TOKEN', label: 'GitHub Token', placeholder: 'ghp_...' },
  { key: 'GITHUB_OWNER', label: 'GitHub Owner / Org', placeholder: 'your-username' },
  { key: 'GITHUB_REPO', label: 'GitHub Repo Name', placeholder: 'my-app' },
  { key: 'CLOUDFLARE_API_TOKEN', label: 'Cloudflare API Token', placeholder: '...' },
  { key: 'CLOUDFLARE_ACCOUNT_ID', label: 'Cloudflare Account ID', placeholder: '...' },
  { key: 'SFTP_HOST', label: 'SFTP / FTPS Host', placeholder: 'ftp.example.com' },
  { key: 'SFTP_PORT', label: 'SFTP / FTPS Port', placeholder: '21 (FTPS) or 22 (SFTP)' },
  { key: 'SFTP_USER', label: 'SFTP / FTPS Username', placeholder: 'deploy' },
  { key: 'SFTP_PASSWORD', label: 'SFTP / FTPS Password', placeholder: '••••••' },
  { key: 'SFTP_REMOTE_DIR', label: 'Remote Target Dir', placeholder: '/public_html/app' },
];

interface Props {
  projectId: string;
  onSyncFirst: () => Promise<void>;
  onClose: () => void;
}

export default function DeployDrawer({ projectId, onSyncFirst, onClose }: Props) {
  const [tab, setTab] = useState<Tab>('vercel');
  const [providers, setProviders] = useState<DeployProviderStatus[]>([]);
  const [vault, setVault] = useState<VaultCredentialStatus[]>([]);
  const [history, setHistory] = useState<DeployReceipt[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  // Approval gate state (required before any live deploy)
  const [approved, setApproved] = useState(false);
  const [vercelEnv, setVercelEnv] = useState<'preview' | 'production'>('preview');
  const [manifest, setManifest] = useState<DeployManifest | null>(null);
  const [vercelDepId, setVercelDepId] = useState<string | null>(null);
  const [vercelPoll, setVercelPoll] = useState<{ readyState: string; url: string; logs: string[] } | null>(null);

  // GitHub PR inputs
  const [ghOwner, setGhOwner] = useState('');
  const [ghRepo, setGhRepo] = useState('');
  const [ghTitle, setGhTitle] = useState(`HINA build: ${projectId}`);

  // SFTP/FTPS inputs
  const [remoteDir, setRemoteDir] = useState('/public_html/app');
  const [proto, setProto] = useState<SftpProtocol>('ftps');
  const [sftpPlan, setSftpPlan] = useState<SftpPlan | null>(null);

  // Fullstack verification receipt
  const [fsStatus, setFsStatus] = useState<string | null>(null);

  // Vault editor inputs
  const [drafts, setDrafts] = useState<Record<string, string>>({});

  const refreshMeta = useCallback(async () => {
    try {
      const [p, v, h] = await Promise.all([
        fetchDeployProviders(),
        fetchVaultCredentials(),
        fetchDeployHistory(20),
      ]);
      setProviders(p);
      setVault(v);
      setHistory(h);
    } catch (e) {
      setErr((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void refreshMeta();
  }, [refreshMeta]);

  const runDryRun = async (target: 'vercel' | 'github-pr') => {
    setBusy(true);
    setErr(null);
    setNote(null);
    try {
      await onSyncFirst();
      const m = await requestDeployPreview({ target, projectId });
      setManifest(m);
      setNote(`Dry-run manifest ready (${m.fileCount} files · sha256 ${m.bundleSha256}).`);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const runFullstackCheck = async () => {
    setBusy(true);
    setErr(null);
    setFsStatus(null);
    try {
      await onSyncFirst();
      const r = await verifyFullstack(projectId);
      setFsStatus(
        `${r.passed ? 'PASS' : 'FAIL'} · stack=${r.stack.stack} · sql=${r.migrations.status} (${r.migrations.checked}) · build=${r.build.backend || 'checked'}`,
      );
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const runVercelLive = async () => {
    setBusy(true);
    setErr(null);
    setNote(null);
    try {
      await onSyncFirst();
      const res = await executeLiveDeploy({
        target: 'vercel',
        projectId,
        approved,
        environment: vercelEnv,
      });
      const id = String(res.deploy.deploymentId || '');
      const url = String(res.deploy.url || '');
      setVercelDepId(id || null);
      setVercelPoll({ readyState: String(res.deploy.readyState || 'QUEUED'), url, logs: [] });
      setNote(`Deployed to Vercel (${url || id}).`);
      setApproved(false);
      await refreshMeta();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const refreshVercelPoll = async () => {
    if (!vercelDepId) return;
    setBusy(true);
    setErr(null);
    try {
      const info = await pollVercelStatus(vercelDepId);
      setVercelPoll({ readyState: info.readyState, url: info.url, logs: info.logs });
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const runGithubPr = async () => {
    setBusy(true);
    setErr(null);
    setNote(null);
    try {
      await onSyncFirst();
      const res = await executeLiveDeploy({
        target: 'github-pr',
        projectId,
        approved,
        githubOwner: ghOwner || undefined,
        githubRepo: ghRepo || undefined,
        prTitle: ghTitle,
      });
      setNote(`Opened PR #${res.deploy.prNumber}: ${String(res.deploy.url || '')}`);
      setApproved(false);
      await refreshMeta();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const runSftpPlan = async () => {
    setBusy(true);
    setErr(null);
    setNote(null);
    try {
      await onSyncFirst();
      const plan = await requestSftpPlan({ projectId, remoteDir, protocol: proto });
      setSftpPlan(plan);
      setNote(`Diff plan ready: ${plan.counts.upload} upload, ${plan.counts.overwrite} overwrite, ${plan.counts.unchanged} unchanged.`);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const runSftpUpload = async () => {
    setBusy(true);
    setErr(null);
    setNote(null);
    try {
      await onSyncFirst();
      const res = await executeSftpSync({ projectId, remoteDir, protocol: proto, approved });
      setNote(`Uploaded ${String(res.sync.uploadedCount || 0)} files via ${proto.toUpperCase()} to ${remoteDir}.`);
      setApproved(false);
      await refreshMeta();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const saveKey = async (key: string) => {
    const val = (drafts[key] || '').trim();
    if (!val) return;
    setBusy(true);
    setErr(null);
    try {
      await saveVaultCredential(key, val);
      setDrafts((d) => ({ ...d, [key]: '' }));
      setNote(`Encrypted & saved ${key} in your private Vault.`);
      await refreshMeta();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const removeKey = async (key: string) => {
    setBusy(true);
    setErr(null);
    try {
      await deleteVaultCredential(key);
      await refreshMeta();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const vercelReady = providers.find((p) => p.id === 'vercel')?.configured ?? false;
  const ghReady = providers.find((p) => p.id === 'github-pr')?.configured ?? false;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-3 backdrop-blur-sm">
      <div className="hairline flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border bg-surface shadow-2xl">
        <div className="hairline flex items-center gap-2 border-b px-4 py-3">
          <Rocket size={16} className="text-accent" />
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-sm font-semibold text-ink">Deploy & Vault · {projectId}</h2>
            <p className="text-[11px] text-faint">Encrypted per-user credentials · dry-run before upload · explicit approval gate</p>
          </div>
          <button onClick={() => void runFullstackCheck()} disabled={busy} className="btn-ghost text-[11px]">
            <ShieldCheck size={13} /> Verify Stack
          </button>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close deploy dialog">
            <X size={15} />
          </button>
        </div>

        <div className="hairline flex gap-1 overflow-x-auto border-b px-3 py-1.5">
          {([
            ['vercel', 'Vercel', Rocket],
            ['github', 'GitHub PR', GitPullRequest],
            ['sftp', 'SFTP / FTPS', Server],
            ['vault', 'Vault Keys', KeyRound],
            ['history', 'History', History],
          ] as const).map(([id, label, I]) => (
            <button
              key={id}
              onClick={() => {
                setTab(id);
                setApproved(false);
                setErr(null);
              }}
              className={`flex shrink-0 items-center gap-1.5 rounded-md px-3 py-1.5 text-xs ${
                tab === id ? 'bg-line/[0.09] font-medium text-ink' : 'text-faint hover:text-ink'
              }`}
            >
              <I size={13} /> {label}
            </button>
          ))}
        </div>

        <div className="scroll-thin min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-xs">
          {fsStatus && <div className="rounded-lg border border-ok/30 bg-ok/[0.08] px-3 py-2 font-mono text-[11px] text-ink">{fsStatus}</div>}
          {note && <div className="rounded-lg border border-accent/30 bg-accent/[0.08] px-3 py-2 text-ink">{note}</div>}
          {err && <div className="rounded-lg border border-err/30 bg-err/[0.08] px-3 py-2 text-err">{err}</div>}

          {tab === 'vercel' && (
            <div className="space-y-3">
              <div className="hairline flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-bg p-3">
                <div>
                  <div className="font-medium text-ink">Vercel REST API v13</div>
                  <div className="text-[11px] text-faint">
                    Status: {vercelReady ? <span className="text-ok">VERCEL_TOKEN configured</span> : <span className="text-err">Missing VERCEL_TOKEN — add it in Vault Keys</span>}
                  </div>
                </div>
                <select
                  value={vercelEnv}
                  onChange={(e) => setVercelEnv(e.target.value as 'preview' | 'production')}
                  className="hairline rounded border bg-surface px-2 py-1 text-xs text-ink"
                >
                  <option value="preview">Preview deployment</option>
                  <option value="production">Production deployment</option>
                </select>
              </div>

              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-line/15 bg-bg px-3 py-2 text-[11.5px] text-dim">
                <input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} className="accent-accent" />
                I approve uploading <span className="font-mono text-ink">{projectId}</span> live to Vercel ({vercelEnv}).
              </label>

              <div className="flex flex-wrap gap-2">
                <button disabled={busy} onClick={() => void runDryRun('vercel')} className="btn-ghost">
                  Dry-Run Manifest
                </button>
                <button disabled={busy || !approved || !vercelReady} onClick={() => void runVercelLive()} className="btn-primary">
                  {busy ? <Loader2 size={13} className="animate-spin" /> : <Rocket size={13} />} Deploy to Vercel
                </button>
              </div>

              {vercelPoll && (
                <div className="hairline space-y-2 rounded-lg border bg-bg p-3">
                  <div className="flex items-center gap-2">
                    <CheckCircle2 size={14} className="text-ok" />
                    <span className="font-mono text-[11px] text-ink">State: {vercelPoll.readyState}</span>
                    {vercelPoll.url && (
                      <a href={vercelPoll.url} target="_blank" rel="noreferrer" className="ml-auto flex items-center gap-1 text-accent hover:underline">
                        Open live URL <ExternalLink size={11} />
                      </a>
                    )}
                    <button onClick={() => void refreshVercelPoll()} className="btn-ghost !p-1" title="Refresh status">
                      <RefreshCw size={12} />
                    </button>
                  </div>
                  {vercelPoll.logs.length > 0 && (
                    <pre className="scroll-thin max-h-36 overflow-auto rounded bg-surface p-2 font-mono text-[10.5px] text-dim">
                      {vercelPoll.logs.join('\n')}
                    </pre>
                  )}
                </div>
              )}
            </div>
          )}

          {tab === 'github' && (
            <div className="space-y-3">
              <div className="text-[11px] text-faint">
                Creates a new branch <span className="font-mono text-ink">hina/{projectId}-…</span> and opens a Pull Request (never pushes directly to <span className="font-mono">main</span>). Token: {ghReady ? <span className="text-ok">ready</span> : <span className="text-err">missing</span>}.
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                <input value={ghOwner} onChange={(e) => setGhOwner(e.target.value)} placeholder="Owner (optional if set in Vault)" className="hairline rounded border bg-bg px-2.5 py-1.5 text-ink" />
                <input value={ghRepo} onChange={(e) => setGhRepo(e.target.value)} placeholder="Repo (optional if set in Vault)" className="hairline rounded border bg-bg px-2.5 py-1.5 text-ink" />
              </div>
              <input value={ghTitle} onChange={(e) => setGhTitle(e.target.value)} placeholder="PR title" className="hairline w-full rounded border bg-bg px-2.5 py-1.5 text-ink" />
              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-line/15 bg-bg px-3 py-2 text-[11.5px] text-dim">
                <input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} className="accent-accent" />
                I approve pushing a new branch and opening a GitHub Pull Request.
              </label>
              <div className="flex gap-2">
                <button disabled={busy} onClick={() => void runDryRun('github-pr')} className="btn-ghost">Dry-Run Manifest</button>
                <button disabled={busy || !approved || !ghReady} onClick={() => void runGithubPr()} className="btn-primary">
                  {busy ? <Loader2 size={13} className="animate-spin" /> : <GitPullRequest size={13} />} Create PR
                </button>
              </div>
            </div>
          )}

          {tab === 'sftp' && (
            <div className="space-y-3">
              <div className="grid gap-2 sm:grid-cols-3">
                <select value={proto} onChange={(e) => setProto(e.target.value as SftpProtocol)} className="hairline rounded border bg-bg px-2 py-1.5 text-ink">
                  <option value="ftps">FTPS (TLS · built-in)</option>
                  <option value="sftp">SFTP (SSH)</option>
                </select>
                <input value={remoteDir} onChange={(e) => setRemoteDir(e.target.value)} placeholder="/public_html/app" className="hairline rounded border bg-bg px-2.5 py-1.5 font-mono text-ink sm:col-span-2" />
              </div>
              <p className="text-[11px] text-faint">Save <span className="font-mono">SFTP_HOST</span>, <span className="font-mono">SFTP_USER</span>, and <span className="font-mono">SFTP_PASSWORD</span> under Vault Keys. Plaintext FTP is blocked by default.</p>
              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-line/15 bg-bg px-3 py-2 text-[11.5px] text-dim">
                <input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} className="accent-accent" />
                I reviewed the diff plan and approve uploading to <span className="font-mono text-ink">{remoteDir}</span>.
              </label>
              <div className="flex gap-2">
                <button disabled={busy} onClick={() => void runSftpPlan()} className="btn-ghost">Preview Upload Diff</button>
                <button disabled={busy || !approved} onClick={() => void runSftpUpload()} className="btn-primary">
                  {busy ? <Loader2 size={13} className="animate-spin" /> : <Server size={13} />} Sync via {proto.toUpperCase()}
                </button>
              </div>
              {sftpPlan && (
                <div className="hairline max-h-40 overflow-auto rounded-lg border bg-bg p-2 font-mono text-[10.5px] text-dim">
                  {sftpPlan.actions.map((a, i) => (
                    <div key={i}>[{a.action}] {a.remotePath || a.path}</div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === 'vault' && (
            <div className="space-y-2">
              <p className="text-[11px] text-faint">Values are Fernet-encrypted at rest per user. Plaintext secrets are never returned by the API.</p>
              {VAULT_GROUPS.map((g) => {
                const status = vault.find((v) => v.key === g.key);
                return (
                  <div key={g.key} className="hairline flex flex-wrap items-center gap-2 rounded-lg border bg-bg px-3 py-2">
                    <div className="w-44 shrink-0">
                      <div className="font-mono text-[11px] text-ink">{g.key}</div>
                      <div className="text-[10px] text-faint">
                        {status?.configured ? `${status.source === 'user_vault' ? 'Vault' : 'Env'}: ${status.hint}` : 'Not set'}
                      </div>
                    </div>
                    <input
                      type={g.key.includes('TOKEN') || g.key.includes('PASSWORD') ? 'password' : 'text'}
                      value={drafts[g.key] || ''}
                      onChange={(e) => setDrafts((d) => ({ ...d, [g.key]: e.target.value }))}
                      placeholder={g.placeholder}
                      className="hairline min-w-[140px] flex-1 rounded border bg-surface px-2 py-1 font-mono text-[11px] text-ink"
                    />
                    <button disabled={busy || !(drafts[g.key] || '').trim()} onClick={() => void saveKey(g.key)} className="btn-primary !px-2.5 !py-1 text-[11px]">
                      Save
                    </button>
                    {status?.source === 'user_vault' && (
                      <button disabled={busy} onClick={() => void removeKey(g.key)} className="btn-ghost !p-1 text-err" aria-label={`Delete ${g.key}`}>
                        <Trash2 size={12} />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {tab === 'history' && (
            <div className="space-y-2">
              {history.length === 0 ? (
                <div className="py-6 text-center text-faint">No deployments recorded yet.</div>
              ) : (
                history.map((h) => (
                  <div key={h.deployId} className="hairline flex flex-wrap items-center gap-2 rounded-lg border bg-bg px-3 py-2">
                    <span className="rounded bg-line/[0.08] px-1.5 py-0.5 font-mono text-[10px] uppercase text-ink">{h.target}</span>
                    <span className="font-mono text-[11px] text-dim">{h.projectId}</span>
                    <span className="text-[10.5px] text-faint">{h.status}</span>
                    {h.url && (
                      <a href={h.url} target="_blank" rel="noreferrer" className="ml-auto flex items-center gap-1 text-accent hover:underline">
                        Open <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                ))
              )}
            </div>
          )}

          {manifest && (tab === 'vercel' || tab === 'github') && (
            <div className="hairline rounded-lg border bg-bg p-3">
              <div className="mb-1 flex items-center justify-between font-mono text-[10.5px] text-faint">
                <span>MANIFEST · {manifest.fileCount} files · sha256 {manifest.bundleSha256}</span>
                <span>{manifest.configured ? 'credentials ok' : `missing: ${manifest.missingEnv.join(', ')}`}</span>
              </div>
              <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-dim">
                {manifest.steps.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
