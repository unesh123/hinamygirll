import React from "react";
import {AbsoluteFill, Img, interpolate, random, staticFile, useCurrentFrame} from "remotion";
import type {Grade} from "./data";
import {HEIGHT, WIDTH, clamp} from "./theme";

/* ------------------------------------------------------------------ *
 *  COLOUR GRADE — filter + a highlight pass + a shadow pass
 * ------------------------------------------------------------------ */

type GradeDef = {
  filter: string;
  hi: string;
  hiOpacity: number;
  hiBlend: React.CSSProperties["mixBlendMode"];
  lo: string;
  loOpacity: number;
  loBlend: React.CSSProperties["mixBlendMode"];
};

const GRADES: Record<Grade, GradeDef> = {
  warm: {
    filter: "saturate(1.22) contrast(1.16) brightness(1.01) sepia(0.06) hue-rotate(-6deg)",
    hi: "linear-gradient(180deg, rgba(255,140,40,0.9) 0%, rgba(255,80,10,0.4) 52%, rgba(255,60,0,0.1) 100%)",
    hiOpacity: 0.34,
    hiBlend: "overlay",
    lo: "linear-gradient(180deg, rgba(0,0,0,0) 34%, rgba(46,10,0,0.55) 78%, rgba(26,5,0,0.8) 100%)",
    loOpacity: 0.8,
    loBlend: "multiply",
  },
  hot: {
    filter: "saturate(1.3) contrast(1.28) brightness(0.99) sepia(0.1) hue-rotate(-9deg)",
    hi: "linear-gradient(180deg, rgba(255,160,60,0.95) 0%, rgba(255,70,0,0.5) 55%, rgba(200,30,0,0.2) 100%)",
    hiOpacity: 0.3,
    hiBlend: "overlay",
    lo: "linear-gradient(180deg, rgba(0,0,0,0) 30%, rgba(52,8,0,0.6) 76%, rgba(28,3,0,0.85) 100%)",
    loOpacity: 0.85,
    loBlend: "multiply",
  },
  cool: {
    filter: "saturate(1.0) contrast(1.18) brightness(0.98) hue-rotate(3deg)",
    hi: "linear-gradient(180deg, rgba(34,66,130,0.5) 0%, rgba(8,16,42,0.35) 60%, rgba(0,0,0,0.3) 100%)",
    hiOpacity: 0.3,
    hiBlend: "soft-light",
    lo: "linear-gradient(180deg, rgba(0,0,0,0.05) 0%, rgba(6,10,26,0.45) 62%, rgba(0,0,0,0.8) 100%)",
    loOpacity: 0.58,
    loBlend: "multiply",
  },
  neutral: {
    filter: "saturate(1.06) contrast(1.06)",
    hi: "linear-gradient(180deg, rgba(255,150,60,0.4) 0%, rgba(0,0,0,0) 100%)",
    hiOpacity: 0.2,
    hiBlend: "overlay",
    lo: "linear-gradient(180deg, rgba(0,0,0,0) 45%, rgba(0,0,0,0.45) 100%)",
    loOpacity: 0.7,
    loBlend: "multiply",
  },
};

export const gradeFilter = (grade: Grade) => GRADES[grade].filter;

export const GradeOverlay: React.FC<{grade: Grade}> = ({grade}) => {
  const g = GRADES[grade];
  return (
    <>
      <AbsoluteFill
        style={{background: g.hi, mixBlendMode: g.hiBlend, opacity: g.hiOpacity, pointerEvents: "none"}}
      />
      <AbsoluteFill
        style={{background: g.lo, mixBlendMode: g.loBlend, opacity: g.loOpacity, pointerEvents: "none"}}
      />
    </>
  );
};

/* ------------------------------------------------------------------ *
 *  FILM TEXTURE
 * ------------------------------------------------------------------ */

export const Grain: React.FC = () => {
  const frame = useCurrentFrame();
  const ox = Math.round(random(`gx${frame}`) * 256);
  const oy = Math.round(random(`gy${frame}`) * 256);
  return (
    <AbsoluteFill style={{pointerEvents: "none", mixBlendMode: "overlay", opacity: 0.07}}>
      <Img
        src={staticFile("grain.png")}
        style={{
          position: "absolute",
          left: -256,
          top: -256,
          width: WIDTH + 512,
          height: HEIGHT + 512,
          objectFit: "none",
          imageRendering: "pixelated",
          transform: `translate(${ox}px, ${oy}px)`,
        }}
      />
    </AbsoluteFill>
  );
};

export const Vignette: React.FC = () => (
  <AbsoluteFill
    style={{
      pointerEvents: "none",
      background:
        "radial-gradient(circle at 50% 46%, rgba(0,0,0,0) 40%, rgba(0,0,0,0.3) 72%, rgba(0,0,0,0.68) 100%)",
    }}
  />
);

export const Flicker: React.FC = () => {
  const frame = useCurrentFrame();
  const v = random(`fl${frame}`);
  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        background: v > 0.984 ? "rgba(255,232,190,0.06)" : "rgba(0,0,0,0.02)",
        mixBlendMode: "overlay",
      }}
    />
  );
};

/* ------------------------------------------------------------------ *
 *  TRANSITION FX
 * ------------------------------------------------------------------ */

export const Flash: React.FC<{framesAgo: number; strength?: number}> = ({framesAgo, strength = 1}) => {
  const o = interpolate(framesAgo, [0, 2, 9], [0.8 * strength, 0.48 * strength, 0], clamp);
  if (o <= 0) return null;
  return (
    <AbsoluteFill
      style={{
        background: "radial-gradient(circle at 50% 50%, #fffdf6 0%, #ffe9c9 55%, #ffab5c 100%)",
        opacity: o,
        pointerEvents: "none",
      }}
    />
  );
};

export const Leak: React.FC<{framesAgo: number}> = ({framesAgo}) => {
  const x = interpolate(framesAgo, [0, 15], [-45, 145], clamp);
  const o = interpolate(framesAgo, [0, 3, 17], [0, 0.8, 0], clamp);
  if (o <= 0) return null;
  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        background:
          "linear-gradient(100deg, rgba(255,120,0,0) 32%, rgba(255,180,80,0.9) 47%, rgba(255,253,240,1) 52%, rgba(255,150,50,0.85) 58%, rgba(255,90,0,0) 74%)",
        transform: `translateX(${x}%) skewX(-12deg) scaleX(1.7)`,
        mixBlendMode: "screen",
        opacity: o,
        filter: "blur(10px)",
      }}
    />
  );
};

export const Glitch: React.FC<{framesAgo: number}> = ({framesAgo}) => {
  if (framesAgo > 6) return null;
  const bars = new Array(8).fill(0).map((_, i) => ({
    top: `${Math.round(random(`gl${framesAgo}-${i}`) * 100)}%`,
    h: 2 + Math.round(random(`gh${framesAgo}-${i}`) * 12),
    x: Math.round((random(`gx2${framesAgo}-${i}`) - 0.5) * 52),
    c:
      i % 3 === 0
        ? "rgba(255,60,0,0.8)"
        : i % 3 === 1
          ? "rgba(0,220,255,0.55)"
          : "rgba(255,255,255,0.7)",
  }));
  return (
    <AbsoluteFill style={{pointerEvents: "none", mixBlendMode: "screen", opacity: 0.85}}>
      {bars.map((b, i) => (
        <div
          key={i}
          style={{position: "absolute", top: b.top, left: b.x, width: WIDTH, height: b.h, background: b.c}}
        />
      ))}
    </AbsoluteFill>
  );
};
