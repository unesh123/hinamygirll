import { useEffect, useState } from 'react';

const WORD = ['H', 'I', 'N', 'A', '.'];

export default function Intro({ onDone }: { onDone: () => void }) {
  const [phase, setPhase] = useState(0);

  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const steps = reduced ? [10, 20, 600, 900] : [80, 900, 2300, 2750];
    const timers = steps.map((ms, i) => window.setTimeout(() => (i === 3 ? onDone() : setPhase(i + 1)), ms));
    const skip = () => onDone();
    window.addEventListener('keydown', skip);
    return () => {
      timers.forEach(clearTimeout);
      window.removeEventListener('keydown', skip);
    };
  }, [onDone]);

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center overflow-hidden bg-[rgb(7,7,9)] text-[rgb(240,238,233)] transition-[opacity,transform] duration-[420ms] ease-out ${
        phase >= 3 ? 'pointer-events-none scale-[1.02] opacity-0' : ''
      }`}
      onClick={onDone}
      role="dialog"
      aria-label="HINA introduction"
    >
      <div
        className="pointer-events-none absolute inset-0 opacity-60"
        style={{ background: 'radial-gradient(60% 50% at 50% 55%, rgba(76,141,255,0.12), transparent 70%)' }}
      />
      <div className="relative flex flex-col items-center" style={{ perspective: 900 }}>
        <h1 className="flex font-display leading-none" style={{ fontSize: 'clamp(88px, 18vw, 240px)', letterSpacing: '-0.055em' }}>
          {WORD.map((ch, i) => (
            <span key={i} className="relative inline-block overflow-hidden pb-[0.06em]">
              <span
                className="inline-block"
                style={{
                  transform: phase >= 1 ? 'translate3d(0,0,0) rotateX(0deg)' : 'translate3d(0,105%,0) rotateX(-40deg)',
                  fontVariationSettings: `'wght' ${phase >= 2 ? 640 : 300}`,
                  fontWeight: phase >= 2 ? 640 : 300,
                  color: ch === '.' ? 'rgb(76,141,255)' : undefined,
                  transition: `transform 760ms cubic-bezier(0.16,1,0.3,1) ${i * 70}ms, font-variation-settings 900ms cubic-bezier(0.65,0,0.35,1) ${i * 45}ms, font-weight 900ms cubic-bezier(0.65,0,0.35,1) ${i * 45}ms`,
                }}
              >
                {ch}
              </span>
            </span>
          ))}
        </h1>
        <div className="relative mt-4 h-px w-[min(60vw,520px)] overflow-hidden">
          <div
            className="absolute inset-y-0 left-0 w-full bg-gradient-to-r from-transparent via-[rgb(56,214,236)] to-transparent"
            style={{
              transform: phase >= 1 ? 'translateX(0)' : 'translateX(-100%)',
              transition: 'transform 1100ms cubic-bezier(0.65,0,0.35,1) 250ms',
            }}
          />
        </div>
        <p
          className="mt-5 overflow-hidden font-sans text-lg italic tracking-tight text-[rgb(170,170,178)] md:text-xl"
          style={{ clipPath: phase >= 2 ? 'inset(0 0 0 0)' : 'inset(0 100% 0 0)', transition: 'clip-path 800ms cubic-bezier(0.65,0,0.35,1)' }}
        >
          Intelligence in motion.
        </p>
      </div>
      <button
        onClick={(e) => {
          e.stopPropagation();
          onDone();
        }}
        className="absolute bottom-8 right-8 font-mono text-micro uppercase text-[rgb(120,120,128)] transition-colors duration-[120ms] hover:text-white"
      >
        Skip — any key
      </button>
      <div className="absolute bottom-8 left-8 font-mono text-micro uppercase text-[rgb(90,90,98)]">HINA OS / v0.1</div>
    </div>
  );
}
