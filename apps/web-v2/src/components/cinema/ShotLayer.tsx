import { memo } from 'react';
import FrameGuide from '@/components/cinema/FrameGuide';
import SceneCanvas from '@/components/cinema/SceneCanvas';
import TitleLayer from '@/components/cinema/TitleLayer';
import { aspectRatio, type CinemaAspect, type Shot } from '@/cinema/model';
import { classifyCinemaScene } from '@/cinema/sceneRenderer';
import { lookStyles, renderEffects } from '@/cinema/fx/looks';
import { getStock } from '@/cinema/fx/stock';
import { titleProgress } from '@/cinema/fx/titles';

function kenBurns(move: Shot['move'], p: number) {
  const c = p - 0.5;
  switch (move) {
    case 'Push in':
      return `scale(${1.05 + 0.15 * p})`;
    case 'Pull out':
      return `scale(${1.2 - 0.15 * p})`;
    case 'Pan left':
    case 'Dolly left':
      return `scale(1.12) translateX(${c * 8}%)`;
    case 'Pan right':
    case 'Dolly right':
      return `scale(1.12) translateX(${-c * 8}%)`;
    case 'Tilt up':
    case 'Crane up':
      return `scale(1.12) translateY(${c * 8}%)`;
    case 'Tilt down':
      return `scale(1.12) translateY(${-c * 8}%)`;
    case 'Handheld':
      return `scale(1.08) translate(${Math.sin(p * 40) * 0.5}%, ${Math.sin(p * 33) * 0.4}%)`;
    case 'Orbit':
      return `scale(1.15) translateX(${Math.sin(c * Math.PI) * -6}%) rotate(${c * 3}deg)`;
    default:
      return 'scale(1.05)';
  }
}

interface Props {
  shot: Shot;
  aspect: CinemaAspect;
  /** 0..1 through the shot. */
  progress?: number;
  guides?: boolean;
  /** Override the title entrance amount (1 = fully shown). */
  titleK?: number;
  /** Shared project look string so grid/player classification matches MP4 export. */
  projectLook?: string;
}

/** A shot's picture: backdrop or brief-grounded procedural scene, grade, effect stack and title. */
function ShotLayer({ shot, aspect, progress = 0, guides = false, titleK, projectLook = '' }: Props) {
  const fx = shot.fx ?? {};
  const t = progress * shot.duration;
  const plate = getStock(fx.plate);
  const scene = plate ? null : classifyCinemaScene(shot, projectLook);
  const look = lookStyles(fx.look, fx.lookAmount ?? 1);
  const eff = renderEffects(fx.effects, t);
  const filter = [look.filter, ...eff.frame.filter].filter(Boolean).join(' ') || undefined;
  const transform = eff.frame.transform.join(' ') || undefined;

  return (
    <div className="relative overflow-hidden bg-black" style={{ aspectRatio: `${aspectRatio(aspect)}`, containerType: 'inline-size' }}>
      {plate ? (
        <div className="absolute inset-0" style={{ transform: [transform, kenBurns(shot.move, progress)].filter(Boolean).join(' '), willChange: 'transform' }}>
          <div className="absolute inset-0" style={{ background: plate.background, backgroundSize: plate.size ?? 'cover', filter }} />
        </div>
      ) : scene && scene.kind !== 'character_guide' ? (
        <div className="absolute inset-0" style={{ filter, transform }}>
          <SceneCanvas shot={shot} aspect={aspect} progress={progress} projectLook={projectLook} />
        </div>
      ) : (
        <div className="absolute inset-0" style={{ filter, transform }}>
          <FrameGuide shot={shot} aspect={aspect} progress={progress} guides={guides} />
        </div>
      )}
      {look.tint && <div className="pointer-events-none absolute inset-0" style={look.tint} />}
      {eff.overlays.map((o, i) => (
        <div key={i} className="pointer-events-none absolute inset-0" style={o} />
      ))}
      {fx.title?.text && <TitleLayer title={fx.title} k={titleK ?? titleProgress(t, shot.duration)} />}
    </div>
  );
}

export default memo(ShotLayer);
