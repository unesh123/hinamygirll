import type { PointerEvent as ReactPointerEvent } from 'react';

// A full-page shield keeps iframes from swallowing pointer events mid-drag.
export function startDrag(e: ReactPointerEvent, cursor: string, onMove: (dx: number, dy: number, ev: PointerEvent) => void, onEnd?: () => void) {
  e.preventDefault();
  const x0 = e.clientX;
  const y0 = e.clientY;
  const shield = document.createElement('div');
  shield.style.cssText = `position:fixed;inset:0;z-index:9999;cursor:${cursor};`;
  document.body.appendChild(shield);
  document.body.style.userSelect = 'none';
  const move = (ev: PointerEvent) => onMove(ev.clientX - x0, ev.clientY - y0, ev);
  const up = () => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', up);
    shield.remove();
    document.body.style.userSelect = '';
    onEnd?.();
  };
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', up);
}
