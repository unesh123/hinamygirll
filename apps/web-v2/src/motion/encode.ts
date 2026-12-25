import { ArrayBufferTarget, Muxer } from 'mp4-muxer';

export interface EncodeJob {
  width: number;
  height: number;
  fps: number;
  duration: number;
  frame: (t: number) => Promise<CanvasImageSource>;
  audio?: AudioBuffer | null;
  onProgress?: (p: number, stage: string) => void;
  signal?: AbortSignal;
}

const AVC = ['avc1.640034', 'avc1.640033', 'avc1.640032', 'avc1.640028', 'avc1.4d0034', 'avc1.4d0028', 'avc1.42e034', 'avc1.42e028'];

const even = (n: number) => Math.max(2, Math.round(n / 2) * 2);

export function canEncodeMp4() {
  return typeof VideoEncoder !== 'undefined' && typeof VideoFrame !== 'undefined';
}

async function pickVideo(width: number, height: number, fps: number) {
  const bitrate = Math.round(Math.min(40, Math.max(8, (width * height * fps) / 1e6 / 3.9)) * 1e6);
  for (const codec of AVC) {
    for (const hardwareAcceleration of ['prefer-hardware', 'no-preference'] as const) {
      const config: VideoEncoderConfig = { codec, width, height, framerate: fps, bitrate, bitrateMode: 'variable', latencyMode: 'quality', hardwareAcceleration, avc: { format: 'avc' } };
      try {
        if ((await VideoEncoder.isConfigSupported(config)).supported) return config;
      } catch {
        /* try the next profile */
      }
    }
  }
  return null;
}

async function pickAudio(sampleRate: number, numberOfChannels: number) {
  if (typeof AudioEncoder === 'undefined' || typeof AudioData === 'undefined') return null;
  for (const [codec, muxCodec] of [['mp4a.40.2', 'aac'], ['opus', 'opus']] as const) {
    const config: AudioEncoderConfig = { codec, sampleRate, numberOfChannels, bitrate: 192_000 };
    try {
      if ((await AudioEncoder.isConfigSupported(config)).supported) return { config, muxCodec };
    } catch {
      /* try the next codec */
    }
  }
  return null;
}

const abortError = () => new DOMException('Export cancelled', 'AbortError');

/** Renders every frame at its exact time and packs it into an H.264 MP4, entirely in the browser. */
export async function encodeMp4(job: EncodeJob): Promise<Blob> {
  if (!canEncodeMp4()) throw new Error('This browser cannot make MP4 files. Use a recent Chrome, Edge or Safari.');
  const width = even(job.width);
  const height = even(job.height);
  const { fps, signal } = job;
  const video = await pickVideo(width, height, fps);
  if (!video) throw new Error(`This browser cannot encode ${width}×${height} H.264 video.`);
  const audioBuf = job.audio && job.audio.duration > 0 ? job.audio : null;
  const channels = audioBuf ? Math.min(2, audioBuf.numberOfChannels) : 0;
  const audio = audioBuf ? await pickAudio(audioBuf.sampleRate, channels) : null;

  const target = new ArrayBufferTarget();
  const muxer = new Muxer({
    target,
    fastStart: 'in-memory',
    firstTimestampBehavior: 'offset',
    video: { codec: 'avc', width, height, frameRate: fps },
    ...(audio && audioBuf ? { audio: { codec: audio.muxCodec, numberOfChannels: channels, sampleRate: audioBuf.sampleRate } } : {}),
  });

  let failure: Error | null = null;
  const venc = new VideoEncoder({ output: (chunk, meta) => muxer.addVideoChunk(chunk, meta), error: (e) => (failure = e) });
  venc.configure(video);

  const total = Math.max(1, Math.round(job.duration * fps));
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d')!;
  try {
    for (let i = 0; i < total; i++) {
      if (signal?.aborted) throw abortError();
      if (failure) throw failure;
      const src = await job.frame(i / fps);
      ctx.drawImage(src, 0, 0, width, height);
      if ('close' in src && typeof src.close === 'function') src.close();
      const vf = new VideoFrame(canvas, { timestamp: Math.round((i * 1e6) / fps), duration: Math.round(1e6 / fps) });
      venc.encode(vf, { keyFrame: i % (fps * 2) === 0 });
      vf.close();
      while (venc.encodeQueueSize > 6) await new Promise((r) => setTimeout(r, 4));
      job.onProgress?.(((i + 1) / total) * (audio ? 0.96 : 0.99), `Frame ${i + 1} of ${total}`);
    }
    await venc.flush();
    if (failure) throw failure;

    if (audio && audioBuf) {
      job.onProgress?.(0.97, 'Encoding the soundtrack');
      await encodeAudio(audioBuf, channels, job.duration, audio.config, muxer, signal);
    }
  } finally {
    if (venc.state !== 'closed') venc.close();
  }
  muxer.finalize();
  job.onProgress?.(1, 'Done');
  return new Blob([target.buffer], { type: 'video/mp4' });
}

async function encodeAudio(buf: AudioBuffer, channels: number, duration: number, config: AudioEncoderConfig, muxer: Muxer<ArrayBufferTarget>, signal?: AbortSignal) {
  let failure: Error | null = null;
  const aenc = new AudioEncoder({ output: (chunk, meta) => muxer.addAudioChunk(chunk, meta), error: (e) => (failure = e) });
  aenc.configure(config);
  const rate = buf.sampleRate;
  const end = Math.min(buf.length, Math.round(duration * rate));
  const data = Array.from({ length: channels }, (_, c) => buf.getChannelData(c));
  const fadeFrom = Math.max(0, end - Math.round(rate * 0.25));
  const CHUNK = 4096;
  try {
    for (let at = 0; at < end; at += CHUNK) {
      if (signal?.aborted) throw abortError();
      if (failure) throw failure;
      const n = Math.min(CHUNK, end - at);
      const planar = new Float32Array(n * channels);
      for (let c = 0; c < channels; c++) {
        const src = data[c];
        for (let i = 0; i < n; i++) {
          const s = at + i;
          planar[c * n + i] = s >= fadeFrom ? src[s] * ((end - s) / (end - fadeFrom)) : src[s];
        }
      }
      const ad = new AudioData({ format: 'f32-planar', sampleRate: rate, numberOfFrames: n, numberOfChannels: channels, timestamp: Math.round((at / rate) * 1e6), data: planar });
      aenc.encode(ad);
      ad.close();
      if (aenc.encodeQueueSize > 16) await new Promise((r) => setTimeout(r, 2));
    }
    await aenc.flush();
    if (failure) throw failure;
  } finally {
    if (aenc.state !== 'closed') aenc.close();
  }
}

export function downloadBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export const fileSlug = (title: string, fallback: string) => (title || fallback).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || fallback;
