import type React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { useEnergy } from "./energy";

export const KineticWords: React.FC<{
  words?: { text: string; at: number }[];
  accent?: string;
}> = ({ words = [{ text: "CREATE", at: 0 }], accent = "#38bdf8" }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const e = useEnergy();

  const safeWords = words.length > 0 ? words : [{ text: "MOTION", at: 0 }];
  const foundIdx = safeWords.reduce((acc, w, i) => (frame >= w.at * fps ? i : acc), -1);
  const currentIdx = foundIdx >= 0 ? foundIdx : 0;

  const w = safeWords[currentIdx];
  const local = Math.max(0, frame - Math.round(w.at * fps));
  const s = spring({ frame: local, fps, config: { damping: 11, stiffness: 220, mass: 0.55 } });
  const scale = interpolate(s, [0, 1], [2.1, 1]);
  const blur = interpolate(s, [0, 1], [16, 0]);
  const flash = foundIdx >= 0 && local < 2;
  const highlight = currentIdx % 3 === 2;

  const scaleFactor = Math.min(width, height) / 1080;
  const maxFitSize = Math.floor((width * 0.84) / Math.max(2.4, w.text.length * 0.56));
  const fontSize = Math.max(36, Math.min(Math.round(180 * scaleFactor), maxFitSize));

  return (
    <AbsoluteFill
      style={{
        background: flash
          ? "#18233d"
          : `radial-gradient(circle at 50% 50%, rgba(56,189,248,${(0.1 + e * 0.14).toFixed(2)}) 0%, #05070e 70%)`,
        justifyContent: "center",
        alignItems: "center",
        padding: "0 7%",
      }}
    >
      <div
        style={{
          fontFamily: "Inter, system-ui, -apple-system, sans-serif",
          fontWeight: 900,
          fontSize,
          letterSpacing: "-0.04em",
          lineHeight: 1.05,
          textAlign: "center",
          textTransform: "uppercase",
          color: highlight ? accent : "#f8fafc",
          transform: `scale(${scale.toFixed(4)}) skewX(${((1 - s) * -7).toFixed(2)}deg)`,
          filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
          textShadow: highlight ? `0 0 48px ${accent}88` : "0 8px 28px rgba(0,0,0,0.45)",
        }}
      >
        {w.text}
      </div>
    </AbsoluteFill>
  );
};
