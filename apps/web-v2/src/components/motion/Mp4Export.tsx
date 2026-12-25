import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Film, Loader2, Server, X } from 'lucide-react';
import { getRenderJobStatus, renderMp4, type RenderProgressInfo, type RenderReceipt } from '@/lib/backend';
import { load, save } from '@/lib/storage';
import { compToRemotionSpec } from '@/motion/bridge';
import { canEncodeMp4, downloadBlob, encodeMp4, fileSlug } from '@/motion/encode';
import { compSize, type Comp } from '@/motion/model';
import { renderFrame, type RenderCache } from '@/motion/render';

const JOB_KEY = 'hina.motion.exportJobId';

const safeHref = (u: string | null) => {
  if (!u) return null;
  try {
    const base = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
    const p = new URL(u, base);
    return p.protocol === 'https:' || p.protocol === 'http:' ? p.href : null;
  } catch {
    return null;
  }
};

const LABELS: Record<string, string> = {
  width: 'Width',
  height: 'Height',
  fps: 'Frame rate',
  r_frame_rate: 'Frame rate',
  duration: 'Duration',
  duration_s: 'Duration (s)',
  duration_sec: 'Duration (s)',
  durationSeconds: 'Duration (s)',
  duration_seconds: 'Duration (s)',
  codec: 'Video codec',
  codec_name: 'Video codec',
  video_codec: 'Video codec',
  audio_codec: 'Audio codec',
  audioCodec: 'Audio codec',
  bit_rate: 'Bitrate',
  bitrate: 'Bitrate',
  loudness_lufs: 'Loudness (LUFS)',
  lufs: 'Loudness (LUFS)',
  size: 'File size',
  size_bytes: 'File size (B)',
  fileSizeBytes: 'File size (B)',
  file_size_bytes: 'File size (B)',
  pix_fmt: 'Pixel format',
  pixelFormat: 'Pixel format',
  frames: 'Frames',
  frame_count: 'Frames',
  nb_frames: 'Frames',
  bpm: 'BPM',
  beats_count: 'Beats',
  render_seconds: 'Render time (s)',
  ffprobe_verified: 'Verified',
};

type Job =
  | ({ state: 'rendering' } & RenderProgressInfo)
  | { state: 'done'; receipt: RenderReceipt }
  | { state: 'saved'; size: number }
  | { state: 'error'; message: string };

interface Mp4ExportProps {
  comp: Comp;
  audio?: AudioBuffer | null;
  backendUrl: string;
  backendOnline?: boolean;
  musicAssetId?: string;
  energy?: number[];
  onConnect: () => void;
}

export default function Mp4Export({ comp, audio = null, backendUrl, backendOnline, musicAssetId, energy, onConnect }: Mp4ExportProps) {
  const [job, setJob] = useState<Job | null>(null);
  const ctrl = useRef<AbortController | null>(null);
  const resumedRef = useRef(false);
  const { W, H } = compSize(comp.aspect);
  const canExport = Boolean(backendOnline || backendUrl);
  const inBrowser = !canExport && canEncodeMp4();

  const runJob = async (resumeJobId?: string) => {
    const ac = new AbortController();
    ctrl.current = ac;
    setJob({ state: 'rendering', progress: 0, jobId: resumeJobId });
    try {
      const spec = compToRemotionSpec(comp, {
        width: W,
        height: H,
        fps: comp.fps,
        duration: comp.duration,
        energy,
      });
      const receipt = await renderMp4(
        backendUrl,
        spec,
        (info) => setJob({ state: 'rendering', ...info }),
        ac.signal,
        {
          resumeJobId,
          musicAssetId,
          onJobId: (jid) => save(JOB_KEY, jid),
        },
      );
      save(JOB_KEY, '');
      setJob({ state: 'done', receipt });
    } catch (e) {
      if (ac.signal.aborted) {
        save(JOB_KEY, '');
        setJob(null);
      } else {
        save(JOB_KEY, '');
        setJob({ state: 'error', message: (e as Error).message });
      }
    }
  };

  useEffect(() => {
    if (!canExport || resumedRef.current) return;
    resumedRef.current = true;
    const savedId = load<string>(JOB_KEY, '').trim();
    if (!savedId) return;
    void getRenderJobStatus(backendUrl, savedId)
      .then((status) => {
        if (!status || status.status === 'failed' || status.status === 'cancelled') {
          save(JOB_KEY, '');
          return;
        }
        if (status.status === 'queued' || status.status === 'running' || status.status === 'completed' || status.status === 'succeeded') {
          void runJob(savedId);
        }
      })
      .catch(() => {});
  }, [canExport, backendUrl]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = async () => {
    if (!canExport && !inBrowser) {
      onConnect();
      return;
    }
    if (inBrowser) {
      const ac = new AbortController();
      ctrl.current = ac;
      setJob({ state: 'rendering', progress: 0 });
      try {
        const canvas = document.createElement('canvas');
        canvas.width = W;
        canvas.height = H;
        const ctx = canvas.getContext('2d')!;
        const cache: RenderCache = {};
        const blob = await encodeMp4({
          width: W,
          height: H,
          fps: comp.fps,
          duration: comp.duration,
          audio,
          signal: ac.signal,
          frame: async (t) => {
            renderFrame(ctx, comp, t, cache);
            return canvas;
          },
          onProgress: (progress, stage) => setJob({ state: 'rendering', progress, stage }),
        });
        downloadBlob(blob, `hina-${fileSlug(comp.title, 'motion')}.mp4`);
        setJob({ state: 'saved', size: blob.size });
      } catch (e) {
        if (ac.signal.aborted) setJob(null);
        else setJob({ state: 'error', message: (e as Error).message });
      }
      return;
    }
    await runJob();
  };

  const href = job?.state === 'done' ? safeHref(job.receipt.url) : null;

  return (
    <>
      <button
        onClick={start}
        disabled={job?.state === 'rendering'}
        className={`ml-1 inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 py-1 text-xs transition-colors duration-[120ms] disabled:opacity-50 ${canExport || inBrowser ? 'border-accent/40 text-ink hover:bg-accent/10' : 'hairline text-faint hover:text-ink'}`}
        title={canExport ? `Frame-exact ${W}×${H} MP4 at ${comp.fps}fps on your HINA backend` : inBrowser ? `Frame-exact ${W}×${H} MP4 at ${comp.fps}fps, rendered in your browser` : 'Backend not connected: click to connect your HINA render server'}
      >
        {canExport || inBrowser ? <Film size={13} /> : <Server size={13} />}
        <span className="hidden md:inline">Export MP4</span>
        {!canExport && !inBrowser && <span className="hidden h-1.5 w-1.5 rounded-full bg-warn md:inline-block" aria-label="Backend not connected" />}
      </button>

      {job && (
        <div className="fixed bottom-4 right-4 z-40 w-[min(360px,calc(100vw-2rem))] animate-rise rounded-xl border border-line/10 bg-raised/95 p-4 shadow-2xl backdrop-blur" role="status">
          <div className="flex items-start gap-2.5">
            {job.state === 'rendering' ? (
              <Loader2 size={15} className="mt-0.5 animate-spin text-accent" />
            ) : job.state === 'done' || job.state === 'saved' ? (
              <CheckCircle2 size={15} className="mt-0.5 text-ok" />
            ) : (
              <X size={15} className="mt-0.5 text-err" />
            )}
            <div className="min-w-0 flex-1">
              <div className="text-[13px] font-medium text-ink">
                {job.state === 'rendering' ? `Rendering MP4 · ${Math.round(job.progress * 100)}%` : job.state === 'done' ? 'MP4 rendered' : job.state === 'saved' ? 'MP4 saved to your downloads' : 'Render failed'}
              </div>
              {job.state === 'rendering' && (
                <>
                  <div className="mt-2 h-1 overflow-hidden rounded-full bg-line/10">
                    <div className="h-full bg-accent transition-[width] duration-200" style={{ width: `${Math.min(100, Math.max(0, job.progress * 100))}%` }} />
                  </div>
                  <div className="mt-1.5 font-mono text-[10px] text-faint">
                    {job.frame != null && job.totalFrames
                      ? `${job.stage ?? 'rendering'} · frame ${job.frame}/${job.totalFrames} · ${job.fps ?? comp.fps}fps${job.etaSec != null ? ` · ETA ${Math.ceil(job.etaSec)}s` : ''}`
                      : job.stage ?? `${W}×${H} · ${comp.fps}fps · ${comp.duration}s`}
                  </div>
                </>
              )}
              {job.state === 'saved' && (
                <p className="mt-1 font-mono text-[11px] text-dim">
                  {W}×${H} · {comp.fps}fps · {comp.duration}s · {(job.size / 1e6).toFixed(1)} MB
                </p>
              )}
              {job.state === 'error' && <p className="mt-1 text-xs leading-[1.5] text-err">{job.message}</p>}
              {job.state === 'done' && (
                <>
                  {href && (
                    <video
                      src={href}
                      controls
                      playsInline
                      preload="metadata"
                      className="mt-2.5 max-h-44 w-full rounded-md border border-line/10 bg-bg"
                    />
                  )}
                  <div className="label-mono mt-3">ffprobe receipt</div>
                  {Object.keys(job.receipt.probe).length ? (
                    <dl className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px]">
                      {Object.entries(job.receipt.probe).slice(0, 12).map(([k, v]) => (
                        <div key={k} className="contents">
                          <dt className="truncate text-faint">{LABELS[k] ?? k}</dt>
                          <dd className="truncate text-right text-ink">{String(v)}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <p className="mt-1 text-xs text-dim">The backend didn't send a receipt for this render.</p>
                  )}
                  {href && (
                    <a href={href} target="_blank" rel="noopener noreferrer" download className="btn-primary mt-3 inline-flex text-xs">
                      Download MP4
                    </a>
                  )}
                </>
              )}
            </div>
            <button
              onClick={() => {
                if (job.state === 'rendering') ctrl.current?.abort();
                else setJob(null);
              }}
              className="btn-ghost !p-1"
              aria-label={job.state === 'rendering' ? 'Cancel render' : 'Close'}
            >
              <X size={13} />
            </button>
          </div>
        </div>
      )}
    </>
  );
}
