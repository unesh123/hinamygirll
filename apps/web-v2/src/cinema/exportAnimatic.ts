import { DEFAULT_TRANSITION_DUR } from '@/cinema/fx/apply';
import { lookStyles } from '@/cinema/fx/looks';
import { aspectRatio, runtime, type CinemaProject } from '@/cinema/model';
import { renderCinemaShotToCanvas } from '@/cinema/sceneRenderer';
import { canEncodeMp4, downloadBlob, encodeMp4 } from '@/motion/encode';

export interface AnimaticExportOptions {
  project: CinemaProject;
  fps?: number;
  maxSide?: number;
  includeTitles?: boolean;
  audio?: AudioBuffer | null;
  signal?: AbortSignal;
  onProgress?: (p: number, stage: string) => void;
}

export function canExportAnimaticMp4(): boolean {
  return canEncodeMp4();
}

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'film';

function drawShotTitle(ctx: CanvasRenderingContext2D, text: string, W: number, H: number, alpha: number) {
  if (!text || alpha <= 0.01) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  const maxWidth = W * 0.82;
  let size = Math.round(Math.min(W, H) * 0.068);
  ctx.font = `700 ${size}px "Space Grotesk", Inter, system-ui, sans-serif`;
  const m = ctx.measureText(text).width;
  if (m > maxWidth && m > 0) {
    size = Math.max(16, Math.floor(size * (maxWidth / m)));
    ctx.font = `700 ${size}px "Space Grotesk", Inter, system-ui, sans-serif`;
  }
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.shadowColor = 'rgba(0,0,0,0.65)';
  ctx.shadowBlur = Math.round(size * 0.35);
  ctx.fillStyle = '#fff9ee';
  ctx.fillText(text, W / 2, H * 0.82);
  ctx.restore();
}

function drawCaptionBand(ctx: CanvasRenderingContext2D, shotIdx: number, title: string, W: number, H: number) {
  ctx.save();
  const barH = Math.round(H * 0.14);
  const grad = ctx.createLinearGradient(0, H - barH * 1.4, 0, H);
  grad.addColorStop(0, 'rgba(0,0,0,0)');
  grad.addColorStop(1, 'rgba(0,0,0,0.72)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, H - barH * 1.4, W, barH * 1.4);
  ctx.fillStyle = 'rgba(255,255,255,0.58)';
  ctx.font = `500 ${Math.max(12, Math.round(Math.min(W, H) * 0.024))}px "JetBrains Mono", ui-monospace, monospace`;
  ctx.textAlign = 'left';
  ctx.fillText(`${String(shotIdx + 1).padStart(2, '0')} · PROCEDURAL ANIMATIC`, Math.round(W * 0.06), H - Math.round(barH * 0.56));
  if (title) {
    ctx.fillStyle = '#ffffff';
    ctx.font = `600 ${Math.max(15, Math.round(Math.min(W, H) * 0.036))}px "Space Grotesk", Inter, system-ui, sans-serif`;
    const maxW = W * 0.88;
    let shown = title;
    while (shown.length > 4 && ctx.measureText(shown).width > maxW) shown = shown.slice(0, -2) + '…';
    ctx.fillText(shown, Math.round(W * 0.06), H - Math.round(barH * 0.24));
  }
  ctx.restore();
}

/** Export a Cinema storyboard project as a real playable H.264 MP4 animatic via WebCodecs (zero API keys/installs). */
export async function exportCinemaAnimaticMp4(opts: AnimaticExportOptions): Promise<{ filename: string; bytes: number; width: number; height: number; duration: number; hasAudio: boolean }> {
  const { project, fps = 24, maxSide = 1280, includeTitles = true, audio = null, signal, onProgress } = opts;
  if (!project.shots.length) throw new Error('Add at least one shot before exporting video.');

  const ar = aspectRatio(project.aspect);
  const width = Math.max(2, Math.round((ar >= 1 ? maxSide : maxSide * ar) / 2) * 2);
  const height = Math.max(2, Math.round((ar >= 1 ? maxSide / ar : maxSide) / 2) * 2);
  const total = Math.max(0.5, runtime(project));
  const shots = project.shots;
  const starts = shots.reduce<number[]>((acc, s, i) => (acc.push(i ? acc[i - 1] + shots[i - 1].duration : 0), acc), []);

  const mainCanvas = document.createElement('canvas');
  mainCanvas.width = width;
  mainCanvas.height = height;
  const mainCtx = mainCanvas.getContext('2d')!;

  const nextCanvas = document.createElement('canvas');
  nextCanvas.width = width;
  nextCanvas.height = height;
  const nextCtx = nextCanvas.getContext('2d')!;

  const hasAudio = Boolean(audio && audio.duration > 0);
  const blob = await encodeMp4({
    width,
    height,
    fps,
    duration: total,
    audio: hasAudio ? audio : null,
    signal,
    onProgress,
    frame: async (t: number) => {
      let idx = starts.findIndex((s, i) => t >= s && t < s + shots[i].duration);
      if (idx < 0) idx = shots.length - 1;
      const shot = shots[idx];
      const local = Math.max(0, t - starts[idx]);
      const p = Math.min(1, local / Math.max(0.01, shot.duration));
      const look = lookStyles(shot.fx?.look, shot.fx?.lookAmount ?? 1);
      mainCtx.filter = look.filter || 'none';
      renderCinemaShotToCanvas(mainCtx, shot, project.aspect, p, width, height, project.look);
      mainCtx.filter = 'none';

      // Crossfade into next shot during transition tail
      const next = shots[idx + 1];
      const tDur = Math.min(shot.fx?.transitionDur ?? DEFAULT_TRANSITION_DUR, shot.duration * 0.45);
      const remain = shot.duration - local;
      if (next && remain < tDur && tDur > 0.01) {
        const blend = Math.max(0, Math.min(1, 1 - remain / tDur));
        const nextLook = lookStyles(next.fx?.look, next.fx?.lookAmount ?? 1);
        nextCtx.filter = nextLook.filter || 'none';
        renderCinemaShotToCanvas(nextCtx, next, project.aspect, 0, width, height, project.look);
        nextCtx.filter = 'none';
        mainCtx.save();
        mainCtx.globalAlpha = blend;
        mainCtx.drawImage(nextCanvas, 0, 0);
        mainCtx.restore();
      }

      if (includeTitles && shot.fx?.title?.text) {
        const alpha = Math.min(1, Math.max(0, local / 0.35)) * Math.min(1, Math.max(0, remain / 0.35));
        drawShotTitle(mainCtx, shot.fx.title.text, width, height, alpha);
      } else if (includeTitles) {
        drawCaptionBand(mainCtx, idx, shot.title, width, height);
      }

      return mainCanvas;
    },
  });

  const filename = `${slug(project.title)}-animatic.mp4`;
  downloadBlob(blob, filename);
  return { filename, bytes: blob.size, width, height, duration: total, hasAudio };
}
