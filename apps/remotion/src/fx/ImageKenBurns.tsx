import type React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

function resolveMediaSrc(raw: string): string {
  if (raw.startsWith("http://") || raw.startsWith("https://") || raw.startsWith("data:") || raw.startsWith("blob:")) {
    return raw;
  }
  return staticFile(raw);
}

export const ImageKenBurns: React.FC<{
  src: string;
  from?: number;
  to?: number;
  panX?: number;
  caption?: string;
}> = ({ src, from = 1.04, to = 1.2, panX = -32, caption }) => {
  const f = useCurrentFrame();
  const { durationInFrames, width } = useVideoConfig();
  const p = f / Math.max(1, durationInFrames);

  return (
    <AbsoluteFill style={{ background: "#05070e" }}>
      <Img
        src={resolveMediaSrc(src)}
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
          transform: `scale(${interpolate(p, [0, 1], [from, to]).toFixed(4)}) translateX(${(p * panX).toFixed(1)}px)`,
        }}
      />
      {caption && (
        <div
          style={{
            position: "absolute",
            bottom: "12%",
            left: "8%",
            right: "8%",
            textAlign: "center",
            color: "#ffffff",
            fontSize: Math.max(24, Math.round(width * 0.048)),
            fontWeight: 800,
            fontFamily: "Inter, system-ui, sans-serif",
            textShadow: "0 4px 20px rgba(0,0,0,0.85)",
          }}
        >
          {caption}
        </div>
      )}
    </AbsoluteFill>
  );
};
