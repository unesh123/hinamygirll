import { memo, useEffect, useRef } from 'react';
import { aspectRatio, type CinemaAspect, type Shot } from '@/cinema/model';
import { renderCinemaShotToCanvas } from '@/cinema/sceneRenderer';

interface Props {
  shot: Shot;
  aspect: CinemaAspect;
  progress?: number;
  projectLook?: string;
}

/** Live canvas rendering a deterministic brief-grounded procedural Cinema shot. */
function SceneCanvas({ shot, aspect, progress = 0, projectLook = '' }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const ar = aspectRatio(aspect);
  const H = 360;
  const W = Math.round(H * ar);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    renderCinemaShotToCanvas(ctx, shot, aspect, progress, W, H, projectLook);
  }, [shot, aspect, progress, projectLook, W, H]);

  return <canvas ref={ref} width={W} height={H} className="block h-full w-full object-cover" aria-hidden />;
}

export default memo(SceneCanvas);
