import { useMemo, useState } from 'react';
import { Check, Loader2, MessageSquare, Pencil, Pin, PinOff, Plus, Search, Trash2, X } from 'lucide-react';
import type { ConversationsApi } from '@/hooks/useConversations';
import type { Conversation } from '@/lib/types';

const group = (ts: number) => {
  const d = (Date.now() - ts) / 86_400_000;
  return d < 1 ? 'Today' : d < 7 ? 'This week' : 'Earlier';
};

function Row({ c, active, running, onSelect, api }: { c: Conversation; active: boolean; running: boolean; onSelect: () => void; api: ConversationsApi }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(c.title);
  const [confirm, setConfirm] = useState(false);

  if (editing)
    return (
      <form
        className="flex items-center gap-1 px-1 py-0.5"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.trim()) api.rename(c.id, draft.trim());
          setEditing(false);
        }}
      >
        <input autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => e.key === 'Escape' && setEditing(false)} className="field !font-sans !text-[13px]" aria-label="Session name" />
        <button type="submit" className="btn-ghost !p-1" aria-label="Save name">
          <Check size={13} />
        </button>
      </form>
    );

  return (
    <div className={`group relative flex items-center rounded-md transition-colors duration-[120ms] ${active ? 'bg-line/[0.07] text-ink' : 'text-dim hover:bg-line/[0.04] hover:text-ink'}`}>
      {active && <span className="absolute left-0 top-1/2 h-4 w-0.5 -translate-y-1/2 rounded-full bg-accent" />}
      <button onClick={onSelect} className="flex min-w-0 flex-1 items-center gap-1.5 px-2.5 py-1.5 text-left text-[13px]" title={c.title}>
        <span className="min-w-0 flex-1 truncate">{c.title}</span>
        {running && <Loader2 size={12} className="shrink-0 animate-spin text-accent" aria-label="Running" />}
      </button>
      {confirm ? (
        <div className="flex shrink-0 items-center gap-0.5 pr-1">
          <button onClick={() => api.remove(c.id)} className="rounded px-1.5 py-0.5 text-[11px] text-err hover:bg-err/10">
            Delete
          </button>
          <button onClick={() => setConfirm(false)} className="btn-ghost !p-1" aria-label="Cancel delete">
            <X size={12} />
          </button>
        </div>
      ) : (
        <div className="flex shrink-0 items-center opacity-0 transition-opacity duration-[120ms] focus-within:opacity-100 group-hover:opacity-100">
          <button onClick={() => api.togglePin(c.id)} className="btn-ghost !p-1" aria-label={c.pinned ? 'Unpin' : 'Pin'}>
            {c.pinned ? <PinOff size={12} /> : <Pin size={12} />}
          </button>
          <button
            onClick={() => {
              setDraft(c.title);
              setEditing(true);
            }}
            className="btn-ghost !p-1"
            aria-label="Rename"
          >
            <Pencil size={12} />
          </button>
          <button onClick={() => setConfirm(true)} className="btn-ghost !p-1 hover:!text-err" aria-label="Delete">
            <Trash2 size={12} />
          </button>
        </div>
      )}
    </div>
  );
}

export default function Sidebar({ api, onPicked }: { api: ConversationsApi; onPicked: () => void }) {
  const [q, setQ] = useState('');

  const sections = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = [...api.conversations]
      .filter((c) => !needle || c.title.toLowerCase().includes(needle) || c.messages.some((m) => m.content.toLowerCase().includes(needle)))
      .sort((a, b) => b.updatedAt - a.updatedAt);
    const out: [string, Conversation[]][] = [];
    const pinned = list.filter((c) => c.pinned);
    if (pinned.length) out.push(['Pinned', pinned]);
    for (const c of list.filter((x) => !x.pinned)) {
      const g = group(c.updatedAt);
      const last = out[out.length - 1];
      if (last?.[0] === g) last[1].push(c);
      else out.push([g, [c]]);
    }
    return out;
  }, [api.conversations, q]);

  return (
    <nav className="flex h-full w-full flex-col bg-surface" aria-label="Sessions">
      <div className="space-y-2 p-3">
        <button
          onClick={() => {
            api.newConversation();
            onPicked();
          }}
          className="hairline flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-sm text-ink transition-[border-color,background-color] duration-[120ms] hover:border-accent/50 hover:bg-accent/[0.05]"
        >
          <Plus size={15} />
          New session
          <kbd className="ml-auto font-mono text-[10px] text-faint">⌘⇧O</kbd>
        </button>
        <label className="hairline flex items-center gap-2 rounded-lg border px-2.5 py-1.5 transition-colors duration-[120ms] focus-within:border-accent/50">
          <Search size={13} className="text-faint" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search sessions" className="w-full bg-transparent text-[13px] text-ink outline-none placeholder:text-faint" />
        </label>
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {sections.length === 0 && (
          <div className="flex flex-col items-center px-4 pt-10 text-center">
            <MessageSquare size={18} className="mb-2 text-faint" />
            <p className="text-xs text-faint">{q ? 'No sessions match.' : 'Sessions you start will appear here.'}</p>
          </div>
        )}
        {sections.map(([label, items]) => (
          <div key={label} className="mb-3">
            <p className="label-mono px-2.5 pb-1 pt-2">{label}</p>
            {items.map((c) => (
              <Row
                key={c.id}
                c={c}
                api={api}
                active={api.active?.id === c.id}
                running={Boolean(api.streamingIds?.[c.id])}
                onSelect={() => {
                  api.select(c.id);
                  onPicked();
                }}
              />
            ))}
          </div>
        ))}
      </div>
    </nav>
  );
}
