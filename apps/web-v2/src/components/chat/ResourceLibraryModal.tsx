import { useCallback, useEffect, useState } from 'react';
import { Archive, BookOpen, Download, Edit3, FileCode2, FileText, FolderOpen, Plus, RotateCcw, Save, Search, Sparkles, Trash2, X } from 'lucide-react';
import { getBackendUrl } from '@/lib/backend';
import {
  activateSkill,
  deleteResource,
  disableSkill,
  listResources,
  proposeSkill,
  readResourceContent,
  resourceDownloadUrl,
  rollbackSkill,
  updateSkill,
  type ResourceRecord,
} from '@/lib/resourceClient';

type Tab = 'all' | 'document' | 'archive' | 'code' | 'skill';

const TABS: { id: Tab; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'document', label: 'Docs' },
  { id: 'archive', label: 'ZIP' },
  { id: 'code', label: 'Code' },
  { id: 'skill', label: 'Skills' },
];

const fmtSize = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);

export default function ResourceLibraryModal({
  onClose,
  onInsertReference,
  conversationId,
  projectId = 'default',
}: {
  onClose: () => void;
  onInsertReference?: (refText: string) => void;
  conversationId?: string | null;
  projectId?: string;
}) {
  const [tab, setTab] = useState<Tab>('all');
  const [query, setQuery] = useState('');
  const [items, setItems] = useState<ResourceRecord[]>([]);
  const [selected, setSelected] = useState<ResourceRecord | null>(null);
  const [viewerText, setViewerText] = useState('');
  const [viewerPath, setViewerPath] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [skillScope, setSkillScope] = useState<'library' | 'project' | 'conversation'>('library');
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const [draftName, setDraftName] = useState('');
  const [editingSkill, setEditingSkill] = useState(false);
  const [editBody, setEditBody] = useState('');

  // Built-in + Internet-imported universal craft skills
  const [craftSkills, setCraftSkills] = useState<{ id: string; slug?: string; name: string; source: 'builtin' | 'imported'; sourceUrl?: string; chars: number; summary: string }[]>([]);
  const [selectedSkill, setSelectedSkill] = useState<{ id: string; slug?: string; name: string; source: 'builtin' | 'imported'; sourceUrl?: string; content?: string } | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importUrl, setImportUrl] = useState('');
  const [importName, setImportName] = useState('');
  const [importText, setImportText] = useState('');
  const [importBusy, setImportBusy] = useState(false);
  const [importMsg, setImportMsg] = useState('');

  const loadCraftSkills = useCallback(async () => {
    try {
      const r = await fetch(`${getBackendUrl()}/api/v1/skills`);
      if (r.ok) {
        const d = (await r.json()) as { skills?: typeof craftSkills };
        setCraftSkills(d.skills || []);
      }
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    void loadCraftSkills();
  }, [loadCraftSkills]);

  const openCraftSkill = async (sk: (typeof craftSkills)[number]) => {
    setSelected(null);
    setSelectedSkill({ ...sk, content: 'Loading skill…' });
    try {
      const r = await fetch(`${getBackendUrl()}/api/v1/skills/content?id=${encodeURIComponent(sk.id)}`);
      if (r.ok) {
        const d = (await r.json()) as { content?: string };
        setSelectedSkill({ ...sk, content: d.content || '' });
      }
    } catch {
      setSelectedSkill({ ...sk, content: 'Could not load skill content.' });
    }
  };

  const handleImportSkill = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setImportMsg('');
    if (!importUrl.trim() && !importText.trim()) {
      setError('Paste a GitHub/raw skill URL or skill instructions text.');
      return;
    }
    setImportBusy(true);
    try {
      const r = await fetch(`${getBackendUrl()}/api/v1/skills/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          url: importUrl.trim(),
          name: importName.trim(),
          content: importText.trim(),
          tasks: ['build', 'motion', 'game', 'director'],
        }),
      });
      if (!r.ok) {
        const d = (await r.json().catch(() => ({}))) as { detail?: string };
        setError(d.detail || 'Could not import skill.');
        return;
      }
      const d = (await r.json()) as { skill: { name: string; chars: number } };
      setImportMsg(`Imported "${d.skill.name}" (${d.skill.chars.toLocaleString()} chars) — now active on every HINA build & motion task!`);
      setImportUrl('');
      setImportName('');
      setImportText('');
      setImportOpen(false);
      await loadCraftSkills();
    } finally {
      setImportBusy(false);
    }
  };

  const handleDeleteCustomSkill = async (slug: string) => {
    const r = await fetch(`${getBackendUrl()}/api/v1/skills/${encodeURIComponent(slug)}`, { method: 'DELETE', credentials: 'include' });
    if (r.ok) {
      setSelectedSkill(null);
      await loadCraftSkills();
    } else {
      setError('Could not remove imported skill.');
    }
  };

  const load = useCallback(async () => {
    setError('');
    try {
      const list = await listResources({
        category: tab !== 'all' && tab !== 'skill' ? tab : undefined,
        skillOnly: tab === 'skill',
        q: query.trim() || undefined,
      });
      setItems(list);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [tab, query]);

  useEffect(() => {
    void load();
  }, [load]);

  const openResource = async (rec: ResourceRecord, innerPath?: string) => {
    setSelectedSkill(null);
    setSelected(rec);
    setViewerPath(innerPath ?? null);
    setViewerText('Loading…');
    try {
      const data = await readResourceContent(rec.resource_id, { path: innerPath, offset: 0, limit: 32_000 });
      setViewerText(data.content + (data.has_more ? `\n\n… [showing first ${data.content.length} of ${data.total_length} chars]` : ''));
    } catch (e) {
      setViewerText(`Could not read content: ${(e as Error).message}`);
    }
  };

  const toggleSkill = async (rec: ResourceRecord) => {
    setBusy(true);
    setError('');
    try {
      const updated =
        rec.skill_state === 'active'
          ? await disableSkill(rec.resource_id)
          : await activateSkill(rec.resource_id, skillScope, {
              projectId,
              conversationId: conversationId ?? undefined,
            });
      setSelected(updated);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const toggleCheck = (id: string) => {
    setCheckedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const createDraftSkill = async () => {
    const name = draftName.trim();
    if (!name || checkedIds.length === 0) return;
    setBusy(true);
    setError('');
    try {
      const created = await proposeSkill({
        name,
        resourceIds: checkedIds,
        scope: skillScope,
        projectId,
        conversationId: conversationId ?? undefined,
      });
      setCheckedIds([]);
      setDraftName('');
      await load();
      await openResource(created);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const saveSkillEdit = async () => {
    if (!selected) return;
    setBusy(true);
    setError('');
    try {
      const updated = await updateSkill(selected.resource_id, { content: editBody });
      setEditingSkill(false);
      await load();
      await openResource(updated);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const doRollbackSkill = async () => {
    if (!selected) return;
    setBusy(true);
    setError('');
    try {
      const updated = await rollbackSkill(selected.resource_id);
      setEditingSkill(false);
      await load();
      await openResource(updated);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (rec: ResourceRecord) => {
    setBusy(true);
    setError('');
    try {
      await deleteResource(rec.resource_id);
      if (selected?.resource_id === rec.resource_id) {
        setSelected(null);
        setViewerText('');
      }
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const IconFor = (cat: string) =>
    cat === 'archive' ? Archive : cat === 'code' ? FileCode2 : cat === 'skill' ? Sparkles : cat === 'document' ? BookOpen : FileText;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Resource Library and Skills">
      <div className="hairline flex h-[84vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-surface shadow-2xl">
        <div className="hairline flex items-center gap-2 border-b px-4 py-3">
          <FolderOpen size={15} className="text-accent" />
          <h2 className="font-display text-sm font-semibold text-ink">Library & Skills</h2>
          <div className="ml-3 flex items-center gap-1 rounded-lg bg-bg p-0.5">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`rounded-md px-2.5 py-1 text-xs ${tab === t.id ? 'bg-surface font-medium text-ink' : 'text-faint hover:text-dim'}`}
              >
                {t.id === 'skill' ? `Skills (${craftSkills.length})` : t.label}
              </button>
            ))}
          </div>
          <div className="relative ml-auto w-48 sm:w-64">
            <Search size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search files & contents…"
              className="field w-full !py-1 !pl-7 !text-xs"
            />
          </div>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close library">
            <X size={15} />
          </button>
        </div>

        {error && <div className="mx-4 mt-3 rounded-lg border border-err/30 bg-err/10 px-3 py-2 text-xs text-err">{error}</div>}
        {importMsg && <div className="mx-4 mt-3 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok">{importMsg}</div>}

        {tab === 'skill' && (
          <div className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-accent/25 bg-accent/[0.05] px-3 py-2">
            <span className="text-xs text-dim">
              <strong className="text-ink">{craftSkills.length} active craft skills</strong> injected automatically into HINA Build, Motion, Game &amp; Director prompts.
            </span>
            <button onClick={() => setImportOpen((v) => !v)} className="btn-primary !px-2.5 !py-1 text-xs">
              <Plus size={12} /> {importOpen ? 'Close Importer' : 'Import Skill from URL / GitHub'}
            </button>
          </div>
        )}

        {tab === 'skill' && importOpen && (
          <form onSubmit={(e) => void handleImportSkill(e)} className="mx-4 mt-2 grid gap-2 rounded-xl border border-line/15 bg-bg p-3 text-xs sm:grid-cols-2">
            <input
              value={importUrl}
              onChange={(e) => setImportUrl(e.target.value)}
              placeholder="GitHub repo or raw SKILL.md / JSON URL (e.g. https://github.com/owner/repo)"
              className="field !py-1.5 !text-xs sm:col-span-2"
            />
            <input
              value={importName}
              onChange={(e) => setImportName(e.target.value)}
              placeholder="Skill name (auto-detected from URL if empty)"
              className="field !py-1.5 !text-xs"
            />
            <button type="submit" disabled={importBusy} className="btn-primary justify-center !py-1.5 text-xs">
              {importBusy ? 'Importing…' : 'Download & Activate Instantly'}
            </button>
            <textarea
              rows={3}
              value={importText}
              onChange={(e) => setImportText(e.target.value)}
              placeholder="Or paste raw Markdown / instructions / JSON skill text directly here…"
              className="field !py-1.5 !text-xs sm:col-span-2"
            />
          </form>
        )}

        {checkedIds.length > 0 && (
          <div className="mx-4 mt-3 flex flex-wrap items-center gap-2 rounded-lg border border-accent/30 bg-accent/10 px-3 py-2">
            <span className="font-mono text-[11px] text-ink">{checkedIds.length} selected</span>
            <input
              value={draftName}
              onChange={(e) => setDraftName(e.target.value)}
              placeholder="New draft skill name…"
              className="field !py-1 !text-xs min-w-[160px] flex-1"
            />
            <select
              value={skillScope}
              onChange={(e) => setSkillScope(e.target.value as 'library' | 'project' | 'conversation')}
              aria-label="Draft skill scope"
              className="field !py-1 !text-xs"
            >
              <option value="library">library</option>
              <option value="project">project</option>
              <option value="conversation">conversation</option>
            </select>
            <button onClick={() => void createDraftSkill()} disabled={busy || !draftName.trim()} className="btn-primary !px-2.5 !py-1 text-xs">
              <Plus size={12} /> Create draft skill
            </button>
            <button onClick={() => setCheckedIds([])} className="btn-ghost !px-2 !py-1 text-xs">
              Clear
            </button>
          </div>
        )}

        <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[300px_1fr]">
          <div className="hairline scroll-thin overflow-y-auto border-b p-2 md:border-b-0 md:border-r">
            {tab === 'skill' && craftSkills.length > 0 && (
              <div className="mb-3">
                <div className="px-2 pb-1 font-mono text-[9.5px] uppercase tracking-wider text-faint">
                  Active Craft &amp; Imported ({craftSkills.length})
                </div>
                {craftSkills
                  .filter((sk) => !query.trim() || `${sk.name} ${sk.summary}`.toLowerCase().includes(query.trim().toLowerCase()))
                  .map((sk) => (
                    <button
                      key={sk.id}
                      onClick={() => void openCraftSkill(sk)}
                      className={`mb-1 flex w-full items-start gap-2 rounded-lg p-2 text-left transition-colors ${selectedSkill?.id === sk.id ? 'bg-accent/15 text-ink' : 'text-dim hover:bg-line/[0.05]'}`}
                    >
                      <Sparkles size={13} className={`mt-0.5 shrink-0 ${sk.source === 'imported' ? 'text-accent' : 'text-ok'}`} />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-xs font-medium text-ink">{sk.name}</span>
                          <span className={`shrink-0 rounded px-1 font-mono text-[8.5px] uppercase ${sk.source === 'imported' ? 'bg-accent/20 text-accent' : 'bg-ok/15 text-ok'}`}>
                            {sk.source === 'imported' ? 'web' : 'built-in'}
                          </span>
                        </div>
                        <div className="truncate text-[10px] text-faint">{sk.summary}</div>
                      </div>
                    </button>
                  ))}
              </div>
            )}
            {loading ? (
              <p className="p-3 text-xs text-faint">Loading resources…</p>
            ) : items.length === 0 ? (
              <p className="p-3 text-xs text-faint">No saved resources match. Upload files in Chat to store them here.</p>
            ) : (
              items.map((r) => {
                const I = IconFor(r.category);
                const on = selected?.resource_id === r.resource_id;
                const checked = checkedIds.includes(r.resource_id);
                return (
                  <div
                    key={r.resource_id}
                    className={`mb-1 flex w-full items-start gap-2 rounded-lg p-2 transition-colors ${on ? 'bg-accent/10 text-ink' : 'hover:bg-line/[0.05] text-dim'}`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleCheck(r.resource_id)}
                      aria-label={`Select ${r.original_filename} for skill draft`}
                      className="mt-1 h-3 w-3 shrink-0 accent-violet-500"
                    />
                    <button
                      onClick={() => void openResource(r)}
                      className="flex min-w-0 flex-1 items-start gap-2 text-left"
                    >
                      <I size={14} className={`mt-0.5 shrink-0 ${r.skill_state === 'active' ? 'text-ok' : 'text-accent'}`} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-medium text-ink">{r.original_filename}</div>
                        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-faint">
                          <span>{fmtSize(r.size_bytes)}</span>
                          <span>·</span>
                          <span className={r.status === 'READY' ? 'text-ok' : r.status === 'FAILED' ? 'text-err' : 'text-warn'}>{r.status}</span>
                          {r.skill_state === 'active' && <span className="rounded bg-ok/15 px-1 text-ok">active ({r.skill_scope || 'library'})</span>}
                        </div>
                      </div>
                    </button>
                  </div>
                );
              })
            )}
          </div>

          <div className="scroll-thin flex min-h-0 flex-col overflow-y-auto p-4">
            {selectedSkill ? (
              <div className="flex flex-1 flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line/10 pb-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <Sparkles size={15} className="text-accent" />
                      <h3 className="font-display text-sm font-semibold text-ink">{selectedSkill.name}</h3>
                      <span className={`rounded px-1.5 py-0.5 font-mono text-[9.5px] uppercase ${selectedSkill.source === 'imported' ? 'bg-accent/20 text-accent' : 'bg-ok/15 text-ok'}`}>
                        {selectedSkill.source === 'imported' ? 'Imported from Internet' : 'Built-in Craft Skill'}
                      </span>
                    </div>
                    {selectedSkill.sourceUrl && (
                      <div className="mt-0.5 truncate font-mono text-[10px] text-faint">{selectedSkill.sourceUrl}</div>
                    )}
                  </div>
                  {selectedSkill.source === 'imported' && selectedSkill.slug && (
                    <button onClick={() => void handleDeleteCustomSkill(selectedSkill.slug!)} className="btn-ghost !px-2 !py-1 text-xs text-err">
                      <Trash2 size={12} /> Remove
                    </button>
                  )}
                </div>
                <pre className="scroll-thin flex-1 overflow-auto whitespace-pre-wrap rounded-xl border border-line/10 bg-bg p-3 font-mono text-[11px] leading-relaxed text-dim">
                  {selectedSkill.content}
                </pre>
              </div>
            ) : !selected ? (
              <div className="flex flex-1 items-center justify-center text-xs text-faint">
                Select a resource to inspect, read full content, browse ZIP files, or activate a skill.
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <div className="min-w-0">
                    <div className="truncate font-display text-sm font-semibold text-ink">{selected.original_filename}</div>
                    <div className="font-mono text-[10.5px] text-faint">
                      {selected.resource_id} · {selected.category} · v{selected.version ?? 1} · {selected.extracted_length} chars
                      {selected.skill_scope ? ` · scope=${selected.skill_scope}` : ''}
                    </div>
                  </div>
                  <div className="ml-auto flex flex-wrap items-center gap-1.5">
                    {(selected.category === 'skill' || selected.has_skill_md) && (
                      <>
                        {selected.skill_state !== 'active' && (
                          <select
                            value={skillScope}
                            onChange={(e) => setSkillScope(e.target.value as 'library' | 'project' | 'conversation')}
                            aria-label="Skill activation scope"
                            className="field !py-1 !text-[11px]"
                          >
                            <option value="library">library</option>
                            <option value="project">project ({projectId})</option>
                            <option value="conversation">conversation</option>
                          </select>
                        )}
                        <button
                          onClick={() => void toggleSkill(selected)}
                          disabled={busy}
                          className={`btn-ghost !px-2.5 !py-1 text-xs ${selected.skill_state === 'active' ? '!text-ok' : '!text-accent'}`}
                        >
                          <Sparkles size={12} />
                          {selected.skill_state === 'active' ? `Disable skill (${selected.skill_scope || 'library'})` : 'Activate skill'}
                        </button>
                        <button
                          onClick={() => {
                            setEditBody(viewerText);
                            setEditingSkill((v) => !v);
                          }}
                          disabled={busy}
                          className="btn-ghost !px-2 !py-1 text-xs"
                        >
                          <Edit3 size={12} /> {editingSkill ? 'Cancel edit' : 'Edit skill'}
                        </button>
                        {Array.isArray(selected.skill_meta?.history) && (selected.skill_meta.history as unknown[]).length > 0 && (
                          <button onClick={() => void doRollbackSkill()} disabled={busy} className="btn-ghost !px-2 !py-1 text-xs">
                            <RotateCcw size={12} /> Rollback
                          </button>
                        )}
                      </>
                    )}
                    {onInsertReference && (
                      <button
                        onClick={() => {
                          onInsertReference(`@${selected.original_filename} (${selected.resource_id})`);
                          onClose();
                        }}
                        className="btn-primary !px-2.5 !py-1 text-xs"
                      >
                        Reference in Chat
                      </button>
                    )}
                    <a href={resourceDownloadUrl(selected.resource_id)} className="btn-ghost !px-2 !py-1 text-xs" download>
                      <Download size={12} /> Download
                    </a>
                    <button onClick={() => void remove(selected)} disabled={busy} className="btn-ghost !p-1.5 text-err" aria-label="Delete resource">
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>

                {selected.extraction_note && (
                  <div className="rounded-lg bg-bg/70 px-3 py-1.5 font-mono text-[11px] text-dim">{selected.extraction_note}</div>
                )}

                {selected.archive_files.length > 0 && (
                  <div className="hairline rounded-xl border bg-bg/40 p-2.5">
                    <div className="mb-1.5 font-mono text-[10.5px] text-faint">
                      Archive contents ({selected.archive_files.length} files){selected.archive_languages.length ? ` · ${selected.archive_languages.join(', ')}` : ''}
                    </div>
                    <div className="scroll-thin flex max-h-36 flex-wrap gap-1 overflow-y-auto">
                      {selected.archive_files.map((fp) => (
                        <button
                          key={fp}
                          onClick={() => void openResource(selected, fp)}
                          className={`rounded border px-2 py-0.5 font-mono text-[10.5px] ${viewerPath === fp ? 'border-accent/60 bg-accent/10 text-ink' : 'border-line/15 text-dim hover:text-ink'}`}
                        >
                          {fp}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div>
                  <div className="mb-1 flex items-center justify-between font-mono text-[10.5px] text-faint">
                    <span>{viewerPath ? `File inside ZIP: ${viewerPath}` : 'Extracted content (untrusted data)'}</span>
                    {editingSkill && (
                      <button onClick={() => void saveSkillEdit()} disabled={busy} className="btn-primary !px-2.5 !py-1 text-xs">
                        <Save size={12} /> Save skill version
                      </button>
                    )}
                  </div>
                  {editingSkill ? (
                    <textarea
                      value={editBody}
                      onChange={(e) => setEditBody(e.target.value)}
                      rows={14}
                      aria-label="Skill markdown editor"
                      className="field w-full font-mono !text-[11.5px] leading-relaxed"
                    />
                  ) : (
                    <pre className="scroll-thin max-h-[45vh] overflow-auto rounded-xl border border-line/10 bg-bg p-3 font-mono text-[11.5px] leading-relaxed text-ink whitespace-pre-wrap break-words">
                      {viewerText || '(no extracted text)'}
                    </pre>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
