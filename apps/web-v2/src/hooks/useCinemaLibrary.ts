import { useCallback, useEffect, useRef, useState } from 'react';
import { getBackendUrl } from '@/lib/backend';

export type FavoriteKind = 'transition' | 'title' | 'look' | 'stack' | 'stock';
export type PresetKind = 'title' | 'finish';

export interface SavedPreset {
  id: string;
  kind: PresetKind;
  name: string;
  data: unknown;
  created_at: string;
}

const apiBase = () => getBackendUrl();

/** Favorites and user presets for the Cinema library, persisted via apps/api storage endpoints. */
export function useCinemaLibrary() {
  const [favorites, setFavorites] = useState<Set<string>>(new Set());
  const [presets, setPresets] = useState<SavedPreset[]>([]);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [error, setError] = useState('');
  const favRef = useRef(favorites);
  favRef.current = favorites;

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [fRes, pRes] = await Promise.all([
          fetch(`${apiBase()}/api/v1/storage/cinema/favorites`, { signal: AbortSignal.timeout(8000) }),
          fetch(`${apiBase()}/api/v1/storage/cinema/presets`, { signal: AbortSignal.timeout(8000) }),
        ]);
        if (!alive) return;
        if (!fRes.ok || !pRes.ok) {
          setStatus('error');
          setError('Favorites and saved presets could not be loaded. The library still works, but stars and presets will not be saved.');
          return;
        }
        const fJson = (await fRes.json()) as { items?: { resource_id: string }[] };
        const pJson = (await pRes.json()) as { items?: SavedPreset[] };
        setFavorites(new Set((fJson.items ?? []).map((r) => String(r.resource_id))));
        setPresets(pJson.items ?? []);
        setStatus('ready');
      } catch {
        if (!alive) return;
        setStatus('error');
        setError('Favorites and saved presets could not be loaded. The library still works, but stars and presets will not be saved.');
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const toggleFavorite = useCallback(async (id: string, kind: FavoriteKind) => {
    const had = favRef.current.has(id);
    setFavorites((s) => {
      const n = new Set(s);
      if (had) n.delete(id);
      else n.add(id);
      return n;
    });
    try {
      const res = had
        ? await fetch(`${apiBase()}/api/v1/storage/cinema/favorites/${encodeURIComponent(id)}`, { method: 'DELETE' })
        : await fetch(`${apiBase()}/api/v1/storage/cinema/favorites`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ resource_id: id, kind }),
          });
      if (!res.ok) throw new Error('Failed to persist favorite');
    } catch {
      setFavorites((s) => {
        const n = new Set(s);
        if (had) n.add(id);
        else n.delete(id);
        return n;
      });
      setError('That star could not be saved. Check your connection and try again.');
    }
  }, []);

  const savePreset = useCallback(async (kind: PresetKind, name: string, data: unknown) => {
    try {
      const res = await fetch(`${apiBase()}/api/v1/storage/cinema/presets`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind, name: name.trim().slice(0, 80) || 'Untitled preset', data }),
      });
      if (!res.ok) throw new Error('Failed to save preset');
      const json = (await res.json()) as { item?: SavedPreset };
      if (!json.item) throw new Error('Missing preset row');
      setPresets((ps) => [json.item!, ...ps]);
      return true;
    } catch {
      setError('The preset could not be saved. Try again.');
      return false;
    }
  }, []);

  const deletePreset = useCallback(async (id: string) => {
    try {
      const res = await fetch(`${apiBase()}/api/v1/storage/cinema/presets/${encodeURIComponent(id)}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Failed to delete preset');
      setPresets((ps) => ps.filter((p) => p.id !== id));
    } catch {
      setError('The preset could not be deleted. Try again.');
    }
  }, []);

  return { favorites, presets, status, error, clearError: () => setError(''), toggleFavorite, savePreset, deletePreset };
}

export type CinemaLibraryApi = ReturnType<typeof useCinemaLibrary>;
