import React from "react";
import {AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from "remotion";
import {COPY} from "./data";
import {CREAM, HEIGHT, ORANGE, WIDTH, clamp} from "./theme";

const BEAT_FRAMES = 27; // 0.45s @60fps

/* ------------------------------------------------------------------ *
 *  S1 — KATAKANA TITLE CARD
 * ------------------------------------------------------------------ */

export const TitleCard: React.FC = () => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const chars = [...COPY.titleJp];
  const beatPhase = (frame % BEAT_FRAMES) / BEAT_FRAMES;
  const glow = 1 + 0.5 * Math.pow(1 - beatPhase, 3);
  const out = interpolate(frame, [404, 440], [1, 0], clamp);
  const swell = interpolate(frame, [400, 440], [1, 1.09], clamp);

  return (
    <AbsoluteFill style={{opacity: out, alignItems: "center", justifyContent: "center"}}>
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          transform: `translateY(-6px) scale(${swell})`,
        }}
      >
        <div
          style={{
            fontFamily: "Inter",
            fontWeight: 600,
            fontSize: 25,
            letterSpacing: "0.6em",
            color: CREAM,
            opacity: interpolate(frame, [92, 128], [0, 0.92], clamp),
            textShadow: "0 2px 20px rgba(0,0,0,0.75)",
            marginBottom: 22,
            paddingLeft: 15,
          }}
        >
          {COPY.titleSub}
        </div>

        <div style={{display: "flex"}}>
          {chars.map((c, i) => {
            const delay = 10 + i * 11;
            const p = spring({frame: frame - delay, fps, config: {damping: 200, mass: 0.55}, durationInFrames: 26});
            return (
              <span
                key={i}
                style={{
                  display: "inline-block",
                  fontFamily: "NotoJP",
                  fontVariationSettings: "'wght' 900",
                  fontSize: 224,
                  lineHeight: 1,
                  color: "#ffffff",
                  letterSpacing: "-0.03em",
                  opacity: p,
                  transform: `translateY(${(1 - p) * 40}px) scale(${1 + (1 - p) * 0.2})`,
                  filter: `blur(${(1 - p) * 20}px)`,
                  textShadow: `0 0 ${26 * glow}px rgba(255,255,255,0.55), 0 0 ${95 * glow}px rgba(255,140,50,0.65), 0 0 ${210 * glow}px rgba(255,70,0,0.45), 0 14px 46px rgba(50,8,0,0.6)`,
                }}
              >
                {c}
              </span>
            );
          })}
        </div>

        <div
          style={{
            marginTop: 26,
            height: 2,
            width: interpolate(frame, [110, 162], [0, 430], {...clamp, easing: Easing.out(Easing.cubic)}),
            background:
              "linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,244,228,1) 50%, rgba(255,255,255,0) 100%)",
            boxShadow: "0 0 26px rgba(255,180,90,0.95)",
          }}
        />
      </div>
    </AbsoluteFill>
  );
};

/* ------------------------------------------------------------------ *
 *  S2 — GIANT DISPLAY WORDS
 * ------------------------------------------------------------------ */

const WordStack: React.FC<{text: string; start: number; topPct: number; size: number}> = ({
  text,
  start,
  topPct,
  size,
}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  if (frame < start) return null;
  const p = spring({frame: frame - start, fps, config: {damping: 15, mass: 0.5, stiffness: 150}, durationInFrames: 32});
  const beatPhase = ((frame - start) % BEAT_FRAMES) / BEAT_FRAMES;
  const pulse = 1 + 0.018 * Math.pow(1 - beatPhase, 3);
  const s = (1.42 - p * 0.42) * pulse;

  const common: React.CSSProperties = {
    position: "absolute",
    top: `${topPct}%`,
    left: "50%",
    fontFamily: "Anton",
    fontSize: size,
    lineHeight: 0.88,
    letterSpacing: "-0.015em",
    whiteSpace: "nowrap",
  };

  return (
    <>
      <div
        style={{
          ...common,
          color: "#ff2d55",
          opacity: 0.68 * p,
          mixBlendMode: "screen",
          transform: `translate(-50%, -50%) translateX(${-11 + (1 - p) * 34}px) scale(${s}) rotate(-3deg)`,
          filter: "blur(1.2px)",
        }}
      >
        {text}
      </div>
      <div
        style={{
          ...common,
          color: "#00e5ff",
          opacity: 0.55 * p,
          mixBlendMode: "screen",
          transform: `translate(-50%, -50%) translateX(${11 - (1 - p) * 34}px) scale(${s}) rotate(-3deg)`,
          filter: "blur(1.2px)",
        }}
      >
        {text}
      </div>
      <div
        style={{
          ...common,
          color: "#ffffff",
          opacity: p,
          transform: `translate(-50%, -50%) scale(${s}) rotate(-3deg)`,
          filter: `blur(${(1 - p) * 8}px)`,
          textShadow: `0 0 36px rgba(255,255,255,0.5), 0 0 110px rgba(255,130,40,0.7), 0 16px 54px rgba(70,12,0,0.65)`,
        }}
      >
        {text}
      </div>
    </>
  );
};

export const BigWords: React.FC = () => (
  <AbsoluteFill>
    <AbsoluteFill
      style={{
        background: "radial-gradient(ellipse 78% 52% at 50% 50%, rgba(0,0,0,0.55) 0%, rgba(0,0,0,0.32) 55%, rgba(0,0,0,0) 100%)",
      }}
    />
    <WordStack text={COPY.bigWords[0]} start={0} topPct={38.0} size={216} />
    <WordStack text={COPY.bigWords[1]} start={38} topPct={62.0} size={216} />
  </AbsoluteFill>
);

/* ------------------------------------------------------------------ *
 *  S3 — SPLIT SCREEN NAME PLATES
 * ------------------------------------------------------------------ */

export const NamePlates: React.FC = () => {
  const frame = useCurrentFrame();
  const inAt = (d: number) => interpolate(frame, [d, d + 12], [0, 1], clamp);
  const rule = (d: number) =>
    interpolate(frame, [d, d + 22], [0, 1], {...clamp, easing: Easing.out(Easing.cubic)});

  const labelBase: React.CSSProperties = {
    position: "absolute",
    top: "63%",
    fontFamily: "Inter",
    fontWeight: 700,
    fontSize: 38,
    letterSpacing: "0.04em",
    color: "#fffdf8",
    textShadow: "0 2px 20px rgba(0,0,0,0.95), 0 0 34px rgba(255,160,80,0.5)",
  };

  return (
    <AbsoluteFill>
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: 0,
          width: 3,
          height: HEIGHT * rule(2),
          transform: "translateX(-50%)",
          background:
            "linear-gradient(180deg, rgba(255,255,255,0) 0%, #fff 20%, #fff 80%, rgba(255,255,255,0) 100%)",
          boxShadow: "0 0 24px rgba(255,190,120,0.95)",
        }}
      />

      <div
        style={{
          ...labelBase,
          left: 40,
          opacity: inAt(6),
          transform: `translateX(${(1 - inAt(6)) * -16}px)`,
        }}
      >
        {COPY.names[0]}
      </div>
      <div
        style={{
          position: "absolute",
          left: 40,
          top: "calc(63% + 42px)",
          height: 2,
          width: 236 * rule(8),
          background: "linear-gradient(90deg, rgba(255,255,255,0.95), rgba(255,255,255,0))",
          boxShadow: "0 0 16px rgba(255,190,120,0.8)",
        }}
      />

      <div
        style={{
          ...labelBase,
          right: 40,
          opacity: inAt(12),
          transform: `translateX(${(1 - inAt(12)) * 16}px)`,
        }}
      >
        {COPY.names[1]}
      </div>
      <div
        style={{
          position: "absolute",
          right: 40,
          top: "calc(63% + 42px)",
          height: 2,
          width: 236 * rule(14),
          background: "linear-gradient(270deg, rgba(255,255,255,0.95), rgba(255,255,255,0))",
          boxShadow: "0 0 16px rgba(255,190,120,0.8)",
        }}
      />

      {/* legibility scrim */}
      <AbsoluteFill
        style={{
          background: "linear-gradient(180deg, rgba(0,0,0,0) 45%, rgba(0,0,0,0.45) 82%, rgba(0,0,0,0.62) 100%)",
        }}
      />
    </AbsoluteFill>
  );
};

/* ------------------------------------------------------------------ *
 *  MONTAGE WORD PUNCHES
 * ------------------------------------------------------------------ */

export const WordPunch: React.FC<{text: string; size?: number}> = ({text, size = 226}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const p = spring({frame, fps, config: {damping: 17, mass: 0.5, stiffness: 190}, durationInFrames: 20});
  const out = interpolate(frame, [20, 32], [1, 0], clamp);
  const op = p * out;
  return (
    <AbsoluteFill style={{alignItems: "center", justifyContent: "center"}}>
      <div
        style={{
          fontFamily: "Anton",
          fontSize: size,
          color: "#fff",
          letterSpacing: "-0.01em",
          opacity: op,
          transform: `scale(${1.48 - p * 0.48}) rotate(-3.5deg)`,
          textShadow: `0 0 40px rgba(255,255,255,0.55), 0 0 130px rgba(255,110,20,0.8)`,
          filter: `blur(${(1 - p) * 6}px)`,
        }}
      >
        {text}
      </div>
    </AbsoluteFill>
  );
};

/* ------------------------------------------------------------------ *
 *  END CARD
 * ------------------------------------------------------------------ */

export const EndCard: React.FC = () => {
  const frame = useCurrentFrame();
  const inP = interpolate(frame, [4, 32], [0, 1], {...clamp, easing: Easing.out(Easing.cubic)});
  const out = interpolate(frame, [120, 168], [1, 0], clamp);
  return (
    <AbsoluteFill style={{alignItems: "center", justifyContent: "center", opacity: inP * out}}>
      <AbsoluteFill
        style={{
          background:
            "radial-gradient(ellipse 74% 36% at 50% 50%, rgba(0,0,0,0.78) 0%, rgba(0,0,0,0.58) 58%, rgba(0,0,0,0) 100%)",
        }}
      />
      <div
        style={{
          fontFamily: "NotoJP",
          fontVariationSettings: "'wght' 900",
          fontSize: 146,
          color: "#fff",
          letterSpacing: "-0.02em",
          textShadow: "0 0 34px rgba(255,255,255,0.75), 0 0 110px rgba(255,150,60,0.8), 0 0 200px rgba(255,80,0,0.5), 0 12px 44px rgba(30,4,0,0.8)",
          transform: `translateY(${(1 - inP) * 20}px)`,
        }}
      >
        {COPY.endJp}
      </div>
      <div
        style={{
          marginTop: 14,
          fontFamily: "Inter",
          fontWeight: 600,
          fontSize: 26,
          letterSpacing: "0.46em",
          color: "#fff3e4",
          paddingLeft: 10,
          opacity: interpolate(frame, [24, 48], [0, 1], clamp),
          textShadow: "0 2px 16px rgba(0,0,0,0.95), 0 0 26px rgba(255,120,30,0.9)",
        }}
      >
        {COPY.endSub.toUpperCase()}
      </div>
    </AbsoluteFill>
  );
};

export const _u = {WIDTH};
