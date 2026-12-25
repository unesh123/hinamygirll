import { Trash2, X } from 'lucide-react';
import { NODE_DEFS, type WfNode } from '@/canvas/workflow';
import { NODE_META } from '@/components/canvas/nodeMeta';

interface Props {
  node: WfNode;
  onChange: (patch: Partial<WfNode>) => void;
  onDelete: () => void;
  onClose: () => void;
}

export default function NodeInspector({ node, onChange, onDelete, onClose }: Props) {
  const def = NODE_DEFS[node.kind];
  const M = NODE_META[node.kind];
  const setCfg = (key: string, v: string | number | boolean) => onChange({ config: { ...node.config, [key]: v } });

  return (
    <div className="flex h-full flex-col bg-surface">
      <div className="hairline flex items-center gap-2.5 border-b px-4 py-3">
        <span className={`flex h-7 w-7 items-center justify-center rounded-md ${M.ring}`}>
          <M.icon size={14} className={M.tone} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="label-mono">{def.label}</p>
          <p className="truncate text-[11px] text-faint">{def.desc}</p>
        </div>
        <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close step settings">
          <X size={14} />
        </button>
      </div>

      <div className="scroll-thin flex-1 space-y-4 overflow-y-auto p-4">
        <label className="block">
          <span className="label-mono mb-1.5 block">Step name</span>
          <input value={node.title} maxLength={48} onChange={(e) => onChange({ title: e.target.value })} className="field w-full !font-sans" />
        </label>
        {def.fields
          .filter((f) => !f.show || f.show(node.config))
          .map((f) => {
            const v = node.config[f.key];
            return (
              <label key={f.key} className="block">
                <span className="label-mono mb-1.5 block">{f.label}</span>
                {f.type === 'textarea' ? (
                  <textarea value={String(v ?? '')} rows={6} maxLength={8000} placeholder={f.placeholder} onChange={(e) => setCfg(f.key, e.target.value)} className="field scroll-thin w-full resize-y !font-sans leading-relaxed" />
                ) : f.type === 'select' ? (
                  <select value={String(v ?? '')} onChange={(e) => setCfg(f.key, e.target.value)} className="field w-full !font-sans">
                    {f.options!.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                ) : f.type === 'number' ? (
                  <input type="number" value={Number(v ?? 0)} min={f.min} max={f.max} onChange={(e) => setCfg(f.key, Math.min(f.max ?? Infinity, Math.max(f.min ?? -Infinity, Number(e.target.value) || 0)))} className="field w-full" />
                ) : (
                  <input value={String(v ?? '')} maxLength={2000} placeholder={f.placeholder} onChange={(e) => setCfg(f.key, e.target.value)} className="field w-full" />
                )}
                {f.help && <span className="mt-1 block text-[11px] leading-relaxed text-faint">{f.help}</span>}
              </label>
            );
          })}
        {node.kind === 'condition' && <p className="text-[11px] leading-relaxed text-faint">Connect the green dot for the yes path and the red dot for the no path.</p>}
      </div>

      <div className="hairline border-t p-3">
        <button onClick={onDelete} className="btn-ghost w-full justify-center text-xs hover:!text-err">
          <Trash2 size={13} /> Delete step
        </button>
      </div>
    </div>
  );
}
