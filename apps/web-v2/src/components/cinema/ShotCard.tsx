import { ArrowRight, GripVertical } from 'lucide-react';
import ShotLayer from '@/components/cinema/ShotLayer';
import { transitionLabel, type CinemaAspect, type Shot } from '@/cinema/model';

interface Props {
  shot: Shot;
  index: number;
  aspect: CinemaAspect;
  projectLook?: string;
  selected: boolean;
  dropTarget: boolean;
  onSelect: () => void;
  onDragStart: () => void;
  onDragOver: () => void;
  onDrop: () => void;
  onDragEnd: () => void;
}

export default function ShotCard({ shot, index, aspect, projectLook = '', selected, dropTarget, onSelect, onDragStart, onDragOver, onDrop, onDragEnd }: Props) {
  const trans = transitionLabel(shot);
  return (
    <div
      draggable
      onDragStart={(e) => {
        e.dataTransfer.effectAllowed = 'move';
        onDragStart();
      }}
      onDragOver={(e) => {
        e.preventDefault();
        onDragOver();
      }}
      onDrop={(e) => {
        e.preventDefault();
        onDrop();
      }}
      onDragEnd={onDragEnd}
      className={`group relative animate-rise rounded-xl border bg-surface transition-[border-color,transform,box-shadow] duration-[160ms] ease-out hover:-translate-y-0.5 hover:shadow-[0_18px_40px_-24px_rgb(0_0_0/0.6)] ${
        selected ? 'border-accent/70' : 'hairline hover:border-line/25'
      } ${dropTarget ? 'ring-2 ring-accent/50 ring-offset-2 ring-offset-bg' : ''}`}
      style={{ animationDelay: `${Math.min(index, 12) * 30}ms` }}
    >
      <button onClick={onSelect} className="block w-full text-left" aria-pressed={selected} aria-label={`Shot ${index + 1}: ${shot.title}`}>
        <div className="relative overflow-hidden rounded-t-xl">
          <ShotLayer shot={shot} aspect={aspect} progress={0.5} guides titleK={1} projectLook={projectLook} />
          <span className="absolute left-2 top-2 rounded bg-black/60 px-1.5 py-0.5 font-mono text-[10px] text-white/85 backdrop-blur">{String(index + 1).padStart(2, '0')}</span>
          <span className="absolute right-2 top-2 rounded bg-black/60 px-1.5 py-0.5 font-mono text-[10px] text-white/85 backdrop-blur">{shot.duration.toFixed(1)}s</span>
        </div>
        <div className="px-3 pb-3 pt-2.5">
          <div className="truncate font-display text-[14px] font-medium tracking-tight text-ink">{shot.title}</div>
          <div className="mt-0.5 font-mono text-[10.5px] text-faint">
            {shot.framing} · {shot.lens}mm · {shot.move}
          </div>
          {shot.action && <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-dim">{shot.action}</p>}
        </div>
      </button>
      <span className="pointer-events-none absolute bottom-3 right-2 cursor-grab text-faint opacity-0 transition-opacity duration-[120ms] group-hover:opacity-100" aria-hidden>
        <GripVertical size={14} />
      </span>
      {trans !== 'Cut' && (
        <span className="absolute -right-3 top-1/3 z-10 hidden max-w-[140px] items-center gap-0.5 rounded-full border border-line/10 bg-raised px-1.5 py-0.5 font-mono text-[9px] text-dim sm:flex" title={`Transition: ${trans}`}>
          <ArrowRight size={9} className="shrink-0" />
          <span className="truncate">{trans}</span>
        </span>
      )}
    </div>
  );
}
