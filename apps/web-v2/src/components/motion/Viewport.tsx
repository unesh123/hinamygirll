import { Player, type PlayerRef } from '@remotion/player';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { compSize, type Comp } from '@/motion/model';
import { renderFrame, type RenderCache } from '@/motion/render';

function MotionPlayerComp({ comp, fontsReady }: { comp: Comp; fontsReady: number }) {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cacheRef = useRef<RenderCache>({});

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    renderFrame(ctx, comp, frame / Math.max(1, fps), cacheRef.current);
  }, [comp, frame, fps, width, height, fontsReady]);

  return (
    <div style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', background: comp.palette.bg }}>
      <canvas
        ref={canvasRef}
        width={width}
        height={height}
        className="block h-full w-full"
        aria-label={`Composition preview of “${comp.title}”`}
        role="img"
      />
    </div>
  );
}

export default function Viewport({ comp, time, safe }: { comp: Comp; time: number; safe: boolean }) {
  const wrap = useRef<HTMLDivElement>(null);
  const playerRef = useRef<PlayerRef>(null);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const [fontsReady, setFontsReady] = useState(0);
  const { W, H } = compSize(comp.aspect);
  const fps = Math.max(1, Math.round(comp.fps));
  const durationInFrames = Math.max(1, Math.round(Math.max(0.1, comp.duration) * fps));
  const targetFrame = Math.max(0, Math.min(durationInFrames - 1, Math.round(Math.max(0, time) * fps)));

  useEffect(() => {
    let active = true;
    document.fonts.ready.then(() => {
      if (active) setFontsReady((n) => n + 1);
    });
    Promise.all([
      '300 40px "Space Grotesk"',
      '700 40px "Space Grotesk"',
      '500 20px "JetBrains Mono"',
    ].map((f) => document.fonts.load(f))).then(() => {
      if (active) setFontsReady((n) => n + 1);
    }).catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => {
      const { width, height } = e.contentRect;
      if (!width || !height) return;
      const ar = W / H;
      const w = Math.min(width, height * ar);
      setBox({ w, h: w / ar });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [W, H]);

  useLayoutEffect(() => {
    const player = playerRef.current;
    if (!player) return;
    if (player.getCurrentFrame() !== targetFrame) {
      player.seekTo(targetFrame);
    }
  }, [targetFrame, durationInFrames, fps]);

  const inputProps = useMemo(() => ({ comp, fontsReady }), [comp, fontsReady]);

  return (
    <div ref={wrap} className="relative flex h-full w-full items-center justify-center">
      <div className="relative shadow-[0_30px_80px_-30px_rgb(0_0_0/0.7)]" style={{ width: box.w, height: box.h }}>
        {box.w > 0 && box.h > 0 && (
          <Player
            ref={playerRef}
            component={MotionPlayerComp}
            inputProps={inputProps}
            durationInFrames={durationInFrames}
            compositionWidth={W}
            compositionHeight={H}
            fps={fps}
            initialFrame={targetFrame}
            controls={false}
            showVolumeControls={false}
            allowFullscreen={false}
            clickToPlay={false}
            doubleClickToFullscreen={false}
            spaceKeyToPlayOrPause={false}
            acknowledgeRemotionLicense
            noSuspense
            style={{ width: '100%', height: '100%' }}
          />
        )}
        {safe && (
          <div className="pointer-events-none absolute inset-0">
            <div className="absolute inset-[5%] border border-dashed border-white/20" />
            <div className="absolute inset-[10%] border border-dashed border-white/10" />
            <div className="absolute left-1/2 top-1/2 h-4 w-px -translate-x-1/2 -translate-y-1/2 bg-white/30" />
            <div className="absolute left-1/2 top-1/2 h-px w-4 -translate-x-1/2 -translate-y-1/2 bg-white/30" />
          </div>
        )}
      </div>
    </div>
  );
}
