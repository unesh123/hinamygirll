import type React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame } from "remotion";

export const BlenderSequence: React.FC<{
  dir: string;
  frames: number;
  startIndex?: number;
}> = ({ dir, frames, startIndex = 1 }) => {
  const f = Math.min(useCurrentFrame(), Math.max(1, frames) - 1) + startIndex;
  return (
    <AbsoluteFill style={{ background: "#05070e" }}>
      <Img
        src={staticFile(`${dir}/frame_${String(f).padStart(4, "0")}.png`)}
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />
    </AbsoluteFill>
  );
};
