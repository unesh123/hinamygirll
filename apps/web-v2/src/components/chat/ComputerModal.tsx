import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw, Terminal, X, XCircle } from 'lucide-react';
import { getLocalRuntimes, type LocalRuntimeInfo } from '@/lib/resourceClient';

export default function ComputerModal({ onClose }: { onClose: () => void }) {
  const [runtimes, setRuntimes] = useState<LocalRuntimeInfo[]>([]);
  const [installedCount, setInstalledCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getLocalRuntimes();
      setRuntimes(data.runtimes ?? []);
      setInstalledCount(data.installed_count ?? 0);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Local Computer Runtimes">
      <div className="hairline flex w-full max-w-2xl flex-col overflow-hidden rounded-2xl border bg-surface shadow-2xl">
        <div className="hairline flex items-center gap-2 border-b px-4 py-3">
          <Terminal size={15} className="text-accent" />
          <h2 className="font-display text-sm font-semibold text-ink">Local Computer</h2>
          <span className="ml-2 rounded bg-bg px-2 py-0.5 font-mono text-[10.5px] text-dim">
            {loading ? 'Probing…' : `${installedCount}/${runtimes.length} ready`}
          </span>
          <button onClick={() => void refresh()} disabled={loading} className="btn-ghost ml-auto !px-2 !py-1 text-xs" aria-label="Refresh runtimes">
            <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close computer panel">
            <X size={15} />
          </button>
        </div>

        <div className="space-y-3 p-4">
          <p className="text-xs text-dim">
            Live probe of runtimes installed on this machine. HINA never installs packages or pulls container images automatically.
          </p>

          {error && <div className="rounded-lg border border-err/30 bg-err/10 px-3 py-2 text-xs text-err">{error}</div>}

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
      </div>
    </div>
  );
}
