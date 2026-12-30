import { useCallback, useEffect, useState } from 'react';
import { Plug, Plus, RefreshCw, Shield, ShieldAlert, Trash2, X } from 'lucide-react';
import {
  deleteMcpServer,
  listMcpStatus,
  refreshAllMcp,
  refreshMcpServer,
  updateMcpServerState,
  upsertMcpServer,
  type McpServerInfo,
  type McpState,
} from '@/lib/mcpClient';

const STATE_CLS: Record<McpState, string> = {
  connected: 'bg-ok/10 text-ok',
  error: 'bg-err/10 text-err',
  disabled: 'bg-line/10 text-faint',
  pending: 'bg-warn/10 text-warn',
};

const MCP_PRESETS: { name: string; label: string; transport: 'http' | 'stdio'; url?: string; command?: string; bearerEnv?: string }[] = [
  { name: 'github', label: 'GitHub', transport: 'http', url: 'https://api.githubcopilot.com/mcp/', bearerEnv: 'GITHUB_TOKEN' },
  { name: 'context7', label: 'Context7 Docs', transport: 'http', url: 'https://mcp.context7.com/mcp' },
  { name: 'notion', label: 'Notion', transport: 'http', url: 'https://mcp.notion.com/mcp', bearerEnv: 'NOTION_API_KEY' },
  { name: 'linear', label: 'Linear', transport: 'http', url: 'https://mcp.linear.app/mcp', bearerEnv: 'LINEAR_API_KEY' },
  { name: 'playwright', label: 'Playwright', transport: 'stdio', command: 'npx -y @playwright/mcp@latest' },
  { name: 'filesystem', label: 'Filesystem', transport: 'stdio', command: 'npx -y @modelcontextprotocol/server-filesystem /opt/hina' },
  { name: 'fetch', label: 'Web Fetch', transport: 'stdio', command: 'npx -y @modelcontextprotocol/server-fetch' },
  { name: 'postgres', label: 'PostgreSQL', transport: 'stdio', command: 'npx -y @modelcontextprotocol/server-postgres' },
  { name: 'memory', label: 'Knowledge Graph', transport: 'stdio', command: 'npx -y @modelcontextprotocol/server-memory' },
];

export default function McpManagerModal({ onClose }: { onClose: () => void }) {
  const [servers, setServers] = useState<McpServerInfo[]>([]);
  const [counts, setCounts] = useState<Record<McpState, number>>({ connected: 0, error: 0, disabled: 0, pending: 0 });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');

  const [name, setName] = useState('');
  const [transport, setTransport] = useState<'http' | 'stdio'>('http');
  const [url, setUrl] = useState('');
  const [command, setCommand] = useState('');
  const [bearerEnv, setBearerEnv] = useState('');

  const load = useCallback(async () => {
    setError('');
    try {
      const data = await listMcpStatus();
      setServers(data.servers);
      setCounts(data.counts);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRefreshAll = async () => {
    setBusy('__all__');
    setError('');
    setNote('');
    try {
      const res = await refreshAllMcp(false);
      setNote(`Refreshed: ${res.succeeded} connected, ${res.failed} failed, ${res.skipped} skipped · ${res.syncedToolCount} tools synced`);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy('__add__');
    setError('');
    setNote('');
    try {
      await upsertMcpServer({
        name: name.trim().toLowerCase(),
        transport,
        url: transport === 'http' ? url.trim() : '',
        command: transport === 'stdio' ? command.trim() : '',
        bearerEnv: transport === 'http' && bearerEnv.trim() ? bearerEnv.trim() : undefined,
        enabled: true,
        trusted: false,
      });
      setName('');
      setUrl('');
      setCommand('');
      setBearerEnv('');
      setNote('Server saved. Click Refresh to discover tools.');
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const act = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError('');
    try {
      await fn();
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="MCP connections">
      <div className="hairline flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border bg-surface shadow-2xl">
        <div className="hairline flex items-center gap-2 border-b px-4 py-3">
          <Plug size={15} className="text-accent" />
          <h2 className="font-display text-sm font-semibold text-ink">MCP Connections</h2>
          <span className="ml-2 font-mono text-[11px] text-faint">
            {counts.connected} connected · {counts.error} error · {counts.disabled} disabled
          </span>
          <button
            onClick={() => void handleRefreshAll()}
            disabled={busy !== null}
            className="btn-ghost ml-auto !px-2 !py-1 text-xs"
          >
            <RefreshCw size={12} className={busy === '__all__' ? 'animate-spin' : ''} />
            Refresh all
          </button>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close MCP manager">
            <X size={15} />
          </button>
        </div>

        <div className="scroll-thin flex-1 space-y-4 overflow-y-auto p-4">
          {error && <div className="rounded-lg border border-err/30 bg-err/10 px-3 py-2 text-xs text-err">{error}</div>}
          {note && <div className="rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok">{note}</div>}

          <section className="hairline space-y-2 rounded-xl border bg-bg/50 p-3">
            <div className="text-xs font-medium text-ink">One-click connector gallery</div>
            <div className="flex flex-wrap gap-1.5">
              {MCP_PRESETS.map((p) => (
                <button
                  key={p.name}
                  type="button"
                  onClick={() => {
                    setName(p.name);
                    setTransport(p.transport);
                    setUrl(p.url ?? '');
                    setCommand(p.command ?? '');
                    setBearerEnv(p.bearerEnv ?? '');
                    setNote(`Loaded ${p.label} preset${p.bearerEnv ? ` (reads env var ${p.bearerEnv})` : ''}. Click Save server to connect.`);
                  }}
                  className="hairline inline-flex items-center gap-1 rounded-lg border bg-surface/70 px-2.5 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent/50 hover:text-accent"
                >
                  <Plus size={11} /> {p.label}
                </button>
              ))}
            </div>
          </section>

          <form onSubmit={(e) => void handleAdd(e)} className="hairline space-y-2 rounded-xl border bg-bg/50 p-3">
            <div className="text-xs font-medium text-ink">Add MCP server (env var names only — never paste secrets)</div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="name (e.g. docs)" className="field !text-xs" required />
              <select value={transport} onChange={(e) => setTransport(e.target.value as 'http' | 'stdio')} className="field !text-xs">
                <option value="http">HTTP (streamable)</option>
                <option value="stdio">stdio (local host)</option>
              </select>
              {transport === 'http' ? (
                <input value={bearerEnv} onChange={(e) => setBearerEnv(e.target.value)} placeholder="BEARER_ENV_NAME (optional)" className="field !text-xs" />
              ) : (
                <input value={command} onChange={(e) => setCommand(e.target.value)} placeholder="command (e.g. python3)" className="field !text-xs" required />
              )}
            </div>
            {transport === 'http' && (
              <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://server/mcp or http://127.0.0.1:PORT/mcp" className="field w-full !text-xs" required />
            )}
            <button type="submit" disabled={busy !== null} className="btn-primary !px-3 !py-1.5 text-xs">
              <Plus size={12} /> Save server
            </button>
          </form>

          {loading ? (
            <p className="text-xs text-faint">Loading MCP connections…</p>
          ) : servers.length === 0 ? (
            <p className="text-xs text-faint">No MCP servers configured yet.</p>
          ) : (
            <div className="space-y-2">
              {servers.map((s) => (
                <div key={s.name} className="hairline rounded-xl border bg-bg/40 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-ink">{s.name}</span>
                    <span className="rounded bg-line/10 px-1.5 py-0.5 font-mono text-[10px] text-dim">{s.transport}</span>
                    <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${STATE_CLS[s.state]}`}>{s.state}</span>
                    <span className="font-mono text-[10.5px] text-faint">{s.toolCount} tool{s.toolCount === 1 ? '' : 's'}</span>
                    <div className="ml-auto flex items-center gap-1">
                      <button
                        onClick={() => void act(`en:${s.name}`, () => updateMcpServerState(s.name, { enabled: !s.enabled }))}
                        disabled={busy !== null}
                        className="btn-ghost !px-2 !py-1 text-[11px]"
                      >
                        {s.enabled ? 'Disable' : 'Enable'}
                      </button>
                      <button
                        onClick={() => void act(`tr:${s.name}`, () => updateMcpServerState(s.name, { trusted: !s.trusted }))}
                        disabled={busy !== null}
                        className="btn-ghost !px-2 !py-1 text-[11px]"
                        title={s.trusted ? 'Trusted (lower friction)' : 'Untrusted (requires user confirmation)'}
                      >
                        {s.trusted ? <Shield size={12} className="text-ok" /> : <ShieldAlert size={12} className="text-warn" />}
                        {s.trusted ? 'Trusted' : 'Ask first'}
                      </button>
                      <button
                        onClick={() => void act(`rf:${s.name}`, () => refreshMcpServer(s.name))}
                        disabled={busy !== null}
                        className="btn-ghost !p-1.5"
                        aria-label={`Refresh ${s.name}`}
                      >
                        <RefreshCw size={12} className={busy === `rf:${s.name}` ? 'animate-spin' : ''} />
                      </button>
                      <button
                        onClick={() => void act(`dl:${s.name}`, () => deleteMcpServer(s.name))}
                        disabled={busy !== null}
                        className="btn-ghost !p-1.5 text-err"
                        aria-label={`Delete ${s.name}`}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                  <div className="mt-1 truncate font-mono text-[10.5px] text-faint">
                    {s.transport === 'http' ? s.url : `${s.command} ${s.args.join(' ')}`}
                  </div>
                  {s.last_error && <div className="mt-1.5 rounded bg-err/10 px-2 py-1 font-mono text-[10.5px] text-err">{s.last_error}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
