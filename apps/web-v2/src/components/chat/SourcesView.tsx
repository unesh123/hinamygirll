import { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Globe, Loader2, Search, Trash2 } from 'lucide-react';
import { deleteWebReference, fetchWebReferences, type StoredReference } from '@/lib/agent';

const host = (u: string) => {
  try {
    return new URL(u).hostname.replace(/^www\./, '');
  } catch {
    return u;
  }
};

export default function SourcesView() {
  const [items, setItems] = useState<StoredReference[]>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (q: string) => {
    setLoading(true);
    try {
      const list = await fetchWebReferences(q.trim());
      setError(null);
      setItems(list);
    } catch {
      setError('Could not load saved references from backend.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => void load(query), query ? 250 : 0);
    return () => clearTimeout(t);
  }, [query, load]);

  const remove = async (id: string) => {
    const prev = items;
    setItems((x) => x.filter((r) => r.id !== id));
    try {
      await deleteWebReference(id);
    } catch {
      setItems(prev);
      setError('Could not remove that reference.');
    }
  };

  return (
    <div className="p-3">
      <p className="px-1 pb-3 text-[12.5px] leading-[1.5] text-dim">
        Pages HINA read on the web and saved as her own reference material. She recalls them in later work.
      </p>
      <label className="hairline flex items-center gap-2 rounded-lg border bg-line/[0.03] px-2.5 py-1.5 focus-within:border-accent/50">
        <Search size={13} className="text-faint" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search saved references"
          className="min-w-0 flex-1 bg-transparent text-[13px] text-ink outline-none placeholder:text-faint"
        />
        {loading && <Loader2 size={13} className="animate-spin text-faint" />}
      </label>
      {error && <p className="mt-3 rounded-md bg-err/10 px-3 py-2 text-[12.5px] text-err">{error}</p>}
      {!loading && !error && !items.length && (
        <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
          <Globe size={22} className="text-faint" />
          <p className="text-sm text-dim">{query ? 'No saved references match.' : 'Nothing saved yet.'}</p>
          {!query && (
            <p className="text-[12.5px] leading-[1.5] text-faint">
              Ask HINA to research something, or paste a link in chat, and the pages she reads will appear here.
            </p>
          )}
        </div>
      )}
      <ul className="mt-3 space-y-2">
        {items.map((r) => (
          <li key={r.id} className="group hairline animate-fade rounded-lg border p-3 transition-colors duration-150 hover:border-line/20">
            <div className="flex items-start gap-2">
              <Globe size={13} className="mt-0.5 shrink-0 text-accent" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium text-ink">{r.title || host(r.url)}</p>
                <p className="truncate font-mono text-micro text-faint">
                  {host(r.url)} · {new Date(r.created_at).toLocaleDateString()}
                </p>
              </div>
              <a
                href={/^https?:\/\//i.test(r.url) ? r.url : undefined}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-ghost !p-1"
                aria-label="Open source page"
              >
                <ExternalLink size={13} />
              </a>
              <button onClick={() => void remove(r.id)} className="btn-ghost !p-1 hover:!text-err" aria-label="Remove reference">
                <Trash2 size={13} />
              </button>
            </div>
            {r.excerpt && <p className="mt-1.5 line-clamp-3 text-[12px] leading-[1.5] text-dim">{r.excerpt}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
