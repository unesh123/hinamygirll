import { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, Server, X, XCircle } from 'lucide-react';
import { checkBackend, getAccessToken, isValidBackendUrl, setAccessToken } from '@/lib/backend';

interface Props {
  url: string;
  onSave: (url: string) => void;
  onClose: () => void;
}

export default function BackendDialog({ url, onSave, onClose }: Props) {
  const [value, setValue] = useState(url);
  const [token, setToken] = useState(() => getAccessToken());
  const [savedToken] = useState(() => getAccessToken());
  const [test, setTest] = useState<{ state: 'idle' | 'testing' | 'ok' | 'fail'; detail?: string }>({ state: 'idle' });
  const valid = !value.trim() || isValidBackendUrl(value);
  const dirty = value.trim() !== url || token.trim() !== savedToken;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const runTest = async () => {
    if (!value.trim() || !valid) return;
    setTest({ state: 'testing' });
    const r = await checkBackend(value.trim().replace(/\/+$/, ''));
    setTest({ state: r.ok ? 'ok' : 'fail', detail: r.detail });
  };

  return (
    <div className="fixed inset-0 z-50 flex animate-fade items-center justify-center bg-black/55 p-4" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-labelledby="backend-title" className="hairline w-full max-w-md animate-rise rounded-2xl border bg-surface p-6 shadow-2xl">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent">
            <Server size={17} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 id="backend-title" className="font-display text-base font-medium tracking-tight">HINA backend</h2>
            <p className="mt-1 text-[13px] leading-[1.5] text-dim">
              Connect to your HINA backend (`apps/api`) for live AI models, project storage, and full-quality MP4 renders.
            </p>
          </div>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close">
            <X size={15} />
          </button>
        </div>

        <label className="label-mono mt-5 block" htmlFor="backend-url">Backend address</label>
        <input
          id="backend-url"
          autoFocus
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setTest({ state: 'idle' });
          }}
          onKeyDown={(e) => e.key === 'Enter' && runTest()}
          placeholder="https://your-hina-server.example.com"
          className="field mt-2 w-full font-mono text-[13px]"
          spellCheck={false}
        />
        {!valid && <p className="mt-2 text-xs text-err">Use an https:// address (http:// works only for localhost).</p>}
        {test.state === 'ok' && (
          <p className="mt-2 flex items-center gap-1.5 text-xs text-ok"><CheckCircle2 size={13} /> {test.detail}</p>
        )}
        {test.state === 'fail' && (
          <p className="mt-2 flex items-start gap-1.5 text-xs text-err"><XCircle size={13} className="mt-px shrink-0" /> {test.detail}</p>
        )}

        <label className="label-mono mt-4 block" htmlFor="backend-token">Access token (optional · for remote uploads)</label>
        <input
          id="backend-token"
          type="password"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          placeholder="Paste HINAA_ACCESS_TOKEN for this device"
          className="field mt-2 w-full font-mono text-[13px]"
          autoComplete="off"
        />
        <p className="mt-1.5 text-[11.5px] leading-[1.4] text-faint">
          Stored only in this browser. Required for uploading videos, files, and using Persistent Computer on a public HTTPS server.
        </p>

        <div className="mt-6 flex flex-wrap items-center gap-2">
          {url && (
            <button onClick={() => { setAccessToken(''); onSave(''); }} className="btn-ghost mr-auto text-xs text-err">
              Disconnect
            </button>
          )}
          <button onClick={runTest} disabled={!value.trim() || !valid || test.state === 'testing'} className="btn-ghost ml-auto text-xs disabled:opacity-40">
            {test.state === 'testing' ? <Loader2 size={13} className="animate-spin" /> : null} Test connection
          </button>
          <button onClick={() => { setAccessToken(token); onSave(value); }} disabled={!valid || !dirty} className="btn-primary text-xs disabled:opacity-40">
            Save
          </button>
        </div>
      </div>
    </div>
  );
}
