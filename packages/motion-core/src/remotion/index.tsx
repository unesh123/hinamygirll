import type React from 'react';
import { useLayoutEffect, useRef } from 'react';
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  OffthreadVideo,
  Sequence,
  Series,
  interpolate,
  random,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { applyPreset, renderFrame, type Comp, type PresetId, type RenderCache } from '../index';

export interface EnergyFrame {
  frame?: number;
  t?: number;
  energy: number;
  bass?: number;
  mid?: number;
  high?: number;
}

export interface LyricWord {
  word: string;
  start: number;
  end: number;
  startFrame?: number;
  endFrame?: number;
  emphasis?: boolean;
}

function resolveSrc(raw?: string): string | undefined {
  if (!raw) return undefined;
  if (raw.startsWith('http://') || raw.startsWith('https://') || raw.startsWith('data:') || raw.startsWith('blob:')) {
    return raw;
  }
  return staticFile(raw);
}

/** Look up normalized band energy at current frame/time from audio energy JSON. */
export function sampleEnergyAtTime(frames: EnergyFrame[] | undefined, t: number): { energy: number; bass: number; mid: number; high: number } {
  if (!frames || frames.length === 0) return { energy: 0.35, bass: 0.35, mid: 0.35, high: 0.35 };
  let lo = 0;
  let hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    const mt = frames[mid].t ?? mid / 30;
    if (mt < t) lo = mid + 1;
    else hi = mid;
  }
  const f = frames[Math.max(0, Math.min(frames.length - 1, lo))];
  return {
    energy: Math.max(0, Math.min(1, f.energy ?? 0.35)),
    bass: Math.max(0, Math.min(1, f.bass ?? f.energy ?? 0.35)),
    mid: Math.max(0, Math.min(1, f.mid ?? f.energy ?? 0.35)),
    high: Math.max(0, Math.min(1, f.high ?? f.energy ?? 0.35)),
  };
}

export const KatanaSlice: React.FC<{
  text?: string;
  subtext?: string;
  slashAtSec?: number;
  slashAt?: number;
  accent?: string;
  bg?: string;
  ink?: string;
  fontSize?: number;
}> = ({ text = 'HINA', subtext, slashAtSec, slashAt, accent = '#ff3b3b', bg = '#05070e', ink = '#f8fafc', fontSize = 188 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const safeText = String(text || 'HINA').trim() || 'HINA';
  const scaleFactor = Math.min(width, height) / 1080;
  const maxFitSize = Math.floor((width * 0.80) / Math.max(2.6, safeText.length * 0.58));
  const effSize = Math.max(36, Math.min(Math.round(fontSize * scaleFactor), maxFitSize));

  const hitFrame = slashAtSec != null ? Math.round(slashAtSec * fps) : Math.round((slashAt ?? 16) * (fps / 30));
  const t = frame - hitFrame;
  const intro = spring({ frame, fps, config: { damping: 18, stiffness: 180, mass: 0.8 } });
  const slashFrames = Math.max(4, Math.round(0.14 * fps));
  const slash = interpolate(t, [0, slashFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.exp),
  });
  const streakOpacity = interpolate(t, [0, Math.max(2, Math.round(0.05 * fps)), Math.max(6, Math.round(0.32 * fps))], [0, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const splitStart = Math.max(2, Math.round(0.06 * fps));
  const split = t >= splitStart ? spring({ frame: t - splitStart, fps, config: { damping: 13, stiffness: 160, mass: 0.7 } }) : 0;
  const off = split * Math.max(16, Math.round(48 * scaleFactor));
  const flash = t >= splitStart && t < splitStart + Math.max(2, Math.round(0.04 * fps));

  const baseStyle: React.CSSProperties = {
    fontSize: effSize,
    fontWeight: 900,
    letterSpacing: '-0.04em',
    lineHeight: 1.02,
    whiteSpace: 'nowrap',
    color: flash ? bg : ink,
    fontFamily: 'Inter, system-ui, -apple-system, sans-serif',
    textShadow: flash ? 'none' : `0 0 ${Math.round(28 * scaleFactor)}px ${accent}55`,
  };

  return (
    <AbsoluteFill
      style={{
        background: flash ? '#ffffff' : `radial-gradient(circle at 50% 45%, #111b36 0%, ${bg} 74%)`,
        justifyContent: 'center',
        alignItems: 'center',
        padding: '0 9%',
      }}
    >
      <div
        style={{
          position: 'relative',
          opacity: Math.max(0.12, intro),
          transform: `scale(${(0.9 + intro * 0.1).toFixed(4)})`,
        }}
      >
        <div
          style={{
            ...baseStyle,
            clipPath: 'polygon(0 0, 100% 0, 100% 41%, 0 59%)',
            transform: `translate(${(-off).toFixed(2)}px, ${(-off * 0.34).toFixed(2)}px)`,
          }}
        >
          {safeText}
        </div>
        <div
          style={{
            ...baseStyle,
            position: 'absolute',
            inset: 0,
            clipPath: 'polygon(0 59%, 100% 41%, 100% 100%, 0 100%)',
            transform: `translate(${off.toFixed(2)}px, ${(off * 0.34).toFixed(2)}px)`,
          }}
        >
          {safeText}
        </div>
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          style={{
            position: 'absolute',
            inset: '-24% -16%',
            width: '132%',
            height: '148%',
            opacity: streakOpacity,
            pointerEvents: 'none',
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
            style={{ filter: `drop-shadow(0 0 10px ${accent}) drop-shadow(0 0 24px ${accent})` }}
          />
        </svg>
      </div>
      {subtext && (
        <div
          style={{
            position: 'absolute',
            bottom: '16%',
            left: '9%',
            right: '9%',
            textAlign: 'center',
            fontSize: Math.max(22, Math.round(effSize * 0.24)),
            fontWeight: 700,
            letterSpacing: '0.2em',
            textTransform: 'uppercase',
            color: flash ? bg : accent,
            opacity: Math.max(0.2, intro),
            fontFamily: 'Inter, system-ui, sans-serif',
          }}
        >
          {subtext}
        </div>
      )}
    </AbsoluteFill>
  );
};

export const KineticWords: React.FC<{
  words?: { text: string; at: number }[];
  accent?: string;
  bg?: string;
  ink?: string;
}> = ({ words = [{ text: 'CREATE', at: 0 }], accent = '#38bdf8', bg = '#05070e', ink = '#f8fafc' }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const tSec = frame / Math.max(1, fps);
  const safeWords = words.length > 0 ? words : [{ text: 'MOTION', at: 0 }];
  const foundIdx = safeWords.reduce((acc, w, i) => (tSec >= w.at ? i : acc), -1);
  const currentIdx = foundIdx >= 0 ? foundIdx : 0;
  const w = safeWords[currentIdx];
  const local = Math.max(0, frame - Math.round(w.at * fps));
  const s = spring({ frame: local, fps, config: { damping: 12, stiffness: 240, mass: 0.55 } });
  const scale = interpolate(s, [0, 1], [1.65, 1]);
  const blur = interpolate(s, [0, 1], [12, 0]);
  const flash = foundIdx >= 0 && local < Math.max(1, Math.round(fps * 0.04));
  const highlight = currentIdx % 3 === 2;
  const scaleFactor = Math.min(width, height) / 1080;
  const maxFitSize = Math.floor((width * 0.80) / Math.max(2.4, w.text.length * 0.56));
  const fontSize = Math.max(36, Math.min(Math.round(176 * scaleFactor), maxFitSize));

  return (
    <AbsoluteFill
      style={{
        background: flash ? '#141e38' : bg,
        justifyContent: 'center',
        alignItems: 'center',
        padding: '0 9%',
      }}
    >
      <div
        style={{
          fontFamily: 'Inter, system-ui, -apple-system, sans-serif',
          fontWeight: 900,
          fontSize,
          letterSpacing: '-0.04em',
          lineHeight: 1.05,
          textAlign: 'center',
          textTransform: 'uppercase',
          color: highlight ? accent : ink,
          transform: `scale(${scale.toFixed(4)}) translateY(${((1 - s) * 28 * scaleFactor).toFixed(1)}px)`,
          filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
          textShadow: highlight ? `0 0 42px ${accent}88` : '0 8px 28px rgba(0,0,0,0.45)',
        }}
      >
        {w.text}
      </div>
    </AbsoluteFill>
  );
};

export const LetterStagger: React.FC<{
  text: string;
  startFrame?: number;
  staggerFrames?: number;
  fontSize?: number;
  color?: string;
  accentColor?: string;
}> = ({ text, startFrame = 0, staggerFrames, fontSize = 120, color = '#f8fafc', accentColor }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const step = staggerFrames ?? Math.max(3, Math.round(0.05 * fps));
  const chars = Array.from(text);

  return (
    <div style={{ display: 'inline-flex', flexWrap: 'wrap', justifyContent: 'center', alignItems: 'baseline' }}>
      {chars.map((ch, idx) => {
        const local = frame - (startFrame + idx * step);
        const s = local >= 0 ? spring({ frame: local, fps, config: { damping: 14, stiffness: 230, mass: 0.65 } }) : 0;
        const opacity = interpolate(local, [0, Math.max(3, Math.round(fps * 0.08))], [0, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        const y = (1 - s) * 34;
        return (
          <span
            key={`${idx}-${ch}`}
            style={{
              display: 'inline-block',
              whiteSpace: 'pre',
              fontSize,
              fontWeight: 900,
              letterSpacing: '-0.03em',
              color: accentColor && idx === 0 ? accentColor : color,
              opacity,
              transform: `translateY(${y.toFixed(1)}px) scale(${(0.84 + s * 0.16).toFixed(4)})`,
            }}
          >
            {ch}
          </span>
        );
      })}
    </div>
  );
};

export const LyricSyncOverlay: React.FC<{
  words: LyricWord[];
  accent?: string;
  ink?: string;
}> = ({ words, accent = '#ff3b3b', ink = '#f8fafc' }) => {
  const frame = useCurrentFrame();
  const { fps, width } = useVideoConfig();
  const t = frame / Math.max(1, fps);

  const activeIdx = words.findIndex((w) => {
    const sf = w.startFrame ?? Math.round(w.start * fps);
    const ef = w.endFrame ?? Math.round(w.end * fps);
    return frame >= sf && frame <= ef + 1;
  });
  const current = activeIdx >= 0 ? words[activeIdx] : words.find((w) => t <= w.end) ?? words[words.length - 1];
  if (!current) return null;

  const sf = current.startFrame ?? Math.round(current.start * fps);
  const local = Math.max(0, frame - sf);
  const pop = spring({ frame: local, fps, config: { damping: 13, stiffness: 260, mass: 0.55 } });
  const fontSize = Math.min(Math.round(width * 0.13), Math.floor((width * 0.80) / Math.max(2.4, current.word.length * 0.56)));

  // Context chunk of adjacent words cleanly grouped inside 9:16 safe bounds
  const windowStart = Math.max(0, (activeIdx >= 0 ? activeIdx : 0) - 2);
  const slice = words.slice(windowStart, windowStart + 5);

  return (
    <AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center', padding: '14% 9%' }}>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'center',
          alignItems: 'center',
          gap: '0.28em',
          maxWidth: '82%',
        }}
      >
        {slice.map((w, idx) => {
          const isNow = windowStart + idx === activeIdx;
          return (
            <span
              key={`${windowStart + idx}-${w.word}`}
              style={{
                fontFamily: 'Inter, system-ui, sans-serif',
                fontWeight: isNow ? 900 : 700,
                fontSize: isNow ? fontSize : Math.round(fontSize * 0.62),
                letterSpacing: '-0.03em',
                color: isNow ? (w.emphasis ? accent : '#ffffff') : `${ink}55`,
                transform: isNow ? `scale(${(0.92 + pop * 0.12).toFixed(4)})` : 'scale(1)',
                textShadow: isNow ? `0 0 32px ${accent}88` : 'none',
                textTransform: 'uppercase',
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

export const AuraTitle: React.FC<{
  text?: string;
  subtext?: string;
  color?: string;
  bg?: string;
  energy?: number;
}> = ({ text = 'HINA', subtext, color = '#8b7bff', bg = '#05070e', energy = 0.45 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const intro = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const scaleFactor = Math.min(width, height) / 1080;
  const safeText = String(text || 'HINA').trim() || 'HINA';
  const maxFitSize = Math.floor((width * 0.80) / Math.max(2.6, safeText.length * 0.56));
  const fontSize = Math.max(36, Math.min(Math.round(160 * scaleFactor), maxFitSize));
  const glow = 24 + energy * 88;

  const particles = Array.from({ length: 48 }, (_, i) => {
    const x = random(`ax${i}`) * width;
    const speed = (1.6 + random(`as${i}`) * 4.5) * (30 / Math.max(15, fps));
    const y = height - ((frame * speed + random(`ay${i}`) * height) % (height + 80));
    const size = Math.max(2, (2 + random(`ar${i}`) * 4) * scaleFactor);
    return (
      <div
        key={i}
        style={{
          position: 'absolute',
          left: x,
          top: y,
          width: size,
          height: size,
          borderRadius: '50%',
          background: color,
          opacity: 0.35 + energy * 0.55,
          boxShadow: `0 0 ${(8 + energy * 16).toFixed(1)}px ${color}`,
        }}
      />
    );
  });

  return (
    <AbsoluteFill style={{ background: `radial-gradient(circle at 50% 56%, #19113b 0%, ${bg} 74%)` }}>
      {particles}
      <AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center', padding: '0 9%' }}>
        <div
          style={{
            fontFamily: 'Inter, system-ui, sans-serif',
            fontWeight: 900,
            fontSize,
            letterSpacing: '-0.04em',
            textAlign: 'center',
            color: '#ffffff',
            opacity: Math.max(0.18, intro),
            transform: `translateY(${((1 - intro) * 44 * scaleFactor).toFixed(1)}px) scale(${(1 + energy * 0.04).toFixed(4)})`,
            textShadow: `0 0 ${glow.toFixed(1)}px ${color}, 0 0 ${(glow * 1.8).toFixed(1)}px ${color}66`,
          }}
        >
          {safeText}
        </div>
        {subtext && (
          <div
            style={{
              marginTop: 22 * scaleFactor,
              fontFamily: 'Inter, system-ui, sans-serif',
              fontWeight: 700,
              fontSize: Math.max(22, Math.round(fontSize * 0.24)),
              letterSpacing: '0.2em',
              textTransform: 'uppercase',
              color,
              opacity: intro,
            }}
          >
            {subtext}
          </div>
        )}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const SpeedLinesHit: React.FC<{
  hitAtSec?: number;
  text?: string;
  accent?: string;
}> = ({ hitAtSec = 0.2, text = 'DROP', accent = '#38bdf8' }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const hitFrame = Math.round(hitAtSec * fps);
  const t = frame - hitFrame;
  const flashFrames = Math.max(2, Math.round(fps * 0.05));
  const impact = t >= 0 && t < flashFrames;
  const cx = width / 2;
  const cy = height / 2;
  const scaleFactor = Math.min(width, height) / 1080;
  const safeText = String(text || '').trim();
  const maxFitSize = safeText ? Math.floor((width * 0.80) / Math.max(2.4, safeText.length * 0.56)) : 120;
  const fontSize = Math.max(36, Math.min(Math.round(168 * scaleFactor), maxFitSize));
  const stepSeed = Math.floor(frame / Math.max(1, Math.round(fps / 15)));
  const lines = Array.from({ length: 64 }, (_, i) => {
    const a = (i / 64) * Math.PI * 2 + random(`sla${i}-${stepSeed}`) * 0.06;
    const inner = (160 + random(`sli${i}-${stepSeed}`) * 200) * scaleFactor;
    const outer = Math.hypot(width, height);
    return (
      <line
        key={i}
        x1={cx + Math.cos(a) * inner}
        y1={cy + Math.sin(a) * inner}
        x2={cx + Math.cos(a) * outer}
        y2={cy + Math.sin(a) * outer}
        stroke={impact ? '#05070e' : i % 4 === 0 ? accent : '#ffffff'}
        strokeWidth={(1 + random(`slw${i}`) * 3) * Math.max(0.6, scaleFactor)}
      />
    );
  });

  return (
    <AbsoluteFill style={{ background: impact ? '#ffffff' : '#070b14' }}>
      <svg width={width} height={height} style={{ position: 'absolute', inset: 0, opacity: 0.72 }}>
        {lines}
      </svg>
      {safeText && (
        <AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center', padding: '0 9%' }}>
          <div
            style={{
              fontSize,
              fontWeight: 900,
              color: impact ? '#05070e' : '#ffffff',
              fontFamily: 'Inter, system-ui, sans-serif',
              letterSpacing: '-0.04em',
              textAlign: 'center',
              textShadow: impact ? 'none' : `0 0 36px ${accent}88`,
              transform: `scale(${(t < 0 ? 0.86 : 1 + Math.max(0, 6 - t) * 0.03).toFixed(4)})`,
            }}
          >
            {safeText}
          </div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};

export const PostFX: React.FC<{
  grade?: 'none' | 'tealOrange' | 'noir' | 'neon' | 'warmFilm';
  vignette?: number;
  grain?: number;
  letterbox?: boolean;
}> = ({ grade = 'tealOrange', vignette = 0.58, grain = 0.07, letterbox = false }) => {
  const f = useCurrentFrame();
  const seed = Math.floor(random(`pfx-${f}`) * 100);
  const grainSvg = `<svg xmlns='http://www.w3.org/2000/svg' width='240' height='240'><filter id='n'><feTurbulence baseFrequency='0.85' numOctaves='2' seed='${seed}'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>`;

  const grades: Record<string, React.CSSProperties> = {
    none: {},
    tealOrange: { background: 'linear-gradient(180deg, rgba(0,69,79,0.16), rgba(255,122,26,0.11))', mixBlendMode: 'overlay' },
    noir: { backdropFilter: 'grayscale(0.95) contrast(1.25)' },
    neon: { background: 'linear-gradient(135deg, rgba(255,0,168,0.16), rgba(0,229,255,0.16))', mixBlendMode: 'screen' },
    warmFilm: { background: 'rgba(255,179,107,0.14)', mixBlendMode: 'soft-light' },
  };

  return (
    <>
      <AbsoluteFill style={{ ...(grades[grade] ?? {}), pointerEvents: 'none' }} />
      {grain > 0 && (
        <AbsoluteFill
          style={{
            pointerEvents: 'none',
            opacity: Math.max(0, Math.min(0.25, grain)),
            mixBlendMode: 'overlay',
            backgroundImage: `url("data:image/svg+xml;utf8,${encodeURIComponent(grainSvg)}")`,
          }}
        />
      )}
      {vignette > 0 && (
        <AbsoluteFill
          style={{
            pointerEvents: 'none',
            background: `radial-gradient(ellipse at center, transparent 58%, rgba(0,0,0,${Math.max(0, Math.min(0.85, vignette))}) 100%)`,
          }}
        />
      )}
      {letterbox && (
        <>
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: '9%', background: '#000', pointerEvents: 'none' }} />
          <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: '9%', background: '#000', pointerEvents: 'none' }} />
        </>
      )}
    </>
  );
};

export const ProceduralPreset: React.FC<{
  preset: PresetId;
  title: string;
  subtitle?: string;
  palette?: Comp['palette'];
}> = ({ preset, title, subtitle = '', palette }) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const cacheRef = useRef<RenderCache>({});
  const aspect = width > height ? '16:9' : width < height ? '9:16' : '1:1';
  const base = applyPreset(
    {
      preset,
      title,
      subtitle,
      aspect,
      duration: Math.max(1, durationInFrames / Math.max(1, fps)),
      fps,
      palette: palette ?? { bg: '#06070d', ink: '#f8fafc', accent: '#ff3b3b' },
      params: {},
      effects: { chromatic: 4, grain: 0.18, vignette: 0.45, letterbox: 0 },
      layers: [],
    } as Comp,
    preset,
  );
  base.title = title;
  base.subtitle = subtitle;
  if (palette) base.palette = palette;

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    renderFrame(ctx, base, frame / Math.max(1, fps), cacheRef.current);
  }, [base, frame, fps]);

  return (
    <AbsoluteFill style={{ background: base.palette.bg }}>
      <canvas ref={canvasRef} width={width} height={height} style={{ width: '100%', height: '100%', display: 'block' }} />
    </AbsoluteFill>
  );
};

export { AbsoluteFill, Audio, Easing, Img, OffthreadVideo, Sequence, Series, interpolate, random, resolveSrc, spring, staticFile };
