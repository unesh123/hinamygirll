import { useCallback, useRef, useState } from 'react';

interface H<T> {
  past: T[];
  present: T;
  future: T[];
}

/** Undo stack; consecutive commits sharing a `tag` within 600ms collapse into one step (slider drags). */
export function useHistory<T>(initial: () => T, limit = 120) {
  const [h, setH] = useState<H<T>>(() => ({ past: [], present: initial(), future: [] }));
  const last = useRef<{ tag?: string; at: number }>({ at: 0 });

  const commit = useCallback(
    (fn: (prev: T) => T, tag?: string) => {
      const now = Date.now();
      const merge = tag != null && last.current.tag === tag && now - last.current.at < 600;
      last.current = { tag, at: now };
      setH((s) => {
        const next = fn(s.present);
        if (next === s.present) return s;
        return { past: merge ? s.past : [...s.past, s.present].slice(-limit), present: next, future: [] };
      });
    },
    [limit],
  );

  const undo = useCallback(() => {
    last.current = { at: 0 };
    setH((s) => (s.past.length ? { past: s.past.slice(0, -1), present: s.past[s.past.length - 1], future: [s.present, ...s.future] } : s));
  }, []);
  const redo = useCallback(() => {
    last.current = { at: 0 };
    setH((s) => (s.future.length ? { past: [...s.past, s.present], present: s.future[0], future: s.future.slice(1) } : s));
  }, []);

  return { value: h.present, commit, undo, redo, canUndo: h.past.length > 0, canRedo: h.future.length > 0, depth: h.past.length };
}
