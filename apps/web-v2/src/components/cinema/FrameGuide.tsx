import { memo } from 'react';
import { aspectRatio, fov, type CinemaAspect, type Framing, type Shot } from '@/cinema/model';

// Figure units: feet at y=0, top of head at y=-100.
const BODY =
  'M -4 -83 L 4 -83 L 4 -79 L 13 -77 Q 16 -76 16 -72 L 15 -50 L 11 -48 L 9 -48 L 8 0 L 2 0 L 0 -40 L -2 0 L -8 0 L -9 -48 L -11 -48 L -15 -50 L -16 -72 Q -16 -76 -13 -77 L -4 -79 Z';

/** Portion of the figure (in figure units, measured from the top of the head) the frame holds, plus the anchor point. */
const SPAN: Record<Framing, { span: number; anchor: number }> = {
  EWS: { span: 800, anchor: -50 },
  WS: { span: 118, anchor: -52 },
  MS: { span: 58, anchor: -74 },
  MCU: { span: 34, anchor: -84 },
  CU: { span: 20, anchor: -90 },
  ECU: { span: 7, anchor: -92 },
  OTS: { span: 40, anchor: -82 },
  POV: { span: 260, anchor: -50 },
  INSERT: { span: 40, anchor: -82 },
};

function tint(lighting: string) {
  const l = lighting.toLowerCase();
  if (/golden|sunset|sunrise|warm|tungsten|candle|fire|amber/.test(l)) return ['#3a2414', '#c98a3c'];
  if (/neon|cyber|magenta|pink/.test(l)) return ['#1a1022', '#e0408a'];
  if (/night|moon|blue|cold|cool|steel/.test(l)) return ['#0b1422', '#4f86c6'];
  if (/red|danger|emergency/.test(l)) return ['#220c0c', '#c0392b'];
  if (/green|forest|toxic/.test(l)) return ['#0d1a12', '#4caf7a'];
  if (/overcast|grey|gray|flat|diffuse/.test(l)) return ['#17181a', '#8a9099'];
  return ['#111214', '#9aa3ad'];
}

function motion(move: Shot['move'], p: number, W: number, H: number) {
  const c = p - 0.5;
  const t = p * 6;
  switch (move) {
    case 'Push in':
      return { s: 1 + 0.2 * p, bx: 0, by: 0, sx: 0 };
    case 'Pull out':
      return { s: 1.2 - 0.2 * p, bx: 0, by: 0, sx: 0 };
    case 'Pan left':
      return { s: 1, bx: W * 0.16 * c, by: 0, sx: W * 0.16 * c };
    case 'Pan right':
      return { s: 1, bx: -W * 0.16 * c, by: 0, sx: -W * 0.16 * c };
    case 'Tilt up':
      return { s: 1, bx: 0, by: H * 0.2 * c, sx: 0 };
    case 'Tilt down':
      return { s: 1, bx: 0, by: -H * 0.2 * c, sx: 0 };
    case 'Dolly left':
      return { s: 1, bx: W * 0.05 * c, by: 0, sx: W * 0.2 * c };
    case 'Dolly right':
      return { s: 1, bx: -W * 0.05 * c, by: 0, sx: -W * 0.2 * c };
    case 'Crane up':
      return { s: 1.08 - 0.08 * p, bx: 0, by: H * 0.22 * c, sx: 0 };
    case 'Handheld':
      return { s: 1.03, bx: Math.sin(t * 7.1) * 0.8 + Math.sin(t * 3.3) * 1.2, by: Math.sin(t * 5.7) * 0.9, sx: 0 };
    case 'Orbit':
      return { s: 1, bx: -W * 0.25 * Math.sin(c * Math.PI), by: 0, sx: W * 0.08 * Math.sin(c * Math.PI) };
    default:
      return { s: 1, bx: 0, by: 0, sx: 0 };
  }
}

interface Props {
  shot: Shot;
  aspect: CinemaAspect;
  progress?: number;
  guides?: boolean;
  className?: string;
}

/** Schematic camera frame: framing scale, angle (horizon), lens field of view (floor perspective), movement and light tint are all derived from the shot. */
function FrameGuide({ shot, aspect, progress = 0, guides = true, className = '' }: Props) {
  const ar = aspectRatio(aspect);
  const H = 100;
  const W = H * ar;
  const [dark, key] = tint(shot.lighting);
  const m = motion(shot.move, progress, W, H);
  const birds = shot.angle === "Bird's eye";
  const horizon = shot.angle === 'Low' ? H * 0.78 : shot.angle === 'High' ? H * 0.22 : H * 0.48;
  const vp = horizon + m.by;
  const spread = (fov(shot.lens) / 40) * W;
  const { span, anchor } = SPAN[shot.framing];
  const scale = (H * 0.92) / span;
  const subjectX = (shot.framing === 'OTS' ? W * 0.64 : shot.framing === 'POV' ? W * 0.55 : W * 0.5) + m.sx;
  const headroom = shot.framing === 'ECU' ? H * 0.5 : shot.framing === 'EWS' || shot.framing === 'POV' ? horizon : H * 0.52;
  const angleTilt = shot.angle === 'Low' ? 0.94 : shot.angle === 'High' ? 1.04 : 1;
  const gid = `g${shot.id}`;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={`block w-full ${className}`} style={{ aspectRatio: `${ar}` }} aria-hidden>
      <defs>
        <radialGradient id={`${gid}k`} cx="0.3" cy="0.25" r="0.9">
          <stop offset="0" stopColor={key} stopOpacity="0.38" />
          <stop offset="1" stopColor={dark} stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`${gid}s`} x1="0" x2="1">
          <stop offset="0" stopColor={key} stopOpacity="0.5" />
          <stop offset="0.6" stopColor="#0a0a0b" />
        </linearGradient>
        <radialGradient id={`${gid}v`} cx="0.5" cy="0.5" r="0.75">
          <stop offset="0.6" stopColor="#000" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity={shot.framing === 'POV' ? 0.85 : 0.5} />
        </radialGradient>
        <clipPath id={`${gid}c`}>
          <rect width={W} height={H} />
        </clipPath>
      </defs>
      <g clipPath={`url(#${gid}c)`}>
        <rect width={W} height={H} fill={dark} />
        <g transform={`translate(${W / 2} ${H / 2}) rotate(${shot.angle === 'Dutch' ? 12 : 0}) scale(${m.s}) translate(${-W / 2} ${-H / 2})`}>
          {birds ? (
            <g transform={`translate(${m.bx} ${m.by})`} stroke={key} strokeOpacity="0.16" strokeWidth="0.3">
              {Array.from({ length: 13 }, (_, i) => (
                <line key={`v${i}`} x1={(i - 2) * (W / 8)} x2={(i - 2) * (W / 8)} y1={-H} y2={H * 2} />
              ))}
              {Array.from({ length: 9 }, (_, i) => (
                <line key={`h${i}`} x1={-W} x2={W * 2} y1={(i - 2) * (H / 4)} y2={(i - 2) * (H / 4)} />
              ))}
            </g>
          ) : (
            <g transform={`translate(${m.bx} 0)`}>
              <rect x={-W} y={vp} width={W * 3} height={H * 2} fill="#000" fillOpacity="0.28" />
              <line x1={-W} x2={W * 2} y1={vp} y2={vp} stroke={key} strokeOpacity="0.35" strokeWidth="0.35" />
              {Array.from({ length: 11 }, (_, i) => (
                <line key={i} x1={W / 2} y1={vp} x2={W / 2 + (i - 5) * spread} y2={H * 1.6} stroke={key} strokeOpacity="0.12" strokeWidth="0.3" />
              ))}
            </g>
          )}
          <rect width={W} height={H} fill={`url(#${gid}k)`} />

          {shot.framing === 'INSERT' ? (
            <g transform={`translate(${subjectX} ${H * 0.55})`}>
              <rect x={-W * 0.16} y={-H * 0.14} width={W * 0.32} height={H * 0.28} rx="2" fill={`url(#${gid}s)`} />
              <rect x={-W * 0.16} y={-H * 0.14} width={W * 0.32} height={H * 0.28} rx="2" fill="none" stroke={key} strokeOpacity="0.6" strokeWidth="0.4" />
            </g>
          ) : birds ? (
            <g transform={`translate(${subjectX} ${H / 2}) scale(${scale * 0.35})`}>
              <ellipse rx="16" ry="9" fill={`url(#${gid}s)`} />
              <circle r="6.5" fill="#0a0a0b" stroke={key} strokeOpacity="0.5" strokeWidth={0.6} />
            </g>
          ) : (
            <g transform={`translate(${subjectX} ${headroom}) scale(${scale} ${scale * angleTilt}) translate(0 ${-anchor})`}>
              <path d={BODY} fill={`url(#${gid}s)`} />
              <ellipse cx="0" cy="-91" rx="6.5" ry="8.5" fill={`url(#${gid}s)`} />
              {(shot.framing === 'CU' || shot.framing === 'ECU' || shot.framing === 'MCU') && (
                <g fill={key} fillOpacity="0.7">
                  <ellipse cx="-2.6" cy="-92" rx="1.3" ry="0.55" />
                  <ellipse cx="2.6" cy="-92" rx="1.3" ry="0.55" />
                </g>
              )}
            </g>
          )}

          {shot.framing === 'OTS' && (
            <g transform={`translate(${W * 0.12 + m.sx * 1.6} ${H * 1.02}) scale(${(H * 1.2) / 60})`}>
              <path d={BODY} fill="#050506" transform="translate(0 52)" />
              <ellipse cx="0" cy="-39" rx="6.5" ry="8.5" fill="#050506" />
            </g>
          )}
          {shot.framing === 'POV' && (
            <g fill="#050506">
              <ellipse cx={W * 0.22} cy={H * 1.02} rx={W * 0.11} ry={H * 0.16} />
              <ellipse cx={W * 0.8} cy={H * 1.04} rx={W * 0.1} ry={H * 0.15} />
            </g>
          )}
        </g>
        <rect width={W} height={H} fill={`url(#${gid}v)`} />
        {guides && (
          <g stroke="#fff" strokeOpacity="0.12" strokeWidth="0.25">
            <line x1={W / 3} x2={W / 3} y1="0" y2={H} />
            <line x1={(2 * W) / 3} x2={(2 * W) / 3} y1="0" y2={H} />
            <line y1={H / 3} y2={H / 3} x1="0" x2={W} />
            <line y1={(2 * H) / 3} y2={(2 * H) / 3} x1="0" x2={W} />
          </g>
        )}
      </g>
    </svg>
  );
}

export default memo(FrameGuide);
