import { useEffect, useMemo, useRef, useState } from 'react';
import { CornerDownLeft, Search } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export interface Command {
  id: string;
  label: string;
  group: string;
  icon: LucideIcon;
  hint?: string;
  run: () => void;
}

const score = (label: string, q: string) => {
  const l = label.toLowerCase();
  if (!q) return 1;
  if (l.startsWith(q)) return 3;
  if (l.includes(q)) return 2;
  let i = 0;
  for (const ch of l) if (ch === q[i]) i++;
  return i === q.length ? 1 : 0;
};

export default function CommandPalette({ commands, onClose }: { commands: Command[]; onClose: () => void }) {
  const [q, setQ] = useState('');
  const [idx, setIdx] = useState(0);
  const list = useRef<HTMLDivElement>(null);

  const results = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return commands
      .map((c) => ({ c, s: score(c.label, needle) }))
      .filter((r) => r.s > 0)
      .sort((a, b) => (needle ? b.s - a.s : 0))
      .map((r) => r.c);
  }, [commands, q]);

  useEffect(() => {
    setIdx(0);
  }, [q]);
  useEffect(() => {
    list.current?.querySelector(`[data-i="${idx}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [idx]);

  const exec = (c?: Command) => {
    if (!c) return;
    onClose();
    c.run();
  };

  let lastGroup = '';
  return (
    <div className="fixed inset-0 z-50 flex animate-fade items-start justify-center bg-black/50 px-4 pt-[12vh] backdrop-blur-[2px]" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-label="Command palette" className="hairline w-full max-w-xl animate-pop overflow-hidden rounded-xl border bg-raised shadow-[0_40px_120px_-20px_rgb(0_0_0/0.6)]">
        <div className="hairline flex items-center gap-3 border-b px-4 py-3">
          <Search size={16} className="text-faint" />
          <input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault();
                setIdx((i) => Math.min(results.length - 1, i + 1));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setIdx((i) => Math.max(0, i - 1));
              } else if (e.key === 'Enter') exec(results[idx]);
              else if (e.key === 'Escape') onClose();
            }}
            placeholder="Type a command or search sessions…"
            className="w-full bg-transparent text-[15px] text-ink outline-none placeholder:text-faint"
            aria-label="Search commands"
          />
          <kbd className="hairline rounded border px-1.5 font-mono text-[10px] text-faint">esc</kbd>
        </div>
        <div ref={list} className="scroll-thin max-h-[52vh] overflow-y-auto p-1.5" role="listbox">
          {results.length === 0 && <p className="px-3 py-8 text-center text-sm text-faint">Nothing matches “{q}”.</p>}
          {results.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : null;
            lastGroup = c.group;
            const Icon = c.icon;
            return (
              <div key={c.id}>
                {header && !q && <p className="label-mono px-3 pb-1 pt-3">{header}</p>}
                <button
                  data-i={i}
                  role="option"
                  aria-selected={i === idx}
                  onMouseMove={() => setIdx(i)}
                  onClick={() => exec(c)}
                  className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm transition-colors duration-[80ms] ${i === idx ? 'bg-line/[0.07] text-ink' : 'text-dim'}`}
                >
                  <Icon size={15} className={i === idx ? 'text-accent' : 'text-faint'} />
                  <span className="min-w-0 flex-1 truncate">{c.label}</span>
                  {c.hint && <span className="font-mono text-[10px] text-faint">{c.hint}</span>}
                  {i === idx && <CornerDownLeft size={12} className="text-faint" />}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
