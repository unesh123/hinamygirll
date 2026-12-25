import type React from "react";
import { AbsoluteFill, OffthreadVideo, staticFile } from "remotion";

function resolveMediaSrc(raw: string): string {
  if (raw.startsWith("http://") || raw.startsWith("https://") || raw.startsWith("data:") || raw.startsWith("blob:")) {
    return raw;
  }
  return staticFile(raw);
}

export const VideoLayer: React.FC<{
  src: string;
  playbackRate?: number;
}> = ({ src, playbackRate = 1 }) => (
  <AbsoluteFill style={{ background: "#000" }}>
    <OffthreadVideo
      src={resolveMediaSrc(src)}
      playbackRate={playbackRate}
      muted
      style={{ width: "100%", height: "100%", objectFit: "cover" }}
    />
  </AbsoluteFill>
);
