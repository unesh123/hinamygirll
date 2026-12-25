import { useCallback, useEffect, useRef, useState } from 'react';
import { Code2, Crosshair, Download, Layers, Loader2, Redo2, Sparkles, Undo2, X } from 'lucide-react';
import CodeMode from '@/components/motion/code/CodeMode';
import PresetLibrary from '@/components/motion/PresetLibrary';
import Mp4Export from '@/components/motion/Mp4Export';
import PropertiesPanel from '@/components/motion/PropertiesPanel';
import Timeline, { type Selection } from '@/components/motion/Timeline';
import Viewport from '@/components/motion/Viewport';
import { useHistory } from '@/hooks/useHistory';
import { directMotion, pickVisionModel, type ProviderStatus } from '@/lib/agent';
import { isVideoData, type VideoData } from '@/lib/videoTool';
import { load, save } from '@/lib/storage';
import { analyzeAudio, syncAudioWithBackend, type AudioAnalysis } from '@/motion/audio';
import { remotionPlanToComp } from '@/motion/bridge';
import type { Bezier } from '@/motion/math';
import { applyPreset, applySpec, ASPECTS, compSize, defaultComp, evaluate, FPS_OPTIONS, keyId, PRESET_BRIEF, PRESETS, type Aspect, type Comp, type LayerId, type Track } from '@/motion/model';
import { renderFrame, type RenderCache } from '@/motion/render';

const KEY = 'hina.motion.comp';
const DEFAULT_EASE: Bezier = [0.25, 0.1, 0.25, 1];

const mapTrack = (layer: LayerId, prop: string, fn: (t: Track) => Track) => (c: Comp): Comp => ({
  ...c,
  layers: c.layers.map((l) => (l.id !== layer ? l : { ...l, props: { ...l.props, [prop]: fn(l.props[prop]) } })),
});
const sorted = (t: Track): Track => ({ ...t, keys: [...t.keys].sort((a, b) => a.t - b.t) });

interface Props {
  provider: ProviderStatus;
  model: string;
  incoming?: { title: string; spec?: unknown; n: number };
  backendUrl: string;
  backendOnline?: boolean;
  onConnectBackend: () => void;
}

const DURATIONS = [5, 10, 15, 20, 30, 45, 60];
const selectCls = 'hairline rounded-md border bg-bg px-1.5 py-1 font-mono text-[11px] text-ink outline-none transition-colors duration-[120ms] hover:border-accent/40 focus:border-accent/60';

export default function MotionStudio({ provider, model, incoming, backendUrl, backendOnline, onConnectBackend }: Props) {
  const h = useHistory<Comp>(() => {
    const saved = load<Comp | null>(KEY, null);
    return saved?.layers?.length === 3 && PRESETS.some((p) => p.id === saved.preset) ? saved : defaultComp();
  });
  const comp = h.value;
  const { commit } = h;
  const [time, setTimeRaw] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [loop, setLoop] = useState(true);
  const [safe, setSafe] = useState(false);
  const [sel, setSel] = useState<Selection>({ layer: 'title' });
  const [audio, setAudio] = useState<AudioAnalysis | null>(null);
  const [songFile, setSongFile] = useState<File | null>(null);
  const [audioError, setAudioError] = useState('');
  const [exporting, setExporting] = useState<{ progress: number; cancel: () => void } | null>(null);
  const [exportError, setExportError] = useState('');
  const [direction, setDirection] = useState('');
  const [directing, setDirecting] = useState(false);
  const [directNote, setDirectNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [handoff, setHandoff] = useState<{ video: VideoData; n: number } | null>(null);
  const [mode, setMode] = useState<'presets' | 'code'>(() => load<'presets' | 'code'>('hina.motion.mode', 'code'));
  const timeRef = useRef(0);
  const audioCtx = useRef<AudioContext | null>(null);
  const source = useRef<AudioBufferSourceNode | null>(null);

  const setTime = useCallback((t: number) => {
    timeRef.current = t;
    setTimeRaw(t);
  }, []);

  useEffect(() => save('hina.motion.mode', mode), [mode]);

  useEffect(() => {
    const id = setTimeout(() => save(KEY, comp), 300);
    return () => clearTimeout(id);
  }, [comp]);

  useEffect(() => {
    if (incoming && load<number>('hina.motion.consumed', 0) !== incoming.n) {
      save('hina.motion.consumed', incoming.n);
      const video = (incoming.spec as { video?: unknown } | undefined)?.video;
      if (isVideoData(video)) {
        commit((c) => ({ ...c, title: video.title, subtitle: video.subtitle, aspect: video.aspect, duration: video.duration, fps: video.fps, palette: video.palette }));
        setHandoff({ video, n: incoming.n });
        setMode('code');
      } else {
        commit((c) => (incoming.spec ? applySpec(c, incoming.spec).comp : { ...c, title: incoming.title.slice(0, 60) }));
      }
      setTime(0);
      setPlaying(true);
    }
  }, [incoming, commit, setTime]);

  const stopAudio = () => {
    try {
      source.current?.stop();
    } catch {
      /* already stopped */
    }
    source.current = null;
  };
  const startAudio = useCallback(
    (at: number) => {
      stopAudio();
      if (!audio || !audioCtx.current || at >= audio.buffer.duration) return;
      const s = audioCtx.current.createBufferSource();
      s.buffer = audio.buffer;
      s.connect(audioCtx.current.destination);
      s.start(0, at);
      source.current = s;
    },
    [audio],
  );

  useEffect(() => {
    if (!playing) {
      stopAudio();
      return;
    }
    void audioCtx.current?.resume();
    startAudio(timeRef.current >= comp.duration ? 0 : timeRef.current);
    let raf = 0;
    let last = performance.now();
    if (timeRef.current >= comp.duration) setTime(0);
    const tick = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      let t = timeRef.current + dt;
      if (t >= comp.duration) {
        if (loop) {
          t = 0;
          startAudio(0);
        } else {
          setTime(comp.duration);
          setPlaying(false);
          return;
        }
      }
      setTime(t);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, loop, comp.duration, setTime, startAudio]);

  const seek = useCallback(
    (t: number) => {
      setPlaying(false);
      setTime(Math.max(0, Math.min(comp.duration, t)));
    },
    [comp.duration, setTime],
  );

  const halfFrame = 0.5 / comp.fps;
  const setProp = (layer: LayerId, prop: string, v: number) =>
    commit(
      mapTrack(layer, prop, (tr) => {
        if (!tr.keys.length) return { ...tr, value: v };
        const at = tr.keys.findIndex((k) => Math.abs(k.t - time) < halfFrame);
        if (at >= 0) return { ...tr, keys: tr.keys.map((k, i) => (i === at ? { ...k, v } : k)) };
        return sorted({ ...tr, keys: [...tr.keys, { id: keyId(), t: time, v, ease: DEFAULT_EASE }] });
      }),
      `prop-${layer}-${prop}-${time.toFixed(3)}`,
    );

  const addKeyAt = (layer: LayerId, prop: string, t: number) =>
    commit(mapTrack(layer, prop, (tr) => (tr.keys.some((k) => Math.abs(k.t - t) < halfFrame) ? tr : sorted({ ...tr, keys: [...tr.keys, { id: keyId(), t, v: evaluate(tr, t), ease: DEFAULT_EASE }] }))));

  const toggleKey = (layer: LayerId, prop: string) => {
    const tr = comp.layers.find((l) => l.id === layer)!.props[prop];
    const existing = tr.keys.find((k) => Math.abs(k.t - time) < halfFrame);
    if (existing) deleteKey(layer, prop, existing.id);
    else {
      addKeyAt(layer, prop, time);
      setSel({ layer, prop });
    }
  };

  const deleteKey = (layer: LayerId, prop: string, id: string) => {
    commit(
      mapTrack(layer, prop, (tr) => {
        const k = tr.keys.find((x) => x.id === id);
        const keys = tr.keys.filter((x) => x.id !== id);
        return { value: keys.length ? tr.value : (k?.v ?? tr.value), keys };
      }),
    );
    setSel((s) => ({ ...s, keyId: undefined }));
  };

  const moveKey = (layer: LayerId, prop: string, id: string, t: number) =>
    commit(mapTrack(layer, prop, (tr) => sorted({ ...tr, keys: tr.keys.map((k) => (k.id === id ? { ...k, t } : k)) })), `move-${id}`);

  const setKey = (layer: LayerId, prop: string, id: string, patch: { t?: number; v?: number }) =>
    commit(
      mapTrack(layer, prop, (tr) => sorted({ ...tr, keys: tr.keys.map((k) => (k.id === id ? { ...k, ...patch, t: Math.max(0, Math.min(comp.duration, patch.t ?? k.t)) } : k)) })),
      `key-${id}`,
    );

  const setEase = (layer: LayerId, prop: string, id: string, ease: Bezier, tag?: string) =>
    commit(mapTrack(layer, prop, (tr) => ({ ...tr, keys: tr.keys.map((k) => (k.id === id ? { ...k, ease } : k)) })), tag && `${tag}-${id}`);

  const update = (fn: (c: Comp) => Comp, tag?: string) => commit(fn, tag);

  const onAudio = async (file: File): Promise<boolean> => {
    setAudioError('');
    try {
      audioCtx.current ??= new AudioContext();
      const local = await analyzeAudio(file, audioCtx.current);
      setAudio(local);
      setSongFile(file);
      if (backendOnline || backendUrl) {
        try {
          const synced = await syncAudioWithBackend(file, local);
          setAudio(synced);
          if (synced.bpm && Number.isFinite(synced.bpm)) {
            commit((c) => ({ ...c, params: { ...c.params, bpm: Math.round(synced.bpm!) } }), 'audio-bpm');
          }
        } catch (err) {
          setAudioError((err as Error).message || 'Local waveform ready; backend librosa sync failed.');
        }
      }
      return true;
    } catch {
      setAudioError('Could not decode that file');
      return false;
    }
  };

  const runDirection = async () => {
    if (!direction.trim()) return;
    setDirecting(true);
    setDirectNote(null);
    try {
      const { W, H } = compSize(comp.aspect);
      const rawPlan = await directMotion(
        direction,
        {
          title: comp.title,
          aspect: comp.aspect,
          width: W,
          height: H,
          durationSeconds: comp.duration,
          fps: comp.fps,
          musicAssetId: audio?.assetId,
        },
        model,
        PRESET_BRIEF,
      );
      const { comp: next, notes } = remotionPlanToComp(comp, rawPlan);
      commit(() => next);
      setTime(0);
      setPlaying(true);
      setDirectNote({ ok: true, text: notes || 'Direction applied. Undo to revert.' });
    } catch (e) {
      setDirectNote({ ok: false, text: (e as Error).message });
    } finally {
      setDirecting(false);
    }
  };

  const exportVideo = () => {
    setExportError('');
    setPlaying(false);
    const { W, H } = compSize(comp.aspect);
    const scale = 1280 / Math.max(W, H);
    const c = document.createElement('canvas');
    c.width = Math.round(W * scale);
    c.height = Math.round(H * scale);
    const ctx = c.getContext('2d')!;
    const stream = c.captureStream(comp.fps);
    let audioSrc: AudioBufferSourceNode | null = null;
    if (audio && audioCtx.current) {
      const dest = audioCtx.current.createMediaStreamDestination();
      audioSrc = audioCtx.current.createBufferSource();
      audioSrc.buffer = audio.buffer;
      audioSrc.connect(dest);
      dest.stream.getAudioTracks().forEach((t) => stream.addTrack(t));
    }
    const mime = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find((m) => MediaRecorder.isTypeSupported(m));
    if (!mime) {
      setExportError('This browser cannot record video. Try Chrome, Edge or Firefox.');
      return;
    }
    const rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 12_000_000 });
    const chunks: Blob[] = [];
    let cancelled = false;
    let raf = 0;
    const cache: RenderCache = {};
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => {
      cancelAnimationFrame(raf);
      try {
        audioSrc?.stop();
      } catch {
        /* not started */
      }
      setExporting(null);
      if (cancelled) return;
      const url = URL.createObjectURL(new Blob(chunks, { type: 'video/webm' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `hina-${(comp.title || 'composition').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.webm`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    };
    renderFrame(ctx, comp, 0, cache);
    rec.start(250);
    void audioCtx.current?.resume();
    audioSrc?.start();
    const start = performance.now();
    const step = (now: number) => {
      const t = (now - start) / 1000;
      if (t >= comp.duration) {
        renderFrame(ctx, comp, comp.duration, cache);
        rec.stop();
        return;
      }
      renderFrame(ctx, comp, t, cache);
      setExporting((e) => e && { ...e, progress: t / comp.duration });
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    setExporting({
      progress: 0,
      cancel: () => {
        cancelled = true;
        rec.stop();
      },
    });
  };

  const stateRef = useRef({ sel, time, comp });
  stateRef.current = { sel, time, comp };
  const actions = useRef({ toggleKey, deleteKey, seek });
  actions.current = { toggleKey, deleteKey, seek };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (e.target as HTMLElement).isContentEditable) return;
      const { sel: s, time: t, comp: c } = stateRef.current;
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) h.redo();
        else h.undo();
      } else if (mod && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        h.redo();
      } else if (e.key === ' ' && !mod) {
        e.preventDefault();
        setPlaying((p) => !p);
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        const n = (e.shiftKey ? 10 : 1) / c.fps;
        actions.current.seek(Math.round((t + (e.key === 'ArrowLeft' ? -n : n)) * c.fps) / c.fps);
      } else if (e.key === 'Home') actions.current.seek(0);
      else if (e.key === 'End') actions.current.seek(c.duration);
      else if (e.key.toLowerCase() === 'k' && s.prop && !mod) actions.current.toggleKey(s.layer, s.prop);
      else if ((e.key === 'Delete' || e.key === 'Backspace') && s.keyId && s.prop) actions.current.deleteKey(s.layer, s.prop, s.keyId);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [h.undo, h.redo]); // eslint-disable-line react-hooks/exhaustive-deps

  const aiReady = provider.state === 'connected';
  const reviewModel = pickVisionModel(provider, model);

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto lg:overflow-hidden">
      <div className="hairline flex items-center gap-3 border-b px-3 py-1.5">
        <div className="flex rounded-lg bg-line/5 p-0.5" role="tablist" aria-label="Motion mode">
          {(
            [
              ['code', 'Code', Code2, 'HINA writes custom animation code with audio beats & reference video sync'],
              ['presets', 'Presets (Fast mode)', Layers, 'Fast mode: 16 procedural engines with sliders and keyframe timeline'],
            ] as const
          ).map(([id, label, Icon, tip]) => (
            <button
              key={id}
              role="tab"
              aria-selected={mode === id}
              onClick={() => setMode(id)}
              title={tip}
              className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors duration-[120ms] ${mode === id ? 'bg-surface text-ink shadow-sm' : 'text-faint hover:text-dim'}`}
            >
              <Icon size={13} /> {label}
            </button>
          ))}
        </div>
        <span className="hidden font-mono text-[11px] text-faint sm:inline">
          {mode === 'code' ? 'Custom render(k, t, s) scripts · 3–60s · beat cuts · reference video · verified MP4 export' : 'Fast mode · 16 procedural motion engines'}
        </span>
      </div>

      {mode === 'code' ? (
        <CodeMode
          comp={comp}
          update={update}
          time={time}
          playing={playing}
          setPlaying={setPlaying}
          audio={audio}
          songFile={songFile}
          audioCtx={audioCtx}
          onSound={onAudio}
          model={model}
          reviewModel={reviewModel}
          aiReady={aiReady}
          backendOnline={Boolean(backendOnline || backendUrl)}
          incoming={handoff}
        />
      ) : (
        <div className="flex shrink-0 flex-col lg:min-h-0 lg:flex-1 lg:flex-row">
        <aside className="hairline order-2 flex shrink-0 flex-col border-t lg:order-1 lg:w-64 lg:border-r lg:border-t-0" aria-label="Motion primitives">
          <div className="scroll-thin p-3 lg:min-h-0 lg:flex-1 lg:overflow-y-auto">
            <div className="mb-3">
              <p className="label-mono mb-1.5">Direct with words</p>
              <textarea
                value={direction}
                onChange={(e) => setDirection(e.target.value)}
                rows={3}
                placeholder="e.g. Neon title that shatters into embers, slow and moody"
                className="hairline w-full resize-none rounded-lg border bg-bg px-2.5 py-2 text-xs text-ink outline-none transition-colors duration-[120ms] placeholder:text-faint focus:border-accent/60"
                aria-label="Describe a motion"
              />
              <button onClick={runDirection} disabled={!aiReady || directing || !direction.trim()} className="btn-primary mt-1.5 w-full justify-center text-xs" title={aiReady ? '' : 'Connect an AI provider to use this'}>
                {directing ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}
                {directing ? 'Directing…' : 'Direct motion'}
              </button>
              {!aiReady && <p className="mt-1.5 text-[11px] text-faint">Needs a connected AI provider. Everything else here works offline.</p>}
              {directNote && <p className={`mt-1.5 animate-fade text-[11px] ${directNote.ok ? 'text-dim' : 'text-err'}`}>{directNote.text}</p>}
            </div>
            <p className="label-mono mb-1.5 mt-4">Procedural primitives</p>
            <PresetLibrary
              comp={comp}
              onApply={(id) => {
                commit((c) => applyPreset(c, id));
                setSel({ layer: 'title' });
                setTime(0);
                setPlaying(true);
              }}
            />
          </div>
        </aside>

        <section className="order-1 flex h-[400px] shrink-0 min-w-0 flex-col sm:h-[460px] lg:order-2 lg:h-auto lg:min-h-[320px] lg:flex-1" aria-label="Composition viewport">
          <div className="hairline flex items-center gap-1 border-b px-3 py-1.5">
            <span className="mr-2 truncate font-display text-sm font-medium tracking-tight">{comp.title || 'Untitled'}</span>
            <div className="hidden items-center gap-1 sm:flex">
              <select className={selectCls} value={comp.aspect} onChange={(e) => update((c) => ({ ...c, aspect: e.target.value as Aspect }))} aria-label="Aspect ratio">
                {ASPECTS.map((a) => (
                  <option key={a} value={a}>
                    {a} · {compSize(a).W}×{compSize(a).H}
                  </option>
                ))}
              </select>
              <select className={selectCls} value={comp.fps} onChange={(e) => update((c) => ({ ...c, fps: Number(e.target.value) }))} aria-label="Frame rate">
                {FPS_OPTIONS.map((f) => (
                  <option key={f} value={f}>
                    {f} fps
                  </option>
                ))}
              </select>
              <select
                className={selectCls}
                value={DURATIONS.includes(comp.duration) ? comp.duration : ''}
                onChange={(e) => {
                  const d = Number(e.target.value);
                  update((c) => ({ ...c, duration: d }));
                  if (timeRef.current > d) setTime(0);
                }}
                aria-label="Duration"
              >
                {!DURATIONS.includes(comp.duration) && <option value="">{comp.duration.toFixed(1)}s</option>}
                {DURATIONS.map((d) => (
                  <option key={d} value={d}>
                    {d}s
                  </option>
                ))}
              </select>
            </div>
            <div className="ml-auto flex items-center gap-0.5">
              <button className="btn-ghost !p-1.5" onClick={h.undo} disabled={!h.canUndo} aria-label="Undo" title="Undo (⌘Z)">
                <Undo2 size={14} />
              </button>
              <button className="btn-ghost !p-1.5" onClick={h.redo} disabled={!h.canRedo} aria-label="Redo" title="Redo (⌘⇧Z)">
                <Redo2 size={14} />
              </button>
              <button className={`btn-ghost !p-1.5 ${safe ? '!text-accent' : ''}`} onClick={() => setSafe((s) => !s)} aria-pressed={safe} aria-label="Safe-area guides" title="Safe-area guides">
                <Crosshair size={14} />
              </button>
              <button
                className="btn-ghost ml-1 shrink-0 whitespace-nowrap !py-1 text-xs"
                onClick={exportVideo}
                disabled={!!exporting}
                title="Records a WebM in your browser at up to 1280px, in real time. Use Export MP4 for a frame-exact full-resolution file."
              >
                <Download size={13} />
                <span className="hidden sm:inline">Quick preview (WebM)</span>
                <span className="sm:hidden">Preview</span>
              </button>
              <Mp4Export
                comp={comp}
                audio={audio?.buffer ?? null}
                backendUrl={backendUrl}
                backendOnline={backendOnline}
                musicAssetId={audio?.assetId}
                energy={
                  audio?.peaks?.length
                    ? Array.from(audio.peaks).filter((_, idx, arr) => idx % Math.max(1, Math.ceil(arr.length / 64)) === 0)
                    : undefined
                }
                onConnect={onConnectBackend}
              />
            </div>
          </div>
          <div className="relative min-h-0 flex-1 bg-[radial-gradient(circle_at_50%_40%,rgb(var(--line)/0.04),transparent_70%)] p-4 sm:p-6">
            <Viewport comp={comp} time={time} safe={safe} />
            {exporting && (
              <div className="absolute inset-x-6 bottom-6 flex animate-rise items-center gap-3 rounded-lg bg-raised/95 px-4 py-3 shadow-xl backdrop-blur">
                <Loader2 size={14} className="animate-spin text-accent" />
                <div className="flex-1">
                  <div className="mb-1 text-xs text-ink">Quick preview · recording in real time · {Math.round(exporting.progress * 100)}%</div>
                  <div className="h-1 overflow-hidden rounded-full bg-line/10">
                    <div className="h-full bg-accent transition-[width] duration-100" style={{ width: `${exporting.progress * 100}%` }} />
                  </div>
                </div>
                <button className="btn-ghost !p-1" onClick={exporting.cancel} aria-label="Cancel export">
                  <X size={14} />
                </button>
              </div>
            )}
            {exportError && <div className="absolute inset-x-6 bottom-6 rounded-lg border border-err/30 bg-err/10 px-4 py-2 text-xs text-err">{exportError}</div>}
          </div>
        </section>

        <div className="hairline order-3 h-[520px] shrink-0 border-t lg:h-auto lg:w-[300px] lg:border-l lg:border-t-0">
          <PropertiesPanel
            comp={comp}
            time={time}
            sel={sel}
            setSel={setSel}
            setProp={setProp}
            onToggleKey={toggleKey}
            setEase={setEase}
            setKey={setKey}
            deleteKey={deleteKey}
            setBlend={(b) => commit((c) => ({ ...c, layers: c.layers.map((l) => (l.id === 'title' ? { ...l, blend: b } : l)) }))}
            update={update}
          />
        </div>
      </div>
      )}

      <div className="hairline h-[300px] shrink-0 overflow-x-auto border-t lg:h-[260px]">
        <Timeline
          comp={comp}
          time={time}
          setTime={seek}
          playing={playing}
          togglePlay={() => setPlaying((p) => !p)}
          loop={loop}
          setLoop={setLoop}
          sel={sel}
          setSel={setSel}
          onToggleKey={toggleKey}
          onAddKey={addKeyAt}
          onMoveKey={moveKey}
          onToggleVisible={(id) => commit((c) => ({ ...c, layers: c.layers.map((l) => (l.id === id ? { ...l, visible: !l.visible } : l)) }))}
          onDuration={(d) => update((c) => ({ ...c, duration: d }), 'duration')}
          audio={audio}
          audioError={audioError}
          onAudio={onAudio}
          onAudioClear={() => {
            stopAudio();
            setAudio(null);
            setSongFile(null);
          }}
        />
      </div>
    </div>
  );
}
