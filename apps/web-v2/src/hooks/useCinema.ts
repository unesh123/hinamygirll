import { useCallback, useEffect, useState } from 'react';
import { useHistory } from '@/hooks/useHistory';
import { applyStoryboard, newProject, newShot, type CinemaProject, type Shot } from '@/cinema/model';
import { load, save } from '@/lib/storage';
import { uid } from '@/lib/types';

const KEY = 'hina.cinema';
const ACTIVE = 'hina.cinema.active';

export function useCinema() {
  const h = useHistory<CinemaProject[]>(() => {
    const saved = load<CinemaProject[]>(KEY, []);
    return Array.isArray(saved) && saved.length && saved.every((p) => Array.isArray(p?.shots)) ? saved : [newProject()];
  });
  const projects = h.value;
  const { commit } = h;
  const [activeId, setActiveId] = useState(() => load<string>(ACTIVE, ''));
  const active = projects.find((p) => p.id === activeId) ?? projects[0];

  useEffect(() => {
    const t = setTimeout(() => save(KEY, projects), 300);
    return () => clearTimeout(t);
  }, [projects]);
  useEffect(() => {
    save(ACTIVE, active.id);
  }, [active.id]);

  const updateProject = useCallback(
    (fn: (p: CinemaProject) => CinemaProject, tag?: string) => {
      const id = active.id;
      commit((ps) => {
        let changed = false;
        const out = ps.map((p) => {
          if (p.id !== id) return p;
          const next = fn(p);
          if (next === p) return p;
          changed = true;
          return { ...next, updatedAt: Date.now() };
        });
        return changed ? out : ps;
      }, tag && `${tag}-${id}`);
    },
    [active.id, commit],
  );

  const create = useCallback(() => {
    const p = newProject();
    commit((ps) => [p, ...ps]);
    setActiveId(p.id);
    return p;
  }, [commit]);

  const importStoryboard = useCallback(
    (raw: unknown) => {
      const p = applyStoryboard(newProject(), raw);
      commit((ps) => [p, ...ps]);
      setActiveId(p.id);
    },
    [commit],
  );

  const remove = useCallback(
    (id: string) => {
      commit((ps) => {
        const rest = ps.filter((p) => p.id !== id);
        return rest.length ? rest : [newProject()];
      });
    },
    [commit],
  );

  const updateShot = (shotId: string, patch: Partial<Shot>, tag?: string) =>
    updateProject((p) => ({ ...p, shots: p.shots.map((s) => (s.id === shotId ? { ...s, ...patch } : s)) }), tag && `${tag}-${shotId}`);

  const addShot = (afterId?: string): Shot => {
    const s = newShot({ title: `Shot ${active.shots.length + 1}` });
    updateProject((p) => {
      const i = afterId ? p.shots.findIndex((x) => x.id === afterId) : -1;
      const shots = [...p.shots];
      shots.splice(i >= 0 ? i + 1 : shots.length, 0, s);
      return { ...p, shots };
    });
    return s;
  };

  const duplicateShot = (shotId: string): string => {
    const id = uid();
    updateProject((p) => {
      const i = p.shots.findIndex((x) => x.id === shotId);
      if (i < 0) return p;
      const shots = [...p.shots];
      shots.splice(i + 1, 0, { ...p.shots[i], id, title: `${p.shots[i].title} (alt)` });
      return { ...p, shots };
    });
    return id;
  };

  const removeShot = (shotId: string) => updateProject((p) => ({ ...p, shots: p.shots.filter((s) => s.id !== shotId) }));

  const moveShot = (from: number, to: number) =>
    updateProject((p) => {
      if (from === to || to < 0 || to >= p.shots.length) return p;
      const shots = [...p.shots];
      const [s] = shots.splice(from, 1);
      shots.splice(to, 0, s);
      return { ...p, shots };
    });

  return {
    projects,
    active,
    select: setActiveId,
    create,
    importStoryboard,
    remove,
    updateProject,
    updateShot,
    addShot,
    duplicateShot,
    removeShot,
    moveShot,
    undo: h.undo,
    redo: h.redo,
    canUndo: h.canUndo,
    canRedo: h.canRedo,
  };
}

export type CinemaApi = ReturnType<typeof useCinema>;
