import type React from "react";
import { AbsoluteFill, Img, interpolate, random, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

function resolveMediaSrc(raw?: string): string | undefined {
  if (!raw) return undefined;
  if (raw.startsWith("http://") || raw.startsWith("https://") || raw.startsWith("data:") || raw.startsWith("blob:")) {
    return raw;
  }
  return staticFile(raw);
}

export const SpeedLinesHit: React.FC<{
  hitAt?: number;
  text?: string;
  image?: string;
  accent?: string;
}> = ({ hitAt = 10, text = "DROP", image, accent = "#38bdf8" }) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const t = frame - hitAt;
  const impact = t >= 0 && t < 3;
  const cx = width / 2;
  const cy = height / 2;
  const linesOpacity = Math.max(
    0.25,
    interpolate(t, [-6, 0, 12], [0.28, 1, 0.35], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }),
  );

  const scaleFactor = Math.min(width, height) / 1080;
  const safeText = String(text || "").trim();
  const maxFitSize = safeText ? Math.floor((width * 0.82) / Math.max(2.4, safeText.length * 0.56)) : 120;
  const fontSize = Math.max(36, Math.min(Math.round(170 * scaleFactor), maxFitSize));
  const resolvedImg = resolveMediaSrc(image);

  const stepSeed = Math.floor(frame / 2);
  const lines = Array.from({ length: 76 }, (_, i) => {
    const a = (i / 76) * Math.PI * 2 + random(`a${i}-${stepSeed}`) * 0.06;
    const inner = (160 + random(`i${i}-${stepSeed}`) * 220) * scaleFactor;
    const outer = Math.hypot(width, height);
    return (
      <line
        key={i}
        x1={cx + Math.cos(a) * inner}
        y1={cy + Math.sin(a) * inner}
        x2={cx + Math.cos(a) * outer}
        y2={cy + Math.sin(a) * outer}
        stroke={impact ? "#05070e" : i % 4 === 0 ? accent : "#ffffff"}
        strokeWidth={(1 + random(`w${i}`) * 3.5) * Math.max(0.6, scaleFactor)}
      />
    );
  });

  return (
    <AbsoluteFill style={{ background: impact ? "#ffffff" : "#070b14" }}>
      {resolvedImg && !impact && (
        <Img
          src={resolvedImg}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            opacity: 0.78,
            transform: `scale(${(1 + Math.max(0, -t) * 0.012).toFixed(4)})`,
          }}
        />
      )}
      <svg width={width} height={height} style={{ position: "absolute", inset: 0, opacity: linesOpacity }}>
        {lines}
      </svg>
      {safeText && (
        <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: "0 7%" }}>
          <div
            style={{
              fontSize,
              fontWeight: 900,
              color: impact ? "#05070e" : "#ffffff",
              fontFamily: "Inter, system-ui, -apple-system, sans-serif",
              letterSpacing: "-0.04em",
              textAlign: "center",
              textShadow: impact ? "none" : `0 0 36px ${accent}88`,
              transform: `scale(${(t < 0 ? 0.86 : 1 + Math.max(0, 4 - t) * 0.05).toFixed(4)})`,
            }}
          >
            {safeText}
          </div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
