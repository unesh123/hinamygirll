import { useState } from 'react';
import { Braces, FileCode2, FilePlus2, Hash, Pencil, Plus, Trash2, X } from 'lucide-react';
import { bytes, ENTRY, langOf, VALID_PATH, type BuildProject } from '@/build/model';
import type { BuildApi } from '@/hooks/useBuild';

const ICON = { html: FileCode2, css: Hash, js: Braces };
const ICON_CLS = { html: 'text-cyan', css: 'text-accent', js: 'text-warn' };

function NameInput({ initial, onSubmit, onCancel }: { initial: string; onSubmit: (v: string) => string | null; onCancel: () => void }) {
  const [v, setV] = useState(initial);
  const [err, setErr] = useState('');
  return (
    <div className="px-1 py-0.5">
      <input
        autoFocus
        value={v}
        onChange={(e) => {
          setV(e.target.value);
          setErr('');
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onCancel();
          if (e.key === 'Enter') setErr(onSubmit(v.trim()) ?? '');
        }}
        onBlur={onCancel}
        placeholder="name.js"
        aria-label="File name"
        className="field !py-1 !text-xs"
      />
      {err && <p className="mt-1 text-[11px] text-err">{err}</p>}
    </div>
  );
}

function ProjectRow({ p, active, onSelect, onDelete }: { p: BuildProject; active: boolean; onSelect: () => void; onDelete: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const size = p.files.reduce((n, f) => n + f.content.length, 0);
  return (
    <div className={`group flex items-center rounded-md transition-colors duration-[120ms] ${active ? 'bg-line/[0.07] text-ink' : 'text-dim hover:bg-line/[0.04] hover:text-ink'}`}>
      <button onClick={onSelect} className="min-w-0 flex-1 px-2.5 py-1.5 text-left">
        <div className="truncate text-[13px]">{p.name || 'Untitled'}</div>
        <div className="font-mono text-[10px] text-faint">
          {p.files.length} files · {bytes(size)}
        </div>
      </button>
      {confirm ? (
        <div className="flex items-center pr-1">
          <button onClick={onDelete} className="rounded px-1.5 py-0.5 text-[11px] text-err hover:bg-err/10">
            Delete
          </button>
          <button onClick={() => setConfirm(false)} className="btn-ghost !p-1" aria-label="Cancel delete">
            <X size={12} />
          </button>
        </div>
      ) : (
        <button onClick={() => setConfirm(true)} className="btn-ghost mr-1 !p-1 opacity-0 transition-opacity duration-[120ms] hover:!text-err focus:opacity-100 group-hover:opacity-100" aria-label={`Delete ${p.name}`}>
          <Trash2 size={12} />
        </button>
      )}
    </div>
  );
}

interface Props {
  b: BuildApi;
  file: string;
  onOpenFile: (path: string) => void;
  onNewProject: () => void;
}

export default function FilesPanel({ b, file, onOpenFile, onNewProject }: Props) {
  const [adding, setAdding] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [confirmDel, setConfirmDel] = useState<string | null>(null);
  const files = b.active.files;

  const validate = (name: string, except?: string) => {
    if (!VALID_PATH.test(name)) return 'Use a simple name ending in .html, .css or .js';
    if (name !== except && files.some((f) => f.path === name)) return 'A file with that name already exists';
    return null;
  };

  return (
    <aside className="flex min-h-0 flex-1 flex-col" aria-label="Projects and files">
      <div className="scroll-thin max-h-[36vh] overflow-y-auto p-3 lg:max-h-none lg:flex-1">
        <div className="mb-1.5 flex items-center justify-between">
          <p className="label-mono">Projects</p>
          <button onClick={onNewProject} className="btn-ghost !p-1" aria-label="New project" title="New project">
            <Plus size={14} />
          </button>
        </div>
        <div className="space-y-0.5">
          {b.projects.map((p) => (
            <ProjectRow key={p.id} p={p} active={p.id === b.active.id} onSelect={() => b.select(p.id)} onDelete={() => b.remove(p.id)} />
          ))}
        </div>

        <div className="hairline mt-5 border-t pt-4">
          <div className="mb-1.5 flex items-center justify-between">
            <p className="label-mono">Files</p>
            <button onClick={() => setAdding(true)} className="btn-ghost !p-1" aria-label="New file" title="New file">
              <FilePlus2 size={13} />
            </button>
          </div>
          <ul className="space-y-0.5">
            {files.map((f) => {
              const lang = langOf(f.path);
              const I = ICON[lang];
              if (renaming === f.path)
                return (
                  <li key={f.path}>
                    <NameInput
                      initial={f.path}
                      onCancel={() => setRenaming(null)}
                      onSubmit={(v) => {
                        const err = validate(v, f.path);
                        if (err) return err;
                        b.renameFile(f.path, v);
                        if (file === f.path) onOpenFile(v);
                        setRenaming(null);
                        return null;
                      }}
                    />
                  </li>
                );
              return (
                <li key={f.path} className={`group flex items-center rounded-md transition-colors duration-[120ms] ${file === f.path ? 'bg-accent/10 text-ink' : 'text-dim hover:bg-line/[0.04] hover:text-ink'}`}>
                  <button onClick={() => onOpenFile(f.path)} className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-1.5 text-left font-mono text-xs">
                    <I size={13} className={ICON_CLS[lang]} />
                    <span className="truncate">{f.path}</span>
                  </button>
                  {f.path !== ENTRY &&
                    (confirmDel === f.path ? (
                      <div className="flex items-center pr-1">
                        <button
                          onClick={() => {
                            b.removeFile(f.path);
                            if (file === f.path) onOpenFile(ENTRY);
                            setConfirmDel(null);
                          }}
                          className="rounded px-1.5 py-0.5 text-[11px] text-err hover:bg-err/10"
                        >
                          Delete
                        </button>
                        <button onClick={() => setConfirmDel(null)} className="btn-ghost !p-1" aria-label="Cancel delete">
                          <X size={12} />
                        </button>
                      </div>
                    ) : (
                      <div className="flex pr-1 opacity-0 transition-opacity duration-[120ms] focus-within:opacity-100 group-hover:opacity-100">
                        <button onClick={() => setRenaming(f.path)} className="btn-ghost !p-1" aria-label={`Rename ${f.path}`}>
                          <Pencil size={11} />
                        </button>
                        <button onClick={() => setConfirmDel(f.path)} className="btn-ghost !p-1 hover:!text-err" aria-label={`Delete ${f.path}`}>
                          <Trash2 size={11} />
                        </button>
                      </div>
                    ))}
                </li>
              );
            })}
            {adding && (
              <li>
                <NameInput
                  initial=""
                  onCancel={() => setAdding(false)}
                  onSubmit={(v) => {
                    const err = validate(v);
                    if (err) return err;
                    b.addFile(v);
                    onOpenFile(v);
                    setAdding(false);
                    return null;
                  }}
                />
              </li>
            )}
          </ul>
          <p className="mt-2 text-[11px] leading-relaxed text-faint">Link files from index.html by name, e.g. a stylesheet or script tag. They are combined when the preview runs.</p>
        </div>
      </div>
    </aside>
  );
}
