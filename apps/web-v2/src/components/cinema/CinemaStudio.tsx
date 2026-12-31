import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Clapperboard, Copy, Download, FileJson, Film, Library, Loader2, Play, Plus, Redo2, Trash2, Undo2, Wand2, X } from 'lucide-react';
import Animatic from '@/components/cinema/Animatic';
import ResourceLibrary, { type LibraryTab } from '@/components/cinema/library/ResourceLibrary';
import ShotCard from '@/components/cinema/ShotCard';
import ShotEditor from '@/components/cinema/ShotEditor';
import { useCinema } from '@/hooks/useCinema';
import { useCinemaLibrary } from '@/hooks/useCinemaLibrary';
import { canExportAnimaticMp4, exportCinemaAnimaticMp4 } from '@/cinema/exportAnimatic';
import { applyPick, type LibraryPick, type PickScope } from '@/cinema/fx/apply';
import { applyStoryboard, ASPECTS, runtime, timecode, toMarkdown, type CinemaProject } from '@/cinema/model';
import { draftStoryboard, type ProviderStatus } from '@/lib/agent';
import { load, save } from '@/lib/storage';

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'film';

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function ProjectRow({ p, active, onSelect, onDelete }: { p: CinemaProject; active: boolean; onSelect: () => void; onDelete: () => void }) {
  const [confirm, setConfirm] = useState(false);
  return (
    <div className={`group flex items-center rounded-md transition-colors duration-[120ms] ${active ? 'bg-line/[0.07] text-ink' : 'text-dim hover:bg-line/[0.04] hover:text-ink'}`}>
      <button onClick={onSelect} className="min-w-0 flex-1 px-2.5 py-1.5 text-left">
        <div className="truncate text-[13px]">{p.title}</div>
        <div className="font-mono text-[10px] text-faint">
          {p.shots.length} shots · {timecode(runtime(p))}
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
        <button onClick={() => setConfirm(true)} className="btn-ghost mr-1 !p-1 opacity-0 transition-opacity duration-[120ms] hover:!text-err focus:opacity-100 group-hover:opacity-100" aria-label={`Delete ${p.title}`}>
          <Trash2 size={12} />
        </button>
      )}
    </div>
  );
}

export default function CinemaStudio({ provider, model, incoming }: { provider: ProviderStatus; model: string; incoming?: { brief: string; storyboard?: unknown; n: number } }) {
  const c = useCinema();
  const p = c.active;
  const [selId, setSelId] = useState<string | null>(null);
  const [brief, setBrief] = useState('');
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState('');
  const [playFrom, setPlayFrom] = useState<number | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [exporting, setExporting] = useState<{ progress: number; stage: string; cancel: () => void } | null>(null);
  const [exportNote, setExportNote] = useState('');
  const [copied, setCopied] = useState(false);
  const [drag, setDrag] = useState<{ from: number; over: number } | null>(null);
  const [libTab, setLibTab] = useState<LibraryTab | null>(null);
  const lib = useCinemaLibrary();
  const closeLibrary = useCallback(() => setLibTab(null), []);

  const selIndex = p.shots.findIndex((s) => s.id === selId);
  const sel = selIndex >= 0 ? p.shots[selIndex] : null;
  const aiReady = provider.state === 'connected';
  const total = runtime(p);

  useEffect(() => {
    if (incoming && load<number>('hina.cinema.consumed', 0) !== incoming.n) {
      save('hina.cinema.consumed', incoming.n);
      setBrief(incoming.brief);
      if (incoming.storyboard) {
        c.importStoryboard(incoming.storyboard);
        setSelId(null);
      }
    }
  }, [incoming, c]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || playFrom != null || libTab != null) return;
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) c.redo();
        else c.undo();
      } else if (e.key === 'Escape') setSelId(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [c, playFrom, libTab]);

  const pickResource = (pick: LibraryPick, scope: PickScope) => {
    const targetId = scope === 'shot' ? sel?.id : undefined;
    c.updateProject((x) => ({ ...x, shots: x.shots.map((s) => (targetId && s.id !== targetId ? s : { ...s, fx: applyPick(s, pick) })) }));
  };

  const runDraft = async () => {
    if (!brief.trim()) return;
    setDrafting(true);
    setDraftError('');
    try {
      const raw = await draftStoryboard(brief, model);
      c.updateProject((proj) => applyStoryboard(proj, raw));
      setSelId(null);
    } catch (e) {
      setDraftError((e as Error).message);
    } finally {
      setDrafting(false);
    }
  };

  const copyMarkdown = async () => {
    try {
      await navigator.clipboard.writeText(toMarkdown(p));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      download(`${slug(p.title)}-shotlist.md`, toMarkdown(p), 'text/markdown');
    }
  };

  const [audioTrack, setAudioTrack] = useState<{ name: string; buffer: AudioBuffer } | null>(null);
  const audioInputRef = useRef<HTMLInputElement>(null);

  const pickAudioTrack = async (file: File | undefined) => {
    if (!file) return;
    setExportNote('');
    const actx = new AudioContext();
    try {
      const buf = await actx.decodeAudioData((await file.arrayBuffer()).slice(0));
      setAudioTrack({ name: file.name, buffer: buf });
      setExportNote(`Audio attached: ${file.name} (${buf.duration.toFixed(1)}s)`);
    } catch (e) {
      setAudioTrack(null);
      setExportNote(`Could not decode audio "${file.name}": ${(e as Error).message}`);
    } finally {
      await actx.close().catch(() => undefined);
    }
  };

  const runVideoExport = async () => {
    if (!p.shots.length || exporting) return;
    setExportOpen(false);
    setExportNote('');
    const ac = new AbortController();
    setExporting({ progress: 0, stage: audioTrack ? 'Preparing animatic MP4 with audio' : 'Preparing silent animatic MP4', cancel: () => ac.abort() });
    try {
      const res = await exportCinemaAnimaticMp4({
        project: p,
        fps: 24,
        maxSide: 1280,
        includeTitles: true,
        audio: audioTrack?.buffer ?? null,
        signal: ac.signal,
        onProgress: (progress, stage) => setExporting((x) => (x ? { ...x, progress, stage } : null)),
      });
      setExportNote(
        `Saved ${res.filename} (${res.width}×${res.height}, ${(res.bytes / 1e6).toFixed(2)} MB, ${res.hasAudio ? `audio: ${audioTrack?.name}` : 'silent procedural animatic'})`,
      );
    } catch (e) {
      if (!ac.signal.aborted) setExportNote(`Export failed: ${(e as Error).message}`);
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      <aside className="hairline flex shrink-0 flex-col border-b lg:w-64 lg:border-b-0 lg:border-r" aria-label="Films and brief">
        <div className="scroll-thin max-h-[40vh] overflow-y-auto p-3 lg:max-h-none lg:flex-1">
          <div className="mb-1.5 flex items-center justify-between">
            <p className="label-mono">Films</p>
            <button
              onClick={() => {
                c.create();
                setSelId(null);
              }}
              className="btn-ghost !p-1"
              aria-label="New film"
              title="New film"
            >
              <Plus size={14} />
            </button>
          </div>
          <div className="space-y-0.5">
            {c.projects.map((proj) => (
              <ProjectRow
                key={proj.id}
                p={proj}
                active={proj.id === p.id}
                onSelect={() => {
                  c.select(proj.id);
                  setSelId(null);
                }}
                onDelete={() => c.remove(proj.id)}
              />
            ))}
          </div>

          <div className="hairline mt-5 border-t pt-4">
            <p className="label-mono mb-1.5">Draft from a brief</p>
            <textarea
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              rows={5}
              maxLength={4000}
              placeholder="e.g. 30 second perfume ad. A dancer in an empty brutalist hall at dawn, ending on the bottle in hand."
              className="hairline w-full resize-none rounded-lg border bg-bg px-2.5 py-2 text-xs leading-relaxed text-ink outline-none transition-colors duration-[120ms] placeholder:text-faint focus:border-accent/60"
              aria-label="Film brief"
            />
            <button onClick={runDraft} disabled={!aiReady || drafting || !brief.trim()} className="btn-primary mt-1.5 w-full justify-center text-xs">
              {drafting ? <Loader2 size={13} className="animate-spin" /> : <Wand2 size={13} />}
              {drafting ? 'Drafting shots…' : 'Draft storyboard'}
            </button>
            <p className="mt-1.5 text-[11px] leading-relaxed text-faint">{aiReady ? 'Replaces the shots in this film. You can undo it.' : 'Needs a connected AI provider. You can still build storyboards by hand.'}</p>
            {draftError && <p className="mt-1.5 animate-fade text-[11px] text-err">{draftError}</p>}
          </div>
        </div>
      </aside>

      <section className="flex min-h-0 min-w-0 flex-1 flex-col" aria-label="Storyboard">
        <div className="hairline border-b px-4 py-3 sm:px-6">
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-0 flex-1">
              <input
                value={p.title}
                maxLength={80}
                onChange={(e) => c.updateProject((x) => ({ ...x, title: e.target.value }), 'title')}
                className="w-full bg-transparent font-display text-2xl font-medium tracking-tight text-ink outline-none placeholder:text-faint"
                aria-label="Film title"
              />
              <input
                value={p.logline}
                maxLength={300}
                onChange={(e) => c.updateProject((x) => ({ ...x, logline: e.target.value }), 'logline')}
                placeholder="Add a logline"
                className="mt-0.5 w-full bg-transparent text-sm text-dim outline-none placeholder:text-faint"
                aria-label="Logline"
              />
            </div>
            <div className="flex items-center gap-0.5">
              <button className="btn-ghost !p-1.5" onClick={c.undo} disabled={!c.canUndo} aria-label="Undo" title="Undo (⌘Z)">
                <Undo2 size={14} />
              </button>
              <button className="btn-ghost !p-1.5" onClick={c.redo} disabled={!c.canRedo} aria-label="Redo" title="Redo (⌘⇧Z)">
                <Redo2 size={14} />
              </button>
              <button className="btn-ghost text-xs" onClick={() => setLibTab('transitions')} title="Transitions, titles, grades, effects and backdrops">
                <Library size={14} />
                <span className="hidden sm:inline">Library</span>
              </button>
              <div className="relative">
                <button className="btn-ghost text-xs" onClick={() => setExportOpen((v) => !v)} aria-expanded={exportOpen}>
                  <Download size={14} />
                  <span className="hidden sm:inline">Export</span>
                </button>
                {exportOpen && (
                  <div className="hairline absolute right-0 top-full z-20 mt-1 w-60 animate-pop rounded-lg border bg-raised p-1 shadow-xl" onMouseLeave={() => setExportOpen(false)}>
                    <input
                      ref={audioInputRef}
                      type="file"
                      accept="audio/*,.mp3,.wav,.m4a,.aac,.ogg"
                      className="hidden"
                      onChange={(e) => {
                        void pickAudioTrack(e.target.files?.[0]);
                        e.currentTarget.value = '';
                      }}
                    />
                    <button
                      className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-dim hover:bg-line/[0.06] hover:text-ink"
                      onClick={() => audioInputRef.current?.click()}
                    >
                      <Plus size={13} /> {audioTrack ? `Audio: ${audioTrack.name}` : 'Attach soundtrack (optional)'}
                    </button>
                    {audioTrack && (
                      <button
                        className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[11px] text-faint hover:bg-line/[0.06] hover:text-err"
                        onClick={() => setAudioTrack(null)}
                      >
                        <X size={12} /> Clear audio track
                      </button>
                    )}
                    <button
                      className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-ink hover:bg-line/[0.08] disabled:opacity-45"
                      disabled={!p.shots.length || !canExportAnimaticMp4() || !!exporting}
                      onClick={() => void runVideoExport()}
                      title={canExportAnimaticMp4() ? (audioTrack ? `Export H.264 MP4 animatic with ${audioTrack.name}` : 'Export playable H.264 MP4 animatic (silent)') : 'WebCodecs MP4 export requires Chrome, Edge, or Safari'}
                    >
                      <Film size={13} className="text-accent" /> Export animatic MP4{audioTrack ? ' + audio' : ''}
                    </button>
                    <button className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-dim hover:bg-line/[0.06] hover:text-ink" onClick={copyMarkdown}>
                      {copied ? <Check size={13} className="text-ok" /> : <Copy size={13} />} {copied ? 'Copied shot list' : 'Copy shot list'}
                    </button>
                    <button className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-dim hover:bg-line/[0.06] hover:text-ink" onClick={() => download(`${slug(p.title)}-shotlist.md`, toMarkdown(p), 'text/markdown')}>
                      <Download size={13} /> Download as Markdown
                    </button>
                    <button className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-dim hover:bg-line/[0.06] hover:text-ink" onClick={() => download(`${slug(p.title)}.json`, JSON.stringify(p, null, 2), 'application/json')}>
                      <FileJson size={13} /> Download project file
                    </button>
                  </div>
                )}
              </div>
              <button className="btn-primary ml-1 !py-1 text-xs" onClick={() => setPlayFrom(Math.max(0, selIndex))} disabled={!p.shots.length}>
                <Play size={13} />
                Play animatic
              </button>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="flex gap-1" role="radiogroup" aria-label="Aspect ratio">
              {ASPECTS.map((a) => (
                <button
                  key={a}
                  role="radio"
                  aria-checked={p.aspect === a}
                  onClick={() => c.updateProject((x) => ({ ...x, aspect: a }))}
                  className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors duration-[120ms] ${p.aspect === a ? 'bg-ink text-bg' : 'bg-line/[0.05] text-dim hover:text-ink'}`}
                >
                  {a}
                </button>
              ))}
            </div>
            <span className="font-mono text-[11px] text-faint">
              {p.shots.length} shots · {timecode(total)} · avg {p.shots.length ? (total / p.shots.length).toFixed(1) : '0'}s
            </span>
            <input
              value={p.look}
              maxLength={300}
              onChange={(e) => c.updateProject((x) => ({ ...x, look: e.target.value }), 'look')}
              placeholder="Look: grade, texture, references"
              className="field min-w-[180px] flex-1 !font-sans !text-xs"
              aria-label="Visual look"
            />
          </div>

          {p.shots.length > 0 && (
            <div className="mt-3 flex h-1.5 gap-px overflow-hidden rounded-full" aria-label="Pacing">
              {p.shots.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setSelId(s.id)}
                  style={{ flex: s.duration }}
                  title={`${s.title} · ${s.duration}s`}
                  aria-label={`Select ${s.title}`}
                  className={`transition-colors duration-[120ms] ${s.id === selId ? 'bg-accent' : 'bg-line/15 hover:bg-line/30'}`}
                />
              ))}
            </div>
          )}
          {exporting && (
            <div className="mt-2.5 flex items-center gap-3 rounded-lg bg-line/[0.05] px-3 py-2 text-xs">
              <Loader2 size={13} className="animate-spin text-accent" />
              <span className="min-w-0 flex-1 truncate text-ink">{exporting.stage}</span>
              <span className="font-mono text-[11px] text-faint">{Math.round(exporting.progress * 100)}%</span>
              <button className="text-faint hover:text-err" onClick={exporting.cancel} aria-label="Cancel MP4 export">
                <X size={13} />
              </button>
            </div>
          )}
          {!exporting && exportNote && (
            <p className="mt-2 text-[11.5px] text-dim">{exportNote}</p>
          )}
        </div>

        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
          {p.shots.length === 0 ? (
            <div className="mx-auto flex max-w-sm flex-col items-center py-16 text-center">
              <Clapperboard size={22} className="mb-3 text-faint" />
              <p className="font-display text-lg font-medium tracking-tight">No shots yet</p>
              <p className="mt-1 text-sm text-dim">Add a shot by hand, or describe the film and let HINA draft one.</p>
              <button onClick={() => setSelId(c.addShot().id)} className="btn-primary mt-4 text-xs">
                <Plus size={13} /> Add first shot
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
              {p.shots.map((s, i) => (
                <ShotCard
                  key={s.id}
                  shot={s}
                  index={i}
                  aspect={p.aspect}
                  projectLook={p.look}
                  selected={s.id === selId}
                  dropTarget={drag != null && drag.over === i && drag.from !== i}
                  onSelect={() => setSelId(s.id === selId ? null : s.id)}
                  onDragStart={() => setDrag({ from: i, over: i })}
                  onDragOver={() => setDrag((d) => (d && d.over !== i ? { ...d, over: i } : d))}
                  onDrop={() => {
                    if (drag) c.moveShot(drag.from, i);
                    setDrag(null);
                  }}
                  onDragEnd={() => setDrag(null)}
                />
              ))}
              <button
                onClick={() => setSelId(c.addShot(p.shots[p.shots.length - 1]?.id).id)}
                className="hairline flex min-h-[160px] flex-col items-center justify-center gap-2 rounded-xl border border-dashed text-sm text-faint transition-colors duration-[140ms] hover:border-accent/50 hover:text-ink"
              >
                <Plus size={18} />
                Add shot
              </button>
            </div>
          )}
        </div>
      </section>

      {sel && (
        <div className="fixed inset-0 z-30 animate-fade bg-black/40 lg:static lg:z-auto lg:animate-none lg:bg-transparent" onClick={(e) => e.target === e.currentTarget && setSelId(null)}>
          <div key={sel.id} className="hairline ml-auto h-full w-full max-w-sm animate-rise border-l lg:w-[340px]">
            <ShotEditor
              project={p}
              shot={sel}
              index={selIndex}
              onChange={(patch, tag) => c.updateShot(sel.id, patch, tag)}
              onDuplicate={() => setSelId(c.duplicateShot(sel.id))}
              onDelete={() => {
                c.removeShot(sel.id);
                setSelId(null);
              }}
              onClose={() => setSelId(null)}
              onBrowse={setLibTab}
              onSavePreset={lib.savePreset}
            />
          </div>
        </div>
      )}

      {libTab && createPortal(<ResourceLibrary initialTab={libTab} shot={sel} shotIndex={selIndex} shotCount={p.shots.length} lib={lib} onPick={pickResource} onClose={closeLibrary} />, document.body)}
      {playFrom != null && p.shots.length > 0 && createPortal(<Animatic project={p} start={playFrom} onClose={() => setPlayFrom(null)} />, document.body)}
    </div>
  );
}
