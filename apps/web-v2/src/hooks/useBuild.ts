import { useCallback, useEffect, useState } from 'react';
import { useHistory } from '@/hooks/useHistory';
import { ENTRY, newProject, type BuildFile, type BuildProject } from '@/build/model';
import { load, save } from '@/lib/storage';

const KEY = 'hina.build';
const ACTIVE = 'hina.build.active';

export function useBuild() {
  const h = useHistory<BuildProject[]>(() => {
    const saved = load<BuildProject[]>(KEY, []);
    return Array.isArray(saved) && saved.length && saved.every((p) => Array.isArray(p?.files)) ? saved : [newProject('landing')];
  }, 200);
  const projects = h.value;
  const { commit } = h;
  const [activeId, setActiveId] = useState(() => load<string>(ACTIVE, ''));
  const active = projects.find((p) => p.id === activeId) ?? projects[0];

  useEffect(() => {
    const t = setTimeout(() => save(KEY, projects), 400);
    return () => clearTimeout(t);
  }, [projects]);
  useEffect(() => {
    save(ACTIVE, active.id);
  }, [active.id]);

  const updateProject = useCallback(
    (fn: (p: BuildProject) => BuildProject, tag?: string) => {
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

  const add = useCallback(
    (p: BuildProject) => {
      commit((ps) => [p, ...ps]);
      setActiveId(p.id);
    },
    [commit],
  );

  const remove = (id: string) =>
    commit((ps) => {
      const rest = ps.filter((p) => p.id !== id);
      return rest.length ? rest : [newProject()];
    });

  const setFiles = (fn: (files: BuildFile[]) => BuildFile[], tag?: string) =>
    updateProject((p) => {
      const files = fn(p.files);
      return files === p.files ? p : { ...p, files };
    }, tag);

  const writeFile = (path: string, content: string) =>
    setFiles((fs) => (fs.find((f) => f.path === path)?.content === content ? fs : fs.map((f) => (f.path === path ? { ...f, content } : f))), `edit-${path}`);

  const addFile = (path: string) => setFiles((fs) => (fs.some((f) => f.path === path) ? fs : [...fs, { path, content: '' }]));

  const renameFile = (from: string, to: string) =>
    setFiles((fs) => (from === ENTRY || from === to || fs.some((f) => f.path === to) ? fs : fs.map((f) => (f.path === from ? { ...f, path: to } : f))));

  const removeFile = (path: string) => setFiles((fs) => (path === ENTRY ? fs : fs.filter((f) => f.path !== path)));

  return {
    projects,
    active,
    select: setActiveId,
    add,
    remove,
    rename: (name: string) => updateProject((p) => ({ ...p, name }), 'name'),
    setFiles,
    writeFile,
    addFile,
    renameFile,
    removeFile,
    undo: h.undo,
    redo: h.redo,
    canUndo: h.canUndo,
    canRedo: h.canRedo,
  };
}

export type BuildApi = ReturnType<typeof useBuild>;
