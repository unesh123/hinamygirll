import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Download, Loader2, Pause, Play, Wand2, X } from 'lucide-react';
import CodeStage, { type StageEvent, type StageHandle, type StageImage } from '@/components/motion/code/CodeStage';
import { assetFile, getAsset, getStoredOrRemoteAsset } from '@/lib/assetStore';
import type { VideoData } from '@/lib/videoTool';
import { audioBufferToWavBlob, synthesizeProceduralAudio } from '@/motion/audio';
import { brandFonts, imagesFromData, stageBrand } from '@/motion/code/assets';
import { canEncodeMp4, downloadBlob, encodeMp4, fileSlug } from '@/motion/encode';
import { compSize } from '@/motion/model';

const NO_CLIPS: File[] = [];

async function loadAudioSlice(assetId: string, name: string | undefined, offsetSec: number, durationSec: number): Promise<AudioBuffer | null> {
  const rec = await getStoredOrRemoteAsset(assetId, name || 'reference-audio.mp4', 'video/mp4');
  if (!rec) return null;
  const file = assetFile(rec);
  const rawBytes = await file.arrayBuffer();
  const ctx = new AudioContext();
  try {
    const decoded = await ctx.decodeAudioData(rawBytes);
    const sr = decoded.sampleRate;
    const ch = decoded.numberOfChannels;
    const startSample = Math.max(0, Math.min(decoded.length, Math.floor(Math.max(0, offsetSec) * sr)));
    const targetLen = Math.max(1, Math.min(decoded.length - startSample, Math.floor(durationSec * sr)));
    if (targetLen <= 0) return null;
    const out = ctx.createBuffer(ch, targetLen, sr);
    for (let c = 0; c < ch; c++) {
      out.copyToChannel(decoded.getChannelData(c).subarray(startSample, startSample + targetLen), c);
    }
    return out;
  } catch {
    return null;
  } finally {
    await ctx.close().catch(() => undefined);
  }
}

export default function VideoCard({ data, onOpen }: { data: VideoData; onOpen: () => void }) {
  const stage = useRef<StageHandle>(null);
  const audioRefEl = useRef<HTMLAudioElement>(null);
  const [images, setImages] = useState<StageImage[] | null>(null);
  const [clips, setClips] = useState<File[] | null>(null);
  const [audioUrl, setAudioUrl] = useState<string>('');
  const [muted, setMuted] = useState(false);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState<{ progress: number; label: string; cancel: () => void } | null>(null);
  const [saved, setSaved] = useState('');
  const { W, H } = compSize(data.aspect);
  const comp = useMemo(
    () => ({ W, H, fps: data.fps, duration: data.duration, title: data.title, subtitle: data.subtitle, palette: data.palette }),
    [W, H, data.fps, data.duration, data.title, data.subtitle, data.palette],
  );
  const brand = useMemo(() => stageBrand(data.kit), [data.kit]);
  const fonts = useMemo(() => brandFonts(data.kit), [data.kit]);

  useEffect(() => {
    let live = true;
    imagesFromData(data.images).then(
      (list) => live && setImages(list),
      () => live && setImages([]),
    );
    return () => {
      live = false;
    };
  }, [data.images]);

  useEffect(() => {
    const sources = data.edit?.timeline.sources;
    if (!sources?.length) {
      setClips(NO_CLIPS);
      return;
    }
    let live = true;
    Promise.all(
      sources.map(async (src) => {
        const rec = await getAsset(src.assetId);
        return rec ? assetFile(rec) : null;
      }),
    ).then(
      (list) => live && setClips(list.filter((f): f is File => !!f)),
      () => live && setClips(NO_CLIPS),
    );
    return () => {
      live = false;
    };
  }, [data.edit]);

  useEffect(() => {
    const audioRef = data.edit?.timeline.audio;
    const directAssetId = audioRef?.assetId ?? data.audioAssetId;
    let live = true;
    let objUrl = '';
    if (directAssetId) {
      getStoredOrRemoteAsset(directAssetId, data.audioName || 'reference-audio.mp4', 'video/mp4')
        .then((rec) => {
          if (!live || !rec) return;
          objUrl = URL.createObjectURL(assetFile(rec));
          setAudioUrl(objUrl);
        })
        .catch(() => undefined);
    } else if (data.audioPreset && data.audioPreset !== 'none') {
      const proc = synthesizeProceduralAudio(data.duration, data.grid?.bpm ?? 116, data.audioPreset);
      if (proc) {
        objUrl = URL.createObjectURL(audioBufferToWavBlob(proc));
        setAudioUrl(objUrl);
      } else {
        setAudioUrl('');
      }
    } else {
      setAudioUrl('');
    }
    return () => {
      live = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [data.edit, data.audioAssetId, data.audioPreset, data.duration, data.grid?.bpm]);

  useEffect(() => {
    const el = audioRefEl.current;
    if (!el || !audioUrl) return;
    el.muted = muted;
    if (!playing || exporting) {
      el.pause();
      return;
    }
    const offset = data.edit?.timeline.audio?.offset ?? 0;
    const target = offset + time;
    if (el.paused) {
      try {
        el.currentTime = target;
      } catch {
        /* ignore seek before metadata ready */
      }
      void el.play().catch(() => undefined);
    } else if (Math.abs(el.currentTime - target) > 0.65) {
      try {
        el.currentTime = target;
      } catch {
        /* ignore seek before metadata ready */
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [audioUrl, playing, exporting, muted, data.edit]);

  useEffect(() => {
    if (!playing || exporting) return;
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      setTime((t) => (t + (now - last) / 1000) % data.duration);
      last = now;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, exporting, data.duration]);

  const onEvent = (e: StageEvent) => {
    if (e.type === 'error') setError(e.message);
    else if (e.type === 'frozen') setError('The script froze.');
    else if (e.type === 'ok') setError('');
  };

  const exportMp4 = async () => {
    const s = stage.current;
    if (!s) return;
    const ac = new AbortController();
    setPlaying(false);
    setSaved('');
    setExporting({ progress: 0, label: 'Preparing the full-resolution render', cancel: () => ac.abort() });
    s.exportMode(true);
    try {
      const audioRef = data.edit?.timeline.audio;
      const directAssetId = audioRef?.assetId ?? data.audioAssetId;
      let audioBuf: AudioBuffer | null = null;
      if (directAssetId) {
        audioBuf = await loadAudioSlice(directAssetId, data.audioName, audioRef?.offset ?? 0, data.duration);
      }
      if (!audioBuf && data.audioPreset && data.audioPreset !== 'none') {
        audioBuf = synthesizeProceduralAudio(data.duration, data.grid?.bpm ?? 116, data.audioPreset);
      }
      const blob = await encodeMp4({
        width: W,
        height: H,
        fps: data.fps,
        duration: data.duration,
        frame: (t) => s.renderAt(t),
        audio: audioBuf,
        signal: ac.signal,
        onProgress: (progress, label) => setExporting((x) => x && { ...x, progress, label }),
      });
      if (!blob || blob.size < 1024) {
        throw new Error('MP4 export produced an empty file. Retry export.');
      }
      downloadBlob(blob, `hina-${fileSlug(data.title, 'video')}.mp4`);
      setSaved(`Verified & saved ${W}×${H} MP4${audioBuf ? ' · with audio' : ' · silent'} · ${(blob.size / 1e6).toFixed(1)} MB`);
    } catch (e) {
      if (!ac.signal.aborted) setError((e as Error).message);
    } finally {
      s.exportMode(false);
      setExporting(null);
    }
  };

  return (
    <>
      <div className={`relative overflow-hidden rounded-lg bg-black ${data.aspect === '9:16' ? 'mx-auto aspect-[9/16] max-h-[420px]' : data.aspect === '1:1' ? 'mx-auto aspect-square max-h-[420px]' : 'aspect-video'}`}>
        {images && clips ? (
          <CodeStage ref={stage} code={data.code} comp={comp} grid={data.grid ?? null} clips={clips} images={images} brand={brand} fonts={fonts} time={time} playing={playing} onEvent={onEvent} />
        ) : (
          <div className="flex h-full items-center justify-center">
            <Loader2 size={16} className="animate-spin text-faint" />
          </div>
        )}
        {exporting && (
          <div className="absolute inset-x-3 bottom-3 flex animate-rise items-center gap-3 rounded-lg bg-raised/95 px-3 py-2.5 shadow-xl backdrop-blur">
            <Loader2 size={13} className="animate-spin text-accent" />
            <div className="min-w-0 flex-1">
              <div className="mb-1 flex gap-2 text-[11.5px] text-ink">
                <span className="min-w-0 flex-1 truncate">{exporting.label}</span>
                <span className="font-mono text-faint">{Math.round(exporting.progress * 100)}%</span>
              </div>
              <div className="h-1 overflow-hidden rounded-full bg-line/10">
                <div className="h-full bg-accent transition-[width] duration-100" style={{ width: `${exporting.progress * 100}%` }} />
              </div>
            </div>
            <button className="text-faint transition-colors hover:text-err" onClick={exporting.cancel} aria-label="Cancel export">
              <X size={13} />
            </button>
          </div>
        )}
      </div>

      <div className="mt-2 flex items-center gap-2">
        {audioUrl && <audio ref={audioRefEl} src={audioUrl} preload="auto" />}
        <button
          onClick={() => setPlaying((p) => !p)}
          disabled={!!exporting}
          className="hairline flex h-7 w-7 items-center justify-center rounded-md border text-ink transition-colors duration-[120ms] hover:border-accent/60"
          aria-label={playing ? 'Pause' : 'Play'}
        >
          {playing ? <Pause size={12} /> : <Play size={12} />}
        </button>
        <div className="h-1 flex-1 overflow-hidden rounded-full bg-line/10">
          <div className="h-full bg-accent/70" style={{ width: `${(time / data.duration) * 100}%` }} />
        </div>
        <span className="font-mono text-micro text-faint">
          {data.duration}s · {data.aspect}
        </span>
        {(audioUrl || data.audioName) && (
          <button
            onClick={() => setMuted((m) => !m)}
            title={data.audioName ? `Locked song: ${data.audioName}` : 'Toggle audio'}
            className="hairline max-w-[140px] truncate rounded-md border px-1.5 py-0.5 font-mono text-[10px] text-dim transition-colors hover:border-accent/60 hover:text-ink"
            aria-label={muted ? 'Unmute audio' : 'Mute audio'}
          >
            {muted ? 'muted' : data.audioName ? `♪ ${data.audioName}` : 'sound'}
          </button>
        )}
        <span className="flex gap-1">
          {[data.palette.bg, data.palette.ink, data.palette.accent].map((c) => (
            <span key={c} className="h-3 w-3 rounded-full border border-line/20" style={{ background: c }} />
          ))}
        </span>
      </div>

      {data.summary && <p className="mt-2 text-[12.5px] leading-[1.5] text-dim">{data.summary}</p>}
      {error && !exporting && (
        <p className="mt-2 flex gap-1.5 text-[12px] leading-[1.5] text-err">
          <AlertTriangle size={12} className="mt-0.5 shrink-0" /> {error}
        </p>
      )}
      {saved && <p className="mt-2 text-[12px] text-ok">{saved}</p>}

      <div className="mt-3 grid grid-cols-2 gap-2">
        {canEncodeMp4() ? (
          <button
            onClick={() => void exportMp4()}
            disabled={!!exporting || !images || !clips || !!error}
            className="btn-primary justify-center !py-2 text-[13px]"
          >
            <Download size={13} /> Download MP4
          </button>
        ) : (
          <span className="flex items-center justify-center rounded-lg bg-line/[0.06] px-3 py-2 text-center text-[11.5px] text-faint">MP4 needs Chrome, Edge or Safari</span>
        )}
        <button
          onClick={onOpen}
          className="hairline inline-flex items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[13px] text-ink transition-colors duration-[120ms] hover:border-accent/60 hover:bg-accent/[0.06]"
        >
          <Wand2 size={13} className="text-accent" /> Edit in Motion
        </button>
      </div>
    </>
  );
}
