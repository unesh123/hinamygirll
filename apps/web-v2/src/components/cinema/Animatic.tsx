import { useEffect, useRef, useState } from 'react';
import { Pause, Play, SkipBack, SkipForward, X } from 'lucide-react';
import ShotLayer from '@/components/cinema/ShotLayer';
import { TransitionStage } from '@/components/cinema/library/cards';
import { DEFAULT_TRANSITION_DUR } from '@/cinema/fx/apply';
import { resolveTransition, transitionFrame } from '@/cinema/fx/transitions';
import { aspectRatio, FRAMING_LABEL, runtime, timecode, type CinemaProject } from '@/cinema/model';

export default function Animatic({ project, start, onClose }: { project: CinemaProject; start: number; onClose: () => void }) {
  const shots = project.shots;
  const total = runtime(project);
  const starts = shots.reduce<number[]>((acc, s, i) => (acc.push(i ? acc[i - 1] + shots[i - 1].duration : 0), acc), []);
  const [t, setT] = useState(() => starts[start] ?? 0);
  const [playing, setPlaying] = useState(true);
  const [notes, setNotes] = useState(() => !shots.some((s) => s.fx?.title?.text));
  const tRef = useRef(t);
  tRef.current = t;

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const next = tRef.current + (now - last) / 1000;
      last = now;
      if (next >= total) {
        setT(total);
        setPlaying(false);
        return;
      }
      setT(next);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, total]);

  let idx = starts.findIndex((s, i) => t >= s && t < s + shots[i].duration);
  if (idx < 0) idx = shots.length - 1;
  const shot = shots[idx];
  const local = t - starts[idx];
  const p = Math.min(1, local / shot.duration);
  const remain = shot.duration - local;
  const next = shots[idx + 1];
  const tDur = Math.min(shot.fx?.transitionDur ?? DEFAULT_TRANSITION_DUR, shot.duration * 0.9);
  const tid = next ? resolveTransition(shot.fx?.transition, shot.transition) : undefined;
  const tp = tid && remain < tDur ? 1 - remain / tDur : -1;
  const endFade = !next && shot.transition === 'Fade' && remain < tDur ? 1 - remain / tDur : 0;

  const seekShot = (i: number) => {
    const c = Math.max(0, Math.min(shots.length - 1, i));
    setT(starts[c]);
  };

  const live = useRef({ idx, local, seekShot, onClose });
  live.current = { idx, local, seekShot, onClose };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') live.current.onClose();
      else if (e.key === ' ') {
        e.preventDefault();
        setPlaying((v) => {
          if (!v && tRef.current >= total) setT(0);
          return !v;
        });
      } else if (e.key === 'ArrowRight') live.current.seekShot(live.current.idx + 1);
      else if (e.key.toLowerCase() === 'n') setNotes((v) => !v);
      else if (e.key === 'ArrowLeft') live.current.seekShot(live.current.local > 0.6 ? live.current.idx : live.current.idx - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [total]);

  const toggle = () => {
    if (!playing && t >= total) setT(0);
    setPlaying((v) => !v);
  };

  return (
    <div className="fixed inset-0 z-50 flex animate-fade flex-col bg-black text-[#f2f0eb]" role="dialog" aria-label="Animatic player">
      <div className="flex items-center gap-3 px-5 py-3">
        <span className="font-display text-sm font-medium tracking-tight">{project.title}</span>
        <span className="font-mono text-[10px] uppercase tracking-wider text-white/40">Animatic · {project.aspect}</span>
        <button onClick={() => setNotes((v) => !v)} aria-pressed={notes} className={`ml-auto rounded-md px-2 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors duration-[120ms] ${notes ? 'bg-white/15 text-white' : 'text-white/50 hover:bg-white/10 hover:text-white'}`} title="Show shot notes (N)">
          Notes
        </button>
        <button onClick={onClose} className="rounded-md p-1.5 text-white/60 transition-colors duration-[120ms] hover:bg-white/10 hover:text-white" aria-label="Close animatic">
          <X size={18} />
        </button>
      </div>

      <div className="relative flex min-h-0 flex-1 items-center justify-center px-4 sm:px-10">
        <div className="relative" style={{ width: `min(100%, 1200px, calc((100vh - 190px) * ${aspectRatio(project.aspect)}))` }}>
          <div className="relative overflow-hidden">
            {tid && tp >= 0 && next ? (
              <>
                <div style={{ aspectRatio: `${aspectRatio(project.aspect)}` }} />
                <TransitionStage className="bg-black" frame={transitionFrame(tid, tp)} a={<ShotLayer shot={shot} aspect={project.aspect} progress={p} projectLook={project.look} />} b={<ShotLayer shot={next} aspect={project.aspect} progress={0} projectLook={project.look} />} />
              </>
            ) : (
              <ShotLayer shot={shot} aspect={project.aspect} progress={p} projectLook={project.look} />
            )}
            {endFade > 0 && <div className="absolute inset-0 z-[5] bg-black" style={{ opacity: endFade }} />}
            {notes && (
            <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 bg-gradient-to-t from-black/80 to-transparent px-5 pb-4 pt-12">
              <div key={shot.id} className="animate-rise">
                <div className="font-mono text-[10px] uppercase tracking-wider text-white/50">
                  {String(idx + 1).padStart(2, '0')} · {FRAMING_LABEL[shot.framing]} · {shot.lens}mm · {shot.move}
                </div>
                <div className="mt-1 font-display text-lg font-medium tracking-tight sm:text-xl">{shot.title}</div>
                {shot.action && <p className="mt-1 max-w-2xl text-sm leading-relaxed text-white/75">{shot.action}</p>}
                {shot.audio && <p className="mt-1 font-mono text-[10.5px] text-white/45">Sound: {shot.audio}</p>}
              </div>
            </div>
            )}
          </div>
        </div>
      </div>

      <div className="px-5 pb-5 pt-4">
        <div className="mb-3 flex h-8 gap-0.5" role="group" aria-label="Shots">
          {shots.map((s, i) => (
            <button
              key={s.id}
              onClick={() => seekShot(i)}
              style={{ flex: s.duration }}
              className={`relative min-w-[6px] overflow-hidden rounded-sm transition-colors duration-[120ms] ${i === idx ? 'bg-white/20' : 'bg-white/[0.07] hover:bg-white/[0.12]'}`}
              aria-label={`Shot ${i + 1}: ${s.title}`}
            >
              {i === idx && <span className="absolute inset-y-0 left-0 bg-accent/60" style={{ width: `${p * 100}%` }} />}
              {i < idx && <span className="absolute inset-0 bg-white/10" />}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => seekShot(idx - 1)} className="rounded-md p-2 text-white/70 hover:bg-white/10 hover:text-white" aria-label="Previous shot">
            <SkipBack size={16} />
          </button>
          <button onClick={toggle} className="flex h-10 w-10 items-center justify-center rounded-full bg-white text-black transition-transform duration-150 hover:scale-105 active:scale-95" aria-label={playing ? 'Pause' : 'Play'}>
            {playing ? <Pause size={16} /> : <Play size={16} className="ml-0.5" />}
          </button>
          <button onClick={() => seekShot(idx + 1)} className="rounded-md p-2 text-white/70 hover:bg-white/10 hover:text-white" aria-label="Next shot">
            <SkipForward size={16} />
          </button>
          <span className="ml-3 font-mono text-xs text-white/60">
            {timecode(t)} <span className="text-white/30">/ {timecode(total)}</span>
          </span>
          <span className="ml-auto hidden font-mono text-[10px] text-white/35 sm:inline">Space play · ← → shots · N notes · Esc close</span>
        </div>
      </div>
    </div>
  );
}
