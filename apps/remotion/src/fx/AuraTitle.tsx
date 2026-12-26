import type React from "react";
import { AbsoluteFill, Img, random, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { useEnergy } from "./energy";

function resolveMediaSrc(raw?: string): string | undefined {
  if (!raw) return undefined;
  if (raw.startsWith("http://") || raw.startsWith("https://") || raw.startsWith("data:") || raw.startsWith("blob:")) {
    return raw;
  }
  return staticFile(raw);
}

export const AuraTitle: React.FC<{
  text?: string;
  subtext?: string;
  color?: string;
  image?: string;
}> = ({ text = "HINAA", subtext, color = "#8b7bff", image }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const e = useEnergy();
  const intro = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const glow = 26 + e * 96;

  const scaleFactor = Math.min(width, height) / 1080;
  const safeText = String(text || "HINAA").trim() || "HINAA";
  const maxFitSize = Math.floor((width * 0.78) / Math.max(2.6, safeText.length * 0.72));
  const fontSize = Math.max(34, Math.min(Math.round(160 * scaleFactor), maxFitSize));
  const resolvedImg = resolveMediaSrc(image);

  const particles = Array.from({ length: 64 }, (_, i) => {
    const x = random(`x${i}`) * width;
    const speed = (1.8 + random(`s${i}`) * 5.2) * (30 / Math.max(15, fps));
    const y = height - ((frame * speed + random(`y${i}`) * height) % (height + 80));
    const size = Math.max(2, (2 + random(`r${i}`) * 4.5) * scaleFactor);
    return (
      <div
        key={i}
        style={{
          position: "absolute",
          left: x,
          top: y,
          width: size,
          height: size,
          borderRadius: "50%",
          background: color,
          opacity: 0.38 + e * 0.58,
          boxShadow: `0 0 ${(8 + e * 18).toFixed(1)}px ${color}`,
        }}
      />
    );
  });

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 58%, #1a1140 0%, #05070e 72%)`,
      }}
    >
      {resolvedImg && (
        <Img
          src={resolvedImg}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            filter: `brightness(${(0.52 + e * 0.28).toFixed(2)}) saturate(1.2)`,
            transform: `scale(${(1.04 + e * 0.04).toFixed(4)})`,
          }}
        />
      )}
      {particles}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: "0 7%" }}>
        <div
          style={{
            fontFamily: "Inter, system-ui, -apple-system, sans-serif",
            fontWeight: 900,
            fontSize,
            letterSpacing: "-0.04em",
            textAlign: "center",
            color: "#ffffff",
            opacity: Math.max(0.18, intro),
            transform: `translateY(${((1 - intro) * 48 * scaleFactor).toFixed(1)}px) scale(${(1 + e * 0.05).toFixed(4)})`,
            textShadow: `0 0 ${glow.toFixed(1)}px ${color}, 0 0 ${(glow * 1.9).toFixed(1)}px ${color}66`,
          }}
        >
          {safeText}
        </div>
        {subtext && (
          <div
            style={{
              marginTop: Math.round(18 * scaleFactor),
              fontSize: Math.max(16, Math.round(fontSize * 0.22)),
              fontWeight: 600,
              letterSpacing: "0.18em",
              textTransform: "uppercase",
              color: "#e2e8f0",
              opacity: Math.max(0.25, intro * 0.85),
              fontFamily: "Inter, system-ui, sans-serif",
            }}
          >
            {subtext}
          </div>
        )}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
