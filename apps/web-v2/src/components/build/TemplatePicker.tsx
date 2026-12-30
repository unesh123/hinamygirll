import { useEffect } from 'react';
import { ArrowRight, X } from 'lucide-react';
import { TEMPLATES } from '@/build/model';

export default function TemplatePicker({ onPick, onClose }: { onPick: (id: string) => void; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex animate-fade items-center justify-center bg-black/50 p-4" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label="New project" className="hairline w-full max-w-2xl animate-pop rounded-xl border bg-surface p-5 shadow-2xl">
        <div className="mb-4 flex items-start justify-between">
          <div>
            <h2 className="font-display text-lg font-medium tracking-tight">New project</h2>
            <p className="text-sm text-dim">Start from a template. Everything stays editable.</p>
          </div>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close">
            <X size={15} />
          </button>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {TEMPLATES.map((t, i) => (
            <button
              key={t.id}
              onClick={() => onPick(t.id)}
              style={{ animationDelay: `${i * 50}ms` }}
              className="hairline group flex animate-rise flex-col rounded-lg border bg-bg p-4 text-left transition-[border-color,transform] duration-[160ms] hover:-translate-y-0.5 hover:border-accent/50"
            >
              <span className="font-display text-[15px] font-medium tracking-tight text-ink">{t.name}</span>
              <span className="mt-1 flex-1 text-xs leading-relaxed text-dim">{t.description}</span>
              <span className="mt-3 flex items-center gap-1 font-mono text-[10px] uppercase text-faint transition-colors duration-[140ms] group-hover:text-accent">
                {t.files.length} file{t.files.length > 1 ? 's' : ''} <ArrowRight size={11} />
              </span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
