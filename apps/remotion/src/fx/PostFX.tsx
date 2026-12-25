import type React from "react";
import { AbsoluteFill, random, useCurrentFrame } from "remotion";

const GRADES: Record<string, React.CSSProperties> = {
  none: {},
  tealOrange: {
    background: "linear-gradient(180deg, rgba(0, 69, 79, 0.16), rgba(255, 122, 26, 0.11))",
    mixBlendMode: "overlay",
  },
  noir: {
    backdropFilter: "grayscale(0.95) contrast(1.25)",
  },
  neon: {
    background: "linear-gradient(135deg, rgba(255, 0, 168, 0.16), rgba(0, 229, 255, 0.16))",
    mixBlendMode: "screen",
  },
  warmFilm: {
    background: "rgba(255, 179, 107, 0.14)",
    mixBlendMode: "soft-light",
  },
};

export const PostFX: React.FC<{ grade: string; letterbox?: boolean }> = ({
  grade,
  letterbox = false,
}) => {
  const f = useCurrentFrame();
  const seed = Math.floor(random(`g${f}`) * 100);
  const grainSvg = `<svg xmlns='http://www.w3.org/2000/svg' width='240' height='240'><filter id='n'><feTurbulence baseFrequency='0.85' numOctaves='2' seed='${seed}'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>`;

  return (
    <>
      <AbsoluteFill style={{ ...(GRADES[grade] ?? {}), pointerEvents: "none" }} />
      <AbsoluteFill
        style={{
          pointerEvents: "none",
          opacity: 0.06,
          mixBlendMode: "overlay",
          backgroundImage: `url("data:image/svg+xml;utf8,${encodeURIComponent(grainSvg)}")`,
        }}
      />
      <AbsoluteFill
        style={{
          pointerEvents: "none",
          background: "radial-gradient(ellipse at center, transparent 58%, rgba(0,0,0,0.62) 100%)",
        }}
      />
      {letterbox && (
        <>
          <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: "9%", background: "#000" }} />
          <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: "9%", background: "#000" }} />
        </>
      )}
    </>
  );
};
