import type React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { useEnergy } from "./energy";

export const KatanaSlice: React.FC<{
  text?: string;
  subtext?: string;
  slashAt?: number;
  accent?: string;
  fontSize?: number;
}> = ({ text = "HINA", subtext, slashAt = 16, accent = "#5eead4", fontSize = 190 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const e = useEnergy();
  const safeText = String(text || "HINA").trim() || "HINA";
  const scaleFactor = Math.min(width, height) / 1080;
  const maxOff = Math.max(14, Math.round(42 * scaleFactor));
  const safeWidth = Math.max(240, width * 0.76 - maxOff * 2);
  const maxFitSize = Math.floor(safeWidth / Math.max(2.6, safeText.length * 0.74));
  const effSize = Math.max(36, Math.min(Math.round(fontSize * scaleFactor), maxFitSize));

  const t = frame - slashAt;
  const intro = spring({ frame, fps, config: { damping: 20, stiffness: 160 } });
  const slash = interpolate(t, [0, 5], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.exp),
  });
  const streakOpacity = interpolate(t, [0, 3, 12], [0, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const split = t >= 3 ? spring({ frame: t - 3, fps, config: { damping: 12, stiffness: 130 } }) : 0;
  const off = split * maxOff;
  const flash = t >= 4 && t < 6;

  const baseStyle: React.CSSProperties = {
    fontSize: effSize,
    fontWeight: 900,
    letterSpacing: "-0.04em",
    lineHeight: 1.02,
    whiteSpace: "nowrap",
    color: flash ? "#05070e" : "#f8fafc",
    fontFamily: "Inter, system-ui, -apple-system, sans-serif",
    textShadow: flash ? "none" : `0 0 ${Math.round(28 + e * 36)}px ${accent}55`,
  };

  return (
    <AbsoluteFill
      style={{
        background: flash
          ? "#ffffff"
          : `radial-gradient(circle at 50% 45%, #111b36 0%, #05070e 72%)`,
        justifyContent: "center",
        alignItems: "center",
        padding: "0 6%",
      }}
    >
      <div
        style={{
          position: "relative",
          opacity: Math.max(0.15, intro),
          transform: `scale(${(0.9 + intro * 0.1 + e * 0.03).toFixed(4)})`,
        }}
      >
        <div
          style={{
            ...baseStyle,
            clipPath: "polygon(0 0, 100% 0, 100% 41%, 0 59%)",
            transform: `translate(${(-off).toFixed(2)}px, ${(-off * 0.34).toFixed(2)}px)`,
          }}
        >
          {safeText}
        </div>
        <div
          style={{
            ...baseStyle,
            position: "absolute",
            inset: 0,
            clipPath: "polygon(0 59%, 100% 41%, 100% 100%, 0 100%)",
            transform: `translate(${off.toFixed(2)}px, ${(off * 0.34).toFixed(2)}px)`,
          }}
        >
          {safeText}
        </div>
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          style={{
            position: "absolute",
            inset: "-24% -16%",
            width: "132%",
            height: "148%",
            opacity: streakOpacity,
            pointerEvents: "none",
          }}
        >
          <line
            x1="-5"
            y1="62"
            x2="105"
            y2="38"
            stroke="#ffffff"
            strokeWidth={5}
            vectorEffect="non-scaling-stroke"
            pathLength={1}
            strokeDasharray={1}
            strokeDashoffset={1 - slash}
            style={{
              filter: `drop-shadow(0 0 10px ${accent}) drop-shadow(0 0 24px ${accent})`,
            }}
          />
        </svg>
      </div>
      {subtext && (
        <div
          style={{
            position: "absolute",
            bottom: "16%",
            left: "6%",
            right: "6%",
            textAlign: "center",
            fontSize: Math.max(18, Math.round(effSize * 0.24)),
            fontWeight: 700,
            letterSpacing: "0.22em",
            textTransform: "uppercase",
            color: flash ? "#0f172a" : accent,
            opacity: Math.max(0.2, intro),
            fontFamily: "Inter, system-ui, sans-serif",
          }}
        >
          {subtext}
        </div>
      )}
    </AbsoluteFill>
  );
};
