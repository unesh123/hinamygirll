import type React from "react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AbsoluteFill, continueRender, delayRender, useCurrentFrame, useVideoConfig } from "remotion";
import { renderFrame, type Comp, type RenderCache } from "../../../../packages/motion-core/src";

const GOOGLE_FONTS_HREF =
  "https://fonts.googleapis.com/css2?family=Inter:ital,opsz,wght@0,14..32,300..700;1,14..32,300..700&family=JetBrains+Mono:wght@400;500&family=Space+Grotesk:wght@300..700&display=swap";

let fontStylesheetPromise: Promise<void> | null = null;

function ensureMotionFonts(): Promise<void> {
  if (typeof document === "undefined") return Promise.resolve();
  if (!fontStylesheetPromise) {
    fontStylesheetPromise = new Promise<void>((resolve) => {
      let link = document.getElementById("hina-motion-fonts") as HTMLLinkElement | null;
      const loadFaces = () => {
        if (!document.fonts?.load) {
          resolve();
          return;
        }
        Promise.allSettled([
          document.fonts.load('300 40px "Space Grotesk"'),
          document.fonts.load('400 40px "Space Grotesk"'),
          document.fonts.load('500 40px "Space Grotesk"'),
          document.fonts.load('600 40px "Space Grotesk"'),
          document.fonts.load('700 40px "Space Grotesk"'),
          document.fonts.load('400 20px "JetBrains Mono"'),
          document.fonts.load('500 20px "JetBrains Mono"'),
          document.fonts.ready,
        ]).then(() => resolve(), () => resolve());
      };
      if (!link) {
        link = document.createElement("link");
        link.id = "hina-motion-fonts";
        link.rel = "stylesheet";
        link.href = GOOGLE_FONTS_HREF;
        link.addEventListener("load", loadFaces, { once: true });
        link.addEventListener("error", () => resolve(), { once: true });
        document.head.appendChild(link);
      } else {
        loadFaces();
      }
      setTimeout(resolve, 4000);
    });
  }
  return fontStylesheetPromise;
}

export const MotionProcedural: React.FC<{ comp?: Comp }> = ({ comp }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cacheRef = useRef<RenderCache>({});
  const [fontsTick, setFontsTick] = useState(0);

  useEffect(() => {
    let active = true;
    const handle = delayRender("Loading motion typography fonts");
    const finish = () => {
      if (!active) return;
      setFontsTick((n) => n + 1);
      continueRender(handle);
    };
    const timer = setTimeout(finish, 4500);
    ensureMotionFonts().then(finish, finish);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !comp) return;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    renderFrame(ctx, comp, frame / Math.max(1, fps), cacheRef.current);
  }, [comp, frame, fps, width, height, fontsTick]);

  return (
    <AbsoluteFill style={{ background: comp?.palette?.bg ?? "#05070e" }}>
      <canvas ref={canvasRef} width={width} height={height} style={{ width: "100%", height: "100%", display: "block" }} />
    </AbsoluteFill>
  );
};
